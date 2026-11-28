"""Peças visuais: estilo, destaque dos trechos, chips e grafos."""

import html

import streamlit as st

CORES = {
    "chave_pix": "#fbbf24", "conta": "#fb923c", "nome": "#60a5fa", "cpf_mascarado": "#a78bfa",
    "banco": "#34d399", "valor": "#f472b6", "data_hora": "#94a3b8", "telefone": "#2dd4bf",
    "e2e": "#c084fc", "frase_golpista": "#facc15",
}
NOMES = {
    "chave_pix": "chave Pix", "conta": "conta", "nome": "nome", "cpf_mascarado": "CPF (meio)",
    "banco": "banco", "valor": "valor", "data_hora": "data e hora", "telefone": "telefone",
    "e2e": "ID da transação", "frase_golpista": "frase do golpista",
}
FONTES = {"texto": "relato", "comprovante_pix": "comprovante Pix", "conversa": "conversa", "contestacao": "relato ao banco"}

CSS = """
<style>
.block-container {padding-top: 2.2rem; max-width: 1250px;}
.rs-topo {display:flex; align-items:center; justify-content:space-between; gap:12px;
  border-bottom:1px solid #e2e8f0; padding-bottom:10px; margin-bottom:14px;}
.rs-topo h1 {font-size:1.45rem; margin:0; color:#0f172a;}
.rs-topo .sub {color:#475569; font-size:.9rem;}
.rs-chip {display:inline-block; padding:2px 9px; border-radius:999px; font-size:.78rem; font-weight:600;
  margin:2px 4px 2px 0; border:1px solid transparent; white-space:nowrap;}
.rs-ok {background:#dcfce7; color:#166534; border-color:#bbf7d0;}
.rs-alerta {background:#fef3c7; color:#92400e; border-color:#fde68a;}
.rs-perigo {background:#fee2e2; color:#991b1b; border-color:#fecaca;}
.rs-neutro {background:#f1f5f9; color:#334155; border-color:#e2e8f0;}
.rs-azul {background:#dbeafe; color:#1e40af; border-color:#bfdbfe;}
.rs-texto {background:#f8fafc; border:1px solid #e2e8f0; border-radius:8px; padding:12px 14px;
  line-height:1.75; font-size:.95rem; white-space:pre-wrap; color:#0f172a;}
.rs-texto mark {border-radius:4px; padding:1px 3px; color:#0f172a;}
.rs-texto mark.fora {background:#e2e8f0 !important; text-decoration:line-through; color:#64748b;}
.rs-fonte {font-size:.75rem; text-transform:uppercase; letter-spacing:.04em; color:#64748b; margin:10px 0 4px;}
.rs-hex {font-family:ui-monospace,Consolas,monospace; font-size:.78rem; padding:3px 6px; border-radius:4px;
  margin:2px 0; background:#f1f5f9; color:#64748b;}
.rs-hex.bate {background:#dcfce7; color:#166534; font-weight:700;}
.rs-aviso {background:#fff7ed; border:1px solid #fed7aa; color:#9a3412; border-radius:8px; padding:6px 10px;
  font-size:.82rem; margin-bottom:10px;}
.rs-minuta {background:#fffdf5; border:1px solid #e7e0c8; border-radius:8px; padding:16px 20px; font-family:Georgia,serif;
  line-height:1.6; white-space:pre-wrap;}
</style>
"""


def estilo():
    st.markdown(CSS, unsafe_allow_html=True)


def topo(titulo: str, sub: str = ""):
    st.markdown(f'<div class="rs-topo"><div><h1>{html.escape(titulo)}</h1>'
                f'<div class="sub">{html.escape(sub)}</div></div></div>', unsafe_allow_html=True)


def chip(texto: str, tipo: str = "neutro") -> str:
    return f'<span class="rs-chip rs-{tipo}">{html.escape(texto)}</span>'


def chips(*partes: str):
    st.markdown(" ".join(partes), unsafe_allow_html=True)


def aviso(texto: str):
    st.markdown(f'<div class="rs-aviso">{html.escape(texto)}</div>', unsafe_allow_html=True)


def reais(v: float) -> str:
    return "R$ " + f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def destacar(texto: str, dados: list[dict]) -> str:
    """Devolve HTML com os trechos marcados. O texto é escapado: BO é dado não confiável."""
    marcas = []
    for d in sorted(dados, key=lambda x: -len(x["trecho"])):
        inicio = texto.find(d["trecho"])
        if inicio < 0:
            continue
        sub = d["trecho"].find(d["valor_original"])
        ini, fim = (inicio + sub, inicio + sub + len(d["valor_original"])) if sub >= 0 else (inicio, inicio + len(d["trecho"]))
        if any(not (fim <= a or ini >= b) for a, b, _ in marcas):
            continue
        marcas.append((ini, fim, d))
    marcas.sort(key=lambda m: m[0])
    partes, pos = [], 0
    for ini, fim, d in marcas:
        partes.append(html.escape(texto[pos:ini]))
        cor = CORES.get(d["campo"], "#e2e8f0")
        aceito = d.get("aceito", True)
        dica = NOMES.get(d["campo"], d["campo"]) + ("" if aceito else f" — descartado: {d.get('motivo', '')}")
        classe = "" if aceito else ' class="fora"'
        partes.append(f'<mark{classe} style="background:{cor}66" title="{html.escape(dica)}">'
                      f'{html.escape(texto[ini:fim])}</mark>')
        pos = fim
    partes.append(html.escape(texto[pos:]))
    return '<div class="rs-texto">' + "".join(partes) + "</div>"


def fontes_do_bo(bo: dict) -> list[tuple[str, str]]:
    saida = [("texto", bo["texto"])]
    for a in bo.get("anexos", []):
        saida.append((a["tipo"], a["texto"]))
    return saida


def mostrar_leitura(fontes: list[tuple[str, str]], item: dict | None):
    dados = item["dados"] if item else []
    for fonte, texto in fontes:
        st.markdown(f'<div class="rs-fonte">{FONTES.get(fonte, fonte)}</div>', unsafe_allow_html=True)
        st.markdown(destacar(texto, [d for d in dados if d["fonte"] == fonte]), unsafe_allow_html=True)
    if not item:
        return
    aceitos = [d for d in dados if d.get("aceito", True)]
    fora = [d for d in dados if not d.get("aceito", True)]
    st.markdown(chip(f"{len(aceitos)} dados conferidos", "ok") + chip(f"{len(fora)} descartados pelo código", "neutro")
                + chip("toda citação existe no texto", "azul"), unsafe_allow_html=True)
    linhas = [{"dado": NOMES.get(d["campo"], d["campo"]), "como está escrito": d["valor_original"],
               "o Rastro entende": d.get("padronizado", ""), "de onde saiu": d["trecho"],
               "situação": "✓ conferido" if d.get("aceito", True) else f"✗ {d.get('motivo', '')}"} for d in dados]
    st.dataframe(linhas, hide_index=True, width="stretch")


def legenda():
    st.markdown(" ".join(f'<span class="rs-chip" style="background:{c}55">{NOMES[k]}</span>' for k, c in CORES.items()),
                unsafe_allow_html=True)


def _q(t: str) -> str:
    return '"' + t.replace('"', "'") + '"'


def grafo_rede(grupo: dict, itens: dict, bos: dict, travas: list[dict], destaque: str = "BO-0001") -> str:
    from tela.motor import identificadores
    linhas = ["digraph G {", 'rankdir=LR; bgcolor="transparent"; node [fontname="Helvetica" fontsize=10];',
              'edge [fontname="Helvetica" fontsize=9 color="#475569"];']
    ids_vistos = set()
    for bid in grupo["itens"]:
        valor = next((d["padronizado"] for d in itens.get(bid, {}).get("dados", [])
                      if d["campo"] == "valor" and d.get("aceito", True)), "")
        rotulo = f"{bid}\\nR$ {valor}" if valor else bid
        cor = "#fde68a" if bid == destaque else "#e0f2fe"
        linhas.append(f'{_q(bid)} [label={_q(rotulo)} shape=box style="rounded,filled" fillcolor="{cor}" color="#0369a1"];')
        for x in identificadores(itens.get(bid, {"dados": []})):
            if x not in ids_vistos:
                ids_vistos.add(x)
                tipo, valor_id = x.split(":", 1)
                curto = valor_id if len(valor_id) <= 24 else valor_id[:21] + "..."
                cor_id = "#fed7aa" if tipo == "conta" else "#fef9c3"
                linhas.append(f'{_q(x)} [label={_q(tipo + chr(92) + "n" + curto)} shape=ellipse style=filled fillcolor="{cor_id}" color="#b45309"];')
            linhas.append(f"{_q(bid)} -> {_q(x)} [arrowhead=none];")
    for lig in grupo.get("ligacoes", []):
        if lig["tipo"] == "provavel":
            linhas.append(f'{_q(lig["a"])} -> {_q(lig["b"])} [style=dashed color="#ea580c" label="provável" dir=none];')
    for t in travas:
        dentro = t["a"] in grupo["itens"] or t["b"] in grupo["itens"]
        if not dentro:
            continue
        outro = t["b"] if t["a"] in grupo["itens"] else t["a"]
        if outro not in grupo["itens"]:
            vermelho = t["tipo"] != "jeito"
            linhas.append(f'{_q(outro)} [label={_q(outro)} shape=box style="rounded,filled,dashed" '
                          f'fillcolor="{"#fee2e2" if vermelho else "#f1f5f9"}" color="{"#b91c1c" if vermelho else "#64748b"}"];')
        rotulo = "barrado: homônimo" if t["tipo"] == "homonimo" else ("mesmo roteiro (só sugestão)" if t["tipo"] == "jeito" else f"barrado: {t['tipo']}")
        cor = "#64748b" if t["tipo"] == "jeito" else "#b91c1c"
        linhas.append(f'{_q(t["a"])} -> {_q(t["b"])} [style=dashed color="{cor}" fontcolor="{cor}" label={_q(rotulo)} dir=none];')
    linhas.append("}")
    return "\n".join(linhas)


def grafo_dinheiro(extratos: list[dict], pedidas: list[str]) -> str:
    linhas = ["digraph D {", 'rankdir=LR; bgcolor="transparent"; node [fontname="Helvetica" fontsize=10 shape=box style="rounded,filled"];',
              'edge [fontname="Helvetica" fontsize=9];', '"vitimas" [label="vítimas" fillcolor="#e0f2fe" color="#0369a1"];']
    for e in extratos:
        cid = e["conta_id"]
        entradas = [l for l in e["lancamentos"] if l["tipo"] == "entrada" and l["contraparte"] == "pagador"]
        if cid in pedidas:
            linhas.append(f'{_q(cid)} [label={_q("laranja" + chr(92) + "n" + cid)} fillcolor="#fed7aa" color="#c2410c"];')
            if entradas:
                linhas.append(f'"vitimas" -> {_q(cid)} [label={_q(f"{len(entradas)} Pix · {reais(sum(l["valor"] for l in entradas))}")}];')
        else:
            linhas.append(f'{_q(cid)} [label={_q("conta central" + chr(92) + "n" + cid)} fillcolor="#fecaca" color="#991b1b" penwidth=2];')
        por_destino: dict[str, float] = {}
        for l in e["lancamentos"]:
            if l["tipo"] == "saida":
                por_destino[l["contraparte"]] = por_destino.get(l["contraparte"], 0) + l["valor"]
        for destino, total in por_destino.items():
            if destino not in {x["conta_id"] for x in extratos}:
                linhas.append(f'{_q(destino)} [fillcolor="#f1f5f9" color="#475569"];')
            linhas.append(f'{_q(cid)} -> {_q(destino)} [label={_q(reais(total))} color="#991b1b" penwidth=1.6];')
    linhas.append("}")
    return "\n".join(linhas)
