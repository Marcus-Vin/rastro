"""Páginas dos perfis Banco e Juiz e as páginas comuns (auditoria e placar)."""

import html

import pandas as pd
import streamlit as st

from tela import dados, motor
from tela.visual import aviso, chip, chips, mostrar_leitura, topo


def _modo_exemplo():
    if dados.modo() == "exemplo":
        aviso("Modo exemplo: dados de saidas/exemplo/, até P1, P2 e P3 gerarem as saídas reais. Tudo é sintético.")


# ---------------- Banco ----------------

def contas_suspeitas():
    topo("Contas suspeitas", "Banco Aurora, Banco Litoral e Banco Serra (fictícios) · sinais de conta laranja, com os pesos à vista")
    _modo_exemplo()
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
    st.caption("Cada sinal ativo soma o seu peso. Corte: nota 3. Nada de caixa-preta: o analista vê por que a conta foi marcada.")


def contestacoes():
    topo("Contestações do MED", "Relatos das vítimas ao banco, lidos pela mesma IA do lado da polícia")
    _modo_exemplo()
    extracao = dados.extracao_banco()
    lista = dados.contestacoes()
    if not lista:
        st.info("Sem contestações ainda: aguardando o corpus (P1).")
        return
    for c in lista[:50]:
        with st.container(border=True):
            chips(chip(c["id"], "neutro"), chip(f"R$ {c['valor']:.2f}".replace(".", ","), "alerta"),
                  chip(f"conta {c['conta_recebedora']}", "neutro"), chip(f"aberta {c['aberta_em']}", "neutro"))
            mostrar_leitura([("contestacao", c["texto"])], extracao.get(c["id"]))


def consultas_hub():
    ss = st.session_state
    topo("Consultas do hub", "O que o banco fica sabendo quando a polícia cruza uma rede")
    _modo_exemplo()
    st.markdown("O banco manda ao hub só os identificadores **cifrados** das suas contas suspeitas. "
                "Ele **não recebe** os BOs, não sabe qual investigação consultou nem **quais** contas bateram.")
    if not ss.consultas_banco:
        st.info("Nenhuma consulta ainda. No perfil Polícia, abra o dossiê de uma rede e consulte o banco pelo hub.")
        return
    for c in reversed(ss.consultas_banco):
        with st.container(border=True):
            st.markdown(f"**{c['em'][11:16]}** · consulta recebida")
            chips(chip(f"{c['enviados']} identificadores do banco enviados, cifrados", "neutro"),
                  chip(f"{c['quantos']} bateram", "azul"), chip("quais: o banco não sabe", "ok"))


# ---------------- Juiz ----------------

def juiz():
    ss = st.session_state
    topo("Pedidos para decidir", "Afastamento de sigilo bancário · fundamentação conta por conta")
    _modo_exemplo()
    if not ss.pedidos:
        st.info("Nenhum pedido. A polícia ainda não mandou nada.")
        return
    for p in reversed(ss.pedidos):
        with st.container(border=True):
            tipo = {"pendente": "alerta", "assinado": "ok", "negado": "perigo"}[p["status"]]
            chips(chip(p["id"], "neutro"), chip(p["status"], tipo), chip(f"{len(p['pedido']['contas'])} contas", "neutro"))
            st.markdown(f'<div class="rs-minuta">{html.escape(p["minuta"])}</div>', unsafe_allow_html=True)
            if p["status"] != "pendente":
                if p["status"] == "assinado":
                    st.caption(f"Assinado (Ed25519): {p['pedido_assinado'].get('assinatura', '')[:48]}…")
                continue
            cols = st.columns(2)
            if cols[0].button("✍️ Assinar", key=f"assinar_{p['id']}", type="primary", width="stretch"):
                p["pedido_assinado"] = motor.assinar(p["pedido"])
                p["status"] = "assinado"
                motor.registrar("juiz", "pedido_assinado", f"{p['id']}: {len(p['pedido']['contas'])} contas")
                st.rerun()
            if cols[1].button("Negar", key=f"negar_{p['id']}", width="stretch"):
                p["status"] = "negado"
                motor.registrar("juiz", "pedido_negado", p["id"])
                st.rerun()


# ---------------- Comum ----------------

def auditoria():
    topo("Auditoria", "Cada ação vira um registro encadeado por hash. Mudar um registro antigo quebra a cadeia.")
    _modo_exemplo()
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
                  "cruzado": "Polícia + banco, pelo hub", "prompt_unico": "Prompt único"}


def placar():
    topo("Como medimos", "Os mesmos dados, quatro sistemas, contra um gabarito com armadilhas")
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
