"""Investigação: o processo inteiro numa página só.

O grafo fica em cima e reage a cada passo (a leitura, o RIF, o pedido, a assinatura e o cofre).
Logo abaixo dele fica a análise do grafo: uma chave Pix, uma conta, um CPF ou um BO.
Embaixo, as etapas: a que está acontecendo fica aberta, as feitas encolhem para uma linha e
as próximas aparecem apagadas. As outras páginas da barra lateral servem para consultar.
"""

import html

import streamlit as st

from tela import analise, estado, grafo_vivo, guia, policia
from tela.visual import reais, topo

ETAPAS = ["Ler o lote de hoje", "A rede da Ana", "Pedir o RIF ao COAF", "Pedir o extrato ao juiz", "O juiz decide",
          "Abrir o cofre"]

# a seta avisa que a página continua abaixo do grafo
SETA = """<style>
.rs-seta{display:flex;flex-direction:column;align-items:center;gap:0;margin:-.4rem 0 .5rem;color:#5b6472;
  font-size:.85rem}
.rs-seta svg{width:28px;height:28px;animation:rs-seta-desce 1.6s ease-in-out infinite}
@keyframes rs-seta-desce{0%,100%{transform:translateY(0)}50%{transform:translateY(5px)}}
@media (prefers-reduced-motion:reduce){.rs-seta svg{animation:none}}
</style>
<div class="rs-seta" role="note"><span>Role para baixo: a análise do grafo e os passos da investigação</span>
<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"
 stroke-linejoin="round" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg></div>"""


def pagina():
    topo("Investigação", "Do lote de hoje ao cofre. O grafo mostra o que o Rastro faz em cada passo.")
    policia.aviso_de_registro()
    grafo_vivo.mostrar(tocar=grafo_vivo.tocar_agora(), altura=600)
    st.markdown(SETA, unsafe_allow_html=True)
    with st.container(border=True, key="analise_no_grafo"):
        analise.painel()

    n = guia.atual()
    g = guia._rede_principal()
    for k, titulo in enumerate(ETAPAS):
        if k == n or (k == 5 and n >= 5):
            with st.container(border=True, key="etapa_atual" if k == n else f"etapa_{k}"):
                rotulo = f"Passo {k + 1} de {len(ETAPAS)}" if k == n else "Concluído"
                st.markdown(f'<div class="rs-etapa-cab"><i>{k + 1}</i><b>{html.escape(titulo)}</b>'
                            f'<span>{rotulo}</span></div>', unsafe_allow_html=True)
                ABERTA[k](g)
        elif k < n:
            _linha("feito", k, titulo, RESUMO[k](g))
            DETALHE[k](g)
        else:
            _linha("depois", k, titulo, "")
    if n >= len(ETAPAS):
        st.markdown('<div class="rs-etapa feito"><i>✓</i><b>Pronto</b><span>Do BO de R$ 800 até a conta central que '
                    'nenhum BO citava. Cada passo ficou registrado.</span></div>', unsafe_allow_html=True)
        c1, c2, _ = st.columns([1, 1, 2])
        c1.page_link(_pagina("auditoria"), label="Ver a auditoria", icon=":material/receipt_long:")
        c2.page_link(_pagina("placar"), label="Como medimos", icon=":material/bar_chart:")


def _pagina(nome: str):
    from tela import nav
    return nav.PAGINAS[nome]


def _linha(classe: str, k: int, titulo: str, resumo: str):
    marca = "✓" if classe == "feito" else str(k + 1)
    st.markdown(f'<div class="rs-etapa {classe}"><i>{marca}</i><b>{html.escape(titulo)}</b>'
                f'<span>{html.escape(resumo)}</span></div>', unsafe_allow_html=True)


# ---------- 1. Ler o lote ----------

def _lote_aberto(g):
    ss = st.session_state
    st.markdown(f"Chegaram {len(ss.lote)} BOs novos. Um deles é o da Ana: R$ 800 num falso anúncio de moto. "
                "A IA lê cada relato, e o código confere cada trecho antes de ligar um BO a outro.")
    esq, dir_ = st.columns([3, 1], vertical_alignment="center")
    if esq.button("Rodar o Rastro no lote de hoje", type="primary", key="rodar_lote"):
        guia._rodar_lote()
    policia.interruptor_ia(dir_)
    policia.lote_lista()


def _lote_resumo(g) -> str:
    return estado.resumo_do_lote()


def _lote_detalhe(g):
    policia.botao_rodar()
    policia.resultado_bos_seus()
    esq, dir_ = st.columns(2)
    with esq.expander("O que a IA leu em cada BO"):
        policia.leitura_dos_bos()
    with dir_.expander("Testar com um BO seu"):
        policia.testar_bo_seu()


# ---------- 2. A rede da Ana ----------

def _metricas(g):
    r = estado.resumo(g)
    c1, c2, c3, c4 = st.columns([1, 1.6, 1, 1])
    c1.metric("Vítimas", r["vitimas"])
    c2.metric("Prejuízo somado", reais(r["prejuizo"]))
    c3.metric("Contas citadas", r["contas"])
    c4.metric("Ligações", len(g.get("ligacoes", [])))


def _seguir():
    st.session_state.viu_rede = True


def _rede_aberta(g):
    r = estado.resumo(g)
    st.markdown(f"O BO da Ana não está sozinho: **{r['vitimas']} vítimas** e **{reais(r['prejuizo'])}**, ligadas pelas "
                "mesmas contas e chaves Pix. Cada ligação aponta o trecho de cada BO; o que o Rastro viu e não juntou "
                "também fica à mostra.")
    _metricas(g)
    with st.expander("Por que estes casos estão juntos"):
        policia._ligacoes(g)
    st.button("Seguir com a rede da Ana", type="primary", key="seguir_rede", on_click=_seguir)


def _rede_resumo(g) -> str:
    r = estado.resumo(g)
    return f"Rede {g['grupo_id']}: {r['vitimas']} vítimas, {reais(r['prejuizo'])}, {r['contas']} contas."


def _rede_detalhe(g):
    with st.expander("Por que estes casos estão juntos"):
        policia._ligacoes(g)


# ---------- 3. RIF ----------

def _rif_aberto(g):
    policia._rif(g)


def _rif_resumo(g) -> str:
    resp = st.session_state.rifs.get(g["grupo_id"]) or {}
    if resp.get("status") != "rif":
        return "O COAF não achou nada sobre as contas da rede."
    pistas = policia.pistas_do_rif(g, resp["rif"])
    novas = ", ".join(p["conta"] for p in pistas)
    return (f"{resp['rif']['id']} recebido: {len(resp['rif']['comunicacoes'])} comunicações que estavam paradas"
            + (f". Pista nova: {novas}." if pistas else "."))


def _rif_detalhe(g):
    with st.expander("Ver o RIF"):
        policia._rif(g)


# ---------- 4. Pedido ao juiz ----------

def _pedido_atual(g) -> dict | None:
    return next((p for p in reversed(st.session_state.pedidos) if p["rede"] == g["grupo_id"]), None)


def _pedido_aberto(g):
    st.markdown("O pedido sai conta por conta, com o trecho de cada BO e o que veio no RIF. Só entra conta da rede "
                "ou do RIF: pedido genérico é anulado.")
    policia._pedido(g)


def _pedido_resumo(g) -> str:
    p = _pedido_atual(g)
    return f"{p['id']} enviado: {len(p['pedido']['contas'])} contas." if p else ""


def _pedido_detalhe(g):
    p = _pedido_atual(g)
    if p:
        with st.expander("Ver o pedido"):
            st.markdown(f'<div class="rs-minuta">{html.escape(p["minuta"]).replace(chr(10), "&#10;")}</div>',
                        unsafe_allow_html=True)


# ---------- 5. Juiz ----------

def _juiz_aberto(g):
    st.markdown("O extrato fica trancado até o juiz assinar. Na demonstração a decisão é simulada, mas a assinatura "
                "é digital de verdade: se o pedido mudar depois, o cofre recusa.")
    st.button("Assinatura do juiz (simulada)", type="primary", key="assinar", on_click=guia._assinar_simulado)


def _juiz_resumo(g) -> str:
    p = _pedido_atual(g)
    return f"{p['id']} assinado (simulado). Só estas contas podem sair do cofre." if p else ""


def _nada(g):
    return None


# ---------- 6. Cofre ----------

def _cofre_aberto(g):
    p = _pedido_atual(g)
    if not p:
        return
    if not p.get("extratos"):
        st.markdown("O juiz assinou. O cofre confere a assinatura e só abre as contas autorizadas.")
    policia.cartao_pedido(p)


ABERTA = [_lote_aberto, _rede_aberta, _rif_aberto, _pedido_aberto, _juiz_aberto, _cofre_aberto]
RESUMO = [_lote_resumo, _rede_resumo, _rif_resumo, _pedido_resumo, _juiz_resumo, _nada]
DETALHE = [_lote_detalhe, _rede_detalhe, _rif_detalhe, _pedido_detalhe, _nada, _nada]
