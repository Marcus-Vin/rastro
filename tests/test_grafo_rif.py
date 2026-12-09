"""Testes de integração; use um Neo4j local descartável."""

import json
import os
import sys
from pathlib import Path

import pytest

from rastro.policia import grafo, grafo_rif
from rastro.policia import redes

pytestmark = pytest.mark.skipif(not os.environ.get("NEO4J_URI", "").strip(), reason="NEO4J_URI não definido")


def montar_redes(itens):
    """O `montar_redes` gravando no Neo4j apontado, como a esteira faz."""
    from rastro.policia import grafo as _grafo

    with _grafo.conectar() as d:
        return redes.montar_redes(itens, driver=d)


LARANJA = "conta:AUR-0001-0045123-9"
CENTRAL = "conta:LIT-0002-0099881-1"
CHAVE = "chave:83991234567"
TITULAR = "pessoa:MARCOS SILVA LIMA|123456"
HOMONIMO = "pessoa:MARCOS SILVA LIMA|987654"
BO = "BO-0001"


@pytest.fixture
def driver(monkeypatch):
    monkeypatch.setenv("RASTRO_NEO4J_RIF", "1")
    limpar = "MATCH (n) WHERE n:BO OR n:Identificador OR n:RIF OR n:Pessoa DETACH DELETE n"
    with grafo.conectar() as d:
        d.execute_query(limpar)
        try:
            yield d
        finally:
            d.execute_query(limpar)


@pytest.fixture
def rif():
    return {
        "rif_id": "RIF-0001",
        "pedido_id": "SEIC-0001",
        "rede": "G-1",
        "bos": [BO, "BO-0004"],
        "aviso": "Relatório de inteligência. Não é prova.",
        "nos": [
            {"id": LARANJA, "tipo": "conta", "papel": "titular", "achado": "reforco",
             "origem": "rede", "rif_id": "RIF-0001", "bos": [BO]},
            {"id": CENTRAL, "tipo": "conta", "papel": "contraparte", "achado": "pista_nova",
             "origem": "veio do RIF", "rif_id": "RIF-0001", "bos": []},
            {"id": CHAVE, "tipo": "chave", "papel": "titular", "achado": "reforco",
             "origem": "rede", "rif_id": "RIF-0001", "bos": [BO, "BO-0004"]},
            {"id": TITULAR, "tipo": "pessoa", "papel": "titular", "achado": "reforco",
             "origem": "rede", "rif_id": "RIF-0001", "bos": [BO]},
            {"id": HOMONIMO, "tipo": "pessoa", "papel": "titular", "achado": "pista_nova",
             "origem": "veio do RIF", "rif_id": "RIF-0001", "bos": []},
        ],
        "titulares": [{"pessoa": TITULAR, "conta": LARANJA}],
        "fluxos": [{"de": LARANJA, "para": CENTRAL, "valor": 29800.0, "hipotese": False}],
        "travas": [{"tipo": "homonimo", "pessoa": HOMONIMO, "bo": BO, "motivo": "CPF do meio diferente"}],
    }


def _dados(driver, consulta, **params):
    with driver.session() as sessao:
        return sessao.run(consulta, **params).data()


def _arestas(driver, rif):
    return _dados(driver, "MATCH (a)-[r {rif: $id, fonte: 'rif'}]->(b) "
                  "RETURN a.id AS de, type(r) AS tipo, b.id AS para, properties(r) AS props "
                  "ORDER BY de, tipo, para", id=rif["rif_id"])


def _bo(id, *ids):
    dados = []
    for identificador in ids:
        tipo, valor = identificador.split(":", 1)
        campo = "chave_pix" if tipo == "chave" else tipo
        dados.append({"campo": campo, "valor_original": valor, "papel": "golpista", "fonte": "texto",
                      "trecho": valor, "padronizado": valor, "aceito": True, "motivo": "", "comprovado": True})
    return {"id": id, "dados": dados}


def _montar_bos():
    return montar_redes([_bo(BO, LARANJA, CHAVE), _bo("BO-0004", CHAVE)])


def test_grava_rif_idempotente_e_reaproveita_conta_e_chave(driver, rif):
    _montar_bos()
    grafo.gravar_rifs(driver, [rif])
    arestas = _arestas(driver, rif)
    nos = _dados(driver, "MATCH (n) RETURN n.id AS id, labels(n) AS rotulos, properties(n) AS props ORDER BY id")
    grafo.gravar_rifs(driver, [rif])
    assert _arestas(driver, rif) == arestas
    assert _dados(driver, "MATCH (n) RETURN n.id AS id, labels(n) AS rotulos, properties(n) AS props ORDER BY id") == nos

    por_id = {no["id"]: no for no in nos}
    assert set(por_id[rif["rif_id"]]["rotulos"]) == {"RIF", "Sigiloso"}
    assert por_id[rif["rif_id"]]["props"] == {
        "id": rif["rif_id"], "pedido_id": rif["pedido_id"], "aviso": rif["aviso"],
        "fonte": "rif", "rifs": [rif["rif_id"]],
    }
    assert set(por_id[LARANJA]["rotulos"]) == {"Identificador", "Conta", "Sigiloso"}
    assert set(por_id[CENTRAL]["rotulos"]) == {"Identificador", "Conta", "Sigiloso"}
    assert por_id[CENTRAL]["props"]["fonte"] == "rif"
    assert por_id[CENTRAL]["props"]["rifs"] == [rif["rif_id"]]
    assert set(por_id[CHAVE]["rotulos"]) == {"Identificador", "Sigiloso"}
    assert len([no for no in nos if no["id"] in (CHAVE, LARANJA)]) == 2
    assert {a["tipo"] for a in arestas} == {
        "SOBRE", "ENVOLVE", "TITULAR", "CONTA_DO_RIF", "CONTRAPARTE", "ENVIOU_PARA", "TRAVA",
    }
    assert _dados(driver, "MATCH (a)-[r]->() WHERE a:RIF OR a:Pessoa OR type(r) = 'ENVIOU_PARA' "
                  "RETURN DISTINCT r.fonte AS fonte, r.rif AS rif") == [{"fonte": "rif", "rif": rif["rif_id"]}]
    assert {(a["tipo"], a["para"], a["props"]["origem"]) for a in arestas
            if a["props"].get("achado") == "reforco" and a["tipo"] != "TITULAR"} == {
        ("CONTA_DO_RIF", LARANJA, "rede"), ("CONTA_DO_RIF", CHAVE, "rede"), ("ENVOLVE", TITULAR, "rede"),
    }
    (contraparte,) = [a for a in arestas if a["tipo"] == "CONTRAPARTE"]
    assert contraparte["props"]["origem"] == "veio do RIF"
    assert {a["para"] for a in arestas if a["tipo"] == "SOBRE"} == set(rif["bos"])
    (fluxo,) = [a for a in arestas if a["tipo"] == "ENVIOU_PARA"]
    assert (fluxo["de"], fluxo["para"]) == (LARANJA, CENTRAL)
    assert fluxo["props"] == {
        "valor": 29800.0, "hipotese": False, "rif": rif["rif_id"], "fonte": "rif", "achado": "pista_nova",
    }


def test_regravar_refaz_so_as_arestas_do_rif(driver, rif):
    _montar_bos()
    outro = {**rif, "rif_id": "RIF-0002", "pedido_id": "SEIC-0002",
             "nos": [{**no, "rif_id": "RIF-0002"} for no in rif["nos"]]}
    grafo.gravar_rifs(driver, [rif, outro])
    outro_antes = _arestas(driver, outro)
    citas = _dados(driver, "MATCH (:BO)-[r:CITA]->() RETURN count(r) AS n")
    atualizado = {**rif, "bos": [BO], "titulares": [], "travas": [],
                  "fluxos": [{"de": LARANJA, "para": CENTRAL, "valor": 29800.0, "hipotese": True}]}
    grafo.gravar_rifs(driver, [atualizado])

    arestas = _arestas(driver, rif)
    assert {a["tipo"] for a in arestas}.isdisjoint({"TITULAR", "TRAVA"})
    assert {a["para"] for a in arestas if a["tipo"] == "SOBRE"} == {BO}
    (fluxo,) = [a["props"] for a in arestas if a["tipo"] == "ENVIOU_PARA"]
    assert fluxo["hipotese"] is True and fluxo["valor"] == 29800.0
    assert _arestas(driver, outro) == outro_antes
    assert _dados(driver, "MATCH (:BO)-[r:CITA]->() RETURN count(r) AS n") == citas == [{"n": 3}]


def test_regravar_remove_so_nos_orfaos_do_rif(driver, rif):
    _montar_bos()
    chave_orfa = "chave:eaec33be-1187-4a63-a423-df480538c20b"
    rif["nos"].append({**rif["nos"][2], "id": chave_orfa, "bos": [],
                       "achado": "pista_nova", "origem": "veio do RIF"})
    grafo.gravar_rifs(driver, [rif])
    outro = {**rif, "rif_id": "RIF-0002", "nos": [{**rif["nos"][1], "rif_id": "RIF-0002"}],
             "titulares": [], "fluxos": [], "travas": []}
    grafo.gravar_rifs(driver, [outro])
    grafo.gravar_rifs(driver, [{**rif, "nos": [], "titulares": [], "fluxos": [], "travas": []}])

    assert _dados(driver, "MATCH (n) WHERE n:Identificador OR n:Pessoa "
                  "RETURN n.id AS id, n.rifs AS rifs, n:Sigiloso AS sigiloso, "
                  "n.fonte AS fonte, n.banco AS banco ORDER BY id") == [
        {"id": CHAVE, "rifs": None, "sigiloso": False, "fonte": None, "banco": None},
        {"id": LARANJA, "rifs": None, "sigiloso": False, "fonte": None, "banco": None},
        {"id": CENTRAL, "rifs": ["RIF-0002"], "sigiloso": True, "fonte": "rif", "banco": "LIT"},
    ]
    assert _arestas(driver, outro)
    arquivo_consultas = Path(grafo.__file__).with_name("consultas.cypher")
    (consulta,) = [q for q in arquivo_consultas.read_text(encoding="utf-8").split(";") if "// 2." in q]
    assert [linha["i"]["id"] for linha in _dados(driver, consulta)] == [LARANJA]


@pytest.mark.parametrize("hipotese", [False, True])
def test_valor_some_so_da_contraparte_com_varias_origens(driver, rif, hipotese):
    outra_origem = "conta:AUR-0002-0045123-9"
    outro_destino = "conta:LIT-0003-0099881-1"
    origem, destino = rif["nos"][:2]
    rif["nos"].extend([{**origem, "id": outra_origem}, {**destino, "id": outro_destino}])
    rif["fluxos"] = [
        {"de": LARANJA, "para": CENTRAL, "valor": 29800.0, "hipotese": hipotese},
        {"de": outra_origem, "para": CENTRAL, "valor": 29800.0, "hipotese": hipotese},
        {"de": LARANJA, "para": outro_destino, "valor": 500.0, "hipotese": False},
    ]
    grafo.gravar_rifs(driver, [rif])
    assert _dados(driver, "MATCH ()-[f:ENVIOU_PARA]->(c:Conta) "
                  "RETURN c.id AS destino, f.valor AS valor, f.hipotese AS hipotese ORDER BY destino") == [
        {"destino": CENTRAL, "valor": None, "hipotese": hipotese},
        {"destino": CENTRAL, "valor": None, "hipotese": hipotese},
        {"destino": outro_destino, "valor": 500.0, "hipotese": False},
    ]


def test_reler_bos_preserva_rif_e_nao_o_inclui_no_resultado(driver, rif):
    esperado = _montar_bos()
    grafo.gravar_rifs(driver, [rif])
    arestas = _arestas(driver, rif)
    assert _montar_bos() == esperado
    assert _arestas(driver, rif) == arestas

    montar_redes([_bo(BO), _bo("BO-0004")])
    assert _dados(driver, "MATCH (:BO)-[r:CITA]->() RETURN count(r) AS n") == [{"n": 0}]
    assert _arestas(driver, rif) == arestas
    assert _dados(driver, "MATCH (n:Identificador) RETURN n.id AS id ORDER BY id") == [
        {"id": id} for id in sorted((CHAVE, CENTRAL, LARANJA))
    ]
    assert _dados(driver, "MATCH (n:Conta:Sigiloso {id: $id}) RETURN n.rifs AS rifs", id=CENTRAL) == [
        {"rifs": [rif["rif_id"]]}
    ]
    montar_redes([_bo(BO, CENTRAL)])
    assert _dados(driver, "MATCH (:BO)-[:CITA]->(n:Conta {id: $id}) "
                  "RETURN n:Sigiloso AS sigiloso, n.fonte AS fonte, n.rifs AS rifs", id=CENTRAL) == [
        {"sigiloso": True, "fonte": "rif", "rifs": [rif["rif_id"]]}
    ]
    assert _arestas(driver, rif) == arestas


def test_regravar_rif_restaura_metadados_de_conta_ja_citada(driver, rif):
    grafo.gravar_rifs(driver, [rif])
    _montar_bos()
    _dados(driver, "MATCH (n:Conta {id: $id}) REMOVE n:Sigiloso, n.fonte, n.rifs", id=LARANJA)
    grafo.gravar_rifs(driver, [rif])
    assert _dados(driver, "MATCH (:BO)-[:CITA]->(n:Conta:Sigiloso {id: $id}) "
                  "RETURN n.fonte AS fonte, n.rifs AS rifs", id=LARANJA) == [
        {"fonte": "rif", "rifs": [rif["rif_id"]]}
    ]


def test_homonimos_nao_fundem_nem_viram_reforco(driver, rif):
    _montar_bos()
    grafo.gravar_rifs(driver, [rif])
    pessoas = _dados(driver, "MATCH (:RIF)-[a:ENVOLVE]->(p:Pessoa:Sigiloso {nome: 'MARCOS SILVA LIMA'}) "
                    "RETURN p.id AS id, p.cpf_meio AS cpf, a.achado AS achado ORDER BY cpf")
    assert pessoas == [{"id": TITULAR, "cpf": "123456", "achado": "reforco"},
                       {"id": HOMONIMO, "cpf": "987654", "achado": None}]
    assert _dados(driver, "MATCH (:RIF)-[t:TRAVA]->(b:BO) "
                  "RETURN t.tipo AS tipo, t.pessoa AS pessoa, b.id AS bo") == [
        {"tipo": "homonimo", "pessoa": HOMONIMO, "bo": BO}
    ]


def test_homonimo_em_outro_bo_nao_remove_reforco_valido(driver, rif):
    _montar_bos()
    rif["travas"].append({"tipo": "homonimo", "pessoa": TITULAR, "bo": "BO-0004",
                          "motivo": "CPF do meio diferente"})
    grafo.gravar_rifs(driver, [rif])
    assert _dados(driver, "MATCH (:RIF)-[a:ENVOLVE]->(p:Pessoa {id: $id}) "
                  "RETURN a.achado AS achado", id=TITULAR) == [{"achado": "reforco"}]
    assert _dados(driver, "MATCH (:RIF)-[t:TRAVA {pessoa: $id}]->(b:BO) "
                  "RETURN b.id AS bo", id=TITULAR) == [{"bo": "BO-0004"}]


def test_consulta_de_reforcos_exige_bo_compativel_na_rede_atual(driver, rif):
    _montar_bos()
    titular = next(no for no in rif["nos"] if no["id"] == TITULAR)
    titular["bos"] = ["BO-0004"]
    rif["travas"].append({"tipo": "homonimo", "pessoa": TITULAR, "bo": BO,
                          "motivo": "CPF do meio diferente"})
    grafo.gravar_rifs(driver, [rif])

    arquivo_consultas = Path(grafo.__file__).with_name("consultas.cypher")
    (consulta,) = [q for q in arquivo_consultas.read_text(encoding="utf-8").split(";") if "// 11." in q]
    assert TITULAR in {linha["alvo"] for linha in _dados(driver, consulta)}

    outra_chave = "chave:11977776666"
    montar_redes([_bo(BO, LARANJA, CHAVE), _bo("BO-0002", CHAVE),
                  _bo("BO-0004", outra_chave), _bo("BO-0005", outra_chave)])
    assert grafo.ler_redes(driver) == {"G-1": [BO, "BO-0002"], "G-2": ["BO-0004", "BO-0005"]}
    achados = {(linha["alvo"], linha["achado"]) for linha in _dados(driver, consulta)}
    assert (LARANJA, "reforco") in achados and (CENTRAL, "pista_nova") in achados
    assert (TITULAR, "reforco") not in achados


@pytest.mark.parametrize("variavel", ["RASTRO_NEO4J_RIF", "NEO4J_URI"])
def test_gravar_rif_exige_as_duas_variaveis(driver, rif, monkeypatch, variavel):
    monkeypatch.delenv(variavel)
    grafo.gravar_rifs(driver, [rif])
    assert _dados(driver, "MATCH (r:RIF) RETURN count(r) AS n") == [{"n": 0}]


def test_cli_e_consultas_do_caminho_laranja_central(driver, rif, tmp_path, monkeypatch):
    _montar_bos()
    arquivo = tmp_path / "rifs.json"
    arquivo.write_text(json.dumps([rif], ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["grafo_rif", str(arquivo)])
    grafo_rif.main()

    arquivo_consultas = Path(grafo.__file__).with_name("consultas.cypher")
    consultas = arquivo_consultas.read_text(encoding="utf-8").split(";")
    resultados = {}
    for n in range(8, 14):
        (consulta,) = [q for q in consultas if f"// {n}." in q]
        resultados[n] = _dados(driver, consulta)
        assert resultados[n]
    assert resultados[9][0]["hipotese"] is False
    assert resultados[10][0]["conta_central"] == CENTRAL
    assert {linha["achado"] for linha in resultados[11]} == {"pista_nova", "reforco"}
    assert all(linha["x"]["id"] not in (CENTRAL, rif["rif_id"]) for linha in resultados[13])


def test_consultas_de_bo_omitem_conta_do_rif_mesmo_quando_o_bo_tambem_cita(driver, rif):
    montar_redes([_bo(BO, CHAVE), _bo("BO-0004", CHAVE)])
    grafo.gravar_rifs(driver, [rif])
    assert _dados(driver, "MATCH (i:Conta:Sigiloso {id: $id}) RETURN count(i) AS n", id=LARANJA) == [{"n": 1}]
    montar_redes([_bo(BO, LARANJA, CHAVE), _bo("BO-0004", LARANJA, CHAVE)])

    arquivo_consultas = Path(grafo.__file__).with_name("consultas.cypher")
    consultas = arquivo_consultas.read_text(encoding="utf-8").split(";")
    resultados = {}
    for n in (*range(1, 8), 13):
        (consulta,) = [q for q in consultas if f"// {n}." in q]
        resultados[n] = _dados(driver, consulta)
    for n in (1, 13):
        alvos = {linha["x"]["id"] for linha in resultados[n]}
        assert alvos and alvos.isdisjoint({LARANJA, CENTRAL, CHAVE, rif["rif_id"]})
    assert resultados[2] == resultados[6] == []
