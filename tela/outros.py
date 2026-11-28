"""Páginas de controle: auditoria e placar."""

import pandas as pd
import streamlit as st

from tela import dados, motor
from tela.visual import aviso, topo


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
