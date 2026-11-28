"""Grafo vivo: a rede se formando, BO por BO, conforme o Rastro lê.

O Python monta os dados (BOs, chaves, contas, ligações e travas) e a ordem de entrada;
o desenho e a animação são JS puro, sem biblioteca externa, para a demo rodar sem internet.
O texto dos BOs é dado não confiável: vai como JSON e o JS só usa textContent.
"""

import json
import re
from pathlib import Path

import streamlit as st

from tela import estado, motor
from tela.motor import identificadores

_HTML = Path(__file__).with_name("grafo_vivo.html")
_CONTA = re.compile(r"^[A-Z]{3}-\d")


ROTULO_TRAVA = {
    "homonimo": "homônimo: barrado", "cpf_divergente": "CPF diferente: barrado", "vizinho": "vizinho: barrado",
    "dado_generico": "dado genérico: não liga", "jeito": "mesmo roteiro: só sugestão",
}


def _curto(valor: str, n: int = 22) -> str:
    return valor if len(valor) <= n else valor[: n - 1] + "…"


def montar(foco: str | None = None, citados: list[str] | None = None, sugestoes: list[dict] | None = None) -> dict:
    """Dados do grafo. Sem `foco`, mostra todas as redes e o lote de hoje; com `foco`, só aquela rede.

    `citados` são os BOs e identificadores que a análise do agente citou: ganham destaque, e o BO
    citado que está fora da rede entra no desenho. `sugestoes` são pares de relato parecido
    (`{"a", "b", "motivo"}`): viram traço de sugestão, nunca ligação.
    """
    ss = st.session_state
    redes = [g for g in ss.redes if foco is None or g["grupo_id"] == foco]
    rede_de = {i: g["grupo_id"] for g in ss.redes for i in g["itens"]}
    mostrar = [i for g in redes for i in g["itens"] if i in ss.lidos]
    if foco is None:
        mostrar += [i for i in ss.lote if i not in mostrar]
    citados = list(dict.fromkeys(citados or []))
    for x in citados:
        if x in ss.lidos and x not in mostrar:
            mostrar.append(x)
    do_agente = [{"a": x["a"], "b": x["b"], "tipo": "jeito", "motivo": x.get("motivo", "")} for x in sugestoes or []]
    travas = []
    for t in [*ss.travas, *do_agente]:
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
    for g in ss.redes:  # todas as redes: o BO citado de outra rede entra com as ligações que tem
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
    processo = _processo(foco or _principal(), ids)  # antes de listar os ids: o RIF e o extrato trazem contas novas
    return {"bos": bos, "ids": list(ids.values()), "ligacoes": ligacoes, "travas": travas,
            "base": base, "ordem": ordem, "pendentes": [b for b in ss.lote if b not in ss.lidos],
            "foco": foco, "processo": processo, "citados": citados}


def _principal() -> str | None:
    g = estado.rede_de(estado.ANA) or next(iter(estado.redes_ordenadas()), None)
    return g["grupo_id"] if g else None


def _etapa() -> str:
    """Até onde a rede principal chegou depois da leitura."""
    ss = st.session_state
    gid = _principal()
    p = next((x for x in reversed(ss.get("pedidos", [])) if x["rede"] == gid), None)
    if p and p.get("extratos"):
        return "cofre"
    if p:
        return "assinado" if p["status"] == "assinado" else "pedido"
    return "rif" if gid in ss.get("rifs", {}) else ""


def _processo(gid: str | None, ids: dict) -> dict:
    """O que aconteceu com a rede depois da leitura: RIF, pedido ao juiz e cofre.

    Tudo sai do estado real da tela: a resposta do COAF, o pedido criado e os extratos que o cofre
    devolveu. Uma conta que só o RIF ou o extrato mostram entra no grafo como conta nova, fora da rede.
    """
    ss = st.session_state
    g = next((x for x in ss.redes if x["grupo_id"] == gid), None)
    vazio = {"rede": gid, "rif": None, "pedido": None, "dinheiro": []}
    if not g:
        return vazio
    contas_rede = [c for c in g.get("contas", []) if f"conta:{c}" in ids]

    def conta(c: str, nova: bool) -> str:
        x = f"conta:{c}"
        # no extrato, a contraparte pode não ser conta (saque em espécie, corretora): vira "destino"
        tipo = "conta" if _CONTA.match(c) else "destino"
        ids.setdefault(x, {"id": x, "tipo": tipo, "rotulo": _curto(c), "nova": nova})
        return x

    resp = ss.get("rifs", {}).get(gid)
    rif = None
    if resp and resp.get("status") == "rif":
        r = resp["rif"]
        titulares = {c for e in r.get("envolvidos", []) if e.get("papel") != "contraparte" for c in e.get("contas", [])}
        quem = {c: e for e in r.get("envolvidos", []) for c in e.get("contas", [])}
        de = [f"conta:{c}" for c in contas_rede if c in titulares] or [f"conta:{c}" for c in contas_rede]
        pistas = [{"id": conta(cp["conta_id"], True), "recebido": cp["recebido"], "de": de,
                   "titular": (quem.get(cp["conta_id"]) or {}).get("nome", "")}
                  for cp in r.get("contrapartes_principais", []) if cp["conta_id"] not in g.get("contas", [])]
        # O que o RIF diz sobre pessoas e dados da rede só aparece depois de aberto: abrir é o que vai para a auditoria.
        aberto = gid in ss.get("rif_aberto", ())
        resumo = (motor.resumo_do_rif(r, g, ss.lidos) if aberto else None) or {"reforcos": [], "travas": []}
        rif = {"id": r.get("id", "RIF"), "status": "rif", "comunicacoes": len(r.get("comunicacoes", [])), "pistas": pistas,
               "reforcos": [n["id"] for n in resumo["reforcos"] if n["id"] in ids],
               "homonimos": [{"bo": t["bo"], "nome": t["pessoa"].split(":", 1)[1].split("|")[0]} for t in resumo["travas"]]}
    elif resp:
        rif = {"id": "", "status": resp.get("status"), "motivo": resp.get("motivo", ""), "pistas": []}

    p = next((x for x in reversed(ss.get("pedidos", [])) if x["rede"] == gid), None)
    pedido, dinheiro = None, []
    if p:
        pedido = {"id": p["id"], "status": p["status"], "contas": [conta(c, True) for c in p["pedido"]["contas"]]}
        soma: dict[tuple[str, str], float] = {}
        for e in p.get("extratos") or []:
            for l in e.get("lancamentos", []):
                if l.get("tipo") == "saida" and l.get("contraparte") and l["contraparte"] != "pagador":
                    k = (conta(e["conta_id"], True), conta(l["contraparte"], True))
                    soma[k] = soma.get(k, 0.0) + float(l.get("valor", 0))
        dinheiro = [{"de": a, "para": b, "valor": v} for (a, b), v in soma.items()]
        pedido["aberto"] = bool(p.get("extratos"))
    return {"rede": gid, "rif": rif, "pedido": pedido, "dinheiro": dinheiro}


def mostrar(foco: str | None = None, tocar: bool = False, altura: int = 560, citados: list[str] | None = None,
            sugestoes: list[dict] | None = None):
    """Desenha o grafo. Com `tocar`, a montagem roda sozinha ao abrir; sem, mostra o fim e o botão de rever."""
    dados = montar(foco, citados, sugestoes)
    dados["tocar"] = tocar
    bruto = json.dumps(dados, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    pagina = _HTML.read_text(encoding="utf-8").replace("/*DADOS*/null", bruto)
    st.iframe(pagina, height=altura)


def tocar_agora() -> str:
    """O que animar ao abrir: "lote" depois de uma leitura nova, o nome da etapa quando o processo
    anda (RIF, pedido, assinatura, cofre) ou "" para mostrar só o fim. Cada coisa anima uma vez."""
    ss = st.session_state
    marca = tuple(ss.lidos_hoje)
    etapa = _etapa()
    if marca and ss.get("_grafo_tocado") != marca:
        ss._grafo_tocado = marca
        ss._grafo_etapa = etapa
        return "lote"
    if etapa != ss.get("_grafo_etapa", ""):
        ss._grafo_etapa = etapa
        return etapa
    return ""
