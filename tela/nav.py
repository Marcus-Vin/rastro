"""Navegação entre páginas e perfis.

Todas as páginas ficam registradas (as de outros perfis, ocultas), para que um botão
possa levar direto da polícia ao juiz. Trocar de perfil num callback e só depois mudar
de página evita mexer num widget que já foi desenhado.
"""

import streamlit as st

PAGINAS: dict = {}
INICIO = {"Polícia": "entrada", "Banco": "contas", "COAF": "coaf_base", "Juiz": "juiz"}


def ir(nome: str):
    st.switch_page(PAGINAS[nome])


def ir_depois(pagina: str, perfil: str | None = None, aba: str | None = None):
    """Para usar em on_click: marca o destino; o app.py troca de página na próxima execução."""
    ss = st.session_state
    if perfil:
        ss.perfil = perfil
    if aba:
        ss.aba_dossie = aba
    ss._ir = pagina


def trocou_perfil():
    perfil = st.session_state.get("perfil") or "Polícia"
    st.session_state.perfil = perfil
    st.session_state._ir = INICIO[perfil]
