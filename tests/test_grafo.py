"""O grafo no Neo4j. Só roda com NEO4J_URI definido (ver rastro/policia/docker-compose.neo4j.yml).

Atenção: estes testes apagam os nós :BO, :Identificador e :Rede do banco apontado antes de cada teste.
"""

import os
from pathlib import Path

import pytest

from rastro.policia import redes

pytestmark = pytest.mark.skipif(not os.environ.get("NEO4J_URI", "").strip(), reason="NEO4J_URI não definido")


def dado(campo, padronizado, papel="golpista", aceito=True, comprovado=False):
    return {"campo": campo, "valor_original": padronizado, "papel": papel, "fonte": "texto",
            "trecho": f"{campo} {padronizado}", "padronizado": padronizado, "aceito": aceito, "motivo": "",
            "comprovado": comprovado}


def bo(numero, *dados):
    return {"id": f"BO-{numero:04d}", "dados": list(dados)}


CHAVE = "83991234567"
MARCOS = (dado("nome", "MARCOS SILVA LIMA"), dado("banco", "AUR"))
ITENS = [
    # rede de 4: cadeia, troca de dígitos e CPF divergente na mesma chave (BO-0001 × BO-0004)
    bo(1, dado("chave_pix", CHAVE, comprovado=True), *MARCOS, dado("cpf_mascarado", "123456")),
    bo(2, dado("chave_pix", CHAVE, comprovado=True), dado("conta", "AUR-0001-0045123-9")),
    bo(3, dado("chave_pix", "83991234576"), dado("nome", "M S LIMA"), dado("banco", "AUR")),
    bo(4, dado("chave_pix", CHAVE), dado("conta", "AUR-0001-0045123-9"), dado("cpf_mascarado", "987654")),
    # rede de 2 pelo E2E
    bo(5, dado("e2e", "E12345678202610141902ABCDEF")), bo(6, dado("e2e", "E12345678202610141902ABCDEF")),
    # não ligam: genérico, vizinho sem nome, dado da vítima e BO sem nada
    bo(7, dado("telefone", "08007210000")), bo(8, dado("telefone", "08007210000")),
    bo(9, dado("chave_pix", "11977776666")), bo(10, dado("chave_pix", "11977776667")),
    bo(11, dado("telefone", "83988776655", papel="vitima", aceito=False)),
    bo(12, dado("telefone", "83988776655", papel="vitima", aceito=False)),
    bo(13),
]


def _ler_redes(driver):
    from rastro.policia import grafo

    return grafo.ler_redes(driver)


@pytest.fixture
def driver():
    from rastro.policia import grafo

    with grafo.conectar() as d:
        with d.session() as sessao:
            for rotulo in (*grafo.ROTULOS_DO_P2, "Rede"):
                sessao.run(f"MATCH (n:{rotulo}) DETACH DELETE n").consume()
        yield d


def _sem_neo4j(itens):
    return redes.montar_redes(itens)


def montar_redes(itens):
    """O `montar_redes` gravando no Neo4j apontado, como a esteira faz."""
    from rastro.policia import grafo as _grafo

    with _grafo.conectar() as d:
        return redes.montar_redes(itens, driver=d)


def _contar(driver, consulta):
    with driver.session() as sessao:
        return sessao.run(consulta).single()[0]


def test_neo4j_devolve_o_mesmo_que_o_networkx(driver, monkeypatch):
    chamadas = []
    original = redes._gravar_no_neo4j
    monkeypatch.setattr(redes, "_gravar_no_neo4j", lambda *a: chamadas.append(1) or original(*a))
    pelo_neo4j = montar_redes(ITENS)
    assert chamadas, "montar_redes não passou pelo Neo4j"
    assert pelo_neo4j == _sem_neo4j(ITENS)
    assert [g["itens"] for g in pelo_neo4j["grupos"]["grupos"]] == [
        ["BO-0001", "BO-0002", "BO-0003", "BO-0004"], ["BO-0005", "BO-0006"]]
    gravadas = _ler_redes(driver)
    assert gravadas == {g["grupo_id"]: g["itens"] for g in pelo_neo4j["grupos"]["grupos"]}


def test_grafo_gravado_tem_os_nos_e_as_arestas(driver):
    r = montar_redes(ITENS)
    ligacoes = sum(len(g["ligacoes"]) for g in r["grupos"]["grupos"])
    assert _contar(driver, "MATCH (b:BO) RETURN count(b)") == 13
    assert _contar(driver, "MATCH (:BO)-[r:LIGADO]->(:BO) RETURN count(r)") == ligacoes == 5
    assert _contar(driver, "MATCH (:BO)-[r:TRAVA]->(:BO) RETURN count(r)") == len(r["travas"]) == 3
    assert _contar(driver, "MATCH (:BO)-[r:CITA]->(i:Identificador) WHERE r.trecho <> '' RETURN count(r)") == 12
    assert _contar(driver, "MATCH (i:Identificador) RETURN count(i)") == 7
    with driver.session() as sessao:
        rede_de = {l["id"]: l["rede"] for l in sessao.run("MATCH (b:BO) RETURN b.id AS id, b.rede AS rede")}
        lig = sessao.run("MATCH (:BO {id:'BO-0001'})-[r:LIGADO]->(:BO {id:'BO-0003'}) RETURN r").single()["r"]
    assert rede_de["BO-0001"] == rede_de["BO-0004"] == "G-1" and rede_de["BO-0005"] == "G-2"
    assert rede_de["BO-0007"] is None and rede_de["BO-0013"] is None
    assert lig["tipo"] == "provavel" and len(lig["trechos"]) == 2 and "1 dígito" in lig["motivo"]
    assert lig["comprovada"] is False


def test_dado_generico_fica_marcado_e_fora_dos_centrais(driver):
    montar_redes(ITENS)
    assert _contar(driver, "MATCH (i:Identificador {id:'telefone:08007210000'}) WHERE i.generico RETURN count(i)") == 1
    assert _contar(driver, f"MATCH (i:Identificador {{id:'chave:{CHAVE}'}}) WHERE NOT i.generico RETURN count(i)") == 1
    consulta = (Path(__file__).resolve().parents[1] / "rastro/policia/consultas.cypher").read_text(encoding="utf-8")
    centrais = [q for q in consulta.split(";") if "// 6." in q][0]
    with driver.session() as sessao:
        valores = {l["valor"] for l in sessao.run(centrais)}
    assert CHAVE in valores and "08007210000" not in valores


def test_centrais_contam_chave_e_telefone_de_mesmo_valor_juntos(driver):
    montar_redes([bo(1, dado("chave_pix", CHAVE)), bo(2, dado("telefone", CHAVE))])
    consulta = (Path(__file__).resolve().parents[1] / "rastro/policia/consultas.cypher").read_text(encoding="utf-8")
    centrais = [q for q in consulta.split(";") if "// 6." in q][0]
    with driver.session() as sessao:
        linhas = sessao.run(centrais).data()
    assert linhas == [{"rede": "G-1", "campos": ["chave_pix", "telefone"], "valor": CHAVE, "bos": 2}]


def test_aviso_cpf_divergente_vai_para_o_grafo_como_trava(driver):
    r = montar_redes(ITENS)
    (aviso,) = [t for t in r["travas"] if t["tipo"] == "cpf_divergente"]
    assert (aviso["a"], aviso["b"], aviso["mesma_rede"]) == ("BO-0001", "BO-0004", True)
    with driver.session() as sessao:
        gravadas = sessao.run("MATCH (:BO {id:'BO-0001'})-[r:TRAVA]->(:BO {id:'BO-0004'}) RETURN r.tipo AS tipo, r.motivo AS motivo").data()
        ligado = sessao.run("MATCH (:BO {id:'BO-0001'})-[r:LIGADO]->(:BO {id:'BO-0004'}) RETURN r.tipo AS tipo").single()
    assert gravadas == [{"tipo": "cpf_divergente", "motivo": aviso["motivo"]}]
    assert ligado["tipo"] == "certa"


def test_comprovado_vai_para_as_arestas(driver):
    r = montar_redes(ITENS)
    esperadas = {(l["a"], l["b"]): l["comprovada"] for g in r["grupos"]["grupos"] for l in g["ligacoes"]}
    assert esperadas[("BO-0001", "BO-0002")] is True and sum(esperadas.values()) == 1
    with driver.session() as sessao:
        gravadas = {(l["a"], l["b"]): l["c"] for l in sessao.run(
            "MATCH (a:BO)-[r:LIGADO]->(b:BO) RETURN a.id AS a, b.id AS b, r.comprovada AS c")}
        citas = {(l["bo"], l["campo"]): l["c"] for l in sessao.run(
            "MATCH (b:BO)-[r:CITA]->(i:Identificador) RETURN b.id AS bo, i.campo AS campo, r.comprovado AS c")}
    assert gravadas == esperadas
    assert citas[("BO-0001", "chave_pix")] is True and citas[("BO-0004", "chave_pix")] is False
    assert all(c is not None for c in citas.values()) and sum(citas.values()) == 2


def test_gravar_duas_vezes_deixa_o_banco_igual(driver):
    def retrato():
        with driver.session() as sessao:
            nos = sessao.run("MATCH (n) WHERE n:BO OR n:Identificador OR n:Rede "
                             "RETURN labels(n) AS l, properties(n) AS p ORDER BY n.id").data()
            arestas = sessao.run("MATCH (a:BO)-[r]->(b) RETURN a.id AS a, type(r) AS t, properties(r) AS p, b.id AS b "
                                 "ORDER BY a, t, b, p.tipo").data()
        return nos, arestas

    montar_redes(ITENS)
    antes = retrato()
    montar_redes(ITENS)
    assert retrato() == antes


def test_sem_driver_nao_grava_redes_parciais_por_cima_das_do_grafo(driver):
    montar_redes(ITENS)
    antes = _ler_redes(driver)
    redes.montar_redes(ITENS[4:6])
    assert _ler_redes(driver) == antes


def test_cada_rede_vira_no_com_a_versao_e_os_bos_apontam_para_ela(driver):
    r = montar_redes(ITENS)
    with driver.session() as sessao:
        redes_no_grafo = sessao.run("MATCH (r:Rede) RETURN r.id AS id, r.versao AS versao, r.bos AS bos "
                                    "ORDER BY id").data()
        em = sessao.run("MATCH (b:BO)-[:EM]->(r:Rede) RETURN r.id AS rede, b.id AS bo, b.rede AS propriedade").data()
    assert redes_no_grafo == [{"id": g["grupo_id"], "versao": redes.VERSAO_REDES, "bos": len(g["itens"])}
                              for g in sorted(r["grupos"]["grupos"], key=lambda g: g["grupo_id"])]
    assert all(linha["rede"] == linha["propriedade"] for linha in em)
    assert sorted(linha["bo"] for linha in em) == sorted(i for g in r["grupos"]["grupos"] for i in g["itens"])


def test_rede_que_sumiu_sai_do_grafo(driver):
    montar_redes(ITENS)
    montar_redes(ITENS[4:6])
    assert _contar(driver, "MATCH (r:Rede) RETURN count(r)") == 1
    assert _contar(driver, "MATCH (:BO)-[e:EM]->() RETURN count(e)") == 2


def test_ler_montagem_devolve_o_que_o_montar_redes_devolveu(driver):
    from rastro.policia import grafo

    r = montar_redes(ITENS)
    assert grafo.ler_montagem(driver) == r


def test_leitura_e_bo_voltam_do_grafo_como_entraram(driver):
    from api import carga
    from rastro.comum.modelos import BO
    from rastro.policia import grafo

    registro = {"id": "BO-0001", "delegacia": "1ª DP", "registrado_em": "2026-10-14", "texto": "Paguei à vista.",
                "anexos": [{"tipo": "comprovante_pix", "texto": "Valor: R$ 800,00"},
                           {"tipo": "conversa", "texto": "oi, é o João"}]}
    carga.carregar(driver, [BO.model_validate(registro)])
    assert grafo.ler_bos(driver) == [{**registro, "lido": False}]
    grafo.gravar_leituras(driver, [ITENS[0]])
    assert grafo.ler_bos(driver)[0]["lido"] is True
    assert grafo.ler_leituras(driver) == [ITENS[0]]
    with pytest.raises(ValueError, match="não está no grafo"):
        grafo.gravar_leituras(driver, [ITENS[1]])


def test_nao_apaga_o_grafo_nem_o_que_e_de_outra_frente(driver):
    with driver.session() as sessao:
        sessao.run("MERGE (:DeOutraFrente {id: 'fica'})").consume()
    try:
        montar_redes(ITENS)
        montar_redes(ITENS[4:6])
        assert _contar(driver, "MATCH (n:DeOutraFrente) RETURN count(n)") == 1
        assert _contar(driver, "MATCH (b:BO) RETURN count(b)") == 13
        assert _contar(driver, "MATCH (:BO)-[r:LIGADO]->(:BO) RETURN count(r)") == 5
        assert _ler_redes(driver) == {"G-1": ["BO-0005", "BO-0006"]}
    finally:
        with driver.session() as sessao:
            sessao.run("MATCH (n:DeOutraFrente) DELETE n").consume()


def test_bo_relido_refaz_so_as_arestas_dele(driver):
    montar_redes(ITENS[4:6])
    montar_redes([bo(7, dado("chave_pix", CHAVE)), bo(8, dado("chave_pix", CHAVE))])
    assert _contar(driver, "MATCH (b:BO) RETURN count(b)") == 4
    assert _contar(driver, "MATCH (:BO)-[r:LIGADO]->(:BO) RETURN count(r)") == 2
    # BO-0008 relido sem a chave: a ligação e o identificador que ninguém cita somem
    montar_redes([bo(7, dado("chave_pix", CHAVE)), bo(8)])
    with driver.session() as sessao:
        ligados = sessao.run("MATCH (a:BO)-[:LIGADO]->(b:BO) RETURN a.id AS a, b.id AS b ORDER BY a").data()
        rede_de = {l["id"]: l["rede"] for l in sessao.run("MATCH (b:BO) RETURN b.id AS id, b.rede AS rede")}
    assert ligados == [{"a": "BO-0005", "b": "BO-0006"}]
    # BO-0005/6 não vieram nas duas últimas chamadas: a ligação fica, a rede (da chamada) não
    assert set(rede_de.values()) == {None}
    assert _contar(driver, f"MATCH (i:Identificador {{id: 'chave:{CHAVE}'}})<-[:CITA]-(b:BO) RETURN count(b)") == 1


def test_sem_nenhuma_ligacao_nao_ha_rede(driver):
    itens = [bo(1, dado("chave_pix", CHAVE)), bo(2, dado("chave_pix", "11977776666"))]
    assert montar_redes(itens) == _sem_neo4j(itens)
    assert montar_redes([]) == _sem_neo4j([])
    assert _contar(driver, "MATCH (b:BO) RETURN count(b)") == 2
    assert _contar(driver, "MATCH (b:BO) WHERE b.rede IS NOT NULL RETURN count(b)") == 0


def test_sem_plugin_gds(driver):
    with driver.session() as sessao:
        procedimentos = sessao.run("SHOW PROCEDURES YIELD name WHERE name STARTS WITH 'gds.' RETURN count(*) AS n").single()
    assert procedimentos["n"] == 0
