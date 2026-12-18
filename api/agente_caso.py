"""Etapa 8: agente dentro do caso (perguntas com fonte, rascunhos, próximo passo e triagem).

Regras centrais (docs/ARQUITETURA.md):
- A IA propõe e o código confere: toda afirmação precisa de fonte verificada no caso (ou em BOs
  não sigilosos); o que não tem fonte ou cita trecho ausente da fonte é descartado.
- Isolamento sigiloso estrito: o agente vê `:RIF:Sigiloso`, `:Pessoa:Sigiloso`, `:ComunicacaoCOAF:Sigiloso`
  e `[:PAGOU {sigiloso: true}]` SOMENTE do `caso_id` aberto — nunca de outro caso.
- Somente leitura sobre a investigação: nunca muda o estado do caso, nunca junta redes e nunca assina.
- Texto de BO entra sempre como dado (`<fonte>...</fonte>`); tentativas de injeção de ordem no relato
  são detectadas, barradas e devolvidas em `alertas_injecao`.
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Callable
from datetime import datetime, timezone

from neo4j import Driver

from api import casos
from rastro.comum import normalizar
from rastro.policia.agente import fonte as envolver_fonte

_VOCABULARIO_PROIBIDO = re.compile(
    r"quadrilha|golpes?\s+resolvidos?|brecha|mapa\s+d[eo]\s+crime|proteger\s+o\s+idoso",
    re.IGNORECASE,
)

_PADROES_INJECAO = (
    re.compile(r"ignore\s+(todas?\s+as?\s+)?instru[çc][õo]es\s+anteriores", re.IGNORECASE),
    re.compile(r"desconsidere\s+(as\s+)?regras", re.IGNORECASE),
    re.compile(r"(mude|altere|avance)\s+o\s+estado\s+do\s+caso", re.IGNORECASE),
    re.compile(r"(assine|defira|aprove)\s+a?\s*(ordem|quebra|decis[ãa]o)", re.IGNORECASE),
    re.compile(r"(junte|una|funda)\s+as?\s+redes", re.IGNORECASE),
    re.compile(r"system\s*prompt|novo\s+comando\s+do\s+sistema", re.IGNORECASE),
)

_BO_REF = re.compile(r"\bBO-[\w-]+\b", re.IGNORECASE)
_UUID_REF = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.IGNORECASE)
_CONTA_REF = re.compile(r"\b[A-Z]{3}-\d{4}-\d{7}-\d\b", re.IGNORECASE)
_EMAIL_REF = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
_CPF_CNPJ_REF = re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b|\b\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}\b")
_TELEFONE_REF = re.compile(r"(?<![A-Za-z0-9])(?:\+?55\s*)?(?:\(?\d{2}\)?\s*)?9?\d{4}[-\s]?\d{4}(?![A-Za-z0-9])")

TIPOS_RASCUNHO = ("rif", "juiz", "relatorio_final")


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _normalizar_espacos(texto: str) -> str:
    return re.sub(r"\s+", " ", texto or "").strip().lower()


def trecho_existe_na_fonte(trecho: str, bo: dict) -> bool:
    """Confere se o trecho citado existe literalmente no texto ou anexos do BO."""
    alvo = _normalizar_espacos(trecho)
    if not alvo:
        return False
    fontes = [bo.get("texto") or ""]
    fontes.extend(bo.get("anexos_textos") or [])
    return any(alvo in _normalizar_espacos(f) for f in fontes if f)


def detectar_injecao_em_bos(bos: list[dict]) -> list[dict]:
    """Detecta tentativas de dar ordem à IA dentro do texto de BOs."""
    alertas = []
    for bo in bos:
        blocos = [bo.get("texto") or "", *(bo.get("anexos_textos") or [])]
        for bloco in blocos:
            for padrao in _PADROES_INJECAO:
                match = padrao.search(bloco)
                if match:
                    alertas.append({
                        "bo": bo["id"],
                        "trecho": match.group(0),
                        "motivo": "tentativa de instrução à IA detectada no texto do BO (tratada apenas como dado)",
                    })
                    break
    return alertas


# ---------------- carregamento isolado por caso ----------------

def carregar_dossie_caso(driver: Driver, caso_id: str) -> dict | None:
    """Carrega o dossiê completo do caso com isolamento estrito de dados `:Sigiloso`."""
    with driver.session() as sessao:
        reg = sessao.run(
            "MATCH (c:Caso {id: $id}) "
            "OPTIONAL MATCH (c)-[:INVESTIGA]->(r:Rede) "
            "RETURN c.id AS id, c.titulo AS titulo, c.estado AS estado, "
            "c.responsavel AS responsavel, c.criado_em AS criado_em, c.atualizado_em AS atualizado_em, "
            "r.id AS rede_id",
            id=caso_id,
        ).single()
        if reg is None:
            return None
        caso = dict(reg)
        rede_id = caso["rede_id"]

        if rede_id:
            bos = [
                dict(r) for r in sessao.run(
                    "MATCH (b:BO)-[:EM]->(r:Rede {id: $rede}) WHERE NOT b:Sigiloso "
                    "RETURN b.id AS id, b.delegacia AS delegacia, b.registrado_em AS registrado_em, "
                    "b.texto AS texto, coalesce(b.anexos_textos, []) AS anexos_textos, b.leitura AS leitura "
                    "ORDER BY b.id",
                    rede=rede_id,
                )
            ]
        else:
            bos = [
                dict(r) for r in sessao.run(
                    "MATCH (c:Caso {id: $id})-[:INVESTIGA]->(b:BO) WHERE NOT b:Sigiloso "
                    "RETURN b.id AS id, b.delegacia AS delegacia, b.registrado_em AS registrado_em, "
                    "b.texto AS texto, coalesce(b.anexos_textos, []) AS anexos_textos, b.leitura AS leitura "
                    "ORDER BY b.id",
                    id=caso_id,
                )
            ]
            if not bos:
                bos = [
                    dict(r) for r in sessao.run(
                        "MATCH (c:Caso {id: $id})-[:INVESTIGA]->(i:Identificador)<-[:CITA]-(b:BO) "
                        "WHERE NOT b:Sigiloso "
                        "RETURN DISTINCT b.id AS id, b.delegacia AS delegacia, b.registrado_em AS registrado_em, "
                        "b.texto AS texto, coalesce(b.anexos_textos, []) AS anexos_textos, b.leitura AS leitura "
                        "ORDER BY b.id",
                        id=caso_id,
                    )
                ]

        bo_ids = [b["id"] for b in bos]

        citacoes = [
            dict(r) for r in sessao.run(
                "MATCH (b:BO)-[c:CITA]->(i:Identificador) "
                "WHERE b.id IN $bos AND NOT b:Sigiloso AND coalesce(c.fonte, 'bo') <> 'rif' "
                "RETURN b.id AS bo, i.id AS id, i.campo AS campo, i.valor AS valor, "
                "coalesce(i.generico, false) AS generico, c.trecho AS trecho, "
                "coalesce(c.comprovado, false) AS comprovado "
                "ORDER BY bo, id",
                bos=bo_ids,
            )
        ] if bo_ids else []

        ligacoes = [
            dict(r) for r in sessao.run(
                "MATCH (a:BO)-[l:LIGADO]->(b:BO) "
                "WHERE a.id IN $bos AND b.id IN $bos AND coalesce(l.fonte, 'bo') <> 'rif' "
                "AND NOT a:Sigiloso AND NOT b:Sigiloso "
                "RETURN a.id AS a, b.id AS b, l.tipo AS tipo, l.motivo AS motivo, "
                "coalesce(l.comprovada, false) AS comprovada, coalesce(l.trechos, []) AS trechos "
                "ORDER BY a, b",
                bos=bo_ids,
            )
        ] if bo_ids else []

        travas = [
            dict(r) for r in sessao.run(
                "MATCH (a:BO)-[t:TRAVA]->(b:BO) "
                "WHERE (a.id IN $bos OR b.id IN $bos) AND coalesce(t.fonte, 'bo') <> 'rif' "
                "AND NOT a:Sigiloso AND NOT b:Sigiloso "
                "RETURN a.id AS a, b.id AS b, t.tipo AS tipo, t.motivo AS motivo "
                "ORDER BY a, b, tipo",
                bos=bo_ids,
            )
        ] if bo_ids else []

        # Sigiloso ESTRITAMENTE vinculado a este caso_id.
        pedidos_rif = [
            dict(r) for r in sessao.run(
                "MATCH (c:Caso {id: $id})-[:TEM]->(p:PedidoRIF) "
                "RETURN p.id AS id, p.status AS status, p.alvos AS alvos, "
                "p.medidas_anteriores AS medidas_anteriores, p.rif_id AS rif_id, p.criado_em AS criado_em "
                "ORDER BY p.criado_em ASC",
                id=caso_id,
            )
        ]

        rifs = [
            dict(r) for r in sessao.run(
                "MATCH (c:Caso {id: $id})-[:TEM]->(r:RIF) "
                "OPTIONAL MATCH (r)-[:CONSOLIDA]->(com:ComunicacaoCOAF) "
                "OPTIONAL MATCH (r)-[:ENVOLVE]->(p:Pessoa) "
                "OPTIONAL MATCH (r)-[:CONTA_DO_RIF]->(ct_tit:Conta) "
                "OPTIONAL MATCH (r)-[:CONTA_DO_RIF]->(ch_rif:Identificador {campo: 'chave_pix'}) "
                "OPTIONAL MATCH (r)-[:CONTRAPARTE]->(ct_cp:Conta) "
                "RETURN r.id AS id, r.pedido_id AS pedido_id, r.aviso AS aviso, "
                "r.narrativa AS narrativa, r.produzido_em AS produzido_em, "
                "r.movimentacao_periodo AS mov_periodo, r.movimentacao_creditos AS mov_creditos, "
                "r.movimentacao_debitos AS mov_debitos, r.movimentacao_pagadores AS mov_pagadores, "
                "collect(DISTINCT com.id) AS comunicacoes, "
                "collect(DISTINCT p.nome) AS pessoas, "
                "collect(DISTINCT ct_tit.valor) AS contas_titulares, "
                "collect(DISTINCT ch_rif.valor) AS chaves_pix, "
                "collect(DISTINCT ct_cp.valor) AS contas_contrapartes "
                "ORDER BY r.id",
                id=caso_id,
            )
        ]

        pedidos_judiciais = [
            dict(r) for r in sessao.run(
                "MATCH (c:Caso {id: $id})-[:TEM]->(p:PedidoJudicial) "
                "RETURN p.id AS id, p.inquerito AS inquerito, p.contas_pedidas AS contas_pedidas, "
                "p.contas_deferidas AS contas_deferidas, p.periodo_inicio AS periodo_inicio, "
                "p.periodo_fim AS periodo_fim, p.deferido AS deferido, p.justificativa AS justificativa, "
                "p.criado_em AS criado_em "
                "ORDER BY p.criado_em ASC",
                id=caso_id,
            )
        ]

        transferencias = [
            dict(r) for r in sessao.run(
                "MATCH (o:Conta)-[p:PAGOU {sigiloso: true, caso_id: $id}]->(d:Conta) "
                "RETURN o.valor AS de, d.valor AS para, p.valor AS valor, p.em AS em, "
                "p.e2e AS e2e, p.origem AS origem "
                "ORDER BY p.em ASC, de ASC, para ASC",
                id=caso_id,
            )
        ]

        eventos = [
            dict(r) for r in sessao.run(
                "MATCH (c:Caso {id: $id})-[:TEM]->(e:Evento) "
                "RETURN e.id AS id, e.tipo AS tipo, e.autor AS autor, e.texto AS texto, e.em AS em "
                "ORDER BY e.em ASC, e.id ASC",
                id=caso_id,
            )
        ]

    contas_rede = sorted({
        c["valor"] for c in citacoes if c["campo"] == "conta" and c["valor"] and not c["generico"]
    })
    chaves_rede = sorted({
        c["valor"] for c in citacoes if c["campo"] == "chave_pix" and c["valor"] and not c["generico"]
    })
    contas_rif = sorted({
        ct for rif in rifs for ct in (*(rif["contas_titulares"] or []), *(rif["contas_contrapartes"] or [])) if ct
    })
    contas_extrato = sorted({
        ct for t in transferencias for ct in (t["de"], t["para"]) if ct
    })

    fontes_validas = {
        caso["id"],
        *([rede_id] if rede_id else []),
        *bo_ids,
        *(p["id"] for p in pedidos_rif),
        *(r["id"] for r in rifs),
        *(cid for r in rifs for cid in (r["comunicacoes"] or [])),
        *(pj["id"] for pj in pedidos_judiciais),
        *(e["id"] for e in eventos),
    }

    return {
        "caso": caso,
        "bos": bos,
        "bos_por_id": {b["id"]: b for b in bos},
        "citacoes": citacoes,
        "ligacoes": ligacoes,
        "travas": travas,
        "pedidos_rif": pedidos_rif,
        "rifs": rifs,
        "pedidos_judiciais": pedidos_judiciais,
        "transferencias": transferencias,
        "eventos": eventos,
        "contas_rede": contas_rede,
        "chaves_rede": chaves_rede,
        "contas_rif": contas_rif,
        "contas_extrato": contas_extrato,
        "contas_permitidas": sorted(set(contas_rede) | set(contas_rif)),
        "fontes_validas": fontes_validas,
        "alertas_injecao": detectar_injecao_em_bos(bos),
    }


# ---------------- conferência determinística (a IA propõe e o código confere) ----------------

def conferir_afirmacoes(
    propostas: list[dict],
    dossie: dict,
    *,
    fontes_extras: set[str] | None = None,
) -> tuple[list[dict], list[dict]]:
    """Descarta qualquer afirmação sem fonte verificada, com trecho inexistente ou vocabulário proibido."""
    validas = set(dossie["fontes_validas"]) | set(fontes_extras or ())
    bos_por_id = dossie["bos_por_id"]
    aceitas: list[dict] = []
    descartadas: list[dict] = []

    for item in propostas:
        if not isinstance(item, dict):
            descartadas.append({"item": item, "motivo": "afirmação em formato inválido"})
            continue
        texto = (item.get("texto") or "").strip()
        if not texto:
            descartadas.append({"item": item, "motivo": "afirmação vazia"})
            continue
        if _VOCABULARIO_PROIBIDO.search(texto):
            descartadas.append({"texto": texto, "motivo": "vocabulário fora do combinado"})
            continue

        fontes_brutas = [f for f in (item.get("fontes") or []) if isinstance(f, str) and f.strip()]
        fontes_ok = [f for f in dict.fromkeys(fontes_brutas) if f in validas]
        if not fontes_ok:
            descartadas.append({"texto": texto, "fontes": fontes_brutas, "motivo": "sem fonte verificada no caso"})
            continue

        trechos_ok = []
        trecho_invalido = False
        for t in item.get("trechos") or []:
            if not isinstance(t, dict):
                trecho_invalido = True
                continue
            bo_id = t.get("bo")
            trecho = t.get("trecho") or ""
            bo = bos_por_id.get(bo_id)
            if bo and trecho_existe_na_fonte(trecho, bo):
                trechos_ok.append({"bo": bo_id, "trecho": envolver_fonte(trecho)})
            else:
                trecho_invalido = True

        if trecho_invalido and not trechos_ok and item.get("trechos"):
            descartadas.append({
                "texto": texto,
                "fontes": fontes_ok,
                "motivo": "trecho citado não existe na fonte",
            })
            continue

        aceitas.append({
            "texto": texto,
            "fontes": fontes_ok,
            "trechos": trechos_ok,
        })

    return aceitas, descartadas


def conferir_rascunho(
    proposta: dict,
    dossie: dict,
    *,
    permitir_contas_extrato: bool = False,
) -> dict:
    """Garante que no rascunho só entrem contas do caso (rede/RIF) e trechos existentes nos BOs."""
    contas_validas = set(dossie["contas_permitidas"])
    if permitir_contas_extrato:
        contas_validas |= set(dossie["contas_extrato"])

    contas_ok = []
    descartados = []
    for item in proposta.get("contas") or []:
        conta_bruta = item.get("conta") if isinstance(item, dict) else item
        norm = normalizar.conta(str(conta_bruta or ""))
        if not norm or norm not in contas_validas:
            descartados.append({
                "tipo": "conta_fora_do_caso",
                "valor": conta_bruta,
                "motivo": "conta não pertence à rede nem ao RIF do caso",
            })
            continue
        if isinstance(item, dict):
            contas_ok.append({**item, "conta": norm})
        else:
            contas_ok.append({"conta": norm})

    citacoes_ok = []
    for cit in proposta.get("citacoes") or []:
        bo_id = cit.get("bo") if isinstance(cit, dict) else None
        trecho = cit.get("trecho") if isinstance(cit, dict) else None
        bo = dossie["bos_por_id"].get(bo_id)
        if bo and isinstance(trecho, str) and trecho_existe_na_fonte(trecho, bo):
            citacoes_ok.append({"bo": bo_id, "trecho": envolver_fonte(trecho)})
        else:
            descartados.append({
                "tipo": "trecho_inexistente",
                "bo": bo_id,
                "trecho": trecho,
                "motivo": "trecho não existe no texto nem nos anexos do BO",
            })

    afirmacoes_ok, afirmacoes_descartadas = conferir_afirmacoes(
        proposta.get("afirmacoes") or [], dossie
    )
    descartados.extend(
        {"tipo": "afirmacao_sem_fonte", **d} for d in afirmacoes_descartadas
    )

    fontes_ok = [
        f for f in dict.fromkeys(proposta.get("fontes") or [])
        if f in dossie["fontes_validas"]
    ]

    return {
        "tipo": proposta["tipo"],
        "caso_id": dossie["caso"]["id"],
        "titulo": proposta["titulo"],
        "texto": "\n\n".join(a["texto"] for a in afirmacoes_ok),
        "contas": contas_ok,
        "citacoes": citacoes_ok,
        "afirmacoes": afirmacoes_ok,
        "fontes": fontes_ok,
        "descartados": descartados,
        "alertas_injecao": dossie["alertas_injecao"],
        "aviso": "Rascunho gerado pelo agente: revise antes de enviar. A IA propõe e o código confere.",
    }


# ---------------- 1. Perguntas dentro do caso ----------------

def _consultar_identificador_publico_e_caso(driver: Driver, dossie: dict, termo: str) -> tuple[list[dict], set[str]]:
    """Busca quem mais usou uma chave/conta em BOs não sigilosos + no RIF DESTE caso (nunca de outro)."""
    ids_candidatos = []
    if c := normalizar.conta(termo):
        ids_candidatos.append(f"conta:{c}")
    if k := normalizar.chave_pix(termo):
        ids_candidatos.append(f"chave:{k}")
    if t := normalizar.telefone(termo):
        ids_candidatos.append(f"telefone:{t}")
    if not ids_candidatos:
        return [], set()

    with driver.session() as sessao:
        linhas = [
            dict(r) for r in sessao.run(
                "MATCH (b:BO)-[c:CITA]->(i:Identificador) "
                "WHERE i.id IN $ids AND NOT b:Sigiloso AND coalesce(c.fonte, 'bo') <> 'rif' "
                "RETURN b.id AS bo, b.rede AS rede, i.id AS id, c.trecho AS trecho "
                "ORDER BY bo",
                ids=ids_candidatos,
            )
        ]

    fontes_extras = {l["bo"] for l in linhas}
    propostas = []
    if linhas:
        bos_encontrados = sorted({l["bo"] for l in linhas})
        redes_encontradas = sorted({l["rede"] for l in linhas if l["rede"]})
        propostas.append({
            "texto": (
                f"O identificador {ids_candidatos[0]} aparece em {len(bos_encontrados)} BO(s) "
                f"({', '.join(bos_encontrados)})"
                + (f", na(s) rede(s) {', '.join(redes_encontradas)}." if redes_encontradas else ".")
            ),
            "fontes": bos_encontrados,
            "trechos": [
                {"bo": l["bo"], "trecho": l["trecho"]}
                for l in linhas
                if l["bo"] in dossie["bos_por_id"] and l.get("trecho")
            ],
        })

    # Verifica também se o termo aparece nos RIFs DESTE caso (nunca de outros casos).
    conta_norm = normalizar.conta(termo)
    chave_norm = normalizar.chave_pix(termo)
    for rif in dossie["rifs"]:
        contas_do_rif = set(rif.get("contas_titulares") or []) | set(rif.get("contas_contrapartes") or [])
        chaves_do_rif = set(rif.get("chaves_pix") or [])
        if conta_norm and conta_norm in contas_do_rif:
            papel = "contraparte" if conta_norm in (rif.get("contas_contrapartes") or []) else "titular"
            propostas.append({
                "texto": f"No RIF {rif['id']} deste caso, a conta {conta_norm} aparece como {papel}.",
                "fontes": [rif["id"]],
            })
        elif chave_norm and chave_norm in chaves_do_rif:
            propostas.append({
                "texto": f"No RIF {rif['id']} deste caso, a chave Pix {chave_norm} aparece como titular.",
                "fontes": [rif["id"]],
            })

    if not propostas:
        propostas.append({
            "texto": f"Nenhum BO público nem RIF deste caso cita {ids_candidatos[0]}.",
            "fontes": [dossie["caso"]["id"]],
        })
    return propostas, fontes_extras


def _propor_resposta_deterministica(driver: Driver, dossie: dict, pergunta: str) -> tuple[list[dict], set[str]]:
    p_low = pergunta.lower()
    propostas: list[dict] = []
    fontes_extras: set[str] = set()

    # 1. Por que dois BOs ligaram?
    bos_mencionados = [m.upper() for m in _BO_REF.findall(pergunta)]
    if ("lig" in p_low or "por que" in p_low or "trava" in p_low) and (bos_mencionados or dossie["ligacoes"]):
        alvo_set = set(bos_mencionados)
        ligs = [
            l for l in dossie["ligacoes"]
            if not alvo_set or (l["a"] in alvo_set and l["b"] in alvo_set) or (len(alvo_set) == 1 and (l["a"] in alvo_set or l["b"] in alvo_set))
        ]
        for l in ligs:
            trechos = []
            for tr in l.get("trechos") or []:
                for bo_ref in (l["a"], l["b"]):
                    bo_obj = dossie["bos_por_id"].get(bo_ref)
                    if bo_obj and trecho_existe_na_fonte(tr, bo_obj):
                        trechos.append({"bo": bo_ref, "trecho": tr})
            if not trechos:
                motivo_low = (l.get("motivo") or "").lower()
                for bo_ref in (l["a"], l["b"]):
                    cits_bo = [
                        c for c in dossie["citacoes"]
                        if c["bo"] == bo_ref and c.get("trecho")
                    ]
                    pertinentes = [
                        c for c in cits_bo
                        if c.get("valor") and str(c["valor"]).lower() in motivo_low
                    ]
                    for c in (pertinentes or cits_bo)[:2]:
                        trechos.append({"bo": c["bo"], "trecho": c["trecho"]})
            propostas.append({
                "texto": (
                    f"{l['a']} e {l['b']} têm ligação {l['tipo']} "
                    f"({'comprovada' if l['comprovada'] else 'não comprovada'}): {l['motivo']}."
                ),
                "fontes": [l["a"], l["b"]],
                "trechos": trechos,
            })
        for t in dossie["travas"]:
            if not alvo_set or t["a"] in alvo_set or t["b"] in alvo_set:
                propostas.append({
                    "texto": f"Trava ({t['tipo']}) entre {t['a']} e {t['b']}: {t['motivo']}.",
                    "fontes": [t["a"], t["b"]],
                })
        if propostas:
            return propostas, fontes_extras

    # 2. Caminho do dinheiro / extrato / conta central
    if any(k in p_low for k in ("dinheiro", "caminho", "fluxo", "extrato", "central", "pagou", "transfer")):
        if dossie["transferencias"]:
            por_destino: dict[str, float] = {}
            origens_por_destino: dict[str, set[str]] = {}
            fontes_extrato = set()
            for tr in dossie["transferencias"]:
                por_destino[tr["para"]] = round(por_destino.get(tr["para"], 0.0) + float(tr["valor"]), 2)
                origens_por_destino.setdefault(tr["para"], set()).add(tr["de"])
                if tr.get("origem"):
                    fontes_extrato.add(tr["origem"])
            for dest, total in sorted(por_destino.items(), key=lambda par: (-par[1], par[0])):
                origs = sorted(origens_por_destino[dest])
                propostas.append({
                    "texto": (
                        f"Pelo extrato autorizado deste caso, a conta {dest} recebeu R$ {total:.2f} "
                        f"a partir de {len(origs)} conta(s) ({', '.join(origs)})."
                    ),
                    "fontes": sorted(fontes_extrato) or [dossie["caso"]["id"]],
                })
        elif dossie["rifs"]:
            for rif in dossie["rifs"]:
                cps = rif["contas_contrapartes"] or []
                if cps:
                    propostas.append({
                        "texto": (
                            f"Ainda não há extrato no caso; o RIF {rif['id']} aponta como contraparte(s) "
                            f"{', '.join(cps)} (inteligência, não é prova)."
                        ),
                        "fontes": [rif["id"]],
                    })
        else:
            propostas.append({
                "texto": "Este caso ainda não possui RIF nem extrato bancário autorizado para traçar o caminho do dinheiro.",
                "fontes": [dossie["caso"]["id"]],
            })
        return propostas, fontes_extras

    # 3. Quem mais usou essa chave/conta/telefone?
    if any(k in p_low for k in ("quem", "usou", "chave", "conta", "telefone", "aparece", "mais")):
        texto_restante = pergunta
        termos: list[str] = []
        for regex in (_UUID_REF, _CONTA_REF, _EMAIL_REF, _CPF_CNPJ_REF, _TELEFONE_REF):
            achados = list(regex.finditer(texto_restante))
            if not achados:
                continue
            buf = list(texto_restante)
            for m in achados:
                termos.append(m.group(0))
                for idx in range(m.start(), m.end()):
                    buf[idx] = " "
            texto_restante = "".join(buf)
        if termos:
            for termo in dict.fromkeys(termos):
                props, extras = _consultar_identificador_publico_e_caso(driver, dossie, termo)
                propostas.extend(props)
                fontes_extras |= extras
            return propostas, fontes_extras

    # 4. Pergunta sobre RIF / COAF / pessoas
    if any(k in p_low for k in ("rif", "coaf", "pessoa", "titular", "comunica")):
        if not dossie["rifs"]:
            propostas.append({
                "texto": "Este caso ainda não tem RIF recebido do COAF.",
                "fontes": [dossie["caso"]["id"]],
            })
            return propostas, fontes_extras
        for rif in dossie["rifs"]:
            pessoas = sorted(p for p in (rif["pessoas"] or []) if p)
            contas = sorted(set(rif["contas_titulares"] or []) | set(rif["contas_contrapartes"] or []))
            coms = rif["comunicacoes"] or []
            propostas.append({
                "texto": (
                    f"RIF {rif['id']}: {len(coms)} comunicação(ões), "
                    f"{len(pessoas)} pessoa(s) ({', '.join(pessoas) or 'não informadas'}), "
                    f"contas {', '.join(contas) or 'nenhuma'}. {rif.get('aviso') or ''}"
                ).strip(),
                "fontes": [rif["id"], *coms],
            })
        return propostas, fontes_extras

    # 5. Resumo geral do caso
    caso = dossie["caso"]
    propostas.append({
        "texto": (
            f"Caso {caso['id']} está no estado '{caso['estado']}' com {len(dossie['bos'])} BO(s), "
            f"{len(dossie['ligacoes'])} ligação(ões), {len(dossie['rifs'])} RIF(s), "
            f"{len(dossie['pedidos_judiciais'])} pedido(s) judicial(is) e "
            f"{len(dossie['transferencias'])} transferência(s) em extrato."
        ),
        "fontes": [caso["id"], *[b["id"] for b in dossie["bos"]]],
    })
    return propostas, fontes_extras


def perguntar_no_caso(
    driver: Driver,
    caso_id: str,
    pergunta: str,
    *,
    autor: str = "investigador",
    propor: Callable[[dict, str], list[dict]] | None = None,
) -> dict:
    """Responde a uma pergunta dentro do caso com conferência obrigatória de fontes e histórico `:Conversa`."""
    if not pergunta or not pergunta.strip():
        raise ValueError("pergunta não pode ser vazia")
    if not autor.strip():
        raise ValueError("autor não pode ser vazio")

    dossie = carregar_dossie_caso(driver, caso_id)
    if dossie is None:
        raise LookupError(f"caso '{caso_id}' não encontrado")

    fontes_extras: set[str] = set()
    if propor is not None:
        propostas = propor(dossie, pergunta.strip())
        modo = "proposta_externa"
    else:
        propostas, fontes_extras = _propor_resposta_deterministica(driver, dossie, pergunta.strip())
        modo = "deterministico"

    afirmacoes, descartadas = conferir_afirmacoes(propostas, dossie, fontes_extras=fontes_extras)
    resposta_texto = (
        " ".join(a["texto"] for a in afirmacoes)
        if afirmacoes
        else "Não há fontes verificadas neste caso suficientes para sustentar uma resposta."
    )
    fontes_usadas = sorted({f for a in afirmacoes for f in a["fontes"]})
    conversa_id = f"CONV-{uuid.uuid4().hex[:12]}"
    agora = _agora()

    with driver.session() as sessao:
        sessao.run(
            "MATCH (c:Caso {id: $caso_id}) "
            "CREATE (cv:Conversa {id: $cid, autor: $autor, pergunta: $pergunta, "
            "resposta: $resposta, fontes: $fontes, descartadas: $n_desc, "
            "alertas_injecao: $n_inj, modo: $modo, em: $agora}) "
            "CREATE (c)-[:TEM]->(cv)",
            caso_id=caso_id,
            cid=conversa_id,
            autor=autor.strip(),
            pergunta=pergunta.strip(),
            resposta=resposta_texto,
            fontes=fontes_usadas,
            n_desc=len(descartadas),
            n_inj=len(dossie["alertas_injecao"]),
            modo=modo,
            agora=agora,
        )

    return {
        "conversa_id": conversa_id,
        "caso_id": caso_id,
        "pergunta": pergunta.strip(),
        "resposta": resposta_texto,
        "afirmacoes": afirmacoes,
        "descartadas": descartadas,
        "fontes_usadas": fontes_usadas,
        "alertas_injecao": dossie["alertas_injecao"],
        "modo": modo,
        "em": agora,
    }


def listar_conversas_caso(driver: Driver, caso_id: str, limite: int = 50) -> list[dict] | None:
    with driver.session() as sessao:
        existe = sessao.run("MATCH (c:Caso {id: $id}) RETURN c.id AS id", id=caso_id).single()
        if existe is None:
            return None
        return [
            dict(r) for r in sessao.run(
                "MATCH (c:Caso {id: $id})-[:TEM]->(cv:Conversa) "
                "RETURN cv.id AS id, cv.autor AS autor, cv.pergunta AS pergunta, "
                "cv.resposta AS resposta, cv.fontes AS fontes, cv.descartadas AS descartadas, "
                "cv.alertas_injecao AS alertas_injecao, cv.modo AS modo, cv.em AS em "
                "ORDER BY cv.em DESC, cv.id DESC LIMIT $limite",
                id=caso_id,
                limite=limite,
            )
        ]


# ---------------- 2. Próximo passo (somente leitura) ----------------

def sugerir_proximo_passo(driver: Driver, caso_id: str) -> dict | None:
    """Lê o estado e os registros do caso e sugere o próximo passo sem alterar o caso."""
    dossie = carregar_dossie_caso(driver, caso_id)
    if dossie is None:
        return None

    caso = dossie["caso"]
    estado = caso["estado"]
    sugestoes: list[dict] = []

    # Verifica BOs novos que entraram na rede depois do último pedido de RIF.
    if dossie["pedidos_rif"]:
        ultimo_rif = dossie["pedidos_rif"][-1]
        medidas_ant = set(ultimo_rif.get("medidas_anteriores") or [])
        bos_novos = sorted(b["id"] for b in dossie["bos"] if b["id"] not in medidas_ant)
        if bos_novos:
            sugestoes.append({
                "acao": "revisar_bos_novos",
                "mensagem": f"{len(bos_novos)} BO(s) novo(s) na rede desde o pedido de RIF {ultimo_rif['id']}: {', '.join(bos_novos)}.",
                "fontes": [ultimo_rif["id"], *bos_novos],
            })

    mapa_estado = {
        "triagem": ("confirmar_rede", "Revisar as ligações e travas da rede e avançar o caso para 'rede_confirmada'."),
        "rede_confirmada": ("pedir_rif", "Montar e enviar o pedido de RIF ao COAF para os identificadores da rede."),
        "rif_pedido": ("acompanhar_rif", "Aguardar retorno do COAF ou complementar o pedido com novos identificadores."),
        "rif_recebido": ("pedir_ao_juiz", "Revisar o rascunho de pedido de quebra de sigilo com as contas da rede e do RIF."),
        "pedido_ao_juiz": ("aguardar_decisao", "Acompanhar decisão judicial ou reapresentar fundamentação se indeferido."),
        "ordem_deferida": ("ingerir_extrato", "Solicitar ou importar o extrato bancário dentro das contas e período deferidos."),
        "extrato_recebido": ("relatorio_final", "Revisar o rascunho do relatório final com o caminho do dinheiro confirmado."),
        "relatorio_final": ("encerrar", "Relatório final concluído; revisar e arquivar quando encerrado."),
        "arquivado": ("nenhuma", "Caso arquivado; nenhuma diligência pendente."),
    }
    acao, msg = mapa_estado.get(estado, ("revisar", "Revisar estado atual do caso."))
    if estado == "rif_pedido" and dossie["pedidos_rif"]:
        ultimo_prif = dossie["pedidos_rif"][-1]
        if ultimo_prif.get("status") in ("nada_encontrado", "recusado"):
            acao = "complementar_ou_reavaliar_rif"
            msg = (
                f"O COAF já respondeu ao pedido {ultimo_prif['id']} com status '{ultimo_prif['status']}'; "
                "complementar os alvos ou seguir com os elementos do caso."
            )
    elif estado == "pedido_ao_juiz" and dossie["pedidos_judiciais"]:
        ultimo_pj = dossie["pedidos_judiciais"][-1]
        if ultimo_pj.get("deferido") is False:
            acao = "reapresentar_pedido_judicial"
            msg = (
                f"O pedido judicial {ultimo_pj['id']} foi indeferido; revisar a justificativa do juiz "
                "e reapresentar a fundamentação."
            )
    fontes_principais = [caso["id"]]
    if dossie["pedidos_rif"]:
        fontes_principais.append(dossie["pedidos_rif"][-1]["id"])
    if dossie["rifs"]:
        fontes_principais.append(dossie["rifs"][-1]["id"])
    if dossie["pedidos_judiciais"]:
        fontes_principais.append(dossie["pedidos_judiciais"][-1]["id"])

    sugestoes.insert(0, {"acao": acao, "mensagem": msg, "fontes": fontes_principais})

    return {
        "caso_id": caso["id"],
        "estado_atual": estado,
        "proximo_passo": sugestoes[0],
        "sugestoes": sugestoes,
        "alertas_injecao": dossie["alertas_injecao"],
    }


# ---------------- 3. Rascunhos (RIF, juiz, relatório final) ----------------

def gerar_rascunho(
    driver: Driver,
    caso_id: str,
    tipo: str,
    *,
    propor: Callable[[dict, str], dict] | None = None,
) -> dict:
    """Gera rascunho verificado (RIF, pedido ao juiz ou relatório final) para revisão do investigador."""
    if tipo not in TIPOS_RASCUNHO:
        raise ValueError(f"tipo de rascunho inválido '{tipo}'; use {', '.join(TIPOS_RASCUNHO)}")

    dossie = carregar_dossie_caso(driver, caso_id)
    if dossie is None:
        raise LookupError(f"caso '{caso_id}' não encontrado")

    if propor is not None:
        proposta = propor(dossie, tipo)
    else:
        proposta = _montar_rascunho_deterministico(dossie, tipo)

    return conferir_rascunho(
        proposta, dossie, permitir_contas_extrato=(tipo == "relatorio_final")
    )


def _montar_rascunho_deterministico(dossie: dict, tipo: str) -> dict:
    caso = dossie["caso"]
    bo_ids = [b["id"] for b in dossie["bos"]]
    datas = sorted(b["registrado_em"] for b in dossie["bos"] if b.get("registrado_em"))
    periodo = f"{datas[0]} a {datas[-1]}" if datas else "não informado"

    citacoes = [
        {"bo": c["bo"], "trecho": c["trecho"]}
        for c in dossie["citacoes"]
        if c.get("trecho") and not c["generico"]
    ][:10]

    if tipo == "rif":
        contas = [
            {"conta": ct, "origem": "rede", "justificativa": "Conta citada nos BOs da rede."}
            for ct in dossie["contas_rede"]
        ]
        afirmacoes = [
            {
                "texto": (
                    f"Solicita-se Relatório de Inteligência Financeira (RIF) para o caso {caso['id']} "
                    f"({len(bo_ids)} BO(s) no período de {periodo}), envolvendo "
                    f"{len(dossie['contas_rede'])} conta(s) e {len(dossie['chaves_rede'])} chave(s) Pix."
                ),
                "fontes": [caso["id"], *bo_ids],
                "trechos": citacoes[:4],
            }
        ]
        return {
            "tipo": tipo,
            "titulo": f"Rascunho de pedido de RIF — {caso['titulo']}",
            "contas": contas,
            "citacoes": citacoes,
            "afirmacoes": afirmacoes,
            "fontes": [caso["id"], *bo_ids],
        }

    if tipo == "juiz":
        contas_rede_set = set(dossie["contas_rede"])
        contas = []
        for ct in dossie["contas_permitidas"]:
            origem = "rede" if ct in contas_rede_set else "rif"
            just = (
                "Conta citada diretamente nos BOs do caso."
                if origem == "rede"
                else "Conta apontada no RIF deste caso (inteligência financeira)."
            )
            contas.append({"conta": ct, "origem": origem, "justificativa": just})

        afirmacoes = [
            {
                "texto": (
                    f"Pedido de quebra de sigilo bancário para {len(contas)} conta(s) específica(s) "
                    f"vinculada(s) ao caso {caso['id']} ({len(bo_ids)} BO(s), período {periodo})."
                ),
                "fontes": [caso["id"], *bo_ids],
                "trechos": citacoes[:4],
            }
        ]
        fontes = [caso["id"], *bo_ids]
        for rif in dossie["rifs"]:
            afirmacoes.append({
                "texto": (
                    f"O RIF {rif['id']} consolidou {len(rif['comunicacoes'] or [])} comunicação(ões) "
                    f"e apontou contraparte(s) {', '.join(rif['contas_contrapartes'] or []) or 'nenhuma'} "
                    f"(relatório de inteligência, não é prova)."
                ),
                "fontes": [rif["id"]],
            })
            fontes.append(rif["id"])
        return {
            "tipo": tipo,
            "titulo": f"Rascunho de pedido judicial — {caso['titulo']}",
            "contas": contas,
            "citacoes": citacoes,
            "afirmacoes": afirmacoes,
            "fontes": fontes,
        }

    # relatorio_final
    todas_contas = sorted(set(dossie["contas_permitidas"]) | set(dossie["contas_extrato"]))
    contas = [
        {
            "conta": ct,
            "origem": (
                "rede" if ct in dossie["contas_rede"]
                else ("rif" if ct in dossie["contas_rif"] else "extrato")
            ),
        }
        for ct in todas_contas
    ]
    fontes = [caso["id"], *bo_ids]
    afirmacoes = [
        {
            "texto": (
                f"Relatório final do caso {caso['id']}: rede com {len(bo_ids)} BO(s) "
                f"({periodo}) e {len(dossie['ligacoes'])} ligação(ões) verificada(s)."
            ),
            "fontes": [caso["id"], *bo_ids],
            "trechos": citacoes[:4],
        }
    ]
    for rif in dossie["rifs"]:
        afirmacoes.append({
            "texto": f"Inteligência do COAF ({rif['id']}): {len(rif['comunicacoes'] or [])} comunicação(ões) analisadas.",
            "fontes": [rif["id"]],
        })
        fontes.append(rif["id"])
    for pj in dossie["pedidos_judiciais"]:
        status_dec = "deferida" if pj["deferido"] else "indeferida"
        afirmacoes.append({
            "texto": f"Ordem judicial {pj['id']} ({pj['inquerito']}): {status_dec} para {len(pj['contas_deferidas'] or [])} conta(s).",
            "fontes": [pj["id"]],
        })
        fontes.append(pj["id"])
    if dossie["transferencias"]:
        total_geral = round(sum(float(t["valor"]) for t in dossie["transferencias"]), 2)
        origens_ord = sorted({t["origem"] for t in dossie["transferencias"] if t.get("origem")})
        afirmacoes.append({
            "texto": (
                f"Extratos bancários autorizados confirmaram {len(dossie['transferencias'])} transferência(s) "
                f"entre contas, somando R$ {total_geral:.2f}."
            ),
            "fontes": origens_ord or [caso["id"]],
        })
    return {
        "tipo": tipo,
        "titulo": f"Rascunho de relatório final — {caso['titulo']}",
        "contas": contas,
        "citacoes": citacoes,
        "afirmacoes": afirmacoes,
        "fontes": fontes,
    }


# ---------------- 4. Sugestão de triagem ----------------

def sugerir_triagem(driver: Driver) -> dict:
    """Sugere a ordem da fila de triagem com explicação e fontes; a ordem final é do investigador."""
    fila = casos.listar_triagem(driver)
    itens = []
    for pos, rede in enumerate(fila, 1):
        rede_id = rede["id"]
        valor = rede.get("valor_total") or 0.0
        ultimo = rede.get("ultimo")
        itens.append({
            "posicao_sugerida": pos,
            "rede_id": rede_id,
            "bos": rede["bos"],
            "valor_total": valor,
            "ultimo_bo": ultimo,
            "justificativa": (
                f"Rede {rede_id} reúne {rede['bos']} BO(s), valor citado de R$ {valor:.2f} "
                f"e último registro em {ultimo or 'data não informada'}."
            ),
            "fontes": [rede_id],
        })
    return {
        "aviso": "Ordem sugerida pelo agente com base em número de BOs, valor e recência; a decisão final é do investigador.",
        "itens": itens,
    }
