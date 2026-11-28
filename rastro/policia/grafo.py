"""O grafo da polícia no Neo4j: BOs, identificadores, ligações, travas e redes.

Aqui não há regra de ligação nem conta de rede: quem decide o que liga é o
`redes.py`, e as redes saem do `networkx`. O Neo4j só guarda o resultado,
para a visualização no Browser e as consultas Cypher (`consultas.cypher`).

    (:BO {id, rede})
    (:Identificador {id, campo, valor, generico})
    (:BO)-[:CITA {trecho, fonte, comprovado}]->(:Identificador)
    (:BO)-[:LIGADO {tipo, motivo, trechos, comprovada}]->(:BO)
    (:BO)-[:TRAVA {tipo, motivo}]->(:BO)

A ingestão é por `MERGE` e não apaga o grafo: o BO e os identificadores entram
ou se atualizam, e só as arestas dos BOs que vieram na chamada são refeitas.
A `rede` gravada nos BOs é sempre a da última chamada (os ids `G-n` são dela).

Variáveis (no `.env`): NEO4J_URI, NEO4J_USER e NEO4J_PASSWORD.
"""

import os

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


def _ingerir(tx, bos: list[str], citacoes: list[dict], ligacoes: list[dict], travas: list[dict],
             redes: dict[str, list[str]]) -> None:
    rede_de = [{"bo": bo, "rede": rede} for rede, itens in redes.items() for bo in itens]
    tx.run("UNWIND $bos AS id MERGE (:BO {id: id})", bos=bos)
    # os ids G-n são da chamada: rede de BO que não veio nela poderia repetir um nome
    tx.run("MATCH (b:BO) WHERE b.rede IS NOT NULL REMOVE b.rede")
    tx.run(
        "UNWIND $bos AS id MATCH (b:BO {id: id})-[r:CITA|LIGADO|TRAVA]-() DELETE r",
        bos=bos,
    )
    tx.run("UNWIND $pares AS p MATCH (b:BO {id: p.bo}) SET b.rede = p.rede", pares=rede_de)
    tx.run(
        "UNWIND $citacoes AS c "
        "MATCH (b:BO {id: c.bo}) "
        "MERGE (i:Identificador {id: c.id}) SET i.campo = c.campo, i.valor = c.valor, i.generico = c.generico "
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
    # identificador que nenhum BO cita mais (o BO foi relido sem ele)
    tx.run("MATCH (i:Identificador) WHERE NOT (i)--() DELETE i")


def gravar(driver: Driver, bos: list[str], citacoes: list[dict], ligacoes: list[dict], travas: list[dict],
           redes: dict[str, list[str]]) -> None:
    """Grava no Neo4j o que o `redes.py` decidiu, numa transação só, sem apagar o grafo.

    Os BOs de `bos` entram ou se atualizam, e as arestas deles são refeitas; BO
    que não veio na chamada fica com as arestas que tinha, mas sem `rede`.
    Rodar duas vezes com a mesma entrada deixa o banco igual.
    """
    with driver.session() as sessao:
        for rotulo in ROTULOS_DO_P2:
            sessao.run(
                f"CREATE CONSTRAINT rastro_p2_{rotulo.lower()}_id IF NOT EXISTS "
                f"FOR (n:{rotulo}) REQUIRE n.id IS UNIQUE"
            ).consume()
        sessao.execute_write(_ingerir, bos, citacoes, ligacoes, travas, redes)


def ler_redes(driver: Driver) -> dict[str, list[str]]:
    """`{"G-1": ["BO-0001", ...]}`, lido do que está gravado nos BOs."""
    with driver.session() as sessao:
        linhas = sessao.run(
            "MATCH (b:BO) WHERE b.rede IS NOT NULL "
            "WITH b.rede AS rede, b.id AS id ORDER BY id "
            "RETURN rede, collect(id) AS bos"
        )
        return {linha["rede"]: linha["bos"] for linha in linhas}
