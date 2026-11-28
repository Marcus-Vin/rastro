"""Rastro: a plataforma do investigador. Rodar: python -m streamlit run app.py"""


import streamlit as st

st.set_page_config(page_title="Rastro", page_icon=":material/content_paste_search:", layout="wide",
                   initial_sidebar_state="auto")

from tela import dados, estado, guia, motor, nav, outros, policia, visual  # noqa: E402

visual.estilo()
estado.iniciar()
ss = st.session_state
ss.setdefault("perfil", "Polícia")

PERFIS = {
    "Polícia": [
        (policia.caixa_entrada, "Caixa de entrada", ":material/inbox:", "entrada"),
        (policia.redes, "Redes", ":material/hub:", "redes"),
        (policia.dossie, "Dossiê da rede", ":material/folder_open:", "dossie"),
        (policia.pedidos, "Pedidos e cofre", ":material/lock:", "pedidos"),
    ],
    "Banco": [
        (outros.contas_suspeitas, "Contas suspeitas", ":material/account_balance:", "contas"),
        (outros.contestacoes, "Contestações do MED", ":material/description:", "contestacoes"),
        (outros.comunicacoes_coaf, "Comunicações ao COAF", ":material/outgoing_mail:", "comunicacoes"),
    ],
    "COAF": [
        (outros.base_coaf, "Base de comunicações", ":material/database:", "coaf_base"),
        (outros.pedidos_coaf, "Pedidos pelo SEI-C", ":material/move_to_inbox:", "coaf_pedidos"),
    ],
    "Juiz": [
        (outros.juiz, "Pedidos para decidir", ":material/gavel:", "juiz"),
    ],
}
COMUNS = [
    (outros.auditoria, "Auditoria", ":material/receipt_long:", "auditoria"),
    (outros.placar, "Como medimos", ":material/bar_chart:", "placar"),
]

paginas = []
for lista in list(PERFIS.values()) + [COMUNS]:
    for fn, titulo, icone, url in lista:
        nav.PAGINAS[url] = st.Page(fn, title=titulo, icon=icone, url_path=url, default=(url == "entrada"))
        paginas.append(nav.PAGINAS[url])

# O menu é desenhado à mão na barra lateral: só as páginas do perfil atual aparecem.
navegacao = st.navigation(paginas, position="hidden")
aqui = navegacao.url_path or "entrada"

destino = ss.pop("_ir", None)
if destino and destino != aqui:
    st.switch_page(nav.PAGINAS[destino])

with st.sidebar:
    st.markdown('<div class="rs-lado-marca"><div class="rs-lado-linha"><svg viewBox="0 0 34 34" class="rs-logo" aria-hidden="true"><path d="M20 4A13 13 0 0 1 31.78 11.5Q31.6 12.6 31 13.4L33.3 17.6 31.7 18.6Q32.3 19.4 31.8 20.1Q31.3 20.6 31.5 21.4Q31.7 22.6 31.26 23.5A13 13 0 0 1 20 30Z" fill="#d9a900"/><path d="M20 4A13 13 0 0 1 31.78 11.5Q31.6 12.6 31 13.4L33.3 17.6 31.7 18.6Q32.3 19.4 31.8 20.1Q31.3 20.6 31.5 21.4Q31.7 22.6 31.26 23.5A13 13 0 0 1 20 30Z" fill="#1b1c1f" transform="translate(34 0) scale(-1 1)"/><circle class="pulso" cx="17" cy="19" r="1.5" fill="#d9a900"/></svg><b>Rastro</b></div><span>Plataforma do investigador</span></div>',
                unsafe_allow_html=True)
    st.markdown('<div class="rs-lado-rot">Você está como</div>', unsafe_allow_html=True)
    st.selectbox("Você está como", list(PERFIS), key="perfil", on_change=nav.trocou_perfil,
                 label_visibility="collapsed")
    st.markdown('<div class="rs-lado-rot">Páginas</div>', unsafe_allow_html=True)
    for _, titulo, icone, url in PERFIS[ss.perfil]:
        st.page_link(nav.PAGINAS[url], label=titulo, icon=icone)
    st.markdown('<div class="rs-lado-rot">Para todos</div>', unsafe_allow_html=True)
    for _, titulo, icone, url in COMUNS:
        st.page_link(nav.PAGINAS[url], label=titulo, icon=icone)
    st.markdown('<div class="rs-lado-pe">Dados 100% sintéticos. Bancos fictícios. COAF, SEI-C, Sisbajud e MED 2.0 '
                'simulados.</div>', unsafe_allow_html=True)
    st.button("Recomeçar a demonstração", on_click=guia.recomecar, width="stretch", key="recomecar",
              icon=":material/restart_alt:")
    with st.expander("O que está ligado"):
        st.caption(f"Dados: modo {dados.modo()}")
        for rotulo, mod, fn in (("Leitor de BOs", "rastro.policia", "ler_bo"), ("Redes", "rastro.policia", "montar_redes"),
                                ("COAF simulado", "rastro.coaf", "pedir_rif"), ("Cofre", "rastro.hub.cofre", "abrir"),
                                ("Log", "rastro.hub.log", "registrar")):
            st.caption(f"{rotulo}: {motor.origem(mod, fn)}")
        st.caption("Chave da API: " + ("presente" if motor.tem_chave() else "ausente, usa as leituras gravadas"))

aviso = ss.pop("_aviso", None)
if aviso:
    st.toast(aviso, icon=":material/check_circle:")

if aqui == "dossie":
    ss.viu_rede = True
if ss.perfil != "Banco":  # o guia narra o RIF, e o RIF nunca aparece para o banco
    guia.faixa(aqui)

navegacao.run()
