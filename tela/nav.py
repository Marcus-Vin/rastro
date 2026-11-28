"""Navegação entre as páginas da plataforma.

Mudar de página num callback e só trocar na próxima execução evita mexer num widget que já foi desenhado.
"""

import streamlit as st

PAGINAS: dict = {}


def ir(nome: str):
    st.switch_page(PAGINAS[nome])


def ir_depois(pagina: str, aba: str | None = None):
    """Para usar em on_click: marca o destino; o app.py troca de página na próxima execução."""
    ss = st.session_state
    if aba:
        ss.aba_dossie = aba
    ss._ir = pagina
