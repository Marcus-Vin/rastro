"""Testes da esteira `python -m rastro.policia` contra o Neo4j, com ler_bo falso: nenhuma chamada à IA.

Só rodam com NEO4J_URI definido. Atenção: apagam os BOs, os identificadores e as redes do banco apontado.
"""

import json
import os
import re
import threading
from pathlib import Path

import pytest

import rastro.policia
from api import carga
from rastro.comum import ia
from rastro.comum import normalizar
from rastro.comum.bancos import BANCOS
from rastro.comum.ia import CacheAusente
from rastro.comum.modelos import BO, Leitura
from rastro.policia import __main__ as esteira
from rastro.policia import grafo, redes
from rastro.policia.leitura import ler_bo as ler_bo_real

PASTA_TESTE = Path(esteira.__file__).resolve().parent / "teste"
com_neo4j = pytest.mark.skipif(not os.environ.get("NEO4J_URI", "").strip(), reason="NEO4J_URI não definido")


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


@pytest.fixture
def ambiente(monkeypatch):
    monkeypatch.setattr(rastro.policia, "ler_bo", ler_bo_falso, raising=False)
    monkeypatch.setenv("RASTRO_MODO", "replay")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with grafo.conectar() as driver:
        for rotulo in (*grafo.ROTULOS_DO_P2, "Rede"):
            driver.execute_query(f"MATCH (n:{rotulo}) DETACH DELETE n")
        yield driver


def _rodar(driver, bos: list[dict], *extras: str) -> int:
    carga.carregar(driver, [BO.model_validate(bo) for bo in bos])
    return esteira.main(list(extras))


def _lidos(driver) -> list[str]:
    return [item["id"] for item in grafo.ler_leituras(driver)]


def _redes(driver) -> list[list[str]]:
    return sorted(grupo["itens"] for grupo in grafo.ler_montagem(driver)["grupos"]["grupos"])


def _contando(monkeypatch) -> list[str]:
    lidos = []

    def ler_bo(bo, forcar_ao_vivo=False):
        lidos.append(bo["id"])
        return ler_bo_falso(bo)

    monkeypatch.setattr(rastro.policia, "ler_bo", ler_bo)
    return lidos


@com_neo4j
def test_grava_leituras_e_redes_no_grafo(ambiente):
    assert _rodar(ambiente, [_bo(n) for n in range(1, 7)]) == esteira.OK

    assert _lidos(ambiente) == [f"BO-{n:04d}" for n in range(1, 7)]
    assert _redes(ambiente) == [["BO-0001", "BO-0003", "BO-0005"], ["BO-0002", "BO-0004", "BO-0006"]]
    montagem = grafo.ler_montagem(ambiente)
    assert sorted(map(tuple, montagem["ids"].values())) == [("chave:chave0@exemplo.com",), ("chave:chave1@exemplo.com",)]
    assert {trava["tipo"] for trava in montagem["travas"]} == {"vizinho"}  # chave0 × chave1: 1 dígito
    linhas = ambiente.execute_query(
        "MATCH (b:BO)-[:EM]->(r:Rede) RETURN r.id AS rede, r.versao AS versao, r.bos AS bos, count(b) AS em"
    ).records
    assert sorted((l["versao"], l["bos"], l["em"]) for l in linhas) == [(redes.VERSAO_REDES, 3, 3)] * 2


@com_neo4j
def test_leitura_no_grafo_guarda_o_acento(ambiente):
    assert _rodar(ambiente, [_bo(1), _bo(3)]) == esteira.OK
    bruto = ambiente.execute_query("MATCH (b:BO {id: 'BO-0001'}) RETURN b.leitura AS l").records[0]["l"]
    assert "telefone da vítima: não liga casos" in bruto
    assert "\\u" not in bruto


@com_neo4j
def test_as_redes_do_grafo_sao_as_do_montar_redes(ambiente, monkeypatch):
    assert _rodar(ambiente, [_bo(n) for n in range(1, 7)]) == esteira.OK
    monkeypatch.delenv("NEO4J_URI")
    assert grafo.ler_montagem(ambiente) == redes.montar_redes(grafo.ler_leituras(ambiente))


@com_neo4j
def test_segunda_rodada_nao_rele_e_mantem_as_redes(ambiente, monkeypatch):
    assert _rodar(ambiente, [_bo(n) for n in range(1, 5)]) == esteira.OK
    antes = grafo.ler_montagem(ambiente)
    lidos = _contando(monkeypatch)
    assert esteira.main([]) == esteira.OK
    assert lidos == []
    assert grafo.ler_montagem(ambiente) == antes
    assert ambiente.execute_query("MATCH (r:Rede) RETURN count(r) AS n").records[0]["n"] == 2


@com_neo4j
def test_reler_le_de_novo_os_ja_lidos(ambiente, monkeypatch):
    assert _rodar(ambiente, [_bo(n) for n in range(1, 4)]) == esteira.OK
    lidos = _contando(monkeypatch)
    assert esteira.main(["--reler"]) == esteira.OK
    assert sorted(lidos) == ["BO-0001", "BO-0002", "BO-0003"]


@com_neo4j
def test_bo_novo_liga_nos_ja_lidos(ambiente, monkeypatch):
    assert _rodar(ambiente, [_bo(1), _bo(2), _bo(3)]) == esteira.OK
    lidos = _contando(monkeypatch)
    assert _rodar(ambiente, [_bo(4), _bo(5)]) == esteira.OK
    assert sorted(lidos) == ["BO-0004", "BO-0005"]
    assert _redes(ambiente) == [["BO-0001", "BO-0003", "BO-0005"], ["BO-0002", "BO-0004"]]


@com_neo4j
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
    assert _rodar(ambiente, [_bo(n) for n in range(1, 13)], "--workers", "4") == esteira.OK
    assert estado["pico"] == 4
    assert esteira.MAX_WORKERS == 8
    with pytest.raises(SystemExit):
        esteira.main(["--workers", "9"])


@com_neo4j
def test_limite_le_so_os_primeiros_e_a_proxima_rodada_continua(ambiente):
    assert _rodar(ambiente, [_bo(n) for n in range(1, 10)], "--limite", "3") == esteira.OK
    assert _lidos(ambiente) == ["BO-0001", "BO-0002", "BO-0003"]
    assert esteira.main(["--limite", "3"]) == esteira.OK
    assert _lidos(ambiente) == [f"BO-{n:04d}" for n in range(1, 7)]


@com_neo4j
def test_cache_ausente_grava_os_outros_e_fica_para_a_proxima(ambiente, monkeypatch, capsys):
    def ler_bo_sem_cache(bo, forcar_ao_vivo=False):
        if bo["id"] == "BO-0002":
            raise CacheAusente(f"Replay sem cache: falta a entrada '{bo['id']}'.")
        return ler_bo_falso(bo)

    monkeypatch.setattr(rastro.policia, "ler_bo", ler_bo_sem_cache)
    assert _rodar(ambiente, [_bo(n) for n in range(1, 7)]) == esteira.COM_FALHA

    assert _lidos(ambiente) == ["BO-0001", "BO-0003", "BO-0004", "BO-0005", "BO-0006"]
    erro = capsys.readouterr().err
    assert "BO-0002" in erro and "sem resposta gravada" in erro
    dica = "Para gravar a resposta desses BOs, rode com RASTRO_MODO=ao_vivo (peça ao dono do P2)."
    assert dica in erro and erro.index("sem resposta gravada") < erro.index(dica)
    assert "BO-0003" not in erro
    assert "Traceback" not in erro

    lidos = _contando(monkeypatch)
    assert esteira.main([]) == esteira.OK
    assert lidos == ["BO-0002"]
    assert _redes(ambiente) == [["BO-0001", "BO-0003", "BO-0005"], ["BO-0002", "BO-0004", "BO-0006"]]


@com_neo4j
def test_cache_ausente_sem_leitura_anterior_nao_grava_nada(ambiente, monkeypatch, capsys):
    def sem_cache(bo, forcar_ao_vivo=False):
        raise CacheAusente("Replay sem cache.")

    monkeypatch.setattr(rastro.policia, "ler_bo", sem_cache)
    assert _rodar(ambiente, [_bo(1), _bo(2)]) == esteira.NAO_GRAVOU
    assert _lidos(ambiente) == []
    assert ambiente.execute_query("MATCH (r:Rede) RETURN count(r) AS n").records[0]["n"] == 0
    erro = capsys.readouterr().err
    assert "sem resposta gravada" in erro
    assert "Para gravar a resposta desses BOs" in erro


@com_neo4j
def test_todos_sem_cache_mantem_as_redes_anteriores(ambiente, monkeypatch):
    assert _rodar(ambiente, [_bo(n) for n in range(1, 5)]) == esteira.OK
    antes = grafo.ler_montagem(ambiente)

    def sem_cache(bo, forcar_ao_vivo=False):
        raise CacheAusente(f"Replay sem cache: falta a entrada '{bo['id']}'.")

    monkeypatch.setattr(rastro.policia, "ler_bo", sem_cache)
    assert esteira.main(["--reler"]) == esteira.COM_FALHA
    assert grafo.ler_montagem(ambiente) == antes


@com_neo4j
def test_cache_invalido_grava_os_outros_bo_com_falha(ambiente, monkeypatch, capsys, tmp_path):
    bos = [_bo(n) for n in range(1, 5)]
    monkeypatch.setattr(ia, "PASTA_CACHE", tmp_path / "cache" / "ia")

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
    assert _rodar(ambiente, bos) == esteira.COM_FALHA
    assert _lidos(ambiente) == ["BO-0001", "BO-0002", "BO-0004"]
    erro = capsys.readouterr().err
    assert "BO-0003" in erro and "sem resposta gravada: Cache inválido" in erro
    assert "Para gravar a resposta desses BOs, rode com RASTRO_MODO=ao_vivo (peça ao dono do P2)." in erro
    assert "Traceback" not in erro


@com_neo4j
def test_bo_que_falha_nao_derruba_os_outros(ambiente, monkeypatch, capsys):
    def ler_bo_com_erro(bo, forcar_ao_vivo=False):
        if bo["id"] == "BO-0003":
            raise RuntimeError("resposta inválida da IA")
        return ler_bo_falso(bo)

    monkeypatch.setattr(rastro.policia, "ler_bo", ler_bo_com_erro)
    assert _rodar(ambiente, [_bo(n) for n in range(1, 6)]) == esteira.COM_FALHA
    assert _lidos(ambiente) == ["BO-0001", "BO-0002", "BO-0004", "BO-0005"]
    erro = capsys.readouterr().err
    assert "BO-0003: RuntimeError: resposta inválida da IA" in erro
    assert "Traceback" not in erro


@com_neo4j
def test_grafo_sem_bo_pede_a_carga(ambiente, capsys):
    assert esteira.main([]) == esteira.NAO_GRAVOU
    assert "python -m api.carga" in capsys.readouterr().err


@com_neo4j
def test_sem_leitura_falha_com_mensagem_clara(ambiente, monkeypatch, capsys):
    monkeypatch.delattr(rastro.policia, "ler_bo")
    assert _rodar(ambiente, [_bo(1)]) == esteira.NAO_GRAVOU
    assert "leitura.py" in capsys.readouterr().err
    assert _lidos(ambiente) == []


@com_neo4j
def test_montar_redes_que_falha_mantem_as_redes_anteriores(ambiente, monkeypatch, capsys):
    assert _rodar(ambiente, [_bo(n) for n in range(1, 5)]) == esteira.OK
    antes = grafo.ler_montagem(ambiente)

    def quebrado(itens, driver=None):
        raise ValueError("grafo vazio")

    monkeypatch.setattr(rastro.policia, "montar_redes", quebrado)
    assert _rodar(ambiente, [_bo(5)]) == esteira.NAO_GRAVOU
    assert "grafo vazio" in capsys.readouterr().err
    assert grafo.ler_montagem(ambiente) == antes


def test_sem_neo4j_para_com_mensagem_clara(monkeypatch, tmp_path, capsys):
    monkeypatch.delenv("NEO4J_URI", raising=False)
    monkeypatch.setattr(esteira, "RAIZ", tmp_path)  # sem .env
    assert esteira.main([]) == esteira.NAO_GRAVOU
    assert "NEO4J_URI" in capsys.readouterr().err


@com_neo4j
def test_corpus_em_replay_grava_no_grafo_as_redes_do_montar_redes(ambiente, monkeypatch):
    monkeypatch.setattr(rastro.policia, "ler_bo", ler_bo_real)
    carga.carregar(ambiente, carga.ler_bos())
    assert esteira.main([]) == esteira.OK
    leituras = grafo.ler_leituras(ambiente)
    assert len(leituras) == 200
    monkeypatch.delenv("NEO4J_URI")
    assert grafo.ler_montagem(ambiente) == redes.montar_redes(leituras)


# ---------------- BOs de teste escritos à mão ----------------

def _bos_de_teste() -> list[dict]:
    linhas = (PASTA_TESTE / "bos.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(linha) for linha in linhas if linha.strip()]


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
