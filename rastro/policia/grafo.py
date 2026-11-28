"""O grafo da polícia no Neo4j: BOs, identificadores, ligações, travas e redes.

Aqui não há regra de ligação nem conta de rede: quem decide o que liga é o
`redes.py`, e as redes saem do `networkx`. O Neo4j só guarda o resultado,
para a visualização no Browser e as consultas Cypher (`consultas.cypher`).

    (:BO {id, rede, delegacia, registrado_em, texto, anexos, leitura})
    (:Identificador {id, campo, valor, generico})
    (:BO)-[:CITA {trecho, fonte, comprovado}]->(:Identificador)
    (:BO)-[:LIGADO {tipo, motivo, trechos, comprovada}]->(:BO)
    (:BO)-[:TRAVA {tipo, motivo, trechos}]->(:BO)

O conteúdo do BO (`gravar_conteudo`) serve à tela, que com NEO4J_URI consulta o banco em vez
dos arquivos: `texto`, `delegacia` e `registrado_em` como vieram, e `anexos` e `leitura` (a saída
do `ler_bo`) como texto JSON, porque o Neo4j não guarda mapa aninhado.

A ingestão é por `MERGE` e não apaga o grafo: o BO e os identificadores entram
ou se atualizam, e só as arestas dos BOs que vieram na chamada são refeitas.
A `rede` gravada nos BOs é sempre a da última chamada (os ids `G-n` são dela).

Variáveis (no `.env`): NEO4J_URI, NEO4J_USER e NEO4J_PASSWORD.
O RIF só é gravado com RASTRO_NEO4J_RIF=1 na instalação da polícia.
"""

from __future__ import annotations

import json
import os
import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from neo4j import Driver

ROTULOS_DO_P2 = ("BO", "Identificador")
_TEMPO_DE_CONEXAO = 5  # segundos; com o banco fora do ar, a tela não fica esperando


def conectar() -> Driver:
    from neo4j import GraphDatabase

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
        "UNWIND $bos AS id MATCH (b:BO {id: id})-[r:CITA|LIGADO|TRAVA]-() "
        "WHERE coalesce(r.fonte, '') <> 'rif' DELETE r",
        bos=bos,
    )
    tx.run("UNWIND $pares AS p MATCH (b:BO {id: p.bo}) SET b.rede = p.rede", pares=rede_de)
    tx.run(
        "UNWIND $citacoes AS c "
        "MATCH (b:BO {id: c.bo}) "
        "MERGE (i:Identificador {id: c.id}) SET i.campo = c.campo, i.valor = c.valor, i.generico = c.generico "
        "FOREACH (_ IN CASE WHEN c.campo = 'conta' THEN [1] ELSE [] END | SET i:Conta) "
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
        "MERGE (a)-[r:TRAVA {tipo: t.tipo}]->(b) SET r.motivo = t.motivo, r.trechos = t.trechos",
        travas=travas,
    )
    # identificador que nenhum BO cita mais (o BO foi relido sem ele)
    tx.run("MATCH (i:Identificador) WHERE NOT i:Sigiloso AND NOT (i)--() DELETE i")


def _garantir_ids(sessao, rotulos: tuple[str, ...]) -> None:
    for rotulo in rotulos:
        sessao.run(
            f"CREATE CONSTRAINT rastro_p2_{rotulo.lower()}_id IF NOT EXISTS "
            f"FOR (n:{rotulo}) REQUIRE n.id IS UNIQUE"
        ).consume()


def gravar(driver: Driver, bos: list[str], citacoes: list[dict], ligacoes: list[dict], travas: list[dict],
           redes: dict[str, list[str]]) -> None:
    """Grava no Neo4j o que o `redes.py` decidiu, numa transação só, sem apagar o grafo.

    Os BOs de `bos` entram ou se atualizam, e as arestas deles são refeitas; BO
    que não veio na chamada fica com as arestas que tinha, mas sem `rede`.
    Rodar duas vezes com a mesma entrada deixa o banco igual.
    """
    with driver.session() as sessao:
        _garantir_ids(sessao, ROTULOS_DO_P2)
        sessao.execute_write(_ingerir, bos, citacoes, ligacoes, travas, redes)


def rif_habilitado() -> bool:
    return bool(os.environ.get("NEO4J_URI", "").strip()) and os.environ.get("RASTRO_NEO4J_RIF") == "1"


def _ingerir_rif(tx, rif: dict) -> None:
    rif_id = rif["rif_id"]
    pessoas = []
    identificadores = []
    homonimos: dict[str, set[str]] = {}
    for trava in rif["travas"]:
        if trava["tipo"] == "homonimo":
            homonimos.setdefault(trava["pessoa"], set()).add(trava["bo"])
    achados = {no["id"]: no["achado"] for no in rif["nos"]}
    origens_por_destino: dict[str, set[str]] = {}
    for fluxo in rif["fluxos"]:
        origens_por_destino.setdefault(fluxo["para"], set()).add(fluxo["de"])
    fluxos = [
        {**f, "achado": achados.get(f["para"]),
         "valor": f.get("valor") if len(origens_por_destino[f["para"]]) == 1 else None}
        for f in rif["fluxos"]
    ]
    for no in rif["nos"]:
        prefixo, _, valor = no["id"].partition(":")
        if no["tipo"] == "pessoa":
            nome, _, cpf = valor.rpartition("|")
            if prefixo != "pessoa" or not nome or not re.fullmatch(r"[0-9]{6}|\?", cpf):
                raise ValueError("Identificador de pessoa do RIF fora do contrato")
            bos_travados = homonimos.get(no["id"], set())
            bos_validos = [bo for bo in no["bos"] if bo not in bos_travados]
            pessoas.append({**no, "nome": nome, "cpf_meio": None if cpf == "?" else cpf,
                            "bos": bos_validos, "achado": None if bos_travados and not bos_validos else no["achado"]})
        else:
            conta = no["tipo"] == "conta"
            identificadores.append({**no, "campo": "conta" if conta else "chave_pix", "valor": valor,
                                    "banco": valor.split("-", 1)[0] if conta else None})

    tx.run(
        "MERGE (r:RIF {id: $id}) "
        "SET r:Sigiloso, r.fonte = 'rif', r.rifs = [$id], r.pedido_id = $pedido, r.aviso = $aviso",
        id=rif_id, pedido=rif["pedido_id"], aviso=rif["aviso"],
    )
    tx.run(
        "MATCH ()-[a:SOBRE|ENVOLVE|TITULAR|CONTA_DO_RIF|CONTRAPARTE|ENVIOU_PARA|TRAVA]->() "
        "WHERE a.fonte = 'rif' AND a.rif = $id DELETE a",
        id=rif_id,
    )
    tx.run(
        "MATCH (n:Sigiloso) WHERE (n:Identificador OR n:Pessoa) AND $id IN n.rifs AND NOT n.id IN $nos "
        "SET n.rifs = [id IN n.rifs WHERE id <> $id] "
        "WITH n WHERE n.rifs = [] "
        "FOREACH (_ IN CASE WHEN n:Identificador AND n.fonte = 'rif' AND EXISTS { MATCH (:BO)-[:CITA]->(n) } "
        "AND NOT EXISTS { MATCH (n)-[a]-() WHERE a.fonte = 'rif' } THEN [1] ELSE [] END | "
        "REMOVE n:Sigiloso, n.fonte, n.rifs, n.banco) "
        "WITH n WHERE NOT (n)--() DELETE n",
        id=rif_id, nos=list(achados),
    )
    tx.run(
        "MATCH (r:RIF {id: $id}) UNWIND $bos AS bo "
        "MATCH (b:BO {id: bo}) "
        "MERGE (r)-[:SOBRE {fonte: 'rif', rif: $id}]->(b)",
        id=rif_id, bos=rif["bos"],
    )
    tx.run(
        "MATCH (r:RIF {id: $id}) UNWIND $pessoas AS p "
        "MERGE (n:Pessoa {id: p.id}) "
        "SET n:Sigiloso, n.nome = p.nome, n.cpf_meio = p.cpf_meio, n.sem_cpf = p.cpf_meio IS NULL, "
        "n.fonte = 'rif' "
        "FOREACH (_ IN CASE WHEN NOT $id IN coalesce(n.rifs, []) THEN [1] ELSE [] END | "
        "SET n.rifs = coalesce(n.rifs, []) + $id) "
        "MERGE (r)-[a:ENVOLVE {fonte: 'rif', rif: $id}]->(n) "
        "SET a.papel = p.papel, a.achado = p.achado, a.origem = p.origem, a.bos = p.bos",
        id=rif_id, pessoas=pessoas,
    )
    tx.run(
        "MATCH (r:RIF {id: $id}) UNWIND $identificadores AS i "
        "MERGE (n:Identificador {id: i.id}) "
        "ON CREATE SET n.campo = i.campo, n.valor = i.valor "
        "SET n:Sigiloso, n.fonte = 'rif' "
        "FOREACH (_ IN CASE WHEN NOT $id IN coalesce(n.rifs, []) THEN [1] ELSE [] END | "
        "SET n.rifs = coalesce(n.rifs, []) + $id) "
        "FOREACH (_ IN CASE WHEN i.tipo = 'conta' THEN [1] ELSE [] END | SET n:Conta, n.banco = i.banco) "
        "FOREACH (_ IN CASE WHEN i.papel = 'contraparte' THEN [1] ELSE [] END | "
        "MERGE (r)-[a:CONTRAPARTE {fonte: 'rif', rif: $id}]->(n) "
        "SET a.achado = i.achado, a.origem = i.origem, a.bos = i.bos) "
        "FOREACH (_ IN CASE WHEN i.papel = 'titular' THEN [1] ELSE [] END | "
        "MERGE (r)-[a:CONTA_DO_RIF {fonte: 'rif', rif: $id}]->(n) "
        "SET a.achado = i.achado, a.origem = i.origem, a.bos = i.bos)",
        id=rif_id, identificadores=identificadores,
    )
    tx.run(
        "UNWIND $titulares AS t "
        "MATCH (p:Pessoa {id: t.pessoa}), (c:Conta:Identificador {id: t.conta}) "
        "MERGE (p)-[a:TITULAR {fonte: 'rif', rif: $id}]->(c) SET a.achado = t.achado",
        id=rif_id, titulares=[{**t, "achado": achados.get(t["conta"])} for t in rif["titulares"]],
    )
    tx.run(
        "UNWIND $fluxos AS f "
        "MATCH (o:Conta:Identificador {id: f.de}), (d:Conta:Identificador {id: f.para}) "
        "MERGE (o)-[a:ENVIOU_PARA {fonte: 'rif', rif: $id}]->(d) "
        "SET a.hipotese = f.hipotese, a.valor = f.valor, a.achado = f.achado",
        id=rif_id, fluxos=fluxos,
    )
    tx.run(
        "MATCH (r:RIF {id: $id}) UNWIND $travas AS t "
        "MATCH (b:BO {id: t.bo}) "
        "MERGE (r)-[a:TRAVA {tipo: t.tipo, pessoa: t.pessoa, fonte: 'rif', rif: $id}]->(b) "
        "SET a.motivo = t.motivo",
        id=rif_id, travas=rif["travas"],
    )


def gravar_rifs(driver: Driver, rifs: list[dict]) -> None:
    """Espelha `saidas/rifs.json` no Neo4j da polícia, sem recalcular as ligações."""
    if not rif_habilitado() or not rifs:
        return
    with driver.session() as sessao:
        _garantir_ids(sessao, (*ROTULOS_DO_P2, "RIF", "Pessoa"))
        for rif in rifs:
            sessao.execute_write(_ingerir_rif, rif)


def ler_redes(driver: Driver) -> dict[str, list[str]]:
    """`{"G-1": ["BO-0001", ...]}`, lido do que está gravado nos BOs."""
    with driver.session() as sessao:
        linhas = sessao.run(
            "MATCH (b:BO) WHERE b.rede IS NOT NULL "
            "WITH b.rede AS rede, b.id AS id ORDER BY id "
            "RETURN rede, collect(id) AS bos"
        )
        return {linha["rede"]: linha["bos"] for linha in linhas}


def gravar_conteudo(driver: Driver, bos: list[dict], itens: list[dict]) -> None:
    """Guarda em cada (:BO) o registro (relato e anexos) e a leitura do `ler_bo`, sem tocar nas arestas.

    `bos` são as linhas de `dados/bos.jsonl` e `itens` as de `policia_extracao.json`; cada lista
    só atualiza os BOs que traz.
    """
    registros = [{"id": bo["id"], "delegacia": bo.get("delegacia"), "registrado_em": bo.get("registrado_em"),
                  "texto": bo.get("texto", ""), "anexos": json.dumps(bo.get("anexos", []), ensure_ascii=False)}
                 for bo in bos]
    leituras = [{"id": item["id"], "leitura": json.dumps(item, ensure_ascii=False)} for item in itens]
    with driver.session() as sessao:
        _garantir_ids(sessao, ROTULOS_DO_P2)
        sessao.run(
            "UNWIND $registros AS r MERGE (b:BO {id: r.id}) "
            "SET b.delegacia = r.delegacia, b.registrado_em = r.registrado_em, b.texto = r.texto, b.anexos = r.anexos",
            registros=registros,
        ).consume()
        sessao.run("UNWIND $leituras AS l MERGE (b:BO {id: l.id}) SET b.leitura = l.leitura",
                   leituras=leituras).consume()


def ler_bos(driver: Driver) -> list[dict]:
    """Os BOs com relato gravado, no formato de `dados/bos.jsonl`."""
    with driver.session() as sessao:
        linhas = sessao.run(
            "MATCH (b:BO) WHERE b.texto IS NOT NULL "
            "RETURN b.id AS id, b.delegacia AS delegacia, b.registrado_em AS registrado_em, b.texto AS texto, "
            "b.anexos AS anexos ORDER BY id"
        )
        return [{**linha.data(), "anexos": json.loads(linha["anexos"] or "[]")} for linha in linhas]


def ler_leituras(driver: Driver) -> list[dict]:
    """A leitura gravada de cada BO, no formato dos itens de `policia_extracao.json`."""
    with driver.session() as sessao:
        linhas = sessao.run("MATCH (b:BO) WHERE b.leitura IS NOT NULL RETURN b.leitura AS leitura ORDER BY b.id")
        return [json.loads(linha["leitura"]) for linha in linhas]


def ler_montagem(driver: Driver, bos: list[str]) -> dict:
    """`{"grupos": [...], "travas": [...]}` como o `montar_redes` devolve, lido do banco.

    Só entram os BOs de `bos`: o banco guarda as arestas de BOs de outras chamadas, que não são desta montagem.
    """
    from rastro.policia.redes import tratar_trava_na_mesma_rede

    with driver.session() as sessao:
        rede_de = {linha["id"]: linha["rede"] for linha in sessao.run(
            "MATCH (b:BO) WHERE b.id IN $bos AND b.rede IS NOT NULL RETURN b.id AS id, b.rede AS rede", bos=bos)}
        contas: dict[str, set[str]] = {}
        for linha in sessao.run(
                "MATCH (b:BO)-[c:CITA]->(i:Identificador {campo: 'conta'}) "
                "WHERE b.id IN $bos AND b.rede IS NOT NULL AND coalesce(c.fonte, '') <> 'rif' "
                "RETURN b.rede AS rede, i.valor AS conta", bos=bos):
            contas.setdefault(linha["rede"], set()).add(linha["conta"])
        ligacoes = [linha.data() for linha in sessao.run(
            "MATCH (a:BO)-[l:LIGADO]->(b:BO) WHERE a.id IN $bos AND b.id IN $bos AND a.rede = b.rede "
            "RETURN a.id AS a, b.id AS b, l.tipo AS tipo, l.motivo AS motivo, l.trechos AS trechos, "
            "l.comprovada AS comprovada ORDER BY a, b", bos=bos)]
        travas = [linha.data() for linha in sessao.run(
            "MATCH (a:BO)-[t:TRAVA]->(b:BO) WHERE a.id IN $bos AND b.id IN $bos AND coalesce(t.fonte, '') <> 'rif' "
            "RETURN a.id AS a, b.id AS b, t.tipo AS tipo, t.motivo AS motivo, coalesce(t.trechos, []) AS trechos "
            "ORDER BY a, b, tipo", bos=bos)]
    redes: dict[str, list[str]] = {}
    for bo, rede in rede_de.items():
        redes.setdefault(rede, []).append(bo)
    grupos = [{"grupo_id": rede, "itens": sorted(itens), "contas": sorted(contas.get(rede, ())),
               "ligacoes": [lig for lig in ligacoes if rede_de[lig["a"]] == rede]}
              for rede, itens in sorted(redes.items(), key=lambda par: int(par[0].split("-")[1]))]
    return {"grupos": grupos, "travas": tratar_trava_na_mesma_rede(travas, rede_de)}
