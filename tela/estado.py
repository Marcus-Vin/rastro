"""Estado da sessão: o que já foi lido, as redes, as consultas ao hub e os pedidos."""

from concurrent.futures import ThreadPoolExecutor, as_completed

import streamlit as st

from tela import dados, motor

ANA = "BO-0001"


def iniciar():
    ss = st.session_state
    if ss.get("iniciado"):
        return
    todos = {b["id"]: b for b in dados.bos()}
    lote = [i for i in dados.lote_novo() if i in todos]
    extracao = dados.extracao_policia()
    ss.bos = todos
    ss.lote = lote
    ss.lidos = {i: extracao[i] for i in todos if i in extracao and i not in lote}
    ss.lidos_hoje = []
    ss.erros = {}
    ss.redes, ss.travas = motor.montar_redes(ss.lidos)
    ss.hub = {}
    ss.consultas_banco = []
    ss.pedidos = []
    ss.rede_aberta = None
    ss.iniciado = True


def rede_de(bid: str) -> dict | None:
    return next((g for g in st.session_state.redes if bid in g["itens"]), None)


def valor_do_bo(bid: str) -> float:
    item = st.session_state.lidos.get(bid)
    if not item:
        return 0.0
    candidatos = [d for d in item["dados"] if d["campo"] == "valor" and d.get("aceito", True)]
    candidatos.sort(key=lambda d: d["fonte"] != "comprovante_pix")
    for d in candidatos:
        try:
            return float(str(d["padronizado"]).replace(",", "."))
        except ValueError:
            continue
    return 0.0


def resumo(g: dict) -> dict:
    bos = [i for i in g["itens"] if i.startswith("BO-")]
    hoje = [i for i in bos if i in st.session_state.lidos_hoje]
    return {"vitimas": len(bos), "prejuizo": sum(valor_do_bo(i) for i in bos), "contas": len(g.get("contas", [])),
            "hoje": hoje}


def redes_ordenadas() -> list[dict]:
    return sorted(st.session_state.redes, key=lambda g: (resumo(g)["vitimas"], resumo(g)["prejuizo"]), reverse=True)


def destino(bid: str) -> tuple[str, str]:
    ss = st.session_state
    if bid in ss.erros:
        return f"não lido: {ss.erros[bid]}", "perigo"
    if bid not in ss.lidos:
        return "aguardando leitura", "neutro"
    g = rede_de(bid)
    if not g:
        return "caso solto: nenhuma ligação com outro caso", "neutro"
    r = resumo(g)
    if all(i in ss.lidos_hoje for i in g["itens"]):
        return f"rede nova {g['grupo_id']} ({r['vitimas']} vítimas)", "alerta"
    return f"entrou na rede {g['grupo_id']}: {r['vitimas']} vítimas, {_reais(r['prejuizo'])}", "ok"


def _reais(v: float) -> str:
    return "R$ " + f"{v:,.0f}".replace(",", ".")


def pendentes() -> list[str]:
    ss = st.session_state
    return [i for i in ss.lote if i not in ss.lidos]


def processar_lote(ao_vivo: bool, escrever):
    """Lê os BOs pendentes, 8 por vez, e remonta as redes. `escrever` recebe uma linha por BO."""
    ss = st.session_state
    fila = pendentes()
    with ThreadPoolExecutor(max_workers=8) as pool:
        futuros = {pool.submit(motor.ler_bo, ss.bos[i], ao_vivo): i for i in fila}
        for f in as_completed(futuros):
            bid = futuros[f]
            try:
                item = f.result()
                ss.lidos[bid] = item
                ss.erros.pop(bid, None)
                if bid not in ss.lidos_hoje:
                    ss.lidos_hoje.append(bid)
                ok = sum(1 for d in item["dados"] if d.get("aceito", True))
                fora = len(item["dados"]) - ok
                escrever(f"**{bid}** lido: {ok} dados conferidos, {fora} descartados")
            except Exception as e:  # um BO com problema não derruba o lote
                ss.erros[bid] = str(e)
                escrever(f"**{bid}**: não deu para ler ({e})")
    ss.redes, ss.travas = motor.montar_redes(ss.lidos)
    motor.registrar("policia", "lote_lido", f"{len(fila)} BOs lidos ({'IA ao vivo' if ao_vivo else 'cache'})")


def novo_bo(texto: str, delegacia: str) -> str:
    ss = st.session_state
    n = sum(1 for i in ss.bos if i.startswith("BO-N")) + 1
    bid = f"BO-N{n:03d}"
    ss.bos[bid] = {"id": bid, "delegacia": delegacia or "Plantão", "registrado_em": motor.agora()[:10],
                   "texto": texto, "anexos": []}
    ss.lote.append(bid)
    return bid
