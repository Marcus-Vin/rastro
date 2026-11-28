"""Grafo vivo: a rede se formando, BO por BO, conforme o Rastro lê.

O Python monta os dados (BOs, chaves, contas, ligações e travas) e a ordem de entrada;
o desenho e a animação são JS puro, sem biblioteca externa, para a demo rodar sem internet.
O texto dos BOs é dado não confiável: vai como JSON e o JS só usa textContent.
"""

import json
from pathlib import Path

import streamlit as st

from tela import estado
from tela.motor import identificadores

_HTML = Path(__file__).with_name("grafo_vivo.html")


ROTULO_TRAVA = {
    "homonimo": "homônimo: barrado", "cpf_divergente": "CPF diferente: barrado", "vizinho": "vizinho: barrado",
    "dado_generico": "dado genérico: não liga", "jeito": "mesmo roteiro: só sugestão",
}


def _curto(valor: str, n: int = 22) -> str:
    return valor if len(valor) <= n else valor[: n - 1] + "…"


def montar(foco: str | None = None) -> dict:
    """Dados do grafo. Sem `foco`, mostra todas as redes e o lote de hoje; com `foco`, só aquela rede."""
    ss = st.session_state
    redes = [g for g in ss.redes if foco is None or g["grupo_id"] == foco]
    rede_de = {i: g["grupo_id"] for g in ss.redes for i in g["itens"]}
    mostrar = [i for g in redes for i in g["itens"] if i in ss.lidos]
    if foco is None:
        mostrar += [i for i in ss.lote if i not in mostrar]
    travas = []
    for t in ss.travas:
        if t["a"] in mostrar or t["b"] in mostrar:
            for x in (t["a"], t["b"]):
                if x not in mostrar and x in ss.lidos:
                    mostrar.append(x)
            if t["a"] in mostrar and t["b"] in mostrar:
                travas.append({"a": t["a"], "b": t["b"], "barrado": t["tipo"] != "jeito",
                               "rotulo": ROTULO_TRAVA.get(t["tipo"], f"barrado: {t['tipo']}"),
                               "motivo": t.get("motivo", "")})

    bos, ids = [], {}
    for bid in mostrar:
        bo = ss.bos.get(bid, {"delegacia": "", "registrado_em": ""})
        item = ss.lidos.get(bid)
        meus = sorted(identificadores(item)) if item else []
        for x in meus:
            tipo, valor = x.split(":", 1)
            ids.setdefault(x, {"id": x, "tipo": tipo, "rotulo": _curto(valor)})
        dados = item["dados"] if item else []
        bos.append({
            "id": bid, "delegacia": bo.get("delegacia", ""), "data": str(bo.get("registrado_em", ""))[:10],
            "valor": estado.valor_do_bo(bid), "ids": meus, "lido": item is not None,
            "conferidos": sum(1 for d in dados if d.get("aceito", True)),
            "descartados": sum(1 for d in dados if not d.get("aceito", True)),
            "ana": bid == estado.ANA, "seu": bid.startswith("BO-N"), "rede": rede_de.get(bid),
        })

    # A rede no desenho sai só das ligações do motor, nunca de "tem a mesma chave": o motor pode
    # recusar uma chave genérica ou um homônimo. A ligação já explicada por uma chave ou conta em
    # comum não ganha traço próprio (desenhar=False), mas continua unindo a rede.
    conjuntos = {b["id"]: set(b["ids"]) for b in bos}
    ligacoes = []
    for g in redes:
        for lig in g.get("ligacoes", []):
            a, b = lig["a"], lig["b"]
            if a in conjuntos and b in conjuntos:
                ligacoes.append({"a": a, "b": b, "provavel": lig["tipo"] == "provavel",
                                 "desenhar": lig["tipo"] == "provavel" or not conjuntos[a] & conjuntos[b],
                                 "motivo": lig.get("motivo", "")})

    hoje = [b for b in ss.lote if b in ss.lidos_hoje]
    if foco is None:
        base = [b["id"] for b in bos if b["id"] not in hoje]
        ordem = hoje
    else:  # no dossiê, a rede se forma do zero, na ordem em que os BOs foram registrados
        base = []
        ordem = [b["id"] for b in sorted(bos, key=lambda b: (b["data"], b["id"]))]
    return {"bos": bos, "ids": list(ids.values()), "ligacoes": ligacoes, "travas": travas,
            "base": base, "ordem": ordem, "pendentes": [b for b in ss.lote if b not in ss.lidos],
            "foco": foco}


def mostrar(foco: str | None = None, tocar: bool = False, altura: int = 560):
    """Desenha o grafo. Com `tocar`, a montagem roda sozinha ao abrir; sem, mostra o fim e o botão de rever."""
    dados = montar(foco)
    dados["tocar"] = tocar
    bruto = json.dumps(dados, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    pagina = _HTML.read_text(encoding="utf-8").replace("/*DADOS*/null", bruto)
    st.iframe(pagina, height=altura)


def tocar_agora() -> bool:
    """Toca a montagem uma vez por leitura nova; depois disso, só pelo botão."""
    ss = st.session_state
    marca = tuple(ss.lidos_hoje)
    if marca and ss.get("_grafo_tocado") != marca:
        ss._grafo_tocado = marca
        return True
    return False
