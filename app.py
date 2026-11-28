"""Rastro: a plataforma do investigador. Rodar: python -m streamlit run app.py"""

import streamlit as st

st.set_page_config(page_title="Rastro", page_icon=":material/content_paste_search:", layout="wide")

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
        (outros.consultas_hub, "Consultas do hub", ":material/sync_lock:", "consultas"),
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
for perfil, lista in PERFIS.items():
    for fn, titulo, icone, url in lista:
        pagina = st.Page(fn, title=titulo, icon=icone, url_path=url, default=(url == "entrada"),
                         visibility="visible" if perfil == ss.perfil else "hidden")
        nav.PAGINAS[url] = pagina
        paginas.append(pagina)
for fn, titulo, icone, url in COMUNS:
    nav.PAGINAS[url] = st.Page(fn, title=titulo, icon=icone, url_path=url)
    paginas.append(nav.PAGINAS[url])

navegacao = st.navigation(paginas, position="top")
aqui = navegacao.url_path or "entrada"

destino = ss.pop("_ir", None)
if destino and destino != aqui:
    st.switch_page(nav.PAGINAS[destino])

# Cabeçalho: o que é, quem você é agora e o que é real.
esq, dir_ = st.columns([3, 2], vertical_alignment="center")
esq.markdown('<div class="rs-marca"><b>Rastro</b><span>Liga BOs de golpe pequenos pelo caminho do dinheiro, '
             'sem que polícia e banco vejam o dado um do outro.</span></div>', unsafe_allow_html=True)
with dir_:
    c1, c2 = st.columns([3, 1], vertical_alignment="center")
    c1.segmented_control("Você está como", list(PERFIS), key="perfil", required=True, on_change=nav.trocou_perfil,
                         label_visibility="collapsed", width="stretch")
    with c2.popover("Sobre", width="stretch"):
        st.markdown("Dados **100% sintéticos**. Sisbajud, SIMBA, DICT e MED 2.0 são simulados.")
        st.caption(f"Dados: modo {dados.modo()}")
        for rotulo, mod, fn in (("Leitor de BOs", "rastro.policia", "ler_bo"), ("Redes", "rastro.policia", "montar_redes"),
                                ("Hub cego", "rastro.hub.psi", "cruzar"), ("Cofre", "rastro.hub.cofre", "abrir"),
                                ("Log", "rastro.hub.log", "registrar")):
            st.caption(f"{rotulo}: {motor.origem(mod, fn)}")
        st.caption("Chave da API: " + ("presente" if motor.tem_chave() else "ausente, usa as leituras gravadas"))

if aqui == "dossie":
    ss.viu_rede = True
guia.faixa(aqui)

navegacao.run()
