"""Log de auditoria encadeado por hash como nós `:Registro` no Neo4j (Etapa 7).

Substitui o arquivo local `saidas/log.jsonl` (que se perde no Render) mantendo exatamente
o mesmo algoritmo de encadeamento SHA-256 de `rastro/hub/log.py`.
"""

import uuid
from datetime import datetime, timezone

from neo4j import Driver

from rastro.hub.log import INICIO, hash_evento, verificar_eventos


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def registrar_na_transacao(tx, ator: str, acao: str, detalhe: str) -> dict:
    """Acrescenta um nó `:Registro` encadeado por hash dentro de uma transação Neo4j aberta."""
    # Serializa escritas concorrentes na cadeia adquirindo write-lock no nó sentinela.
    tx.run("MERGE (a:Auditoria {id: 'cadeia'}) SET a._trava = coalesce(a._trava, 0) + 1")

    ultimo = tx.run(
        "MATCH (r:Registro) RETURN r.id AS id, r.seq AS seq, r.hash AS hash "
        "ORDER BY r.seq DESC LIMIT 1"
    ).single()

    evento = {
        "seq": ultimo["seq"] + 1 if ultimo else 1,
        "em": _agora(),
        "ator": ator,
        "acao": acao,
        "detalhe": detalhe,
        "hash_anterior": ultimo["hash"] if ultimo else INICIO,
    }
    evento["hash"] = hash_evento(evento)
    registro_id = f"REG-{uuid.uuid4().hex[:12]}"

    tx.run(
        "CREATE (r:Registro {id: $id, seq: $seq, em: $em, ator: $ator, acao: $acao, "
        "detalhe: $detalhe, hash_anterior: $hash_anterior, hash: $hash})",
        id=registro_id,
        **evento,
    )
    if ultimo:
        tx.run(
            "MATCH (ant:Registro {id: $ant}), (novo:Registro {id: $novo}) "
            "MERGE (novo)-[:ANTERIOR]->(ant)",
            ant=ultimo["id"],
            novo=registro_id,
        )
    return {"id": registro_id, **evento}


def registrar(driver: Driver, ator: str, acao: str, detalhe: str) -> dict:
    """Acrescenta um `:Registro` encadeado por hash no Neo4j."""
    with driver.session() as sessao:
        return sessao.execute_write(registrar_na_transacao, ator, acao, detalhe)


def listar(driver: Driver, limite: int = 100) -> list[dict]:
    """Devolve os registros de auditoria mais recentes (em ordem decrescente de `seq`)."""
    linhas = driver.execute_query(
        "MATCH (r:Registro) "
        "RETURN r.id AS id, r.seq AS seq, r.em AS em, r.ator AS ator, r.acao AS acao, "
        "r.detalhe AS detalhe, r.hash_anterior AS hash_anterior, r.hash AS hash "
        "ORDER BY r.seq DESC LIMIT $limite",
        limite=limite,
    ).records
    return [dict(l) for l in linhas]


def verificar(driver: Driver) -> dict:
    """Recalcula a cadeia inteira de `:Registro` do começo e aponta o primeiro adulterado."""
    linhas = driver.execute_query(
        "MATCH (r:Registro) "
        "RETURN r.seq AS seq, r.em AS em, r.ator AS ator, r.acao AS acao, "
        "r.detalhe AS detalhe, r.hash_anterior AS hash_anterior, r.hash AS hash "
        "ORDER BY r.seq ASC"
    ).records
    eventos = [dict(l) for l in linhas]
    resultado = verificar_eventos(eventos)
    return {**resultado, "total": len(eventos)}
