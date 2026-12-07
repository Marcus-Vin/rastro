"""Estado da sessão: o que já foi lido, as redes, os pedidos de RIF e os pedidos ao juiz."""

from concurrent.futures import ThreadPoolExecutor, as_completed

import streamlit as st

from tela import banco_grafo, dados, motor

ANA = "BO-0001"


def iniciar():
    ss = st.session_state
    if ss.get("iniciado"):
        return
    banco_grafo.sincronizar()
    todos = {b["id"]: b for b in dados.bos()}
    extracao = dados.extracao_policia()
    lote = [i for i in dados.lote_novo() if i in todos]
    # BO escrito na tela e guardado no Neo4j sem leitura (a leitura falhou): volta para a fila.
    lote += [i for i in todos if i.startswith("BO-N") and i not in extracao]
    ss.bos = todos
    ss.lote = lote
    ss.lidos = {i: extracao[i] for i in todos if i in extracao and i not in lote}
    ss.lidos_hoje = []
    ss.erros = {}
    ss.redes, ss.travas = motor.montar_redes(ss.lidos, ss.bos)
    ss.rifs = {}
    ss.pedidos_rif = []
    ss.rif_aberto = set()
    ss.pedidos = []
    ss.rede_aberta = None
    ss.iniciado = True


def rede_de(bid: str) -> dict | None:
    return next((g for g in st.session_state.redes if bid in g["itens"]), None)


def valor_do_bo(bid: str) -> float:
    item = st.session_state.lidos.get(bid)
    if not item:
        return 0.0
    # O motor marca o valor pago pela vítima como "não liga casos" (aceito=False): o trecho foi
    # conferido, só não serve de ligação. Para somar o prejuízo ele vale; o de trecho recusado, não.
    candidatos = [d for d in item["dados"] if d["campo"] == "valor"
                  and (d.get("aceito", True) or str(d.get("motivo", "")).startswith("valor da vítima"))]
    # Vale o comprovante; sem ele, o menor valor do relato: o preço anunciado ("moto por R$ 3.200")
    # também é lido como valor, e o que a vítima pagou de sinal nunca passa dele.
    valores = []
    for d in candidatos:
        try:
            valores.append((d["fonte"] != "comprovante_pix", float(str(d["padronizado"]).replace(",", "."))))
        except ValueError:
            continue
    return min(valores)[1] if valores else 0.0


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
        return "fora de rede", "neutro"
    r = resumo(g)
    if all(i in ss.lidos_hoje for i in g["itens"]):
        return f"rede nova {g['grupo_id']}", "alerta"
    return f"rede {g['grupo_id']}", "ok"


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
    ss.redes, ss.travas = motor.montar_redes(ss.lidos, ss.bos)
    motor.registrar("policia", "lote_lido", f"{len(fila)} BOs lidos ({'IA ao vivo' if ao_vivo else 'cache'})")


def novo_bo(texto: str, delegacia: str) -> str:
    ss = st.session_state
    usados = set(ss.bos) | banco_grafo.ids()
    n = sum(1 for i in usados if i.startswith("BO-N")) + 1
    while f"BO-N{n:03d}" in usados:
        n += 1
    bid = f"BO-N{n:03d}"
    ss.bos[bid] = {"id": bid, "delegacia": delegacia or "Plantão", "registrado_em": motor.agora()[:10],
                   "texto": texto, "anexos": []}
    ss.lote.append(bid)
    banco_grafo.guardar_bo(ss.bos[bid])
    return bid


def avisar(texto: str):
    """Guarda um aviso curto do que acabou de acontecer; o app.py mostra no próximo desenho da tela."""
    st.session_state._aviso = texto


def resumo_do_lote() -> str:
    ss = st.session_state
    na_rede = [b for b in ss.lote if b in ss.lidos and rede_de(b)]
    fora = [b for b in ss.lote if b in ss.lidos and not rede_de(b)]
    return f"{len(na_rede) + len(fora)} BOs lidos: {len(na_rede)} na rede, {len(fora)} fora."
