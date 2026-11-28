"""Rastro: a plataforma do investigador. Rodar: python -m streamlit run app.py"""


from pathlib import Path

import streamlit as st

st.set_page_config(page_title="Rastro", page_icon=str(Path(__file__).parent / "tela" / "logo.png"), layout="wide",
                   initial_sidebar_state="auto")

from tela import analise, banco_grafo, dados, estado, guia, investigacao, motor, nav, outros, policia, visual  # noqa: E402

visual.estilo()
dados.preparar()
estado.iniciar()
ss = st.session_state
PAGINAS = [
    (investigacao.pagina, "Investigação", ":material/play_circle:", "entrada"),
]
CONSULTA = [
    (policia.caixa_entrada, "BOs do dia", ":material/inbox:", "bos"),
    (policia.redes, "Redes", ":material/hub:", "redes"),
    (policia.dossie, "Dossiê da rede", ":material/folder_open:", "dossie"),
    (policia.pedidos, "Pedidos e cofre", ":material/lock:", "pedidos"),
    (analise.bo, "Ver um BO", ":material/description:", "bo"),
]
COMUNS = [
    (outros.auditoria, "Auditoria", ":material/receipt_long:", "auditoria"),
    (outros.placar, "Como medimos", ":material/bar_chart:", "placar"),
]

paginas = []
for lista in (PAGINAS, CONSULTA, COMUNS):
    for fn, titulo, icone, url in lista:
        nav.PAGINAS[url] = st.Page(fn, title=titulo, icon=icone, url_path=url, default=(url == "entrada"))
        paginas.append(nav.PAGINAS[url])

# A plataforma é da polícia. Banco, COAF e juiz aparecem simulados dentro do fluxo, sem trocar de perfil.
navegacao = st.navigation(paginas, position="hidden")
aqui = navegacao.url_path or "entrada"

destino = ss.pop("_ir", None)
if destino and destino != aqui:
    st.switch_page(nav.PAGINAS[destino])

with st.sidebar:
    st.markdown('<div class="rs-lado-marca"><div class="rs-lado-linha"><svg class="rs-logo" viewBox="0 0 32 32" aria-hidden="true"><rect width="32" height="32" rx="8" fill="#ffe14d"/><path d="M8.6 22.6V6.6h6c3.3 0 5.3 2 5.3 4.8s-2 4.8-5.3 4.8H8.6M14.2 16.2l5.2 6.3" fill="none" stroke="#1b1c1f" stroke-width="3.4" stroke-linecap="round" stroke-linejoin="round"/><circle cx="22.3" cy="26" r="1.7" fill="#1b1c1f"/><circle cx="25.1" cy="29.3" r="1.15" fill="#1b1c1f" opacity=".75"/></svg><b>Rastro</b></div><span>Plataforma do investigador</span></div>',
                unsafe_allow_html=True)
    st.markdown('<div class="rs-lado-rot">Investigação</div>', unsafe_allow_html=True)
    for _, titulo, icone, url in PAGINAS:
        st.page_link(nav.PAGINAS[url], label=titulo, icon=icone)
    st.markdown('<div class="rs-lado-rot">Consultar</div>', unsafe_allow_html=True)
    for _, titulo, icone, url in CONSULTA:
        st.page_link(nav.PAGINAS[url], label=titulo, icon=icone)
    st.markdown('<div class="rs-lado-rot">Controle</div>', unsafe_allow_html=True)
    for _, titulo, icone, url in COMUNS:
        st.page_link(nav.PAGINAS[url], label=titulo, icon=icone)
    st.markdown('<div class="rs-lado-pe">Dados 100% sintéticos. Bancos fictícios. COAF, SEI-C, Sisbajud e MED 2.0 '
                'simulados.</div>', unsafe_allow_html=True)
    st.button("Recomeçar a demonstração", on_click=guia.recomecar, width="stretch", key="recomecar",
              icon=":material/restart_alt:")
    with st.expander("O que está ligado"):
        st.caption(f"Dados: modo {dados.modo()}")
        if banco_grafo.ligado():
            st.caption(f"BOs: {banco_grafo.FONTE['bos']}. Leitura: {banco_grafo.FONTE['leitura']}. "
                       f"Redes: {banco_grafo.FONTE['redes']}.")
            if banco_grafo.FONTE["aviso"]:
                st.caption(banco_grafo.FONTE["aviso"])
        for rotulo, mod, fn in (("Leitor de BOs", "rastro.policia", "ler_bo"), ("Redes", "rastro.policia", "montar_redes"),
                                ("Agente do grafo", "rastro.policia.agente", "analisar"),
                                ("COAF simulado", "rastro.coaf", "pedir_rif"), ("Cofre", "rastro.hub.cofre", "abrir"),
                                ("Log", "rastro.hub.log", "registrar")):
            st.caption(f"{rotulo}: {motor.origem(mod, fn)}")
        st.caption("Chave da API: " + ("presente" if motor.tem_chave() else "ausente, usa as leituras gravadas"))

aviso = ss.pop("_aviso", None)
if aviso:
    st.toast(aviso, icon=":material/check_circle:")

if aqui == "dossie":
    ss.viu_rede = True
guia.faixa(aqui)

navegacao.run()
