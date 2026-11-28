import json
import sys
from runpy import run_path
from types import ModuleType

import pytest

from rastro.policia import rif as consumidor
from rastro.policia.redes import montar_redes
from rastro.policia.rif import ligar_rif, solicitar_rif
from rastro.policia.teste.coaf import CHAVE, CONTA, CONTA_CENTRAL, pedir_rif

DELEGACIA = "DP Mangabeira"
PROCEDIMENTO = {"tipo": "IP", "numero": "IP 123/2026"}


def dado(campo, valor, trecho=None):
    return {"campo": campo, "padronizado": valor, "papel": "golpista", "aceito": True, "trecho": trecho or valor}


@pytest.fixture
def rede(monkeypatch):
    monkeypatch.delenv("NEO4J_URI", raising=False)
    itens = [
        {"id": "BO-0001", "registrado_em": "2026-10-08", "dados": [
            dado("conta", CONTA, f"transferi para {CONTA}"), dado("chave_pix", CHAVE),
            dado("nome", "M S LIMA"), dado("cpf_mascarado", "123456"), dado("valor", "R$ 800,00"),
        ]},
        {"id": "BO-0004", "registrado_em": "2026-10-19", "dados": [
            dado("chave_pix", CHAVE), dado("telefone", "83997654321"),
            dado("nome", "MARCOS SILVA LIMA"), dado("cpf_mascarado", "654321"), dado("valor", "750"),
        ]},
    ]
    montado = montar_redes(itens)
    return montado["grupos"]["grupos"][0], montado["ids"], itens


def test_prefere_coaf_definitivo_quando_disponivel(monkeypatch):
    coaf = ModuleType("rastro.coaf")
    coaf.pedir_rif = object()
    monkeypatch.setitem(sys.modules, "rastro.coaf", coaf)
    assert run_path(consumidor.__file__)["pedir_rif"] is coaf.pedir_rif


@pytest.mark.parametrize(("itens_da_rede", "quantos_alvos", "motivo"), [
    (["BO-0001", "BO-0004"], 21, "20 alvos"),
    ([], 1, "pelo menos 2 BOs"),
    (["BO-0001"], 1, "pelo menos 2 BOs"),
])
def test_pedido_invalido_nao_sai(rede, tmp_path, itens_da_rede, quantos_alvos, motivo):
    grupo, _, itens = rede
    grupo = {**grupo, "itens": itens_da_rede}
    ids = {grupo["grupo_id"]: [f"chave:{i}" for i in range(quantos_alvos)]}

    def consultar(_):
        pytest.fail("Pedido inválido não deve chegar ao COAF")

    with pytest.raises(ValueError, match=motivo):
        solicitar_rif(grupo, ids, itens, delegacia=DELEGACIA, procedimento=PROCEDIMENTO,
                      consultar=consultar, pasta_saida=tmp_path)
    assert not list(tmp_path.iterdir())


def test_pedido_e_rif_gravam_apenas_saidas_sigiliosas(rede, tmp_path):
    grupo, ids, itens = rede
    alvo, central = f"conta:{CONTA}", f"conta:{CONTA_CENTRAL}"
    r = solicitar_rif(grupo, ids, itens, delegacia=DELEGACIA, procedimento=PROCEDIMENTO,
                      pasta_saida=tmp_path, consultar=pedir_rif)
    pedido, rif, grafo = r["pedido"], r["rif"], r["grafo"]
    assert pedido["procedimento"] == PROCEDIMENTO
    assert pedido["delegacia"] == DELEGACIA
    assert pedido["medidas_anteriores"] == ["BO-0001", "BO-0004"]
    assert pedido["alvos"] == ids[grupo["grupo_id"]]
    assert pedido["motivo"] == ("Rede G-1: 2 BOs; valor total identificado: R$ 1550,00; "
                                "período dos registros: 2026-10-08 a 2026-10-19.")
    assert r["resposta"] == {"status": "rif", "motivo": "", "rif_id": rif["rif_id"]}
    assert {arq.name for arq in tmp_path.iterdir()} == {"rifs.json", "coaf_pedidos.json"}
    assert json.loads((tmp_path / "coaf_pedidos.json").read_text(encoding="utf-8")) == [
        {**pedido, "resposta": r["resposta"]},
    ]
    bruto = pedir_rif(pedido)["rif"]
    assert json.loads((tmp_path / "rifs.json").read_text(encoding="utf-8")) == [
        {**bruto, **rif, "pedido_por": grupo["grupo_id"]},
    ]
    assert set(rif) == {"rif_id", "pedido_id", "rede", "bos", "aviso", "nos", "titulares", "fluxos", "travas"}
    assert rif["pedido_id"] == pedido["id"]
    assert rif["rede"] == "G-1"
    assert rif["bos"] == pedido["medidas_anteriores"]
    assert "Não é prova" in rif["aviso"]
    nos = {no["id"]: no for no in rif["nos"]}
    assert nos[alvo] == {
        "id": alvo, "tipo": "conta", "papel": "titular", "achado": "reforco",
        "origem": "rede", "rif_id": rif["rif_id"], "bos": ["BO-0001"],
    }
    assert nos[central] == {
        "id": central, "tipo": "conta", "papel": "contraparte", "achado": "pista_nova",
        "origem": "veio do RIF", "rif_id": rif["rif_id"], "bos": [],
    }
    assert nos[f"chave:{CHAVE}"]["bos"] == ["BO-0001", "BO-0004"]
    assert grafo["BO-0001"][alvo]["cita"]["trecho"] == f"transferi para {CONTA}"
    assert grafo["BO-0004"]["telefone:83997654321"]["cita"]["tipo"] == "cita"
    assert grafo[rif["rif_id"]][central]["contraparte"]["achado"] == "pista_nova"
    assert grafo[rif["rif_id"]]["BO-0001"]["sobre"]["tipo"] == "sobre"


def test_placar_le_contas_e_rede_dos_arquivos(rede, tmp_path):
    placar = pytest.importorskip("placar.placar")
    grupo, ids, itens = rede
    solicitar_rif(grupo, ids, itens, delegacia=DELEGACIA, procedimento=PROCEDIMENTO,
                  pasta_saida=tmp_path, consultar=pedir_rif)

    [rif] = placar.ler_rifs(tmp_path)
    pedidos = placar.ler_pedidos(tmp_path)
    assert placar.contas_do_rif(rif) == {CONTA, CONTA_CENTRAL}
    assert rif["pedido_por"] == grupo["grupo_id"]
    rif_sem_rede = {chave: valor for chave, valor in rif.items() if chave != "pedido_por"}
    [religado] = placar.ligar_rifs_aos_pedidos([rif_sem_rede], pedidos, [grupo], ids)
    assert religado["pedido_por"] == grupo["grupo_id"]


def test_homonimo_nao_liga_por_nome_nem_se_funde(rede):
    grupo, _, itens = rede
    bruto = pedir_rif({"id": "SEIC-0001", "delegacia": DELEGACIA, "procedimento": PROCEDIMENTO,
                       "motivo": "Rede anterior", "alvos": [f"conta:{CONTA}"],
                       "medidas_anteriores": grupo["itens"]})["rif"]
    bruto["envolvidos"][0]["nome"] = "Márcos Silva Lima"
    resumo, grafo = ligar_rif(bruto, grupo, itens)
    pessoa = "pessoa:MARCOS SILVA LIMA|123456"
    homonimo = "pessoa:MARCOS SILVA LIMA|654321"
    no = next(n for n in resumo["nos"] if n["id"] == pessoa)
    assert no["achado"] == "reforco"
    assert no["bos"] == ["BO-0001"]
    assert resumo["titulares"] == [{"pessoa": pessoa, "conta": f"conta:{CONTA}"}]
    assert resumo["travas"] == [{"tipo": "homonimo", "pessoa": pessoa, "bo": "BO-0004",
                                "motivo": "Nome compatível, mas o CPF do meio é diferente."}]
    assert grafo.has_edge("BO-0001", pessoa, key="reforco")
    assert not grafo.has_edge("BO-0004", pessoa)
    assert grafo.has_edge("BO-0004", homonimo, key="cita")


@pytest.mark.parametrize("origem", ["explicita", "ausente", "nula", "multipla"])
def test_fluxos_com_origem_e_hipoteticos(rede, origem):
    grupo, _, itens = rede
    conta2 = "SER-0003-0012345-6"
    contraparte = {"conta_id": CONTA_CENTRAL, "recebido": 29800.0}
    if origem != "ausente":
        contraparte["de"] = {"explicita": [CONTA], "nula": None, "multipla": [CONTA, conta2]}[origem]
    rif = {"id": "RIF-0001", "pedido_id": "SEIC-0001", "aviso": "Não é prova.",
           "envolvidos": [{"contas": [CONTA, conta2]}], "contrapartes_principais": [contraparte]}
    resumo, grafo = ligar_rif(rif, grupo, itens)
    hipotese = origem in {"ausente", "nula"}
    esperados = [{"de": f"conta:{CONTA}", "para": f"conta:{CONTA_CENTRAL}",
                  "valor": 29800.0 if origem == "explicita" else None, "hipotese": hipotese}]
    if origem != "explicita":
        esperados.append({**esperados[0], "de": f"conta:{conta2}"})
    assert resumo["fluxos"] == esperados
    for fluxo in esperados:
        assert grafo[fluxo["de"]][fluxo["para"]]["enviou_para"]["hipotese"] is hipotese


def test_nada_encontrado_e_recusado_mantem_rifs_anteriores(rede, tmp_path):
    grupo, ids, itens = rede
    inicial = solicitar_rif(grupo, ids, itens, delegacia=DELEGACIA, procedimento=PROCEDIMENTO,
                            pasta_saida=tmp_path, consultar=pedir_rif)
    rifs_antes = (tmp_path / "rifs.json").read_text(encoding="utf-8")
    sem_alvo_conhecido = {grupo["grupo_id"]: ["chave:sem-comunicacao@exemplo.com"]}
    nada = solicitar_rif(grupo, sem_alvo_conhecido, itens, delegacia=DELEGACIA, procedimento=PROCEDIMENTO,
                         pasta_saida=tmp_path, consultar=pedir_rif)
    recusado = solicitar_rif(grupo, ids, itens, delegacia=DELEGACIA, procedimento={}, pasta_saida=tmp_path,
                             consultar=pedir_rif)
    assert nada["resposta"]["status"] == "nada_encontrado"
    assert recusado["resposta"] == {"status": "recusado", "motivo": "Informe o procedimento e o motivo."}
    assert nada["rif"] is recusado["rif"] is nada["grafo"] is recusado["grafo"] is None
    assert (tmp_path / "rifs.json").read_text(encoding="utf-8") == rifs_antes
    enviados = json.loads((tmp_path / "coaf_pedidos.json").read_text(encoding="utf-8"))
    assert [entrada["id"] for entrada in enviados] == [r["pedido"]["id"] for r in (inicial, nada, recusado)]
    assert [entrada["resposta"]["status"] for entrada in enviados] == ["rif", "nada_encontrado", "recusado"]
