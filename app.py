"""Rastro: a plataforma do investigador. Rodar: python -m streamlit run app.py"""

import streamlit as st

st.set_page_config(page_title="Rastro", page_icon="🔎", layout="wide")

from tela import dados, estado, motor, nav, outros, policia, visual  # noqa: E402

visual.estilo()
estado.iniciar()

PERFIS = {
    "Polícia": [
        st.Page(policia.caixa_entrada, title="Caixa de entrada", icon="📥", url_path="entrada", default=True),
        st.Page(policia.redes, title="Redes", icon="🕸️", url_path="redes"),
        st.Page(policia.dossie, title="Dossiê da rede", icon="🗂️", url_path="dossie"),
        st.Page(policia.pedidos, title="Pedidos e cofre", icon="🔐", url_path="pedidos"),
    ],
    "Banco": [
        st.Page(outros.contas_suspeitas, title="Contas suspeitas", icon="🏦", url_path="contas", default=True),
        st.Page(outros.contestacoes, title="Contestações do MED", icon="📄", url_path="contestacoes"),
        st.Page(outros.consultas_hub, title="Consultas do hub", icon="🔒", url_path="consultas"),
    ],
    "Juiz": [
        st.Page(outros.juiz, title="Pedidos para decidir", icon="⚖️", url_path="juiz", default=True),
    ],
}
COMUNS = [
    st.Page(outros.auditoria, title="Auditoria", icon="🧾", url_path="auditoria"),
    st.Page(outros.placar, title="Como medimos", icon="📊", url_path="placar"),
]

with st.sidebar:
    st.markdown("## 🔎 Rastro")
    st.caption("Liga golpes pequenos numa rede só, sem que polícia e banco vejam o dado um do outro.")
    perfil = st.radio("Você é", list(PERFIS), horizontal=True, key="perfil")
    pendentes = [p for p in st.session_state.pedidos if p["status"] == "pendente"]
    if pendentes and perfil != "Juiz":
        st.info(f"{len(pendentes)} pedido(s) aguardando o juiz.")

for pagina in PERFIS["Polícia"]:
    nav.PAGINAS[pagina.url_path] = pagina

navegacao = st.navigation({perfil: PERFIS[perfil], "Para todos": COMUNS})

with st.sidebar:
    st.divider()
    st.caption("Dados 100% sintéticos. Sisbajud, SIMBA, DICT e MED 2.0 simulados.")
    with st.expander("Peças conectadas"):
        st.caption(f"Dados: modo {dados.modo()}")
        for rotulo, mod, fn in (("Leitor de BOs", "rastro.policia", "ler_bo"), ("Redes", "rastro.policia", "montar_redes"),
                                ("Hub cego", "rastro.hub.psi", "cruzar"), ("Cofre", "rastro.hub.cofre", "abrir"),
                                ("Log", "rastro.hub.log", "registrar")):
            st.caption(f"{rotulo}: {motor.origem(mod, fn)}")
        st.caption("Chave da API: " + ("presente" if motor.tem_chave() else "ausente (replay)"))

navegacao.run()
