"""Registro das páginas, para uma página abrir a outra."""

import streamlit as st

PAGINAS: dict = {}


def ir(nome: str):
    st.switch_page(PAGINAS[nome])
