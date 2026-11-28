"""A faixa "o que fazer agora", no topo de toda página.

Quem abre a plataforma pela primeira vez (um jurado) vê em que passo está e tem um botão
que leva até ele, trocando de perfil quando é a vez do juiz.
"""

import html

import streamlit as st

from tela import estado, nav
from tela.visual import reais

PASSOS = ["Ler o lote do dia", "Ver a rede da Ana", "Consultar o banco", "Pedir ao juiz", "Juiz decide",
          "Abrir o cofre"]
ABA_BANCO = "Banco, pelo hub cego"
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
    if g["grupo_id"] not in ss.hub:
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
    with st.status("O Rastro está lendo os BOs de hoje...", expanded=True) as status:
        estado.processar_lote(bool(st.session_state.get("ao_vivo")), st.write)
        status.update(label="Lote lido.", state="complete", expanded=False)
    st.rerun()


def recomecar():
    for k in list(st.session_state.keys()):
        del st.session_state[k]
    st.session_state._ir = "entrada"


def faixa(pagina_atual: str):
    ss = st.session_state
    n = atual()
    g = _rede_principal()
    r = estado.resumo(g) if g else None
    valor_ana = reais(estado.valor_do_bo(estado.ANA)) if estado.ANA in ss.lidos else "R$ 800,00"

    if n == 0:
        texto = (f"Você é investigador(a) de uma delegacia de estelionato. Chegaram {len(ss.lote)} BOs hoje. "
                 "Um deles é o da Ana: R$ 800 num anúncio falso de moto. Sozinho, ele seria arquivado.")
        dica = "Peça ao Rastro para ler o lote: a IA lê cada relato e o código confere cada dado."
        botao, acao = "Rodar o Rastro no lote de hoje", "lote"
    elif n == 1:
        texto = (f"O BO de {valor_ana} da Ana não está sozinho: ele entrou numa rede de {r['vitimas']} vítimas "
                 f"e {reais(r['prejuizo'])}, ligadas pelas mesmas contas e chaves Pix.")
        dica = "Abra a rede e veja por que cada caso está ali. Cada ligação mostra o trecho de onde saiu."
        botao, acao = "Abrir a rede da Ana", ("dossie", None, "Mapa")
    elif n == 2:
        texto = (f"A rede cita {r['contas']} contas. O banco sabe coisas sobre elas que a polícia não sabe, "
                 "mas nenhum dos dois pode mostrar seus dados ao outro.")
        dica = "Consulte o banco pelo hub cego: só identificadores cifrados saem de cada lado."
        botao, acao = "Ir para a consulta ao banco", ("dossie", None, ABA_BANCO)
    elif n == 3:
        resultado = ss.hub[g["grupo_id"]]
        contas = [p for p in resultado["policia_ve"] if p["identificador"].startswith("conta:")]
        extra = sum(p["contestacoes"] for p in contas)
        texto = (f"{len(contas)} contas da rede também estão marcadas no banco, com +{extra} contestações "
                 "que a polícia não tinha. Agora existe base para pedir os extratos.")
        dica = "Prepare o pedido ao juiz: só entram as contas que bateram, cada uma com seus fatos."
        botao, acao = "Preparar o pedido ao juiz", ("dossie", None, ABA_PEDIDO)
    elif n == 4:
        texto = "O pedido foi enviado. O extrato continua trancado até o juiz assinar."
        dica = "Entre como juiz, leia a fundamentação e decida."
        botao, acao = "Entrar como juiz", ("juiz", "Juiz", None)
    elif n == 5:
        texto = "O juiz assinou. A assinatura é digital de verdade: se alguém mudar o pedido, o cofre recusa."
        dica = "Volte como polícia e abra o cofre. Só as contas autorizadas saem."
        botao, acao = "Voltar como polícia e abrir o cofre", ("pedidos", "Polícia", None)
    else:
        texto = ("Pronto. De um BO de R$ 800 que seria arquivado até a conta central que recebe o dinheiro, "
                 "que nenhum BO citava. Cada passo ficou registrado.")
        dica = "Veja a auditoria, ou escreva um BO seu na caixa de entrada e rode de novo."
        botao, acao = "Ver a auditoria", ("auditoria", None, None)

    with st.container(key="guia"):
        passos = "".join(
            f'<span class="{"feito" if i < n else ("atual" if i == n else "")}">{html.escape(p)}</span>'
            for i, p in enumerate(PASSOS))
        st.markdown(f'<div class="rs-passos">{passos}</div>'
                    f'<p class="rs-guia-txt">{html.escape(texto)}<small>{html.escape(dica)}</small></p>',
                    unsafe_allow_html=True)
        cols = st.columns([3, 2, 4])
        if acao == "lote":
            if cols[0].button(botao, type="primary", key="guia_botao", width="stretch"):
                _rodar_lote()
        else:
            destino, perfil, aba = acao
            ja_aqui = destino == pagina_atual and (aba is None or ss.get("aba_dossie") == aba)
            if not ja_aqui:
                cols[0].button(botao, type="primary", key="guia_botao", width="stretch",
                               on_click=nav.ir_depois, args=(destino, perfil, aba))
            else:
                cols[0].markdown('<p class="rs-guia-txt" style="margin:6px 0 0"><small>Está logo abaixo.</small></p>',
                                 unsafe_allow_html=True)
        if n > 0:
            cols[1].button("Recomeçar a demonstração", key="guia_recomecar", on_click=recomecar, width="stretch")
