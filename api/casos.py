"""Casos investigativos (etapa 6 de docs/ARQUITETURA.md): estados, triagem, linha do tempo, notas e avisos.

    (:Caso {id, titulo, estado, responsavel, origem_tipo, origem_id, bos_conhecidos, criado_em, atualizado_em})
    (:Evento {id, tipo, autor, em, texto, detalhe})
    (:Caso)-[:INVESTIGA]->(:Rede | :BO | :Identificador)
    (:Caso)-[:TEM]->(:Evento)

Só o investigador muda o estado do caso. Cada mudança de estado, nota ou aviso de BO novo
entra na linha do tempo como um nó `:Evento`.
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from api import esquema
from rastro.comum import normalizar

if TYPE_CHECKING:
    from neo4j import Driver

FLUXO = (
    "triagem",
    "rede_confirmada",
    "rif_pedido",
    "rif_recebido",
    "pedido_ao_juiz",
    "ordem_deferida",
    "extrato_recebido",
    "relatorio_final",
)
ARQUIVADO = "arquivado"
ESTADOS = (*FLUXO, ARQUIVADO)

_CAMPOS_CASO = (
    "id", "titulo", "estado", "responsavel", "origem_tipo", "origem_id",
    "criado_em", "atualizado_em",
)
_RETORNO_CASO = ", ".join(f"c.{campo} AS {campo}" for campo in _CAMPOS_CASO)


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def proximos_estados(atual: str) -> tuple[str, ...]:
    if atual == ARQUIVADO:
        return ()
    if atual not in FLUXO:
        return ()
    indice = FLUXO.index(atual)
    if indice + 1 < len(FLUXO):
        return (FLUXO[indice + 1], ARQUIVADO)
    return (ARQUIVADO,)


def validar_transicao(atual: str, novo: str) -> None:
    if novo not in ESTADOS:
        raise ValueError(f"estado inválido: {novo} (use {', '.join(ESTADOS)})")
    if novo == atual:
        raise ValueError(f"caso já está no estado '{atual}'")
    permitidos = proximos_estados(atual)
    if not permitidos:
        raise ValueError(f"caso em '{atual}' não pode mudar de estado")
    if novo not in permitidos:
        raise ValueError(
            f"transição inválida de '{atual}' para '{novo}' (permitidos: {', '.join(permitidos)})"
        )


def _parse_valor(valor: object) -> float:
    if isinstance(valor, (int, float)):
        return float(valor)
    if not isinstance(valor, str):
        return 0.0
    limpo = re.sub(r"[^\d.,]", "", valor.strip())
    if not limpo:
        return 0.0
    if "," in limpo and "." in limpo:
        if limpo.rfind(",") > limpo.rfind("."):
            limpo = limpo.replace(".", "").replace(",", ".")
        else:
            limpo = limpo.replace(",", "")
    elif "," in limpo:
        limpo = limpo.replace(",", ".")
    try:
        return float(limpo)
    except ValueError:
        return 0.0


def _valor_da_leitura(leitura_json: str | None) -> float:
    if not leitura_json:
        return 0.0
    try:
        leitura = json.loads(leitura_json)
    except json.JSONDecodeError:
        return 0.0
    total = 0.0
    for dado in leitura.get("dados", []):
        if dado.get("campo") == "valor" and dado.get("padronizado") is not None:
            total += _parse_valor(dado["padronizado"])
    return total


def _criar_evento(tx, caso_id: str, tipo: str, autor: str, texto: str,
                  detalhe: dict | None = None, em: str | None = None) -> dict:
    agora = em or _agora()
    registro = tx.run(
        "MATCH (c:Caso {id: $caso_id}) "
        "CREATE (ev:Evento {id: $id, tipo: $tipo, autor: $autor, em: $em, texto: $texto, detalhe: $detalhe}) "
        "CREATE (c)-[:TEM]->(ev) "
        "RETURN ev.id AS id, ev.tipo AS tipo, ev.autor AS autor, ev.em AS em, ev.texto AS texto, ev.detalhe AS detalhe",
        caso_id=caso_id,
        id=uuid.uuid4().hex,
        tipo=tipo,
        autor=autor,
        em=agora,
        texto=texto,
        detalhe=json.dumps(detalhe, ensure_ascii=False) if detalhe is not None else None,
    ).single()
    return _serializar_evento(dict(registro))


def _serializar_evento(registro: dict) -> dict:
    saida = dict(registro)
    saida["detalhe"] = json.loads(saida["detalhe"]) if saida.get("detalhe") else None
    return saida


def listar_triagem(driver: Driver) -> list[dict]:
    """Redes sem caso aberto, ordenadas por nº de vítimas (BOs), valor e data do último BO."""
    linhas = driver.execute_query(
        "MATCH (r:Rede) "
        "WHERE NOT EXISTS { MATCH (c:Caso)-[:INVESTIGA]->(r) WHERE c.estado <> $arquivado } "
        "OPTIONAL MATCH (b:BO)-[:EM]->(r) WHERE NOT b:Sigiloso "
        "RETURN r.id AS id, r.versao AS versao, "
        "collect({id: b.id, registrado_em: b.registrado_em, leitura: b.leitura}) AS bos",
        arquivado=ARQUIVADO,
    ).records

    redes = []
    for linha in linhas:
        bos = [b for b in linha["bos"] if b.get("id") is not None]
        datas = [b["registrado_em"] for b in bos if b.get("registrado_em")]
        valor_total = round(sum(_valor_da_leitura(b.get("leitura")) for b in bos), 2)
        redes.append({
            "id": linha["id"],
            "versao": linha["versao"],
            "bos": len(bos),
            "valor_total": valor_total,
            "primeiro": min(datas) if datas else None,
            "ultimo": max(datas) if datas else None,
        })

    # ordenação: mais BOs primeiro, maior valor, data do último BO mais recente, id crescente
    redes.sort(key=lambda r: r["id"])
    redes.sort(key=lambda r: r["ultimo"] or "", reverse=True)
    redes.sort(key=lambda r: (r["bos"], r["valor_total"]), reverse=True)
    return redes


def criar_caso(
    driver: Driver,
    rede_id: str | None = None,
    bo_id: str | None = None,
    chave_pix: str | None = None,
    titulo: str | None = None,
    responsavel: str | None = None,
    autor: str = "investigador",
    criador_usuario_id: str | None = None,
) -> dict:
    origens = [x for x in (rede_id, bo_id, chave_pix) if x and x.strip()]
    if len(origens) != 1:
        raise ValueError("informe exatamente uma origem: rede_id, bo_id ou chave_pix")

    esquema.aplicar(driver)
    caso_id = f"CASO-{uuid.uuid4().hex[:8].upper()}"
    agora = _agora()

    chave_ident: str | None = None
    if chave_pix is not None and chave_pix.strip():
        norm = normalizar.chave_pix(chave_pix.strip())
        if not norm:
            raise ValueError(f"chave Pix inválida: {chave_pix}")
        chave_ident = normalizar.identificador("chave_pix", norm)

    def _executar(tx) -> str:
        alvo_rede: str | None = None
        origem_tipo: str
        origem_id: str
        bos_iniciais: list[str]

        if rede_id and rede_id.strip():
            alvo_rede = rede_id.strip()
            reg = tx.run(
                "MATCH (r:Rede {id: $id}) "
                "REMOVE r._trava "
                "WITH r "
                "OPTIONAL MATCH (b:BO)-[:EM]->(r) WHERE NOT b:Sigiloso "
                "RETURN r.id AS id, collect(b.id) AS bos",
                id=alvo_rede,
            ).single()
            if reg is None:
                raise LookupError(f"rede '{alvo_rede}' não encontrada")
            aberto = tx.run(
                "MATCH (c:Caso)-[:INVESTIGA]->(r:Rede {id: $id}) WHERE c.estado <> $arquivado "
                "RETURN c.id AS id LIMIT 1",
                id=alvo_rede, arquivado=ARQUIVADO,
            ).single()
            if aberto is not None:
                raise FileExistsError(f"a rede '{alvo_rede}' já tem o caso aberto {aberto['id']}")
            origem_tipo, origem_id = "rede", alvo_rede
            bos_iniciais = sorted(b for b in reg["bos"] if b is not None)

        elif bo_id and bo_id.strip():
            alvo_bo = bo_id.strip()
            reg = tx.run(
                "MATCH (b:BO {id: $id}) WHERE b.texto IS NOT NULL AND NOT b:Sigiloso "
                "OPTIONAL MATCH (b)-[:EM]->(r:Rede) "
                "RETURN b.id AS id, r.id AS rede",
                id=alvo_bo,
            ).single()
            if reg is None:
                raise LookupError(f"BO '{alvo_bo}' não encontrado")
            origem_tipo, origem_id = "bo", alvo_bo
            if reg["rede"] is not None:
                alvo_rede = reg["rede"]
                aberto = tx.run(
                    "MATCH (r:Rede {id: $id}) REMOVE r._trava "
                    "WITH r "
                    "OPTIONAL MATCH (c:Caso)-[:INVESTIGA]->(r) WHERE c.estado <> $arquivado "
                    "RETURN c.id AS id LIMIT 1",
                    id=alvo_rede, arquivado=ARQUIVADO,
                ).single()
                if aberto is not None and aberto["id"] is not None:
                    raise FileExistsError(f"a rede '{alvo_rede}' (do {alvo_bo}) já tem o caso aberto {aberto['id']}")
                bos_reg = tx.run(
                    "MATCH (b:BO)-[:EM]->(r:Rede {id: $id}) WHERE NOT b:Sigiloso RETURN collect(b.id) AS bos",
                    id=alvo_rede,
                ).single()
                bos_iniciais = sorted(b for b in bos_reg["bos"] if b is not None)
            else:
                bos_iniciais = [alvo_bo]

        else:
            reg = tx.run(
                "MATCH (i:Identificador {id: $id}) WHERE NOT i:Sigiloso "
                "OPTIONAL MATCH (b:BO)-[:CITA]->(i) WHERE NOT b:Sigiloso "
                "RETURN i.id AS id, collect(DISTINCT b.id) AS bos",
                id=chave_ident,
            ).single()
            if reg is None:
                raise LookupError(f"chave Pix '{chave_pix}' não encontrada no grafo")
            origem_tipo, origem_id = "chave_pix", chave_ident
            bos_iniciais = sorted(b for b in reg["bos"] if b is not None)

        titulo_final = (titulo or "").strip() or f"Investigação {origem_id}"
        resp_final = (responsavel or "").strip() or None

        tx.run(
            "CREATE (c:Caso {id: $id, titulo: $titulo, estado: $estado, responsavel: $responsavel, "
            "origem_tipo: $origem_tipo, origem_id: $origem_id, bos_conhecidos: $bos_conhecidos, "
            "criado_em: $agora, atualizado_em: $agora})",
            id=caso_id,
            titulo=titulo_final,
            estado=FLUXO[0],
            responsavel=resp_final,
            origem_tipo=origem_tipo,
            origem_id=origem_id,
            bos_conhecidos=bos_iniciais,
            agora=agora,
        )

        if alvo_rede is not None:
            tx.run(
                "MATCH (c:Caso {id: $caso_id}), (r:Rede {id: $rede_id}) MERGE (c)-[:INVESTIGA]->(r)",
                caso_id=caso_id, rede_id=alvo_rede,
            )
        elif origem_tipo == "bo":
            tx.run(
                "MATCH (c:Caso {id: $caso_id}), (b:BO {id: $bo_id}) MERGE (c)-[:INVESTIGA]->(b)",
                caso_id=caso_id, bo_id=origem_id,
            )
        else:
            tx.run(
                "MATCH (c:Caso {id: $caso_id}), (i:Identificador {id: $ident_id}) MERGE (c)-[:INVESTIGA]->(i)",
                caso_id=caso_id, ident_id=origem_id,
            )

        if criador_usuario_id is not None:
            reg_u = tx.run(
                "MATCH (u:Usuario {id: $uid}), (c:Caso {id: $cid}) "
                "MERGE (u)-[a:ACESSA]->(c) "
                "SET a.papel = 'responsavel', a.concedido_por = $autor, a.em = $agora "
                "RETURN u.id AS id",
                uid=criador_usuario_id, cid=caso_id, autor=autor, agora=agora,
            ).single()
            if reg_u is None:
                raise LookupError(f"usuário '{criador_usuario_id}' não encontrado para vincular ao caso")

        _criar_evento(
            tx,
            caso_id=caso_id,
            tipo="criado",
            autor=autor,
            texto=f"Caso aberto a partir de {origem_tipo} {origem_id}",
            detalhe={"origem_tipo": origem_tipo, "origem_id": origem_id, "rede_id": alvo_rede},
            em=agora,
        )
        return caso_id

    with driver.session() as sessao:
        criado_id = sessao.execute_write(_executar)
    return abrir_caso(driver, criado_id)


def listar_casos(
    driver: Driver,
    estado: str | None = None,
    responsavel: str | None = None,
    limite: int = 50,
    usuario_id: str | None = None,
) -> list[dict]:
    if estado is not None and estado not in ESTADOS:
        raise ValueError(f"estado inválido: {estado} (use {', '.join(ESTADOS)})")
    match_inicial = (
        "MATCH (u:Usuario {id: $usuario_id})-[:ACESSA]->(c:Caso) "
        if usuario_id is not None
        else "MATCH (c:Caso) "
    )
    linhas = driver.execute_query(
        match_inicial
        + "WHERE ($estado IS NULL OR c.estado = $estado) "
        "AND ($responsavel IS NULL OR c.responsavel = $responsavel) "
        "OPTIONAL MATCH (c)-[:INVESTIGA]->(r:Rede) "
        "OPTIONAL MATCH (c)-[:TEM]->(av:Evento {tipo: 'aviso_bo_novo'}) "
        "WITH c, r, count(DISTINCT av) AS avisos "
        "RETURN " + _RETORNO_CASO + ", r.id AS rede_id, coalesce(r.bos, size(coalesce(c.bos_conhecidos, []))) AS bos, "
        "avisos "
        "ORDER BY c.atualizado_em DESC, c.id DESC LIMIT $limite",
        estado=estado,
        responsavel=responsavel,
        limite=limite,
        usuario_id=usuario_id,
    ).records
    return [dict(linha) for linha in linhas]


def abrir_caso(driver: Driver, caso_id: str) -> dict | None:
    linhas = driver.execute_query(
        "MATCH (c:Caso {id: $id}) "
        "OPTIONAL MATCH (c)-[:INVESTIGA]->(r:Rede) "
        "RETURN " + _RETORNO_CASO + ", r.id AS rede_id",
        id=caso_id,
    ).records
    if not linhas:
        return None
    caso = dict(linhas[0])

    if caso["rede_id"] is not None:
        bos = [
            dict(b) for b in driver.execute_query(
                "MATCH (b:BO)-[:EM]->(r:Rede {id: $rede_id}) WHERE NOT b:Sigiloso "
                "RETURN b.id AS id, b.delegacia AS delegacia, b.registrado_em AS registrado_em "
                "ORDER BY b.id",
                rede_id=caso["rede_id"],
            ).records
        ]
    elif caso["origem_tipo"] == "bo":
        bos = [
            dict(b) for b in driver.execute_query(
                "MATCH (c:Caso {id: $id})-[:INVESTIGA]->(b:BO) WHERE NOT b:Sigiloso "
                "RETURN b.id AS id, b.delegacia AS delegacia, b.registrado_em AS registrado_em "
                "ORDER BY b.id",
                id=caso_id,
            ).records
        ]
    else:
        bos = [
            dict(b) for b in driver.execute_query(
                "MATCH (c:Caso {id: $id})-[:INVESTIGA]->(i:Identificador)<-[:CITA]-(b:BO) WHERE NOT b:Sigiloso "
                "RETURN DISTINCT b.id AS id, b.delegacia AS delegacia, b.registrado_em AS registrado_em "
                "ORDER BY b.id",
                id=caso_id,
            ).records
        ]

    eventos = [
        _serializar_evento(dict(ev)) for ev in driver.execute_query(
            "MATCH (c:Caso {id: $id})-[:TEM]->(ev:Evento) "
            "RETURN ev.id AS id, ev.tipo AS tipo, ev.autor AS autor, ev.em AS em, "
            "ev.texto AS texto, ev.detalhe AS detalhe "
            "ORDER BY ev.em ASC, ev.id ASC",
            id=caso_id,
        ).records
    ]

    return {
        **caso,
        "proximos_estados": list(proximos_estados(caso["estado"])),
        "bos": bos,
        "eventos": eventos,
        "avisos": [ev for ev in eventos if ev["tipo"] == "aviso_bo_novo"],
    }


def atualizar_caso(
    driver: Driver,
    caso_id: str,
    titulo: str | None = None,
    responsavel: str | None = None,
    autor: str = "investigador",
) -> dict:
    if titulo is None and responsavel is None:
        raise ValueError("informe titulo ou responsavel para atualizar")
    agora = _agora()

    def _executar(tx) -> None:
        reg = tx.run(
            "MATCH (c:Caso {id: $id}) REMOVE c._trava RETURN c.titulo AS titulo, c.responsavel AS responsavel",
            id=caso_id,
        ).single()
        if reg is None:
            raise LookupError(f"caso '{caso_id}' não encontrado")
        mudancas = {}
        novo_titulo = reg["titulo"]
        novo_resp = reg["responsavel"]
        if titulo is not None:
            limpo = titulo.strip()
            if not limpo:
                raise ValueError("titulo não pode ficar vazio")
            if limpo != novo_titulo:
                mudancas["titulo"] = {"de": novo_titulo, "para": limpo}
                novo_titulo = limpo
        if responsavel is not None:
            limpo_r = responsavel.strip() or None
            if limpo_r != novo_resp:
                mudancas["responsavel"] = {"de": novo_resp, "para": limpo_r}
                novo_resp = limpo_r
        if mudancas:
            tx.run(
                "MATCH (c:Caso {id: $id}) SET c.titulo = $titulo, c.responsavel = $responsavel, c.atualizado_em = $agora",
                id=caso_id, titulo=novo_titulo, responsavel=novo_resp, agora=agora,
            )
            _criar_evento(
                tx,
                caso_id=caso_id,
                tipo="atualizado",
                autor=autor,
                texto="Dados do caso atualizados",
                detalhe=mudancas,
                em=agora,
            )

    with driver.session() as sessao:
        sessao.execute_write(_executar)
    return abrir_caso(driver, caso_id)


def mudar_estado(
    driver: Driver,
    caso_id: str,
    novo_estado: str,
    motivo: str = "",
    autor: str = "investigador",
) -> dict:
    agora = _agora()

    def _executar(tx) -> None:
        reg = tx.run(
            "MATCH (c:Caso {id: $id}) REMOVE c._trava RETURN c.estado AS estado",
            id=caso_id,
        ).single()
        if reg is None:
            raise LookupError(f"caso '{caso_id}' não encontrado")
        atual = reg["estado"]
        validar_transicao(atual, novo_estado)
        tx.run(
            "MATCH (c:Caso {id: $id}) SET c.estado = $novo, c.atualizado_em = $agora",
            id=caso_id, novo=novo_estado, agora=agora,
        )
        texto = f"Estado alterado de {atual} para {novo_estado}"
        if motivo.strip():
            texto += f": {motivo.strip()}"
        _criar_evento(
            tx,
            caso_id=caso_id,
            tipo="estado",
            autor=autor,
            texto=texto,
            detalhe={"de": atual, "para": novo_estado, "motivo": motivo.strip()},
            em=agora,
        )

    with driver.session() as sessao:
        sessao.execute_write(_executar)
    return abrir_caso(driver, caso_id)


def adicionar_nota(driver: Driver, caso_id: str, texto: str, autor: str = "investigador") -> dict:
    limpo = texto.strip()
    if not limpo:
        raise ValueError("texto da nota não pode ficar vazio")
    agora = _agora()

    def _executar(tx) -> dict:
        reg = tx.run("MATCH (c:Caso {id: $id}) RETURN c.id AS id", id=caso_id).single()
        if reg is None:
            raise LookupError(f"caso '{caso_id}' não encontrado")
        tx.run("MATCH (c:Caso {id: $id}) SET c.atualizado_em = $agora", id=caso_id, agora=agora)
        return _criar_evento(tx, caso_id=caso_id, tipo="nota", autor=autor, texto=limpo, em=agora)

    with driver.session() as sessao:
        return sessao.execute_write(_executar)


def avisar_bos_novos(driver: Driver) -> int:
    """Registra um `:Evento` de aviso em cada caso aberto cuja rede recebeu BOs novos.

    Também promove casos abertos em um `:BO` avulso para a `:Rede` dele assim que esse BO
    passa a integrar uma rede sem outro caso aberto.
    """
    agora = _agora()

    def _executar(tx) -> int:
        # promove caso aberto em BO avulso para a rede dele, se ainda não houver outro caso nela
        tx.run(
            "MATCH (c:Caso)-[:INVESTIGA]->(b:BO)-[:EM]->(r:Rede) "
            "WHERE c.estado <> $arquivado "
            "AND NOT (c)-[:INVESTIGA]->(:Rede) "
            "AND NOT EXISTS { MATCH (outro:Caso)-[:INVESTIGA]->(r) WHERE outro.estado <> $arquivado } "
            "MERGE (c)-[:INVESTIGA]->(r)",
            arquivado=ARQUIVADO,
        )

        linhas = list(tx.run(
            "MATCH (c:Caso)-[:INVESTIGA]->(r:Rede)<-[:EM]-(b:BO) "
            "WHERE c.estado <> $arquivado AND NOT b:Sigiloso "
            "RETURN c.id AS caso_id, r.id AS rede_id, "
            "coalesce(c.bos_conhecidos, []) AS conhecidos, collect(DISTINCT b.id) AS atuais",
            arquivado=ARQUIVADO,
        ))

        avisos = 0
        for linha in linhas:
            conhecidos = set(linha["conhecidos"])
            novos = sorted(set(linha["atuais"]) - conhecidos)
            if not novos:
                continue
            todos = sorted(conhecidos | set(novos))
            tx.run(
                "MATCH (c:Caso {id: $id}) SET c.bos_conhecidos = $todos, c.atualizado_em = $agora",
                id=linha["caso_id"], todos=todos, agora=agora,
            )
            texto = (
                f"{len(novos)} BO novo entrou na rede {linha['rede_id']}: {', '.join(novos)}"
                if len(novos) == 1
                else f"{len(novos)} BOs novos entraram na rede {linha['rede_id']}: {', '.join(novos)}"
            )
            _criar_evento(
                tx,
                caso_id=linha["caso_id"],
                tipo="aviso_bo_novo",
                autor="sistema",
                texto=texto,
                detalhe={"rede_id": linha["rede_id"], "bos": novos},
                em=agora,
            )
            avisos += 1
        return avisos

    with driver.session() as sessao:
        return sessao.execute_write(_executar)
