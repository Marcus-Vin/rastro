"""Etapa 7: RIF (COAF simulado), pedido judicial (juiz simulado) e extrato no grafo (banco simulado).

Regras de isolamento (docs/ARQUITETURA.md):
- Este módulo nunca lê o arquivo de extratos brutos do banco nem a chave privada do juiz.
- Antes de gravar qualquer lançamento `[:PAGOU]`, valida a assinatura Ed25519 da decisão
  judicial contra a chave pública confiável do juiz e descarta contas/datas fora do deferido.
- Todo passo grava `:Evento` na linha do tempo do caso e `:Registro` na auditoria do Neo4j.
"""

import json
import uuid
from collections.abc import Callable
from datetime import datetime, timezone

from neo4j import Driver

from api import auditoria, casos
from rastro.comum import normalizar
from rastro.policia.grafo import _ingerir_rif
from rastro.policia.rif import LIMITE_ALVOS, ligar_rif, montar_pedido
from simulado import banco as banco_simulado
from simulado import coaf as coaf_simulado
from simulado import juiz as juiz_simulado


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _dentro_do_periodo(em: str | None, inicio: str | None, fim: str | None) -> bool:
    return juiz_simulado.dentro_do_periodo(em, inicio, fim)


def _carregar_contexto_caso(tx, caso_id: str) -> dict:
    """Trava o `:Caso` e carrega seus BOs, leituras, identificadores da rede e contas permitidas."""
    caso = tx.run(
        "MATCH (c:Caso {id: $id}) "
        "SET c._trava = coalesce(c._trava, 0) + 1 "
        "WITH c "
        "OPTIONAL MATCH (c)-[:INVESTIGA]->(r:Rede) "
        "RETURN c.id AS id, c.estado AS estado, c.titulo AS titulo, r.id AS rede_id",
        id=caso_id,
    ).single()
    if caso is None:
        raise LookupError(f"caso '{caso_id}' não encontrado")
    if caso["estado"] == casos.ARQUIVADO:
        raise ValueError("caso arquivado não aceita novas diligências")

    bos_ids = _bos_do_caso(tx, caso_id, caso["rede_id"])
    bos_registrados = [
        dict(r) for r in tx.run(
            "MATCH (b:BO) WHERE b.id IN $bos AND NOT b:Sigiloso "
            "RETURN b.id AS id, b.delegacia AS delegacia, b.registrado_em AS registrado_em "
            "ORDER BY b.id",
            bos=bos_ids,
        )
    ]

    # Identificadores (conta e chave_pix) citados pelos BOs do caso.
    identificadores = [
        r["id"] for r in tx.run(
            "MATCH (b:BO)-[c:CITA]->(i:Identificador) "
            "WHERE b.id IN $bos AND NOT b:Sigiloso AND coalesce(c.fonte, 'bo') <> 'rif' "
            "AND (i.id STARTS WITH 'conta:' OR i.id STARTS WITH 'chave:') "
            "RETURN DISTINCT i.id AS id ORDER BY id",
            bos=bos_ids,
        )
    ]

    # Contas permitidas para quebra de sigilo: contas da rede/BOs do caso + contas dos RIFs do caso.
    contas_rede = {
        normalizar.conta(i.split(":", 1)[1])
        for i in identificadores
        if i.startswith("conta:")
    }
    contas_rif = {
        normalizar.conta(r["valor"])
        for r in tx.run(
            "MATCH (c:Caso {id: $id})-[:TEM]->(rif:RIF)-[:CONTA_DO_RIF|CONTRAPARTE]->(ct:Conta) "
            "RETURN DISTINCT ct.valor AS valor",
            id=caso_id,
        )
        if r["valor"]
    }
    contas_permitidas = sorted(c for c in (contas_rede | contas_rif) if c)

    return {
        "caso": dict(caso),
        "bos": bos_ids,
        "bos_registrados": bos_registrados,
        "identificadores": identificadores,
        "contas_permitidas": contas_permitidas,
    }


def _bos_do_caso(tx, caso_id: str, rede_id: str | None) -> list[str]:
    if rede_id:
        reg = tx.run(
            "MATCH (b:BO)-[:EM]->(r:Rede {id: $rede}) WHERE NOT b:Sigiloso "
            "RETURN collect(b.id) AS bos",
            rede=rede_id,
        ).single()
        return sorted(reg["bos"]) if reg else []
    reg = tx.run(
        "MATCH (c:Caso {id: $id})-[:INVESTIGA]->(b:BO) WHERE NOT b:Sigiloso "
        "RETURN collect(b.id) AS bos",
        id=caso_id,
    ).single()
    if reg and reg["bos"]:
        return sorted(reg["bos"])
    reg = tx.run(
        "MATCH (c:Caso {id: $id})-[:INVESTIGA]->(i:Identificador)<-[:CITA]-(b:BO) "
        "WHERE NOT b:Sigiloso RETURN collect(DISTINCT b.id) AS bos",
        id=caso_id,
    ).single()
    return sorted(reg["bos"]) if reg else []


def _todas_leituras(tx) -> list[dict]:
    return [
        json.loads(r["leitura"])
        for r in tx.run(
            "MATCH (b:BO) WHERE b.leitura IS NOT NULL AND NOT b:Sigiloso "
            "RETURN b.leitura AS leitura ORDER BY b.id"
        )
    ]


def _registrar_evento_caso(tx, caso_id: str, tipo: str, autor: str, texto: str, agora: str) -> None:
    tx.run(
        "MATCH (c:Caso {id: $caso_id}) "
        "CREATE (e:Evento {id: $eid, tipo: $tipo, autor: $autor, texto: $texto, em: $agora}) "
        "CREATE (c)-[:TEM]->(e) "
        "SET c.atualizado_em = $agora",
        caso_id=caso_id,
        eid=f"EVT-{uuid.uuid4().hex[:12]}",
        tipo=tipo,
        autor=autor,
        texto=texto,
        agora=agora,
    )


def _avancar_estado_se_antes(tx, caso_id: str, estado_atual: str, estado_alvo: str, autor: str, agora: str) -> str:
    if estado_atual == casos.ARQUIVADO or estado_atual not in casos.FLUXO or estado_alvo not in casos.FLUXO:
        return estado_atual
    if casos.FLUXO.index(estado_atual) >= casos.FLUXO.index(estado_alvo):
        return estado_atual
    tx.run(
        "MATCH (c:Caso {id: $id}) SET c.estado = $estado, c.atualizado_em = $agora",
        id=caso_id,
        estado=estado_alvo,
        agora=agora,
    )
    _registrar_evento_caso(
        tx, caso_id, "estado", autor, f"Estado alterado de {estado_atual} para {estado_alvo}.", agora
    )
    return estado_alvo


# ---------------- RIF (COAF simulado) ----------------

def pedir_rif_do_caso(
    driver: Driver,
    caso_id: str,
    *,
    delegacia: str,
    procedimento_tipo: str,
    procedimento_numero: str,
    motivo: str | None = None,
    alvos: list[str] | None = None,
    autor: str = "investigador",
    consultar: Callable[[dict], dict] | None = None,
) -> dict:
    """Envia pedido de RIF ao COAF simulado e grava `:PedidoRIF` e `:RIF:Sigiloso` no caso."""
    if not delegacia.strip():
        raise ValueError("informe a delegacia")
    if not procedimento_tipo.strip() or not procedimento_numero.strip():
        raise ValueError("informe o tipo e o número do procedimento")
    if not autor.strip():
        raise ValueError("autor não pode ser vazio")

    # 1. Lê o contexto do caso e monta o pedido antes de chamar o serviço externo.
    with driver.session() as sessao:
        def _ler(tx):
            ctx = _carregar_contexto_caso(tx, caso_id)
            leituras = _todas_leituras(tx)
            return ctx, leituras
        ctx, leituras = sessao.execute_write(_ler)

    bos = ctx["bos"]
    if not bos:
        raise ValueError("o caso não possui BOs para fundamentar o pedido de RIF")

    if alvos is not None:
        permitidos = set(ctx["identificadores"])
        alvos_norm = []
        for alvo in alvos:
            tipo_a, _, valor_a = alvo.partition(":")
            if tipo_a == "conta":
                norm = normalizar.identificador("conta", normalizar.conta(valor_a))
            elif tipo_a == "chave":
                norm = normalizar.identificador("chave_pix", normalizar.chave_pix(valor_a))
            else:
                norm = None
            if not norm or norm not in permitidos:
                raise ValueError(f"alvo fora dos identificadores do caso: '{alvo}'")
            if norm not in alvos_norm:
                alvos_norm.append(norm)
        alvos_finais = sorted(alvos_norm)
    else:
        alvos_finais = ctx["identificadores"]
    if not alvos_finais:
        raise ValueError("nenhum identificador (conta ou chave Pix) disponível para o pedido de RIF")
    if len(alvos_finais) > LIMITE_ALVOS:
        raise ValueError(f"o pedido de RIF deve ter no máximo {LIMITE_ALVOS} alvos")

    grupo_id = ctx["caso"]["rede_id"] or caso_id
    grupo = {"grupo_id": grupo_id, "itens": bos}
    pedido_id = f"PRIF-{uuid.uuid4().hex[:12]}"
    procedimento = {"tipo": procedimento_tipo.strip(), "numero": procedimento_numero.strip()}

    if len(bos) >= 2 and not (motivo and motivo.strip()):
        pedido = montar_pedido(
            grupo,
            {grupo_id: alvos_finais},
            leituras,
            delegacia=delegacia.strip(),
            procedimento=procedimento,
            bos_registrados=ctx["bos_registrados"],
            pedido_id=pedido_id,
        )
    else:
        motivo_final = (motivo or "").strip() or f"Caso {caso_id}: {len(bos)} BO(s) vinculados."
        pedido = {
            "id": pedido_id,
            "delegacia": delegacia.strip(),
            "procedimento": procedimento,
            "motivo": motivo_final,
            "alvos": alvos_finais,
            "medidas_anteriores": bos,
        }

    # 2. Chama o COAF simulado (serviço externo).
    retorno = (consultar or coaf_simulado.pedir_rif)(pedido)
    status_resp = retorno.get("status")
    motivo_resp = retorno.get("motivo") or ""
    if status_resp not in {"rif", "nada_encontrado", "recusado"}:
        raise ValueError("status inesperado na resposta do COAF")

    bruto = None
    resumo = None
    if status_resp == "rif":
        bruto = {**retorno["rif"], "pedido_id": pedido["id"]}
        resumo, _ = ligar_rif(bruto, grupo, leituras)

    # 3. Persiste :PedidoRIF, :RIF:Sigiloso, :ComunicacaoCOAF:Sigiloso, :Evento e :Registro.
    agora = _agora()

    def _gravar(tx):
        ctx_atual = _carregar_contexto_caso(tx, caso_id)
        estado_atual = ctx_atual["caso"]["estado"]
        rif_id = resumo["rif_id"] if resumo else None

        tx.run(
            "MATCH (c:Caso {id: $caso_id}) "
            "CREATE (p:PedidoRIF {id: $id, delegacia: $delegacia, "
            "procedimento_tipo: $ptipo, procedimento_numero: $pnum, motivo: $motivo, "
            "alvos: $alvos, medidas_anteriores: $medidas, status: $status, "
            "resposta_motivo: $rmotivo, rif_id: $rif_id, criado_em: $agora, autor: $autor}) "
            "CREATE (c)-[:TEM]->(p)",
            caso_id=caso_id,
            id=pedido["id"],
            delegacia=pedido["delegacia"],
            ptipo=procedimento["tipo"],
            pnum=procedimento["numero"],
            motivo=pedido["motivo"],
            alvos=pedido["alvos"],
            medidas=pedido["medidas_anteriores"],
            status=status_resp,
            rmotivo=motivo_resp,
            rif_id=rif_id,
            agora=agora,
            autor=autor.strip(),
        )

        if resumo is not None and bruto is not None:
            _ingerir_rif(tx, resumo)
            mov = bruto.get("movimentacao") or {}
            tx.run(
                "MATCH (c:Caso {id: $caso_id}), (p:PedidoRIF {id: $pid}), (r:RIF {id: $rid}) "
                "MERGE (p)-[:GEROU]->(r) "
                "MERGE (c)-[:TEM]->(r) "
                "SET r.produzido_em = $prod, r.narrativa = $narr, "
                "r.movimentacao_periodo = $mov_periodo, r.movimentacao_creditos = $mov_creditos, "
                "r.movimentacao_debitos = $mov_debitos, r.movimentacao_pagadores = $mov_pagadores",
                caso_id=caso_id,
                pid=pedido["id"],
                rid=resumo["rif_id"],
                prod=bruto.get("produzido_em"),
                narr=bruto.get("narrativa"),
                mov_periodo=mov.get("periodo") or [],
                mov_creditos=mov.get("creditos"),
                mov_debitos=mov.get("debitos"),
                mov_pagadores=mov.get("pagadores_distintos"),
            )
            comunicacoes = bruto.get("comunicacoes") or []
            if comunicacoes:
                tx.run(
                    "MATCH (r:RIF {id: $rid}) "
                    "UNWIND $coms AS cid "
                    "MERGE (com:ComunicacaoCOAF {id: cid}) "
                    "SET com:Sigiloso, com.fonte = 'rif' "
                    "MERGE (r)-[:CONSOLIDA {fonte: 'rif', rif: $rid}]->(com)",
                    rid=resumo["rif_id"],
                    coms=comunicacoes,
                )
            _registrar_evento_caso(
                tx,
                caso_id,
                "rif_recebido",
                autor.strip(),
                f"RIF {resumo['rif_id']} recebido do COAF ({len(comunicacoes)} comunicações).",
                agora,
            )
            estado_atual = _avancar_estado_se_antes(
                tx, caso_id, estado_atual, "rif_recebido", autor.strip(), agora
            )
        else:
            desc = (
                f"Pedido de RIF {pedido['id']}: nenhuma comunicação encontrada."
                if status_resp == "nada_encontrado"
                else f"Pedido de RIF {pedido['id']} recusado: {motivo_resp}"
            )
            _registrar_evento_caso(tx, caso_id, f"rif_{status_resp}", autor.strip(), desc, agora)
            if status_resp == "nada_encontrado":
                estado_atual = _avancar_estado_se_antes(
                    tx, caso_id, estado_atual, "rif_pedido", autor.strip(), agora
                )

        auditoria.registrar_na_transacao(
            tx, autor.strip(), f"caso_rif_{status_resp}", f"{caso_id}: {pedido['id']}"
        )
        return estado_atual

    with driver.session() as sessao:
        estado_final = sessao.execute_write(_gravar)

    return {
        "caso_id": caso_id,
        "estado_caso": estado_final,
        "pedido": {
            "id": pedido["id"],
            "delegacia": pedido["delegacia"],
            "procedimento": procedimento,
            "motivo": pedido["motivo"],
            "alvos": pedido["alvos"],
            "medidas_anteriores": pedido["medidas_anteriores"],
            "status": status_resp,
            "resposta_motivo": motivo_resp,
            "rif_id": resumo["rif_id"] if resumo else None,
            "criado_em": agora,
            "autor": autor.strip(),
        },
        "rif": {
            **resumo,
            "comunicacoes": bruto.get("comunicacoes") or [],
            "narrativa": bruto.get("narrativa"),
            "movimentacao": bruto.get("movimentacao") or {},
        } if resumo and bruto else None,
    }


def listar_rifs_do_caso(driver: Driver, caso_id: str) -> dict | None:
    """Lista os `:PedidoRIF` e `:RIF:Sigiloso` vinculados ao caso."""
    with driver.session() as sessao:
        existe = sessao.run("MATCH (c:Caso {id: $id}) RETURN c.id AS id", id=caso_id).single()
        if existe is None:
            return None
        pedidos = [
            dict(r) for r in sessao.run(
                "MATCH (c:Caso {id: $id})-[:TEM]->(p:PedidoRIF) "
                "RETURN p.id AS id, p.delegacia AS delegacia, "
                "p.procedimento_tipo AS procedimento_tipo, p.procedimento_numero AS procedimento_numero, "
                "p.motivo AS motivo, p.alvos AS alvos, p.medidas_anteriores AS medidas_anteriores, "
                "p.status AS status, p.resposta_motivo AS resposta_motivo, p.rif_id AS rif_id, "
                "p.criado_em AS criado_em, p.autor AS autor "
                "ORDER BY p.criado_em DESC",
                id=caso_id,
            )
        ]
        rifs = [
            {
                "id": r["id"],
                "pedido_id": r["pedido_id"],
                "aviso": r["aviso"],
                "produzido_em": r["produzido_em"],
                "narrativa": r["narrativa"],
                "movimentacao": {
                    "periodo": r["mov_periodo"] or [],
                    "creditos": r["mov_creditos"],
                    "debitos": r["mov_debitos"],
                    "pagadores_distintos": r["mov_pagadores"],
                },
                "comunicacoes": r["comunicacoes"],
                "pessoas": r["pessoas"],
                "contas": r["contas"],
            }
            for r in sessao.run(
                "MATCH (c:Caso {id: $id})-[:TEM]->(r:RIF) "
                "OPTIONAL MATCH (r)-[:CONSOLIDA]->(com:ComunicacaoCOAF) "
                "OPTIONAL MATCH (r)-[:ENVOLVE]->(p:Pessoa) "
                "OPTIONAL MATCH (r)-[:CONTA_DO_RIF|CONTRAPARTE]->(ct:Conta) "
                "RETURN r.id AS id, r.pedido_id AS pedido_id, r.aviso AS aviso, "
                "r.produzido_em AS produzido_em, r.narrativa AS narrativa, "
                "r.movimentacao_periodo AS mov_periodo, r.movimentacao_creditos AS mov_creditos, "
                "r.movimentacao_debitos AS mov_debitos, r.movimentacao_pagadores AS mov_pagadores, "
                "collect(DISTINCT com.id) AS comunicacoes, "
                "collect(DISTINCT p.nome) AS pessoas, "
                "collect(DISTINCT ct.valor) AS contas "
                "ORDER BY r.id",
                id=caso_id,
            )
        ]
        return {"caso_id": caso_id, "pedidos": pedidos, "rifs": rifs}


# ---------------- Pedido judicial (juiz simulado) ----------------

def pedir_quebra_sigilo(
    driver: Driver,
    caso_id: str,
    *,
    inquerito: str,
    contas: list[str],
    motivo: str,
    periodo_inicio: str | None = None,
    periodo_fim: str | None = None,
    autor: str = "investigador",
    contas_deferidas: list[str] | None = None,
    periodo_deferido_inicio: str | None = None,
    periodo_deferido_fim: str | None = None,
    deferido: bool = True,
    justificativa_juiz: str = "",
    decidir_fn: Callable[..., dict] | None = None,
) -> dict:
    """Envia pedido de quebra de sigilo ao juiz simulado e grava `:PedidoJudicial` assinado."""
    if not autor.strip():
        raise ValueError("autor não pode ser vazio")

    contas_norm = []
    for conta in contas:
        norm = normalizar.conta(conta)
        if not norm:
            raise ValueError(f"conta inválida: '{conta}'")
        if norm not in contas_norm:
            contas_norm.append(norm)
    if not contas_norm:
        raise ValueError("informe ao menos uma conta para o pedido judicial")

    deferidas_norm = None
    if contas_deferidas is not None:
        deferidas_norm = []
        for conta in contas_deferidas:
            norm = normalizar.conta(conta)
            if not norm:
                raise ValueError(f"conta deferida inválida: '{conta}'")
            if norm not in deferidas_norm:
                deferidas_norm.append(norm)

    with driver.session() as sessao:
        ctx = sessao.execute_write(_carregar_contexto_caso, caso_id)

    permitidas = set(ctx["contas_permitidas"])
    fora = [c for c in contas_norm if c not in permitidas]
    if fora:
        raise ValueError(
            f"conta fora da rede e do RIF do caso: {', '.join(fora)}. Quebra genérica não é permitida."
        )

    try:
        pedido = juiz_simulado.criar_pedido(
            inquerito.strip(),
            contas_norm,
            motivo.strip(),
            periodo_inicio=periodo_inicio,
            periodo_fim=periodo_fim,
        )
        decisao = (decidir_fn or juiz_simulado.decidir)(
            pedido,
            contas_deferidas=deferidas_norm,
            periodo_inicio=periodo_deferido_inicio,
            periodo_fim=periodo_deferido_fim,
            deferido=deferido,
            justificativa=justificativa_juiz,
            registrar_log=False,
        )
    except juiz_simulado.DecisaoRecusada as erro:
        raise ValueError(str(erro)) from erro

    pedido_id = f"PJUD-{uuid.uuid4().hex[:12]}"
    agora = _agora()
    decisao_json = json.dumps(decisao, sort_keys=True, ensure_ascii=False)

    def _gravar(tx):
        ctx_atual = _carregar_contexto_caso(tx, caso_id)
        estado_atual = ctx_atual["caso"]["estado"]

        tx.run(
            "MATCH (c:Caso {id: $caso_id}) "
            "CREATE (p:PedidoJudicial {id: $id, inquerito: $inquerito, motivo: $motivo, "
            "contas_pedidas: $contas_pedidas, contas_deferidas: $contas_deferidas, "
            "periodo_pedido_inicio: $p_ini, periodo_pedido_fim: $p_fim, "
            "periodo_inicio: $d_ini, periodo_fim: $d_fim, "
            "deferido: $deferido, justificativa: $just, "
            "decisao_json: $decisao_json, assinatura: $assinatura, chave_publica: $pub, "
            "criado_em: $agora, decidido_em: $dec_em, autor: $autor}) "
            "CREATE (c)-[:TEM]->(p)",
            caso_id=caso_id,
            id=pedido_id,
            inquerito=pedido["inquerito"],
            motivo=pedido["motivo"],
            contas_pedidas=contas_norm,
            contas_deferidas=decisao["contas"] if decisao["deferido"] else [],
            p_ini=pedido.get("periodo_inicio"),
            p_fim=pedido.get("periodo_fim"),
            d_ini=decisao.get("periodo_inicio"),
            d_fim=decisao.get("periodo_fim"),
            deferido=bool(decisao["deferido"]),
            just=decisao.get("justificativa") or "",
            decisao_json=decisao_json,
            assinatura=decisao["assinatura"],
            pub=decisao["chave_publica"],
            agora=agora,
            dec_em=decisao.get("decidido_em"),
            autor=autor.strip(),
        )

        if decisao["deferido"]:
            _registrar_evento_caso(
                tx,
                caso_id,
                "ordem_deferida",
                autor.strip(),
                f"Ordem judicial {pedido_id} deferida ({len(decisao['contas'])} contas).",
                agora,
            )
            estado_atual = _avancar_estado_se_antes(
                tx, caso_id, estado_atual, "ordem_deferida", autor.strip(), agora
            )
            acao_log = "ordem_judicial_deferida"
        else:
            _registrar_evento_caso(
                tx,
                caso_id,
                "ordem_indeferida",
                autor.strip(),
                f"Pedido judicial {pedido_id} indeferido: {decisao.get('justificativa') or 'sem justificativa'}.",
                agora,
            )
            estado_atual = _avancar_estado_se_antes(
                tx, caso_id, estado_atual, "pedido_ao_juiz", autor.strip(), agora
            )
            acao_log = "ordem_judicial_indeferida"

        auditoria.registrar_na_transacao(
            tx, autor.strip(), acao_log, f"{caso_id}: {pedido_id} ({len(decisao['contas'])} contas)"
        )
        return estado_atual

    with driver.session() as sessao:
        estado_final = sessao.execute_write(_gravar)

    return {
        "id": pedido_id,
        "caso_id": caso_id,
        "estado_caso": estado_final,
        "inquerito": pedido["inquerito"],
        "motivo": pedido["motivo"],
        "contas_pedidas": contas_norm,
        "contas_deferidas": decisao["contas"] if decisao["deferido"] else [],
        "periodo_inicio": decisao.get("periodo_inicio"),
        "periodo_fim": decisao.get("periodo_fim"),
        "deferido": bool(decisao["deferido"]),
        "justificativa": decisao.get("justificativa") or "",
        "assinatura": decisao["assinatura"],
        "chave_publica": decisao["chave_publica"],
        "criado_em": agora,
        "decidido_em": decisao.get("decidido_em"),
        "autor": autor.strip(),
    }


def listar_pedidos_judiciais(driver: Driver, caso_id: str) -> list[dict] | None:
    with driver.session() as sessao:
        existe = sessao.run("MATCH (c:Caso {id: $id}) RETURN c.id AS id", id=caso_id).single()
        if existe is None:
            return None
        return [
            dict(r) for r in sessao.run(
                "MATCH (c:Caso {id: $id})-[:TEM]->(p:PedidoJudicial) "
                "RETURN p.id AS id, p.inquerito AS inquerito, p.motivo AS motivo, "
                "p.contas_pedidas AS contas_pedidas, p.contas_deferidas AS contas_deferidas, "
                "p.periodo_inicio AS periodo_inicio, p.periodo_fim AS periodo_fim, "
                "p.deferido AS deferido, p.justificativa AS justificativa, "
                "p.assinatura AS assinatura, p.chave_publica AS chave_publica, "
                "p.criado_em AS criado_em, p.decidido_em AS decidido_em, p.autor AS autor "
                "ORDER BY p.criado_em DESC",
                id=caso_id,
            )
        ]


# ---------------- Extrato bancário conferido contra a decisão ----------------

def ingerir_extrato(
    driver: Driver,
    caso_id: str,
    pedido_id: str,
    *,
    extratos: list[dict] | None = None,
    solicitar_banco_simulado: bool = False,
    nome_arquivo: str | None = None,
    autor: str = "investigador",
    chave_publica_juiz: str | None = None,
    gerar_extrato_fn: Callable[..., list[dict]] | None = None,
) -> dict:
    """Confere a assinatura do juiz e o escopo da decisão, grava `:Envio` e `[:PAGOU {sigiloso: true}]`."""
    if not autor.strip():
        raise ValueError("autor não pode ser vazio")

    with driver.session() as sessao:
        def _ler_pedido(tx):
            ctx = _carregar_contexto_caso(tx, caso_id)
            pj = tx.run(
                "MATCH (c:Caso {id: $caso_id})-[:TEM]->(p:PedidoJudicial {id: $pid}) "
                "RETURN p.id AS id, p.deferido AS deferido, p.decisao_json AS decisao_json",
                caso_id=caso_id,
                pid=pedido_id,
            ).single()
            if pj is None:
                raise LookupError(f"pedido judicial '{pedido_id}' não encontrado no caso '{caso_id}'")
            return ctx, dict(pj)
        ctx, pj = sessao.execute_write(_ler_pedido)

    try:
        decisao = json.loads(pj["decisao_json"])
    except (TypeError, ValueError) as erro:
        auditoria.registrar(driver, autor.strip(), "extrato_recusado", f"{caso_id}: decisão corrompida")
        raise PermissionError("decisão judicial ausente ou corrompida") from erro

    if not pj["deferido"] or not decisao.get("deferido"):
        auditoria.registrar(driver, autor.strip(), "extrato_recusado", f"{caso_id}: {pedido_id} indeferido")
        raise PermissionError("pedido judicial não foi deferido pelo juiz")

    if not juiz_simulado.verificar_assinatura(decisao, chave_publica_esperada=chave_publica_juiz):
        auditoria.registrar(
            driver, autor.strip(), "extrato_recusado", f"{caso_id}: {pedido_id} assinatura inválida"
        )
        raise PermissionError("assinatura Ed25519 do juiz inválida ou decisão adulterada")

    if extratos is None:
        if not solicitar_banco_simulado:
            raise ValueError("envie a lista de extratos ou informe solicitar_banco_simulado=true")
        try:
            extratos = (gerar_extrato_fn or banco_simulado.gerar_extrato)(
                decisao,
                ctx["contas_permitidas"],
                chave_publica_esperada=chave_publica_juiz,
                registrar_log=False,
            )
        except banco_simulado.ExtratoRecusado as erro:
            auditoria.registrar(driver, autor.strip(), "extrato_recusado", f"{caso_id}: {pedido_id} recusado pelo banco")
            raise PermissionError(str(erro)) from erro

    if not isinstance(extratos, list):
        raise ValueError("extratos deve ser uma lista de objetos {conta_id, lancamentos}")

    contas_deferidas = {normalizar.conta(c) for c in decisao["contas"] if normalizar.conta(c)}
    inicio = decisao.get("periodo_inicio")
    fim = decisao.get("periodo_fim")

    pagamentos_unicos: dict[tuple, dict] = {}
    fora_do_escopo: list[dict] = []
    ignorados_pagador = 0
    total_lancamentos = 0

    for item in extratos:
        if not isinstance(item, dict):
            fora_do_escopo.append({"tipo": "formato_invalido", "motivo": "item de extrato deve ser objeto"})
            continue
        conta_bruta = item.get("conta_id")
        conta_norm = normalizar.conta(conta_bruta) if isinstance(conta_bruta, str) else None
        if not conta_norm or conta_norm not in contas_deferidas:
            fora_do_escopo.append({
                "tipo": "conta_fora_da_decisao",
                "conta_id": conta_bruta,
                "motivo": "conta não deferida na decisão judicial",
            })
            continue

        lancamentos = item.get("lancamentos") or []
        if not isinstance(lancamentos, list):
            fora_do_escopo.append({
                "tipo": "formato_invalido",
                "conta_id": conta_norm,
                "motivo": "lancamentos deve ser uma lista",
            })
            continue

        for lanc in lancamentos:
            total_lancamentos += 1
            if not isinstance(lanc, dict):
                fora_do_escopo.append({
                    "tipo": "formato_invalido",
                    "conta_id": conta_norm,
                    "motivo": "lançamento inválido",
                })
                continue

            em = lanc.get("em")
            if not _dentro_do_periodo(em, inicio, fim):
                fora_do_escopo.append({
                    "tipo": "lancamento_fora_do_periodo",
                    "conta_id": conta_norm,
                    "em": em,
                    "valor": lanc.get("valor"),
                    "motivo": "lançamento fora do período deferido",
                })
                continue

            tipo = lanc.get("tipo")
            if tipo not in ("saida", "entrada"):
                fora_do_escopo.append({
                    "tipo": "tipo_invalido",
                    "conta_id": conta_norm,
                    "em": em,
                    "motivo": "tipo deve ser 'saida' ou 'entrada'",
                })
                continue

            try:
                valor = round(float(lanc.get("valor")), 2)
            except (TypeError, ValueError):
                fora_do_escopo.append({
                    "tipo": "valor_invalido",
                    "conta_id": conta_norm,
                    "em": em,
                    "motivo": "valor numérico inválido",
                })
                continue

            contraparte = lanc.get("contraparte")
            cp_conta = normalizar.conta(contraparte) if isinstance(contraparte, str) else None
            if not cp_conta:
                ignorados_pagador += 1
                continue

            origem, destino = (conta_norm, cp_conta) if tipo == "saida" else (cp_conta, conta_norm)
            e2e = str(lanc.get("e2e") or "")
            chave_pgto = (origem, destino, str(em or ""), valor, e2e)
            pagamentos_unicos[chave_pgto] = {
                "origem": origem,
                "destino": destino,
                "banco_origem": origem.split("-", 1)[0],
                "banco_destino": destino.split("-", 1)[0],
                "em": str(em or ""),
                "valor": valor,
                "e2e": e2e,
            }

    pagamentos = list(pagamentos_unicos.values())
    envio_id = f"ENV-{uuid.uuid4().hex[:12]}"
    agora = _agora()

    def _gravar(tx):
        ctx_atual = _carregar_contexto_caso(tx, caso_id)
        estado_atual = ctx_atual["caso"]["estado"]

        tx.run(
            "MATCH (c:Caso {id: $caso_id}), (p:PedidoJudicial {id: $pid}) "
            "CREATE (e:Envio {id: $eid, tipo: 'extrato', formato: 'json', "
            "nome_arquivo: $nome, total_registros: $total, aceitos: $aceitos, "
            "recusados: $recusados, criado_em: $agora, autor: $autor}) "
            "CREATE (e)-[:PARA]->(p) "
            "CREATE (c)-[:TEM]->(e)",
            caso_id=caso_id,
            pid=pedido_id,
            eid=envio_id,
            nome=nome_arquivo or ("banco_simulado.json" if solicitar_banco_simulado else "extrato.json"),
            total=total_lancamentos,
            aceitos=len(pagamentos),
            recusados=len(fora_do_escopo),
            agora=agora,
            autor=autor.strip(),
        )

        if pagamentos:
            tx.run(
                "UNWIND $pagamentos AS pg "
                "MERGE (o:Identificador {id: 'conta:' + pg.origem}) "
                "ON CREATE SET o:Sigiloso, o.campo = 'conta', o.valor = pg.origem, o.fonte = 'extrato' "
                "SET o:Conta, o.banco = pg.banco_origem "
                "MERGE (d:Identificador {id: 'conta:' + pg.destino}) "
                "ON CREATE SET d:Sigiloso, d.campo = 'conta', d.valor = pg.destino, d.fonte = 'extrato' "
                "SET d:Conta, d.banco = pg.banco_destino "
                "MERGE (o)-[r:PAGOU {caso_id: $caso_id, em: pg.em, valor: pg.valor, e2e: pg.e2e}]->(d) "
                "ON CREATE SET r.origem = $pid, r.origens = [$pid] "
                "SET r.sigiloso = true "
                "FOREACH (_ IN CASE WHEN NOT $pid IN coalesce(r.origens, []) THEN [1] ELSE [] END | "
                "SET r.origens = coalesce(r.origens, []) + $pid)",
                pagamentos=pagamentos,
                pid=pedido_id,
                caso_id=caso_id,
            )

        houve_valido = bool(pagamentos) or ignorados_pagador > 0
        _registrar_evento_caso(
            tx,
            caso_id,
            "extrato_recebido" if houve_valido else "extrato_recusado",
            autor.strip(),
            f"Extrato recebido para {pedido_id}: {len(pagamentos)} transferências entre contas "
            f"({len(fora_do_escopo)} fora do escopo descartados).",
            agora,
        )
        if houve_valido:
            estado_atual = _avancar_estado_se_antes(
                tx, caso_id, estado_atual, "extrato_recebido", autor.strip(), agora
            )
        auditoria.registrar_na_transacao(
            tx,
            autor.strip(),
            "extrato_ingerido",
            f"{caso_id}: {pedido_id} ({len(pagamentos)} aceitos, {len(fora_do_escopo)} fora do escopo)",
        )
        return estado_atual

    with driver.session() as sessao:
        estado_final = sessao.execute_write(_gravar)

    fluxo = consultar_fluxo(driver, caso_id)
    return {
        "envio_id": envio_id,
        "caso_id": caso_id,
        "pedido_id": pedido_id,
        "estado_caso": estado_final,
        "aceitos": len(pagamentos),
        "ignorados_pagador": ignorados_pagador,
        "fora_do_escopo": fora_do_escopo,
        "fluxo": fluxo,
    }


def consultar_fluxo(driver: Driver, caso_id: str) -> dict | None:
    """Consulta Cypher sobre `(:Conta)-[:PAGOU {sigiloso: true, caso_id}]->(:Conta)` do caso."""
    with driver.session() as sessao:
        existe = sessao.run("MATCH (c:Caso {id: $id}) RETURN c.id AS id", id=caso_id).single()
        if existe is None:
            return None

        transferencias = [
            dict(r) for r in sessao.run(
                "MATCH (o:Conta)-[p:PAGOU {sigiloso: true, caso_id: $id}]->(d:Conta) "
                "RETURN o.valor AS de, d.valor AS para, p.valor AS valor, p.em AS em, "
                "p.e2e AS e2e, p.origem AS origem "
                "ORDER BY p.em ASC, o.valor ASC, d.valor ASC",
                id=caso_id,
            )
        ]
        resumo_por_par = [
            dict(r) for r in sessao.run(
                "MATCH (o:Conta)-[p:PAGOU {sigiloso: true, caso_id: $id}]->(d:Conta) "
                "RETURN o.valor AS de, d.valor AS para, "
                "round(sum(p.valor) * 100) / 100.0 AS total, count(p) AS quantidade "
                "ORDER BY total DESC, de ASC, para ASC",
                id=caso_id,
            )
        ]
        destinos_principais = [
            dict(r) for r in sessao.run(
                "MATCH (o:Conta)-[p:PAGOU {sigiloso: true, caso_id: $id}]->(d:Conta) "
                "RETURN d.valor AS conta, round(sum(p.valor) * 100) / 100.0 AS total_recebido, "
                "count(DISTINCT o) AS origens_distintas, count(p) AS transferencias "
                "ORDER BY total_recebido DESC, conta ASC",
                id=caso_id,
            )
        ]
        return {
            "caso_id": caso_id,
            "transferencias": transferencias,
            "resumo_por_par": resumo_por_par,
            "destinos_principais": destinos_principais,
        }
