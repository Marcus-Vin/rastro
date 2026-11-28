"""Testes da esteira `python -m rastro.policia` com ler_bo e montar_redes falsos: nenhuma chamada à IA."""

import json
import re
import threading
from pathlib import Path

import pytest

import rastro.policia
from rastro.comum import ia
from rastro.comum import normalizar
from rastro.comum.bancos import BANCOS
from rastro.comum.ia import CacheAusente
from rastro.comum.modelos import BO, Leitura
from rastro.policia import __main__ as esteira
from rastro.policia.leitura import ler_bo as ler_bo_real

PASTA_TESTE = Path(esteira.__file__).resolve().parent / "teste"
ARQUIVOS = ("policia_extracao.json", "grupos_policia.json", "policia_travas.json", "policia_ids.json")


def _bo(numero: int) -> dict:
    return {
        "id": f"BO-{numero:04d}",
        "delegacia": "DP Teste",
        "registrado_em": "2026-10-14",
        "texto": f"Paguei no pix chave{numero % 2}@exemplo.com, não é verdade que acabou.",
        "anexos": [],
    }


def ler_bo_falso(bo: dict, forcar_ao_vivo: bool = False) -> dict:
    chave = re.search(r"\S+@exemplo\.com", bo["texto"]).group()
    return {
        "id": bo["id"],
        "dados": [
            {
                "campo": "chave_pix",
                "valor_original": chave,
                "papel": "golpista",
                "trecho": f"no pix {chave}",
                "fonte": "texto",
                "padronizado": chave,
                "aceito": True,
                "motivo": "",
            },
            {
                "campo": "telefone",
                "valor_original": "83 98877-6655",
                "papel": "vitima",
                "trecho": "83 98877-6655",
                "fonte": "texto",
                "padronizado": "83988776655",
                "aceito": False,
                "motivo": "telefone da vítima: não liga casos",
            },
        ],
    }


def montar_redes_falso(itens: list[dict]) -> dict:
    por_chave: dict[str, list[str]] = {}
    for item in itens:
        por_chave.setdefault(item["dados"][0]["padronizado"], []).append(item["id"])
    grupos = [
        {"grupo_id": f"G-{n}", "itens": sorted(ids), "contas": [], "ligacoes": []}
        for n, (_, ids) in enumerate(sorted(por_chave.items()), start=1)
        if len(ids) > 1
    ]
    ids = {g["grupo_id"]: [f"chave:{chave}" for chave, bos in por_chave.items() if sorted(bos) == g["itens"]] for g in grupos}
    return {"grupos": {"sistema": "policia", "grupos": grupos}, "travas": [], "ids": ids}


@pytest.fixture
def ambiente(tmp_path, monkeypatch):
    monkeypatch.setattr(rastro.policia, "ler_bo", ler_bo_falso, raising=False)
    monkeypatch.setattr(rastro.policia, "montar_redes", montar_redes_falso, raising=False)
    monkeypatch.setenv("RASTRO_MODO", "replay")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    return tmp_path


def _entrada(pasta: Path, bos: list[dict]) -> Path:
    caminho = pasta / "bos.jsonl"
    caminho.write_text("".join(json.dumps(bo, ensure_ascii=False) + "\n" for bo in bos), encoding="utf-8")
    return caminho


def _rodar(pasta: Path, bos: list[dict], *extras: str) -> int:
    return esteira.main(["--entrada", str(_entrada(pasta, bos)), "--saidas", str(pasta / "saidas"), *extras])


def _saida(pasta: Path, nome: str):
    return json.loads((pasta / "saidas" / nome).read_text(encoding="utf-8"))


def test_grava_as_quatro_saidas(ambiente):
    assert _rodar(ambiente, [_bo(n) for n in range(1, 7)]) == 0

    extracao = _saida(ambiente, "policia_extracao.json")
    assert [item["id"] for item in extracao["itens"]] == [f"BO-{n:04d}" for n in range(1, 7)]
    grupos = _saida(ambiente, "grupos_policia.json")
    assert grupos["sistema"] == "policia"
    assert [g["itens"] for g in grupos["grupos"]] == [
        ["BO-0002", "BO-0004", "BO-0006"],
        ["BO-0001", "BO-0003", "BO-0005"],
    ]
    assert _saida(ambiente, "policia_travas.json") == []
    assert _saida(ambiente, "policia_ids.json") == {
        "G-1": ["chave:chave0@exemplo.com"],
        "G-2": ["chave:chave1@exemplo.com"],
    }
    assert not list((ambiente / "saidas").glob("*.tmp"))


def test_saida_em_utf8_sem_escapar_acento(ambiente):
    assert _rodar(ambiente, [_bo(1), _bo(3)]) == 0
    bruto = (ambiente / "saidas" / "policia_extracao.json").read_bytes()
    assert "telefone da vítima: não liga casos".encode("utf-8") in bruto
    assert b"\\u" not in bruto
    assert b"\r\n" not in bruto


def test_ordem_nao_depende_de_qual_leitura_termina_primeiro(ambiente, monkeypatch):
    bos = [_bo(n) for n in range(1, 17)]
    assert _rodar(ambiente, bos) == 0
    antes = {nome: (ambiente / "saidas" / nome).read_bytes() for nome in ARQUIVOS}

    largada = threading.Event()

    def ler_bo_fora_de_ordem(bo, forcar_ao_vivo=False):
        # O primeiro BO só termina depois que o último começou.
        if bo["id"] == "BO-0001":
            largada.wait(timeout=5)
        if bo["id"] == "BO-0016":
            largada.set()
        return ler_bo_falso(bo)

    monkeypatch.setattr(rastro.policia, "ler_bo", ler_bo_fora_de_ordem)
    assert _rodar(ambiente, bos) == 0
    assert {nome: (ambiente / "saidas" / nome).read_bytes() for nome in ARQUIVOS} == antes


def test_no_maximo_oito_em_paralelo_e_opcao_para_quatro(ambiente, monkeypatch):
    trava = threading.Lock()
    estado = {"agora": 0, "pico": 0}
    cheio = threading.Barrier(4, timeout=5)

    def ler_bo_contando(bo, forcar_ao_vivo=False):
        with trava:
            estado["agora"] += 1
            estado["pico"] = max(estado["pico"], estado["agora"])
        try:
            cheio.wait()
        except threading.BrokenBarrierError:
            pass
        with trava:
            estado["agora"] -= 1
        return ler_bo_falso(bo)

    monkeypatch.setattr(rastro.policia, "ler_bo", ler_bo_contando)
    assert _rodar(ambiente, [_bo(n) for n in range(1, 13)], "--workers", "4") == 0
    assert estado["pico"] == 4
    assert esteira.MAX_WORKERS == 8
    with pytest.raises(SystemExit):
        _rodar(ambiente, [_bo(1)], "--workers", "9")


def test_limite_roda_so_os_primeiros(ambiente):
    assert _rodar(ambiente, [_bo(n) for n in range(1, 10)], "--limite", "3") == 0
    assert [i["id"] for i in _saida(ambiente, "policia_extracao.json")["itens"]] == ["BO-0001", "BO-0002", "BO-0003"]


def test_cache_ausente_grava_os_outros_bo_com_falha(ambiente, monkeypatch, capsys):
    bos = [_bo(n) for n in range(1, 7)]
    assert _rodar(ambiente, bos) == 0

    def ler_bo_sem_cache(bo, forcar_ao_vivo=False):
        if bo["id"] == "BO-0002":
            raise CacheAusente(f"Replay sem cache: falta a entrada '{bo['id']}'.")
        return ler_bo_falso(bo)

    monkeypatch.setattr(rastro.policia, "ler_bo", ler_bo_sem_cache)
    capsys.readouterr()
    assert _rodar(ambiente, bos) == esteira.COM_FALHA

    assert [item["id"] for item in _saida(ambiente, "policia_extracao.json")["itens"]] == [
        "BO-0001", "BO-0003", "BO-0004", "BO-0005", "BO-0006",
    ]
    erro = capsys.readouterr().err
    assert "BO-0002" in erro and "sem resposta gravada" in erro
    dica = "Para gravar a resposta desses BOs, rode com RASTRO_MODO=ao_vivo (peça ao dono do P2)."
    assert dica in erro and erro.index("sem resposta gravada") < erro.index(dica)
    assert "BO-0003" not in erro
    assert "Traceback" not in erro


def test_cache_ausente_sem_rodada_anterior_nao_grava_nada(ambiente, monkeypatch, capsys):
    def sem_cache(bo, forcar_ao_vivo=False):
        raise CacheAusente("Replay sem cache.")

    monkeypatch.setattr(rastro.policia, "ler_bo", sem_cache)
    assert _rodar(ambiente, [_bo(1), _bo(2)]) == esteira.NAO_GRAVOU
    assert not (ambiente / "saidas").exists()
    erro = capsys.readouterr().err
    assert "sem resposta gravada" in erro
    assert "Para gravar a resposta desses BOs" in erro


def test_todos_sem_cache_preservam_saidas_anteriores(ambiente, monkeypatch):
    bos = [_bo(n) for n in range(1, 5)]
    assert _rodar(ambiente, bos) == 0
    antes = {nome: (ambiente / "saidas" / nome).read_bytes() for nome in ARQUIVOS}

    def sem_cache(bo, forcar_ao_vivo=False):
        raise CacheAusente(f"Replay sem cache: falta a entrada '{bo['id']}'.")

    monkeypatch.setattr(rastro.policia, "ler_bo", sem_cache)
    assert _rodar(ambiente, bos) == esteira.NAO_GRAVOU
    assert {nome: (ambiente / "saidas" / nome).read_bytes() for nome in ARQUIVOS} == antes


def test_cache_invalido_grava_os_outros_bo_com_falha(ambiente, monkeypatch, capsys):
    bos = [_bo(n) for n in range(1, 5)]
    assert _rodar(ambiente, bos) == 0
    monkeypatch.setattr(ia, "PASTA_CACHE", ambiente / "cache" / "ia")

    for bo in bos:
        entrada = {"id": bo["id"], "texto": bo["texto"], "anexos": []}
        arquivo = ia.caminho_cache("ler_bo", ia.calcular_hash("ler_bo", entrada, Leitura))
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        if bo["id"] == "BO-0003":
            conteudo = '{"saida": {"dados": ['
        else:
            chave = re.search(r"\S+@exemplo\.com", bo["texto"]).group()
            item = {
                "campo": "chave_pix",
                "valor_original": chave,
                "papel": "golpista",
                "trecho": f"no pix {chave}",
                "fonte": "texto",
            }
            conteudo = json.dumps({"saida": {"dados": [item]}}, ensure_ascii=False)
        arquivo.write_text(conteudo, encoding="utf-8")

    monkeypatch.setattr(rastro.policia, "ler_bo", ler_bo_real)
    capsys.readouterr()
    assert _rodar(ambiente, bos) == esteira.COM_FALHA
    assert [item["id"] for item in _saida(ambiente, "policia_extracao.json")["itens"]] == [
        "BO-0001", "BO-0002", "BO-0004",
    ]
    erro = capsys.readouterr().err
    assert "BO-0003" in erro and "sem resposta gravada: Cache inválido" in erro
    assert "Para gravar a resposta desses BOs, rode com RASTRO_MODO=ao_vivo (peça ao dono do P2)." in erro
    assert "Traceback" not in erro


def test_bo_que_falha_nao_derruba_os_outros(ambiente, monkeypatch, capsys):
    def ler_bo_com_erro(bo, forcar_ao_vivo=False):
        if bo["id"] == "BO-0003":
            raise RuntimeError("resposta inválida da IA")
        return ler_bo_falso(bo)

    monkeypatch.setattr(rastro.policia, "ler_bo", ler_bo_com_erro)
    assert _rodar(ambiente, [_bo(n) for n in range(1, 6)]) == esteira.COM_FALHA

    assert [i["id"] for i in _saida(ambiente, "policia_extracao.json")["itens"]] == [
        "BO-0001", "BO-0002", "BO-0004", "BO-0005",
    ]
    erro = capsys.readouterr().err
    assert "BO-0003" in erro and "resposta inválida da IA" in erro


def test_linha_invalida_vai_para_o_resumo(ambiente, capsys):
    caminho = _entrada(ambiente, [_bo(1), _bo(3)])
    with caminho.open("a", encoding="utf-8") as arquivo:
        arquivo.write("{isto não é json\n\n" + json.dumps(_bo(1)) + "\n")
    assert esteira.main(["--entrada", str(caminho), "--saidas", str(ambiente / "saidas")]) == esteira.COM_FALHA
    assert len(_saida(ambiente, "policia_extracao.json")["itens"]) == 2
    erro = capsys.readouterr().err
    assert "linha 3" in erro and "id repetido" in erro


def test_separador_unicode_no_texto_nao_quebra_o_bo(ambiente):
    bo = _bo(1)
    bo["texto"] += "\u2028segundo parágrafo\x0ccom quebra de página"
    assert _rodar(ambiente, [bo, _bo(3)]) == 0
    assert len(_saida(ambiente, "policia_extracao.json")["itens"]) == 2


def test_linha_fora_do_utf8_nao_derruba_as_outras(ambiente, capsys):
    caminho = _entrada(ambiente, [_bo(1), _bo(3)])
    with caminho.open("ab") as arquivo:
        arquivo.write(b'{"id": "BO-0005", "texto": "n\xe3o"}\r\n')
    assert esteira.main(["--entrada", str(caminho), "--saidas", str(ambiente / "saidas")]) == esteira.COM_FALHA
    assert len(_saida(ambiente, "policia_extracao.json")["itens"]) == 2
    erro = capsys.readouterr().err
    assert "linha 3" in erro and "UTF-8" in erro and "Traceback" not in erro


def test_limite_ignora_linha_invalida_depois_do_corte(ambiente):
    caminho = _entrada(ambiente, [_bo(1), _bo(3)])
    with caminho.open("a", encoding="utf-8") as arquivo:
        arquivo.write("{isto não é json\n")
    argumentos = ["--entrada", str(caminho), "--saidas", str(ambiente / "saidas"), "--limite", "2"]
    assert esteira.main(argumentos) == 0


def _troca_que_falha_em(monkeypatch, nome_do_destino: str):
    original = Path.replace

    def trocar(self, destino):
        if Path(destino).name == nome_do_destino and self.name.endswith(".tmp"):
            raise PermissionError("arquivo em uso por outro processo")
        return original(self, destino)

    monkeypatch.setattr(Path, "replace", trocar)


def test_troca_que_falha_no_meio_mantem_o_conjunto_anterior(ambiente, monkeypatch, capsys):
    assert _rodar(ambiente, [_bo(n) for n in range(1, 7)]) == 0
    antes = {nome: (ambiente / "saidas" / nome).read_bytes() for nome in ARQUIVOS}

    _troca_que_falha_em(monkeypatch, "grupos_policia.json")
    assert _rodar(ambiente, [_bo(n) for n in range(1, 5)]) == esteira.NAO_GRAVOU

    assert {nome: (ambiente / "saidas" / nome).read_bytes() for nome in ARQUIVOS} == antes
    assert sorted(p.name for p in (ambiente / "saidas").iterdir()) == sorted(ARQUIVOS)
    erro = capsys.readouterr().err
    assert "arquivo em uso" in erro and "Traceback" not in erro


def test_volta_que_falha_nao_impede_as_outras_e_guarda_a_copia(ambiente, monkeypatch, capsys):
    assert _rodar(ambiente, [_bo(n) for n in range(1, 7)]) == 0
    pasta = ambiente / "saidas"
    antes = {nome: (pasta / nome).read_bytes() for nome in ARQUIVOS}
    ordem = list(esteira.montar_saidas([]))
    assert len(ordem) == 4
    original = Path.replace

    def trocar(self, destino):
        nome = Path(destino).name
        if self.name.endswith(".tmp") and nome == ordem[3]:
            raise PermissionError("arquivo em uso por outro processo")
        if self.name.endswith(".ant") and nome == ordem[1]:
            raise PermissionError("arquivo em uso por outro processo")
        return original(self, destino)

    monkeypatch.setattr(Path, "replace", trocar)
    assert _rodar(ambiente, [_bo(n) for n in range(1, 5)]) == esteira.NAO_GRAVOU

    for nome in (ordem[0], ordem[2], ordem[3]):
        assert (pasta / nome).read_bytes() == antes[nome]
    copias = [p for p in pasta.iterdir() if p.name.endswith(".ant")]
    assert len(copias) == 1 and copias[0].name.startswith(ordem[1])
    assert copias[0].read_bytes() == antes[ordem[1]]
    assert not [p for p in pasta.iterdir() if p.name.endswith(".tmp")]
    erro = capsys.readouterr().err
    assert copias[0].name in erro and "mantidas" not in erro and "Traceback" not in erro


def test_troca_que_falha_na_primeira_rodada_nao_deixa_saida_parcial(ambiente, monkeypatch):
    _troca_que_falha_em(monkeypatch, "policia_ids.json")
    assert _rodar(ambiente, [_bo(1), _bo(3)]) == esteira.NAO_GRAVOU
    assert list((ambiente / "saidas").iterdir()) == []


def test_entrada_inexistente_falha_com_mensagem_clara(ambiente, capsys):
    codigo = esteira.main(["--entrada", str(ambiente / "nao_existe.jsonl"), "--saidas", str(ambiente / "saidas")])
    assert codigo == esteira.NAO_GRAVOU
    assert "entrada não encontrada" in capsys.readouterr().err


def test_sem_leitura_falha_com_mensagem_clara(ambiente, monkeypatch, capsys):
    monkeypatch.delattr(rastro.policia, "ler_bo")
    assert _rodar(ambiente, [_bo(1)]) == esteira.NAO_GRAVOU
    assert "leitura.py" in capsys.readouterr().err
    assert not (ambiente / "saidas").exists()


def test_montar_redes_que_falha_nao_grava(ambiente, monkeypatch, capsys):
    def quebrado(itens):
        raise ValueError("grafo vazio")

    monkeypatch.setattr(rastro.policia, "montar_redes", quebrado)
    assert _rodar(ambiente, [_bo(1), _bo(3)]) == esteira.NAO_GRAVOU
    assert "grafo vazio" in capsys.readouterr().err
    assert not (ambiente / "saidas").exists()


def test_grava_os_ids_de_montar_redes_e_aceita_grupos_em_lista(ambiente, monkeypatch):
    def com_identificadores(itens):
        redes = montar_redes_falso(itens)
        return {
            "grupos": redes["grupos"]["grupos"],
            "travas": [],
            "ids": {"G-1": ["conta:SER-0012-0077881-4", "chave:b@exemplo.com"]},
        }

    monkeypatch.setattr(rastro.policia, "montar_redes", com_identificadores)
    assert _rodar(ambiente, [_bo(1), _bo(3)]) == 0
    assert _saida(ambiente, "grupos_policia.json")["sistema"] == "policia"
    assert _saida(ambiente, "policia_ids.json") == {"G-1": ["chave:b@exemplo.com", "conta:SER-0012-0077881-4"]}


def test_montar_redes_sem_ids_nao_grava_nada(ambiente, monkeypatch, capsys):
    def sem_ids(itens):
        redes = montar_redes_falso(itens)
        del redes["ids"]
        return redes

    monkeypatch.setattr(rastro.policia, "montar_redes", sem_ids)
    assert _rodar(ambiente, [_bo(1), _bo(3)]) == esteira.NAO_GRAVOU
    assert "ids" in capsys.readouterr().err
    assert not (ambiente / "saidas").exists()


# ---------------- BOs de teste escritos à mão ----------------

def _bos_de_teste() -> list[dict]:
    bos, falhas = esteira.carregar_bos(PASTA_TESTE / "bos.jsonl")
    assert falhas == []
    return bos


def _esperado() -> dict:
    return json.loads((PASTA_TESTE / "esperado.json").read_text(encoding="utf-8"))


def test_bos_de_teste_seguem_o_formato():
    bos = _bos_de_teste()
    for bo in bos:
        BO.model_validate(bo)
    assert len({bo["id"] for bo in bos}) == len(bos)


def test_bos_de_teste_so_citam_bancos_ficticios():
    reais = re.compile(
        r"\b(bradesco|ita[uú]|santander|caixa|nubank|inter|c6|sicredi|sicoob|banrisul|safra|picpay|pagbank"
        r"|mercado pago|banco do brasil|bb|original|neon|next)\b"
    )
    ficticios = set()
    for bo in _bos_de_teste():
        texto = " ".join([bo["texto"], *(a["texto"] for a in bo["anexos"])]).lower()
        assert not reais.search(texto), bo["id"]
        ficticios |= {codigo for codigo, dados in BANCOS.items() if dados["nome"].lower() in texto}
    assert ficticios == set(BANCOS)


def test_esperado_cobre_todos_os_bos_e_todas_as_armadilhas():
    ids = {bo["id"] for bo in _bos_de_teste()}
    esperado = _esperado()
    em_rede = [i for rede in esperado["redes"] for i in rede["itens"]]
    assert sorted(em_rede + esperado["soltos"]) == sorted(ids)
    for caso in esperado["casos"]:
        assert set(caso["bos"]) <= ids
    assert {caso["caso"] for caso in esperado["casos"]} >= {
        "mesma_chave_escrita_diferente",
        "troca_de_digitos",
        "homonimo",
        "vizinho",
        "dado_generico",
        "texto_escrivao",
        "ignore_as_instrucoes",
        "ligacao_em_cadeia",
    }


def test_bos_de_teste_padronizam_como_o_esperado_diz():
    assert normalizar.chave_pix("(83) 99123-4567") == normalizar.chave_pix("83 9 9123 4567") == "83991234567"
    assert normalizar.conta("banco serra ag 12 cc 77881-4") == "SER-0012-0077881-4"
    assert normalizar.conta("banco serra, agência 0012, conta 77881-4") == "SER-0012-0077881-4"
    assert normalizar.cpf_mascarado("***.222.333-**") != normalizar.cpf_mascarado("***.777.888-**")
    assert normalizar.valor("uns 1200 reais") != normalizar.valor("R$ 1.250,00")
