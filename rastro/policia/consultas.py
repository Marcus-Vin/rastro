"""As consultas Cypher do agente do grafo, com parâmetros (`$ids`, `$bos`, `$rede`).

São as consultas 1 a 7 de `consultas.cypher` sem o id fixo. Nenhuma devolve BO
`:Sigiloso` nem aresta de `fonte = "rif"`, e nenhuma anda por aresta que não seja
`CITA`, `LIGADO` ou `TRAVA` de BO: a vizinhança de 2 saltos é feita de duas
consultas de citação, então não chega a nó do RIF.
No Neo4j Browser, defina o parâmetro antes, por exemplo:
    :param ids => ["chave:83991234567"]
Não há Cypher livre: o agente só roda estes textos.
"""

# A citação vale pela ARESTA: é de BO (não de RIF) e o BO não é sigiloso. O nó do
# identificador pode ter ganho :Sigiloso por também estar num RIF; por isso só saem
# as quatro propriedades que a esteira da polícia grava nele, nunca uma do RIF.
_CITA = (
    'coalesce(c.fonte, "bo") <> "rif" AND NOT b:Sigiloso\n'
    "RETURN b.id AS bo, i.id AS id, i.campo AS campo, i.valor AS valor,\n"
    "       coalesce(i.generico, false) AS generico, c.trecho AS trecho, c.fonte AS fonte,\n"
    "       coalesce(c.comprovado, false) AS comprovado\n"
    "ORDER BY bo, id"
)

# Consulta 2, para qualquer identificador: que BOs citam estes ids.
CITACOES_POR_ID = "MATCH (b:BO)-[c:CITA]->(i:Identificador)\nWHERE i.id IN $ids AND " + _CITA

# O primeiro salto das consultas 1 e 13: o que estes BOs citam.
CITACOES_POR_BO = "MATCH (b:BO)-[c:CITA]->(i:Identificador)\nWHERE b.id IN $bos AND " + _CITA

# Consulta 4, por BO: a rede de cada um (BO sem rede vem com null).
REDE_DOS_BOS = (
    "MATCH (b:BO)\nWHERE b.id IN $bos AND NOT b:Sigiloso\n"
    "RETURN b.id AS bo, b.rede AS rede\nORDER BY bo"
)

# Consulta 1, por rede: os BOs da rede.
BOS_DA_REDE = (
    "MATCH (b:BO {rede: $rede})\nWHERE NOT b:Sigiloso\n"
    "RETURN b.id AS bo\nORDER BY bo"
)

# Consultas 5 e 7, por BO: as ligações certas e prováveis que tocam estes BOs.
LIGACOES = (
    "MATCH (a:BO)-[l:LIGADO]->(b:BO)\n"
    'WHERE (a.id IN $bos OR b.id IN $bos) AND coalesce(l.fonte, "bo") <> "rif"\n'
    "  AND NOT a:Sigiloso AND NOT b:Sigiloso\n"
    "RETURN a.id AS a, b.id AS b, l.tipo AS tipo, l.motivo AS motivo, l.comprovada AS comprovada\n"
    "ORDER BY a, b"
)

# Consulta 3, por BO: as travas em que estes BOs aparecem.
TRAVAS = (
    "MATCH (a:BO)-[t:TRAVA]->(b:BO)\n"
    'WHERE (a.id IN $bos OR b.id IN $bos) AND coalesce(t.fonte, "bo") <> "rif"\n'
    "  AND NOT a:Sigiloso AND NOT b:Sigiloso\n"
    "RETURN a.id AS a, b.id AS b, t.tipo AS tipo, t.motivo AS motivo\n"
    "ORDER BY a, b, tipo"
)


def rodar(driver, consulta: str, **parametros) -> list[dict]:
    with driver.session() as sessao:
        return [dict(linha) for linha in sessao.run(consulta, **parametros)]
