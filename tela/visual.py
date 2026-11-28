"""Peças visuais: estilo, destaque dos trechos, etiquetas e grafos.

A ideia visual é o BO grifado: papel off-white, tinta grafite e um marca-texto amarelo
para o que a IA leu. Chave e conta (o que liga casos) levam o grifo cheio; os outros
dados, um grifo leve; o que o código descartou fica riscado.
"""

import html

import streamlit as st

TINTA = "#1b1c1f"
PAPEL = "#f6f5f0"
FOLHA = "#fffdf8"
CINZA = "#8a877c"
LINHA = "#d9d7cd"
GRIFO = "#ffe14d"
VERMELHO = "#b42318"
VERDE = "#1d7a46"

IDENTIFICADORES = {"chave_pix", "conta"}
NOMES = {
    "chave_pix": "chave Pix", "conta": "conta", "nome": "nome", "cpf_mascarado": "CPF (meio)",
    "banco": "banco", "valor": "valor", "data_hora": "data e hora", "telefone": "telefone",
    "e2e": "ID da transação", "frase_golpista": "frase do golpista",
}
FONTES = {"texto": "Relato da vítima", "comprovante_pix": "Comprovante Pix anexado", "conversa": "Conversa anexada",
          "contestacao": "Relato ao banco"}

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Source+Serif+4:opsz,wght@8..60,400;8..60,600&display=swap');
.block-container {padding-top: 4.6rem; padding-bottom: 4rem; max-width: 1180px;}
h1, h2, h3, h4 {letter-spacing: -0.02em;}
[data-testid="stMetricLabel"] p {font-size: .85rem; color: #5c5a52;}
[data-testid="stMetricValue"] {letter-spacing: -0.02em;}
.rs-marca {display:flex; align-items:baseline; gap:14px; flex-wrap:wrap;}
.rs-marca b {font-size:1.6rem; font-weight:700; letter-spacing:-0.04em; color:#1b1c1f;
  background: linear-gradient(transparent 58%, #ffe14d 58%, #ffe14d 92%, transparent 92%); padding:0 2px;}
.rs-marca span {color:#5c5a52; font-size:.95rem;}
.rs-demo {color:#5c5a52; font-size:.85rem; margin-top:2px;}
.rs-topo {margin: 6px 0 18px;}
.rs-topo h1 {font-size:2.1rem; line-height:1.1; font-weight:650; margin:0 0 6px; padding:0; color:#1b1c1f;}
.rs-topo .sub {color:#5c5a52; font-size:1rem; max-width:70ch;}
.rs-tag {display:inline-block; padding:1px 8px; border-radius:3px; font-size:.8rem; font-weight:500; line-height:1.6;
  margin:2px 6px 2px 0; border:1px solid #d9d7cd; color:#4a4943; white-space:nowrap;}
.rs-ok {background:#e3efe6; border-color:#c4dccb; color:#14532d;}
.rs-alerta {background:#fff1a8; border-color:#ecd35a; color:#1b1c1f;}
.rs-perigo {background:#f7e3df; border-color:#ecc3bb; color:#8a1c12;}
.rs-neutro {background:transparent;}
.rs-azul {background:#1b1c1f; border-color:#1b1c1f; color:#f6f5f0;}
.rs-texto {font-family:'Source Serif 4', Georgia, serif; font-size:1.06rem; line-height:1.75; color:#1b1c1f;
  background:#fffdf8; border:1px solid #e2dfd3; border-radius:4px; padding:14px 18px; white-space:pre-wrap; max-width:78ch;}
.rs-texto mark {background:none; color:inherit; padding:0 1px; border-radius:2px;}
.rs-texto mark.id {background: linear-gradient(transparent 10%, #ffe14d 10%, #ffe14d 90%, transparent 90%); font-weight:600;}
.rs-texto mark.dado {background: linear-gradient(transparent 62%, #f1e3a0 62%);}
.rs-texto mark.fora {text-decoration: line-through; text-decoration-color:#b42318; color:#8a877c;}
.rs-fonte {font-size:.85rem; font-weight:600; color:#5c5a52; margin:14px 0 6px;}
.rs-legenda {font-size:.85rem; color:#5c5a52; display:flex; gap:18px; flex-wrap:wrap; margin:4px 0 8px;}
.rs-legenda i {font-style:normal; padding:0 4px; margin-right:6px; color:#1b1c1f;}
.rs-legenda .id {background:#ffe14d; font-weight:600;}
.rs-legenda .dado {background: linear-gradient(transparent 55%, #f1e3a0 55%);}
.rs-legenda .fora {text-decoration: line-through; text-decoration-color:#b42318; color:#8a877c;}
.rs-hex {font-family:'Geist Mono', ui-monospace, monospace; font-size:.8rem; padding:3px 8px; margin:2px 0;
  border-left:3px solid #e2dfd3; color:#8a877c; overflow-wrap:anywhere;}
.rs-hex.bate {border-left-color:#1b1c1f; background:#fff1a8; color:#1b1c1f; font-weight:600;}
.rs-minuta {font-family:'Source Serif 4', Georgia, serif; font-size:1rem; line-height:1.65; background:#fffdf8;
  border:1px solid #e2dfd3; border-radius:4px; padding:22px 26px; white-space:pre-wrap; max-width:80ch;}
.rs-aviso {color:#5c5a52; font-size:.88rem; border-left:3px solid #e0b100; padding:2px 10px; margin:0 0 12px;}
.st-key-guia {background:#1b1c1f; border-radius:6px; padding:16px 20px 18px; margin: 4px 0 10px;}
.st-key-guia p, .st-key-guia span {color:#f6f5f0;}
.st-key-guia button[kind="primary"] {background:#ffe14d; color:#1b1c1f; border:1px solid #ffe14d; font-weight:600;}
.st-key-guia button[kind="primary"]:hover {background:#fff1a8; border-color:#fff1a8; color:#1b1c1f;}
.st-key-guia button[kind="primary"] p {color:#1b1c1f;}
.st-key-guia button[kind="secondary"] {background:transparent; color:#f6f5f0; border:1px solid #5c5a52;}
.st-key-guia button[kind="secondary"]:hover {border-color:#f6f5f0; color:#f6f5f0;}
.rs-passos {display:flex; gap:4px; flex-wrap:wrap; margin-bottom:12px;}
.rs-passos span {font-size:.8rem; padding:3px 9px; border-radius:3px; color:#8a877c !important; border:1px solid #3a3b3f;}
.rs-passos span.feito {color:#c9c7bd !important; border-color:#3a3b3f;}
.rs-passos span.feito::before {content:"✓ ";}
.rs-passos span.atual {background:#ffe14d; color:#1b1c1f !important; border-color:#ffe14d; font-weight:600;}
.rs-guia-txt {font-size:1.12rem; line-height:1.5; max-width:72ch; margin:0 0 12px; color:#f6f5f0;}
.rs-guia-txt small {display:block; font-size:.88rem; color:#c9c7bd; margin-top:4px;}
</style>
"""


def estilo():
    st.markdown(CSS, unsafe_allow_html=True)


def topo(titulo: str, sub: str = ""):
    st.markdown(f'<div class="rs-topo"><h1>{html.escape(titulo)}</h1>'
                f'<div class="sub">{html.escape(sub)}</div></div>', unsafe_allow_html=True)


def chip(texto: str, tipo: str = "neutro") -> str:
    return f'<span class="rs-tag rs-{tipo}">{html.escape(texto)}</span>'


def chips(*partes: str):
    st.markdown(" ".join(partes), unsafe_allow_html=True)


def aviso(texto: str):
    st.markdown(f'<div class="rs-aviso">{html.escape(texto)}</div>', unsafe_allow_html=True)


def reais(v: float) -> str:
    return "R$ " + f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def destacar(texto: str, dados: list[dict]) -> str:
    """Devolve HTML com os valores grifados. O texto é escapado: BO é dado não confiável."""
    marcas = []
    for d in sorted(dados, key=lambda x: -len(x["trecho"])):
        inicio = texto.find(d["trecho"])
        if inicio < 0:
            continue
        sub = d["trecho"].find(d["valor_original"])
        if sub < 0:
            continue
        ini, fim = inicio + sub, inicio + sub + len(d["valor_original"])
        if any(not (fim <= a or ini >= b) for a, b, _ in marcas):
            continue
        marcas.append((ini, fim, d))
    marcas.sort(key=lambda m: m[0])
    partes, pos = [], 0
    for ini, fim, d in marcas:
        partes.append(html.escape(texto[pos:ini]))
        aceito = d.get("aceito", True)
        classe = "fora" if not aceito else ("id" if d["campo"] in IDENTIFICADORES else "dado")
        dica = NOMES.get(d["campo"], d["campo"]) + ("" if aceito else f": descartado ({d.get('motivo', '')})")
        partes.append(f'<mark class="{classe}" title="{html.escape(dica)}">{html.escape(texto[ini:fim])}</mark>')
        pos = fim
    partes.append(html.escape(texto[pos:]))
    return '<div class="rs-texto">' + "".join(partes) + "</div>"


def fontes_do_bo(bo: dict) -> list[tuple[str, str]]:
    saida = [("texto", bo["texto"])]
    for a in bo.get("anexos", []):
        saida.append((a["tipo"], a["texto"]))
    return saida


def legenda():
    st.markdown('<div class="rs-legenda"><span><i class="id">grifo cheio</i>chave ou conta: é o que liga casos</span>'
                '<span><i class="dado">grifo leve</i>outro dado lido</span>'
                '<span><i class="fora">riscado</i>descartado pelo código</span></div>', unsafe_allow_html=True)


def mostrar_leitura(fontes: list[tuple[str, str]], item: dict | None):
    dados = item["dados"] if item else []
    if item:
        legenda()
    for fonte, texto in fontes:
        st.markdown(f'<div class="rs-fonte">{html.escape(FONTES.get(fonte, fonte))}</div>', unsafe_allow_html=True)
        st.markdown(destacar(texto, [d for d in dados if d["fonte"] == fonte]), unsafe_allow_html=True)
    if not item:
        return
    aceitos = [d for d in dados if d.get("aceito", True)]
    fora = [d for d in dados if not d.get("aceito", True)]
    st.markdown(f"**{len(aceitos)} dados conferidos** e {len(fora)} descartados pelo código. "
                "Cada um vem com o trecho exato de onde saiu; o código confere que o trecho existe no texto.")
    linhas = [{"dado": NOMES.get(d["campo"], d["campo"]), "como está escrito": d["valor_original"],
               "o Rastro entende": d.get("padronizado", ""), "de onde saiu": d["trecho"],
               "situação": "conferido" if d.get("aceito", True) else f"descartado: {d.get('motivo', '')}"} for d in dados]
    st.dataframe(linhas, hide_index=True, width="stretch")


def _q(t: str) -> str:
    return '"' + t.replace('"', "'") + '"'


_FONTE_GRAFO = 'fontname="Geist, Helvetica, Arial, sans-serif"'


def grafo_rede(grupo: dict, itens: dict, bos: dict, travas: list[dict], destaque: str = "BO-0001") -> str:
    from tela.motor import identificadores
    linhas = ["graph G {", 'rankdir=LR; bgcolor="transparent"; pad=0.2; nodesep=0.25; ranksep=0.7;',
              f'node [{_FONTE_GRAFO} fontsize=11 color="{TINTA}" fontcolor="{TINTA}" penwidth=1];',
              f'edge [{_FONTE_GRAFO} fontsize=9 color="{CINZA}" fontcolor="{CINZA}"];']
    ids_vistos = set()
    for bid in grupo["itens"]:
        valor = next((d["padronizado"] for d in itens.get(bid, {}).get("dados", [])
                      if d["campo"] == "valor" and d.get("aceito", True)), "")
        rotulo = f"{bid}\\nR$ {valor}" if valor else bid
        if bid == destaque:
            rotulo += "\\n(Ana)"
        cor = GRIFO if bid == destaque else FOLHA
        largura = 2 if bid == destaque else 1
        linhas.append(f'{_q(bid)} [label={_q(rotulo)} shape=box style="filled" fillcolor="{cor}" penwidth={largura}];')
        for x in identificadores(itens.get(bid, {"dados": []})):
            if x not in ids_vistos:
                ids_vistos.add(x)
                tipo, valor_id = x.split(":", 1)
                curto = valor_id if len(valor_id) <= 24 else valor_id[:21] + "..."
                if tipo == "conta":
                    linhas.append(f'{_q(x)} [label={_q("conta" + chr(92) + "n" + curto)} shape=box style="filled" '
                                  f'fillcolor="{TINTA}" fontcolor="{PAPEL}"];')
                else:
                    linhas.append(f'{_q(x)} [label={_q("chave Pix" + chr(92) + "n" + curto)} shape=box style="rounded,filled" '
                                  f'fillcolor="#ecebe4" color="{CINZA}"];')
            linhas.append(f"{_q(bid)} -- {_q(x)};")
    for lig in grupo.get("ligacoes", []):
        if lig["tipo"] == "provavel":
            linhas.append(f'{_q(lig["a"])} -- {_q(lig["b"])} [style=dashed color="#a07800" fontcolor="#a07800" '
                          f'label="provável: 1 dígito"];')
    for t in travas:
        if not (t["a"] in grupo["itens"] or t["b"] in grupo["itens"]):
            continue
        outro = t["b"] if t["a"] in grupo["itens"] else t["a"]
        barrado = t["tipo"] != "jeito"
        if outro not in grupo["itens"]:
            linhas.append(f'{_q(outro)} [label={_q(outro + chr(92) + "n(fora da rede)")} shape=box style="dashed" '
                          f'color="{VERMELHO if barrado else CINZA}" fontcolor="{VERMELHO if barrado else CINZA}"];')
        rotulo = "barrado: homônimo" if t["tipo"] == "homonimo" else ("mesmo roteiro: só sugestão" if not barrado else f"barrado: {t['tipo']}")
        cor = VERMELHO if barrado else CINZA
        linhas.append(f'{_q(t["a"])} -- {_q(t["b"])} [style={"dashed" if barrado else "dotted"} color="{cor}" '
                      f'fontcolor="{cor}" label={_q(rotulo)}];')
    linhas.append("}")
    return "\n".join(linhas)


def grafo_dinheiro(extratos: list[dict], pedidas: list[str]) -> str:
    linhas = ["digraph D {", 'rankdir=LR; bgcolor="transparent"; pad=0.2; ranksep=0.9;',
              f'node [{_FONTE_GRAFO} fontsize=11 shape=box style="filled" color="{TINTA}" fontcolor="{TINTA}"];',
              f'edge [{_FONTE_GRAFO} fontsize=10 color="{TINTA}" fontcolor="{TINTA}"];',
              f'"vitimas" [label="vítimas" fillcolor="{FOLHA}"];']
    contas = {x["conta_id"] for x in extratos}
    for e in extratos:
        cid = e["conta_id"]
        entradas = [l for l in e["lancamentos"] if l["tipo"] == "entrada" and l["contraparte"] == "pagador"]
        if cid in pedidas:
            linhas.append(f'{_q(cid)} [label={_q("conta laranja" + chr(92) + "n" + cid)} fillcolor="#ecebe4"];')
            if entradas:
                linhas.append(f'"vitimas" -> {_q(cid)} [label={_q(f"{len(entradas)} Pix, {reais(sum(l["valor"] for l in entradas))}")}];')
        else:
            linhas.append(f'{_q(cid)} [label={_q("conta central" + chr(92) + "n" + cid + chr(92) + "n(nenhum BO cita)")} '
                          f'fillcolor="{TINTA}" fontcolor="{PAPEL}" penwidth=2];')
        por_destino: dict[str, float] = {}
        for l in e["lancamentos"]:
            if l["tipo"] == "saida":
                por_destino[l["contraparte"]] = por_destino.get(l["contraparte"], 0) + l["valor"]
        for destino, total in por_destino.items():
            if destino not in contas:
                linhas.append(f'{_q(destino)} [fillcolor="{GRIFO}"];')
            linhas.append(f'{_q(cid)} -> {_q(destino)} [label={_q(reais(total))} penwidth=1.6];')
    linhas.append("}")
    return "\n".join(linhas)
