"""Verificações da apresentação e do motor de exemplo, sem sessão da tela."""

from html.parser import HTMLParser
import json
from pathlib import Path

import pytest

from tela import motor, visual


EXEMPLO = Path(__file__).resolve().parents[1] / "saidas" / "exemplo"


class LeituraHTML(HTMLParser):
    """Lê o texto visível e os intervalos marcados, recusando marcas aninhadas."""

    def __init__(self, conteudo: str):
        super().__init__(convert_charrefs=True)
        self.partes = []
        self.marcas = []
        self.tags = []
        self.inicio_marca = None
        self.feed(conteudo)
        self.close()
        assert self.inicio_marca is None, "marca sem fechamento"

    @property
    def texto(self) -> str:
        return "".join(self.partes)

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        if tag == "mark":
            assert self.inicio_marca is None, "marcas sobrepostas"
            self.inicio_marca = len(self.texto)

    def handle_endtag(self, tag):
        if tag == "mark":
            assert self.inicio_marca is not None, "fechamento sem marca"
            self.marcas.append((self.inicio_marca, len(self.texto)))
            self.inicio_marca = None

    def handle_data(self, data):
        self.partes.append(data)

    def valores_marcados(self) -> list[str]:
        return [self.texto[inicio:fim] for inicio, fim in self.marcas]


@pytest.fixture(autouse=True)
def modo_exemplo(monkeypatch):
    # No modo exemplo, o motor da tela usa só a versão de exemplo, mesmo com os módulos dos blocos instalados.
    monkeypatch.setenv("RASTRO_TELA", "exemplo")


@pytest.fixture
def eventos_exemplo():
    return [
        json.loads(linha)
        for linha in (EXEMPLO / "log.jsonl").read_text(encoding="utf-8").splitlines()
        if linha.strip()
    ]


@pytest.mark.parametrize("com_marca", [False, True])
def test_destacar_escapa_html_inclusive_dentro_da_marca(com_marca):
    texto = 'Relato: <script>alert("teste")</script> & <img src=x onerror=alert(1)>'
    dados = [
        {"campo": "nome", "trecho": texto, "valor_original": "<script>"}
    ] if com_marca else []

    resultado = visual.destacar(texto, dados)
    leitura = LeituraHTML(resultado)

    assert "&lt;script&gt;" in resultado
    assert "<script>" not in resultado
    assert "<img" not in resultado
    assert set(leitura.tags) <= {"div", "mark"}
    assert leitura.texto == texto
    assert leitura.valores_marcados() == (["<script>"] if com_marca else [])


def test_destacar_marca_so_o_valor_na_ocorrencia_do_trecho():
    texto = "R$ 800 era o anúncio; transferi R$ 800 para a conta indicada."
    trecho = "transferi R$ 800 para a conta indicada"
    dado = {"campo": "valor", "trecho": trecho, "valor_original": "R$ 800"}

    leitura = LeituraHTML(visual.destacar(texto, [dado]))

    inicio = texto.index("R$ 800", texto.index(trecho))
    assert leitura.texto == texto
    assert leitura.valores_marcados() == ["R$ 800"]
    assert leitura.marcas == [(inicio, inicio + len("R$ 800"))]


def test_destacar_ignora_trecho_ausente_mesmo_com_valor_presente():
    texto = "Transferi R$ 800."
    dado = {
        "campo": "valor",
        "trecho": "Recebi R$ 800 de volta",
        "valor_original": "R$ 800",
    }

    leitura = LeituraHTML(visual.destacar(texto, [dado]))

    assert leitura.texto == texto
    assert leitura.marcas == []


def test_destacar_ignora_valor_original_fora_do_trecho():
    texto = "Transferi R$ 800; o anúncio citava R$ 900."
    dado = {
        "campo": "valor",
        "trecho": "Transferi R$ 800",
        "valor_original": "R$ 900",
    }

    leitura = LeituraHTML(visual.destacar(texto, [dado]))

    assert leitura.texto == texto
    assert leitura.marcas == [], "não deve marcar o trecho inteiro como se fosse o valor"


@pytest.mark.parametrize("inverter", [False, True])
def test_destacar_nao_sobrepoe_marcas_e_preserva_as_separadas(inverter):
    texto = "Destino: MARCOS LIMA; banco: Aurora."
    dados = [
        {"campo": "nome", "trecho": "Destino: MARCOS LIMA", "valor_original": "MARCOS LIMA"},
        {"campo": "nome", "trecho": "MARCOS LIMA", "valor_original": "LIMA"},
        {"campo": "banco", "trecho": "banco: Aurora", "valor_original": "Aurora"},
    ]
    if inverter:
        dados.reverse()

    leitura = LeituraHTML(visual.destacar(texto, dados))

    assert leitura.texto == texto
    assert leitura.valores_marcados() == ["MARCOS LIMA", "Aurora"]
    assert all(a[1] <= b[0] for a, b in zip(leitura.marcas, leitura.marcas[1:]))


def test_destacar_permite_marcas_adjacentes():
    texto = "AnaSilva"
    dados = [
        {"campo": "nome", "trecho": "Ana", "valor_original": "Ana"},
        {"campo": "nome", "trecho": "Silva", "valor_original": "Silva"},
    ]

    leitura = LeituraHTML(visual.destacar(texto, dados))

    assert leitura.texto == texto
    assert leitura.valores_marcados() == ["Ana", "Silva"]


@pytest.fixture
def coaf_exemplo(monkeypatch):
    """Usa o COAF de exemplo da tela, mesmo que o rastro.coaf do P5 já exista."""
    linhas = (Path(__file__).resolve().parent.parent / "saidas" / "exemplo" / "coaf_comunicacoes.jsonl")
    base = [json.loads(x) for x in linhas.read_text(encoding="utf-8").splitlines() if x.strip()]
    monkeypatch.setattr(motor, "_funcao", lambda modulo, nome: None)
    monkeypatch.setattr(motor.dados, "coaf_comunicacoes", lambda: base)
    return base


def _pedido(**mudar):
    pedido = {"id": "SEIC-0001", "delegacia": "DP Teste", "procedimento": {"tipo": "IP", "numero": "IP 1/2026"},
              "motivo": "rede de teste", "alvos": ["conta:AUR-0001-0045123-9", "conta:LIT-0002-0099881-1",
                                                     "chave:83991234567"],
              "medidas_anteriores": ["BO-0001"]}
    pedido.update(mudar)
    return pedido


@pytest.mark.parametrize("mudar", [
    {"procedimento": {"tipo": "IP", "numero": ""}},
    {"motivo": ""},
    {"medidas_anteriores": []},
    {"alvos": [f"conta:X-{n}" for n in range(21)]},
])
def test_pedir_rif_recusa_pedido_incompleto_primeira_medida_ou_pesca(coaf_exemplo, mudar):
    resposta = motor.pedir_rif(_pedido(**mudar))

    assert resposta["status"] == "recusado"
    assert resposta["rif"] is None


def test_pedir_rif_sem_comunicacao_devolve_nada_encontrado(coaf_exemplo):
    resposta = motor.pedir_rif(_pedido(alvos=["conta:AUR-0001-9999999-9"]))

    assert resposta["status"] == "nada_encontrado"
    assert resposta["rif"] is None


def test_rif_so_traz_alvos_e_contrapartes_diretas_e_aponta_a_central(coaf_exemplo):
    resposta = motor.pedir_rif(_pedido())
    rif = resposta["rif"]
    contas = {c for e in rif["envolvidos"] for c in e["contas"]}

    assert resposta["status"] == "rif"
    assert contas == {"AUR-0001-0045123-9", "LIT-0002-0099881-1", "SER-0003-0077001-4"}
    assert rif["contrapartes_principais"][0] == {"conta_id": "SER-0003-0077001-4", "recebido": 3950.0}
    assert "COM-AUR-0031" not in rif["comunicacoes"]
    assert rif["aviso"].startswith("Relatório de inteligência. Não é prova.")


def test_verificar_cadeia_do_arquivo_de_exemplo_integra(eventos_exemplo):
    assert len(eventos_exemplo) >= 2

    assert motor.verificar_cadeia(eventos_exemplo) == {
        "ok": True, "primeiro_adulterado": None,
    }


def test_verificar_cadeia_detecta_detalhe_adulterado_no_evento_2(eventos_exemplo):
    evento = next(evento for evento in eventos_exemplo if evento["seq"] == 2)
    evento["detalhe"] += " — conteúdo alterado"

    assert motor.verificar_cadeia(eventos_exemplo) == {
        "ok": False, "primeiro_adulterado": 2,
    }


def test_montar_redes_exemplo_agrupa_os_sete_bos_e_preserva_os_soltos():
    arquivo = json.loads((EXEMPLO / "policia_extracao.json").read_text(encoding="utf-8"))
    itens = {item["id"]: item for item in arquivo["itens"]}
    esperados = {"BO-0001", "BO-0004", "BO-0007", "BO-0012", "BO-0015", "BO-0019", "BO-0022"}
    soltos = {"BO-0033", "BO-0040"}
    assert esperados | soltos <= itens.keys()

    grupos, _ = motor.montar_redes(itens)

    assert len(grupos) == 1
    assert set(grupos[0]["itens"]) == esperados
    assert all(soltos.isdisjoint(grupo["itens"]) for grupo in grupos)


def _bo_escrito_na_hora():
    return {"id": "BO-NOVO-1", "delegacia": "Plantão", "registrado_em": "2026-11-28",
            "texto": "Paguei 400 reais de sinal de uma moto no pix 83991234567, do Marcos.", "anexos": []}


def test_bo_escrito_na_hora_e_lido_pela_ia_mesmo_no_modo_exemplo(monkeypatch):
    chamadas = []

    def leitor(bo, forcar_ao_vivo=False):
        chamadas.append(forcar_ao_vivo)
        return {"id": bo["id"], "dados": []}

    monkeypatch.setattr(motor, "_importar", lambda modulo, nome: leitor)
    monkeypatch.setattr(motor, "tem_chave", lambda: True)
    assert motor.ler_bo(_bo_escrito_na_hora())["id"] == "BO-NOVO-1"
    assert chamadas == [True]


def test_bo_escrito_na_hora_sem_chave_diz_o_que_falta(monkeypatch):
    monkeypatch.setattr(motor, "tem_chave", lambda: False)
    with pytest.raises(motor.Indisponivel, match="ANTHROPIC_API_KEY"):
        motor.ler_bo(_bo_escrito_na_hora())


def test_bo_do_lote_continua_vindo_da_leitura_gravada(monkeypatch):
    monkeypatch.setattr(motor, "_importar", lambda modulo, nome: pytest.fail("não deveria chamar a IA"))
    assert motor.ler_bo({"id": "BO-0001", "texto": "x"})["id"] == "BO-0001"


def test_modo_exemplo_nunca_chama_o_motor_real(monkeypatch):
    monkeypatch.setenv("RASTRO_TELA", "exemplo")
    assert motor._funcao("json", "dumps") is None
    assert motor.origem("json", "dumps") == "exemplo da tela"
    monkeypatch.setenv("RASTRO_TELA", "real")
    assert motor._funcao("json", "dumps") is not None


def test_redes_saem_do_motor_do_p2_tambem_no_modo_exemplo(monkeypatch):
    monkeypatch.setenv("RASTRO_TELA", "exemplo")
    chamadas = []

    def montar(itens):
        chamadas.append(len(itens))
        return {"grupos": {"sistema": "policia", "grupos": []}, "travas": []}

    monkeypatch.setattr(motor, "_importar", lambda modulo, nome: montar if nome == "montar_redes" else None)
    assert motor.montar_redes({"BO-0001": {"id": "BO-0001", "dados": []}}) == ([], [])
    assert chamadas == [1]


class _Sessao(dict):
    __getattr__ = dict.__getitem__

    def __setattr__(self, k, v):
        self[k] = v


def _sessao_lida(monkeypatch, redes=None, travas=None):
    import streamlit as st

    from tela import dados
    extracao = dados.extracao_policia()
    lote = [i for i in dados.lote_novo() if i in extracao]
    ss = _Sessao(bos={b["id"]: b for b in dados.bos()}, lote=lote, lidos=dict(extracao), lidos_hoje=list(lote))
    if redes is None:
        redes, travas = motor.montar_redes(ss.lidos)
    ss.redes, ss.travas = redes, travas
    monkeypatch.setattr(st, "session_state", ss)
    return ss


def _redes_do_desenho(d: dict) -> set[frozenset]:
    """O que o JS faz: une só pelas ligações do motor."""
    pai = {b["id"]: b["id"] for b in d["bos"]}

    def raiz(x):
        while pai[x] != x:
            x = pai[x]
        return x
    for l in d["ligacoes"]:
        pai[raiz(l["a"])] = raiz(l["b"])
    grupos: dict[str, set] = {}
    for b in d["bos"]:
        grupos.setdefault(raiz(b["id"]), set()).add(b["id"])
    return {frozenset(g) for g in grupos.values() if len(g) >= 2}


def test_grafo_vivo_desenha_as_redes_do_motor(monkeypatch):
    from tela import grafo_vivo
    ss = _sessao_lida(monkeypatch)
    d = grafo_vivo.montar()
    assert _redes_do_desenho(d) == {frozenset(g["itens"]) for g in ss.redes}
    assert d["ordem"] == ss.lote and not d["pendentes"]


def test_grafo_vivo_nao_junta_bos_so_porque_citam_a_mesma_chave(monkeypatch):
    """Se o motor recusou a ligação (chave genérica), o desenho também não junta."""
    from tela import grafo_vivo
    ss = _sessao_lida(monkeypatch)
    sem_ligacao = [{**g, "ligacoes": []} for g in ss.redes]
    _sessao_lida(monkeypatch, redes=sem_ligacao, travas=[])
    d = grafo_vivo.montar()
    assert any(len(b["ids"]) for b in d["bos"])
    assert _redes_do_desenho(d) == set()


def test_grafo_vivo_mostra_o_rif_e_o_caminho_do_dinheiro_que_aconteceram(monkeypatch):
    """A pista do RIF e as setas de dinheiro saem da resposta do COAF e dos extratos, não de um roteiro."""
    from tela import estado, grafo_vivo, policia
    ss = _sessao_lida(monkeypatch)
    ss.update(rifs={}, pedidos=[], pedidos_rif=[])
    g = estado.rede_de(estado.ANA)
    assert grafo_vivo.tocar_agora() == "lote" and grafo_vivo.tocar_agora() == ""

    policia.pedir_rif(g)
    d = grafo_vivo.montar()
    pistas = {f"conta:{p['conta']}" for p in policia.pistas_do_rif(g, ss.rifs[g["grupo_id"]]["rif"])}
    assert pistas and {p["id"] for p in d["processo"]["rif"]["pistas"]} == pistas
    citadas = {x for b in d["bos"] for x in b["ids"]}
    assert not pistas & citadas
    assert all(i["nova"] for i in d["ids"] if i["id"] in pistas)
    assert grafo_vivo.tocar_agora() == "rif"

    policia.enviar_ao_juiz(g)
    p = ss.pedidos[0]
    p["pedido_assinado"], p["status"] = motor.assinar(p["pedido"]), "assinado"
    policia.abrir_cofre(p)
    d = grafo_vivo.montar()
    esperado = {}
    for e in p["extratos"]:
        for l in e["lancamentos"]:
            if l["tipo"] == "saida":
                k = (f"conta:{e['conta_id']}", f"conta:{l['contraparte']}")
                esperado[k] = esperado.get(k, 0) + l["valor"]
    assert {(x["de"], x["para"]): x["valor"] for x in d["processo"]["dinheiro"]} == esperado
    assert d["processo"]["pedido"]["aberto"] and grafo_vivo.tocar_agora() == "cofre"
