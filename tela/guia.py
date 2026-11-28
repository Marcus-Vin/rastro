"""A barra "próximo passo", no topo de toda página.

Quem abre a plataforma pela primeira vez (um jurado) vê em que passo está e tem um botão
que faz o passo. O processo inteiro acontece na página Investigação; em outra página, o botão
faz o passo e volta para lá. A assinatura do juiz é simulada ali mesmo.
"""

import html

import streamlit as st

from tela import estado, motor, nav
from tela.visual import reais

PASSOS = ["Ler o lote do dia", "Ver a rede da Ana", "Pedir o RIF ao COAF", "Pedir ao juiz", "Juiz decide",
          "Abrir o cofre"]
ABA_RIF = "Pedido de RIF ao COAF"
ABA_PEDIDO = "Pedido ao juiz"


def _rede_principal() -> dict | None:
    return estado.rede_de(estado.ANA) or next(iter(estado.redes_ordenadas()), None)


def atual() -> int:
    ss = st.session_state
    if estado.ANA in estado.pendentes():
        return 0
    g = _rede_principal()
    if not g:
        return 0
    if not ss.get("viu_rede"):
        return 1
    if ss.rifs.get(g["grupo_id"], {}).get("status") in (None, "recusado"):
        return 2
    pedidos = [p for p in ss.pedidos if p["rede"] == g["grupo_id"] and p["status"] != "negado"]
    if not pedidos:
        return 3
    p = pedidos[-1]
    if p["status"] == "pendente":
        return 4
    if not p.get("extratos"):
        return 5
    return 6


def _rodar_lote(voltar: bool = False):
    with st.status("O Rastro está lendo os BOs de hoje...", expanded=False) as status:
        estado.processar_lote(bool(st.session_state.get("ao_vivo")), st.write)
        status.update(label="Lote lido.", state="complete", expanded=False)
    estado.avisar(estado.resumo_do_lote())
    if voltar:
        st.session_state._ir = "entrada"
    st.rerun()


def recomecar():
    for k in list(st.session_state.keys()):
        del st.session_state[k]
    st.session_state._ir = "entrada"


def _assinar_simulado():
    """O juiz assina o pedido pendente (simulado na demonstração), e a polícia vai para o cofre."""
    ss = st.session_state
    p = next((x for x in ss.pedidos if x["status"] == "pendente"), None)
    if not p:
        return
    p["pedido_assinado"] = motor.assinar(p["pedido"])
    p["status"] = "assinado"
    motor.registrar("juiz", "pedido_assinado", f"{p['id']}: {len(p['pedido']['contas'])} contas")
    estado.avisar(f"{p['id']} assinado pelo juiz (simulado).")


def _fazer(passo: int, pagina_atual: str):
    """Faz o passo n direto (o mesmo código dos botões das etapas) e volta para a Investigação."""
    from tela import policia  # aqui dentro: a policia importa o guia
    ss = st.session_state
    g = _rede_principal()
    if passo == 1:
        ss.viu_rede = True
    elif passo == 2:
        policia.pedir_rif(g)
    elif passo == 3:
        policia.enviar_ao_juiz(g)
    elif passo == 4:
        _assinar_simulado()
    elif passo == 5:
        p = next((x for x in reversed(ss.pedidos) if x["rede"] == g["grupo_id"] and x["status"] == "assinado"), None)
        if p:
            policia.abrir_cofre(p)
    if pagina_atual != "entrada":
        nav.ir_depois("entrada")


def _botao_do_passo(n: int, g: dict | None) -> str:
    """A chave do botão que faz o passo n, para ele pulsar na tela."""
    ss = st.session_state
    pedido = ss.pedidos[0]["id"] if ss.pedidos else ""
    if not g:
        return ""
    return {2: f"rif_{g['grupo_id']}", 3: f"enviar_{g['grupo_id']}", 5: f"abrir_{pedido}"}.get(n, "")


def faixa(pagina_atual: str):
    """Uma linha só: em que passo a demonstração está, o que fazer e o botão que leva lá."""
    ss = st.session_state
    n = atual()
    g = _rede_principal()
    sem_conta = False
    r = estado.resumo(g) if g else None

    if n == 0:
        titulo = f"Ler os {len(ss.lote)} BOs de hoje"
        botao = "Rodar o Rastro no lote de hoje"
    elif n == 1:
        titulo = f"A Ana não está sozinha: {r['vitimas']} vítimas e {reais(r['prejuizo'])}"
        botao = "Seguir com a rede da Ana"
    elif n == 2:
        titulo = "Pedir o RIF ao COAF"
        botao = "Pedir o RIF ao COAF"
    elif n == 3:
        rif = ss.rifs[g["grupo_id"]].get("rif")
        novas = [c for c in rif["contrapartes_principais"] if c["conta_id"] not in g.get("contas", [])] if rif else []
        titulo = ("Pedir o extrato ao juiz: o RIF apontou uma conta que nenhum BO citava" if novas
                  else "Pedir o extrato ao juiz")
        botao = "Enviar o pedido ao juiz"
        from tela import policia  # aqui dentro: a policia importa o guia
        if not policia._contas_possiveis(g)[1]:
            # Rede só com chave Pix e sem RIF: não há conta para pedir ao juiz, e o botão não faria nada.
            sem_conta = True
            titulo = (f"A rede {g['grupo_id']} não tem conta para pedir ao juiz: os BOs só citam chaves Pix "
                      "e o COAF não achou nada. Siga com outra rede em Redes")
    elif n == 4:
        titulo = "O juiz decide"
        botao = "Assinatura do juiz (simulada)"
    elif n == 5:
        titulo = "Abrir o cofre"
        botao = "Abrir o cofre"
    else:
        titulo = "Pronto: do BO de R$ 800 até a conta central"
        botao = "Ver a auditoria"

    total = len(PASSOS)
    feito = min(n, total)
    rotulo = "Concluído" if n >= total else f"Passo {n + 1} de {total}"
    alvo = _botao_do_passo(n, g)
    with st.container(key="guia"):
        esq, dir_ = st.columns([5, 2], vertical_alignment="center")
        esq.markdown(f'<div class="rs-prox"><div class="rs-prox-n">{rotulo}<span>'
                     f'<i style="--de:{max(feito - 1, 0) / total:.0%};--ate:{feito / total:.0%}"></i></span></div>'
                     f'<b>{html.escape(titulo)}</b></div>'
                     + (f'<style>.st-key-{alvo} button {{animation: rs-pulso 1.6s ease-out .5s 3;}}</style>' if alvo else ""),
                     unsafe_allow_html=True)
        if n == 0:
            if dir_.button(botao, type="primary", key="guia_botao", width="stretch"):
                _rodar_lote(voltar=pagina_atual != "entrada")
        elif n >= total:
            dir_.button(botao, type="primary", key="guia_botao", width="stretch", on_click=nav.ir_depois,
                        args=("auditoria",), disabled=pagina_atual == "auditoria")
        else:
            dir_.button(botao, type="primary", key="guia_botao", width="stretch", on_click=_fazer,
                        args=(n, pagina_atual), disabled=sem_conta)
