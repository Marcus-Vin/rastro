"""Páginas dos perfis Banco, COAF e Juiz e as páginas comuns (auditoria e placar)."""

import html

import pandas as pd
import streamlit as st

from tela import dados, estado, motor
from tela.visual import aviso, chip, chips, mostrar_leitura, selo, topo


def _modo_exemplo():
    if dados.modo() == "exemplo":
        aviso("Modo exemplo: dados de saidas/exemplo/, até P1, P2 e P3 gerarem as saídas reais. Tudo é sintético.")


# ---------------- Banco ----------------

def contas_suspeitas():
    topo("Contas suspeitas", "Sinais de conta laranja, com o peso de cada um.")
    contas = sorted(dados.banco_suspeitas(), key=lambda c: c["nota"], reverse=True)
    if not contas:
        st.info("Sem contas ainda: aguardando o Rastro Banco (P3).")
        return
    for c in contas:
        with st.container(border=True):
            cols = st.columns([4, 1])
            cols[0].markdown(f"**{c['conta_id']}** · {c['banco']} · {c['titular_nome']}")
            cols[0].markdown(" ".join(chip(s["texto"], "alerta" if s["ativo"] else "neutro") for s in c["sinais"]),
                             unsafe_allow_html=True)
            cols[1].markdown(chip("suspeita" if c["suspeita"] else "fora do corte", "perigo" if c["suspeita"] else "ok"),
                             unsafe_allow_html=True)
            cols[1].progress(min(c["nota"] / max(len(c["sinais"]), 1), 1.0), text=f"nota {c['nota']} de {len(c['sinais'])}")
    st.caption("Corte: nota 3.")


def contestacoes():
    topo("Contestações do MED", "Relatos das vítimas ao banco.")
    extracao = dados.extracao_banco()
    lista = dados.contestacoes()
    if not lista:
        st.info("Sem contestações ainda: aguardando o corpus (P1).")
        return
    for c in lista[:50]:
        with st.container(border=True):
            chips(chip(c["id"], "neutro"), chip(f"R$ {c['valor']:.2f}".replace(".", ",")),
                  chip(f"conta {c['conta_recebedora']}", "neutro"), chip(f"aberta {c['aberta_em']}", "neutro"))
            mostrar_leitura([("contestacao", c["texto"])], extracao.get(c["id"]))


def comunicacoes_coaf():
    topo("Comunicações ao COAF", "Contas suspeitas comunicadas.")
    selo()
    st.markdown("O banco comunica e segue em frente. Ele **não fica sabendo** se a comunicação virou RIF, nem qual "
                "investigação pediu. O RIF nunca aparece neste perfil.")
    lista = motor.comunicacoes_do_banco()
    if not lista:
        st.info("Nenhuma comunicação ainda: aguardando o Rastro Banco (P3).")
        return
    for c in lista:
        with st.container(border=True):
            chips(chip(c["id"], "azul"), chip(c["conta_id"]), chip(c["tipo"]), chip(f"comunicada em {c['comunicada_em']}"))
            st.markdown(html.escape(c["descricao"]))


# ---------------- COAF (simulado) ----------------

def _virou_rif() -> set[str]:
    return {cid for r in st.session_state.rifs.values() if r.get("rif") for cid in r["rif"]["comunicacoes"]}


def base_coaf():
    topo("Base de comunicações", "O que os bancos comunicaram.")
    selo()
    base = dados.coaf_comunicacoes()
    viraram = _virou_rif()
    c1, c2, c3 = st.columns(3)
    c1.metric("Comunicações na base", len(base))
    c2.metric("Usadas em algum RIF", len([c for c in base if c["id"] in viraram]))
    c3.metric("No Brasil, em 2024", "1 em 400", help="Cerca de 7,5 milhões de comunicações e 18.762 RIFs (COAF).")
    st.dataframe([{"comunicação": c["id"], "banco": c["banco"], "conta": c["conta_id"], "titular": c["titular_nome"],
                   "tipo": c["tipo"], "em": c["comunicada_em"],
                   "origem": "Rastro Banco" if c.get("origem") == "rastro_banco" else "histórico",
                   "usada em RIF": "sim" if c["id"] in viraram else "parada"} for c in base],
                 hide_index=True, width="stretch")
    st.caption("Sem pedido, a comunicação fica parada.")


def pedidos_coaf():
    ss = st.session_state
    topo("Pedidos pelo SEI-C", "Pedidos da polícia e respostas.")
    selo()
    if not ss.pedidos_rif:
        st.info("Nenhum pedido ainda.")
        return
    for x in reversed(ss.pedidos_rif):
        ped = x["pedido"]
        tipo = {"rif": "ok", "nada_encontrado": "neutro", "recusado": "perigo"}[x["status"]]
        rotulo = {"rif": f"{x['rif_id']} entregue", "nada_encontrado": "nada encontrado",
                  "recusado": "recusado"}[x["status"]]
        with st.container(border=True):
            chips(chip(ped["id"], "azul"), chip(ped["procedimento"].get("numero") or "sem procedimento"),
                  chip(rotulo, tipo), chip(f"{len(ped['alvos'])} alvos"),
                  chip(f"{len(ped['medidas_anteriores'])} BOs analisados antes"))
            st.markdown(html.escape(ped["motivo"] or "sem motivo"))
            if x["status"] == "recusado":
                st.caption(f"Motivo da recusa: {x['motivo']}")


# ---------------- Juiz ----------------

def juiz():
    ss = st.session_state
    topo("Pedidos para decidir", "Afastamento de sigilo bancário.")
    if not ss.pedidos:
        st.info("Nenhum pedido. A polícia ainda não mandou nada.")
        return
    for p in reversed(ss.pedidos):
        with st.container(border=True):
            tipo = {"pendente": "alerta", "assinado": "ok", "negado": "perigo"}[p["status"]]
            chips(chip(p["id"], "neutro"), chip(p["status"], tipo), chip(f"{len(p['pedido']['contas'])} contas", "neutro"))
            st.markdown(f'<div class="rs-minuta">{html.escape(p["minuta"]).replace(chr(10), "&#10;")}</div>', unsafe_allow_html=True)
            if p["status"] != "pendente":
                if p["status"] == "assinado":
                    st.caption(f"Assinado (Ed25519): {p['pedido_assinado'].get('assinatura', '')[:48]}…")
                continue
            cols = st.columns(2)
            if cols[0].button("Assinar", key=f"assinar_{p['id']}", type="primary", width="stretch"):
                p["pedido_assinado"] = motor.assinar(p["pedido"])
                p["status"] = "assinado"
                motor.registrar("juiz", "pedido_assinado", f"{p['id']}: {len(p['pedido']['contas'])} contas")
                estado.avisar(f"{p['id']} assinado.")
                st.rerun()
            if cols[1].button("Negar", key=f"negar_{p['id']}", width="stretch"):
                p["status"] = "negado"
                motor.registrar("juiz", "pedido_negado", p["id"])
                estado.avisar(f"{p['id']} negado.")
                st.rerun()


# ---------------- Comum ----------------

def auditoria():
    topo("Auditoria", "Cada ação registrada, encadeada por hash.")
    eventos = motor.ler_log()
    st.dataframe([{"seq": e["seq"], "quando": e["em"].replace("T", " "), "quem": e["ator"], "ação": e["acao"],
                   "detalhe": e["detalhe"], "hash": e["hash"][:16] + "…"} for e in eventos],
                 hide_index=True, width="stretch")
    cols = st.columns(2)
    if cols[0].button("Verificar a cadeia", type="primary", width="stretch"):
        r = motor.verificar_cadeia(eventos)
        if r["ok"]:
            st.success(f"Cadeia íntegra: {len(eventos)} registros conferidos.")
        else:
            st.error(f"Registro {r['primeiro_adulterado']} foi alterado.")
    if cols[1].button("Simular adulteração (numa cópia)", width="stretch") and len(eventos) >= 2:
        copia = [dict(e) for e in eventos]
        copia[1]["detalhe"] += " (alterado)"
        r = motor.verificar_cadeia(copia)
        st.error(f"Alguém mudou o registro 2 numa cópia do log. A verificação apontou o registro "
                 f"{r['primeiro_adulterado']} como adulterado.")


NOMES_SISTEMAS = {"busca_exata": "Busca exata (sem IA)", "policia": "Só a polícia", "banco": "Só o banco",
                  "cruzado": "Polícia + RIF", "prompt_unico": "Prompt único"}


def placar():
    topo("Como medimos", "Quatro sistemas contra o mesmo gabarito.")
    p = dados.placar()
    if not p:
        st.info("O placar ainda não rodou (P1).")
        return
    if p.get("exemplo"):
        aviso("Números de exemplo, só para desenhar a tela. Os números reais saem do placar do P1.")
    sistemas = p["sistemas"]
    total = sistemas[0]["r1_total"] if sistemas else 0
    df = pd.DataFrame({"sistema": [NOMES_SISTEMAS.get(s["sistema"], s["sistema"]) for s in sistemas],
                       "casos da rede da Ana achados": [s["r1_achadas"] for s in sistemas]}).set_index("sistema")
    st.markdown(f"**Rede da Ana: quantos dos {total} casos (BOs e contestações) cada sistema achou**")
    st.bar_chart(df, horizontal=True, height=260)
    st.dataframe([{"sistema": NOMES_SISTEMAS.get(s["sistema"], s["sistema"]),
                   "acerto": f"{s['acerto']:.0%}", "alcance": f"{s['alcance']:.0%}",
                   "fusões erradas nas armadilhas": s["fusoes_erradas"],
                   "precisão das contas": "—" if s.get("precisao_contas") is None else f"{s['precisao_contas']:.0%}"}
                  for s in sistemas], hide_index=True, width="stretch")
    proj = p.get("projecao")
    if proj:
        st.metric("BOs por ano que viram redes investigáveis (projeção)", f"{proj['bos_em_redes']:,}".replace(",", "."),
                  help=f"{proj['bos_ano']:,} BOs de estelionato por ano × {proj['fracao_em_redes']:.0%} que caíram numa rede certa".replace(",", "."))
    st.caption("Acerto: dos pares juntados, quantos estão certos. Alcance: dos pares que existem, quantos foram achados. "
               "Fusão errada nas armadilhas tem que ser zero.")
