"""O grafo da polícia no Neo4j: BOs, identificadores, ligações e travas.

Aqui não há regra de ligação: quem decide o que liga é o `redes.py`. Este
arquivo só grava o que foi decidido e pede ao Neo4j os componentes conexos
(GDS, `gds.wcc.stream`), que são as redes.

    (:BO {id, rede})
    (:Identificador {id, campo, valor})
    (:BO)-[:CITA {trecho, fonte, comprovado}]->(:Identificador)
    (:BO)-[:LIGADO {tipo, motivo, trechos, comprovada}]->(:BO)
    (:BO)-[:TRAVA {tipo, motivo}]->(:BO)

Variáveis (no `.env`): NEO4J_URI, NEO4J_USER e NEO4J_PASSWORD.
"""

import os
import uuid

from neo4j import Driver, GraphDatabase

ROTULOS_DO_P2 = ("BO", "Identificador")
_TEMPO_DE_CONEXAO = 5  # segundos; com o banco fora do ar, a tela não fica esperando


def conectar() -> Driver:
    driver = GraphDatabase.driver(
        os.environ["NEO4J_URI"].strip(),
        auth=(os.environ.get("NEO4J_USER", "neo4j"), os.environ.get("NEO4J_PASSWORD", "")),
        connection_timeout=_TEMPO_DE_CONEXAO,
        max_transaction_retry_time=_TEMPO_DE_CONEXAO,
    )
    try:
        driver.verify_connectivity()
    except Exception:
        driver.close()
        raise
    return driver


def _regravar(tx, bos: list[str], citacoes: list[dict], ligacoes: list[dict], travas: list[dict]) -> None:
    for rotulo in ROTULOS_DO_P2:
        tx.run(f"MATCH (n:{rotulo}) DETACH DELETE n")
    tx.run("UNWIND $bos AS id MERGE (:BO {id: id})", bos=bos)
    tx.run(
        "UNWIND $citacoes AS c "
        "MATCH (b:BO {id: c.bo}) "
        "MERGE (i:Identificador {id: c.id}) SET i.campo = c.campo, i.valor = c.valor "
        "MERGE (b)-[r:CITA]->(i) SET r.trecho = c.trecho, r.fonte = c.fonte, r.comprovado = c.comprovado",
        citacoes=citacoes,
    )
    tx.run(
        "UNWIND $ligacoes AS l "
        "MATCH (a:BO {id: l.a}), (b:BO {id: l.b}) "
        "MERGE (a)-[r:LIGADO]->(b) SET r.tipo = l.tipo, r.motivo = l.motivo, r.trechos = l.trechos, "
        "r.comprovada = l.comprovada",
        ligacoes=ligacoes,
    )
    tx.run(
        "UNWIND $travas AS t "
        "MATCH (a:BO {id: t.a}), (b:BO {id: t.b}) "
        "MERGE (a)-[r:TRAVA {tipo: t.tipo}]->(b) SET r.motivo = t.motivo",
        travas=travas,
    )


def gravar(driver: Driver, bos: list[str], citacoes: list[dict], ligacoes: list[dict], travas: list[dict]) -> None:
    """Regrava o grafo do P2 numa transação só. Apaga antes só os rótulos do P2.

    Rodar duas vezes com a mesma entrada deixa o banco igual (MERGE).
    """
    with driver.session() as sessao:
        for rotulo in ROTULOS_DO_P2:
            sessao.run(
                f"CREATE CONSTRAINT rastro_p2_{rotulo.lower()}_id IF NOT EXISTS "
                f"FOR (n:{rotulo}) REQUIRE n.id IS UNIQUE"
            ).consume()
        sessao.execute_write(_regravar, bos, citacoes, ligacoes, travas)


def componentes(driver: Driver) -> list[list[str]]:
    """Os componentes conexos sobre LIGADO, sem direção (GDS `gds.wcc.stream`)."""
    with driver.session() as sessao:
        if not sessao.run("MATCH (:BO)-[r:LIGADO]->(:BO) RETURN count(r) AS n").single()["n"]:
            # sem nenhuma ligação, a projeção do GDS recusa o tipo LIGADO
            return [[r["id"]] for r in sessao.run("MATCH (b:BO) RETURN b.id AS id ORDER BY id")]
        projecao = f"rastro_p2_{uuid.uuid4().hex}"
        sessao.run(
            "CALL gds.graph.project($nome, 'BO', {LIGADO: {orientation: 'UNDIRECTED'}})", nome=projecao
        ).consume()
        try:
            linhas = sessao.run(
                "CALL gds.wcc.stream($nome) YIELD nodeId, componentId "
                "RETURN componentId AS componente, collect(gds.util.asNode(nodeId).id) AS bos",
                nome=projecao,
            )
            return [sorted(linha["bos"]) for linha in linhas]
        finally:
            sessao.run("CALL gds.graph.drop($nome, false) YIELD graphName", nome=projecao).consume()


def gravar_redes(driver: Driver, redes: dict[str, list[str]]) -> None:
    """Grava em cada BO o id da rede dele (`rede`); BO sem rede fica sem a propriedade."""
    pares = [{"bo": bo, "rede": rede} for rede, bos in redes.items() for bo in bos]
    with driver.session() as sessao:
        sessao.execute_write(
            lambda tx: (
                tx.run("MATCH (b:BO) REMOVE b.rede").consume(),
                tx.run("UNWIND $pares AS p MATCH (b:BO {id: p.bo}) SET b.rede = p.rede", pares=pares).consume(),
            )
        )


def ler_redes(driver: Driver) -> dict[str, list[str]]:
    """`{"G-1": ["BO-0001", ...]}`, lido do que está gravado nos BOs."""
    with driver.session() as sessao:
        linhas = sessao.run(
            "MATCH (b:BO) WHERE b.rede IS NOT NULL "
            "WITH b.rede AS rede, b.id AS id ORDER BY id "
            "RETURN rede, collect(id) AS bos"
        )
        return {linha["rede"]: linha["bos"] for linha in linhas}
