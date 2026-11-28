"""Jornada da demonstração pelo app real, sem API nem servidor do Streamlit."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from tela import motor


APP = Path(__file__).resolve().parents[1] / "app.py"


def _sem_excecao(app):
    assert not app.exception, [erro.message for erro in app.exception]


def _clicar(app, chave):
    app.button(key=chave).click().run()
    _sem_excecao(app)


@pytest.mark.skipif(
    not hasattr(motor, "pedir_rif"),
    reason="A jornada RIF depende da atualização da plataforma do P4.",
)
def test_do_lote_ao_cofre_com_rif_juiz_e_auditoria(monkeypatch):
    monkeypatch.setenv("RASTRO_TELA", "exemplo")
    monkeypatch.setenv("RASTRO_MODO", "replay")
    monkeypatch.setattr(motor, "tem_chave", lambda: False)

    app = AppTest.from_file(str(APP), default_timeout=20).run()
    _sem_excecao(app)
    assert "BO-0001" not in app.session_state["lidos"]

    # O guia lê o lote e abre a rede que contém o BO da Ana.
    _clicar(app, "guia_botao")
    assert "BO-0001" in app.session_state["lidos"]
    assert not app.session_state["erros"]
    rede = next(g for g in app.session_state["redes"] if "BO-0001" in g["itens"])
    gid = rede["grupo_id"]
    _clicar(app, "guia_botao")

    _clicar(app, f"rif_{gid}")
    resposta = app.session_state["rifs"][gid]
    assert resposta["status"] == "rif"
    assert resposta["rif"]["contrapartes_principais"]
    _clicar(app, f"abrir_rif_{gid}")
    assert gid in app.session_state["rif_aberto"]

    _clicar(app, f"enviar_{gid}")
    pedido = app.session_state["pedidos"][0]
    pid = pedido["id"]
    assert pedido["status"] == "pendente"
    assert set(pedido["pedido"]["contas"]) <= set(pedido["permitidas"])

    # Exercita também a decisão pelo perfil Juiz, além do atalho do guia.
    app.selectbox(key="perfil").select("Juiz").run()
    _sem_excecao(app)
    _clicar(app, f"assinar_{pid}")
    assert app.session_state["pedidos"][0]["status"] == "assinado"

    _clicar(app, "guia_botao")
    _clicar(app, f"abrir_{pid}")
    pedido = app.session_state["pedidos"][0]
    assert pedido["extratos"]
    assert {e["conta_id"] for e in pedido["extratos"]} <= set(pedido["pedido_assinado"]["contas"])

    _clicar(app, f"alterar_{pid}")
    assert any("Cofre recusou" in erro.value for erro in app.error)

    _clicar(app, "guia_botao")
    next(botao for botao in app.button if botao.label == "Verificar a cadeia").click().run()
    _sem_excecao(app)
    assert any("Cadeia íntegra" in aviso.value for aviso in app.success)

    _clicar(app, "recomecar")
    assert not app.session_state["pedidos"]
    assert not app.session_state["rifs"]
    assert not app.session_state["lidos_hoje"]
