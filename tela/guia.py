"""A barra "próximo passo", no topo de toda página.

Quem abre a plataforma pela primeira vez (um jurado) vê em que passo está e tem um botão
que leva até ele. A demonstração mostra o Rastro trabalhando: a assinatura do juiz é simulada
ali mesmo, sem trocar de perfil (o perfil Juiz continua no menu).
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


def _rodar_lote():
    with st.status("O Rastro está lendo os BOs de hoje...", expanded=False) as status:
        estado.processar_lote(bool(st.session_state.get("ao_vivo")), st.write)
        status.update(label="Lote lido.", state="complete", expanded=False)
    estado.avisar(estado.resumo_do_lote())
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
    nav.ir_depois("pedidos", "Polícia", None)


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
    r = estado.resumo(g) if g else None

    if n == 0:
        titulo = f"Ler os {len(ss.lote)} BOs de hoje"
        texto = f"São {len(ss.lote)} BOs novos. Um é o da Ana: R$ 800 num falso anúncio de moto."
        botao, acao = "Rodar o Rastro no lote de hoje", "lote"
    elif n == 1:
        titulo = f"A Ana não está sozinha: {r['vitimas']} vítimas"
        texto = (f"O BO da Ana não está sozinho: {r['vitimas']} vítimas e {reais(r['prejuizo'])}, "
                 "ligadas pelas mesmas contas.")
        botao, acao = "Abrir a rede da Ana", ("dossie", None, "Mapa")
    elif n == 2:
        titulo = "Pedir o RIF ao COAF"
        texto = "O banco já avisou o COAF sobre essas contas. O pedido sai pronto da rede."
        botao, acao = "Ir para o pedido de RIF", ("dossie", None, ABA_RIF)
    elif n == 3:
        rif = ss.rifs[g["grupo_id"]].get("rif")
        novas = [c for c in rif["contrapartes_principais"] if c["conta_id"] not in g.get("contas", [])] if rif else []
        titulo = "Pedir o extrato ao juiz"
        texto = (f"O RIF apontou {len(novas)} conta que nenhum BO citava." if novas
                 else "O pedido ao juiz sai com as contas da rede.")
        botao, acao = "Preparar o pedido ao juiz", ("dossie", None, ABA_PEDIDO)
    elif n == 4:
        titulo = "O juiz decide"
        texto = "O extrato fica trancado até o juiz assinar."
        botao, acao = "Assinatura do juiz (simulada)", "juiz"
    elif n == 5:
        titulo = "Abrir o cofre"
        texto = "O juiz assinou. Só saem as contas autorizadas."
        botao, acao = "Ir para o cofre", ("pedidos", "Polícia", None)
    else:
        titulo = "Pronto"
        texto = "Do BO de R$ 800 até a conta central que nenhum BO citava. Tudo ficou registrado."
        botao, acao = "Ver a auditoria", ("auditoria", None, None)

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
        if acao == "lote":
            if dir_.button(botao, type="primary", key="guia_botao", width="stretch"):
                _rodar_lote()
            return
        if acao == "juiz":
            dir_.button(botao, type="primary", key="guia_botao", width="stretch", on_click=_assinar_simulado)
            return
        destino, perfil, aba = acao
        ja_aqui = destino == pagina_atual and (aba is None or ss.get("aba_dossie") == aba)
        if ja_aqui:
            dir_.markdown('<p class="rs-prox-aqui">Logo abaixo <i>↓</i></p>', unsafe_allow_html=True)
        else:
            dir_.button(botao, type="primary", key="guia_botao", width="stretch",
                        on_click=nav.ir_depois, args=(destino, perfil, aba))
