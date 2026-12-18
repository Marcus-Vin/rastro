"""Banco simulado (zona vermelha): único módulo que lê `dados/extratos.jsonl`.

Só libera extratos quando recebe uma decisão judicial com assinatura Ed25519 válida,
e filtra contas e lançamentos estritamente ao que foi deferido pelo juiz.
"""

import json
from pathlib import Path

from fastapi import FastAPI, HTTPException, status

from rastro.hub import log
from simulado import juiz

RAIZ = Path(__file__).resolve().parents[1]
EXTRATOS = RAIZ / "dados" / "extratos.jsonl"


class ExtratoRecusado(juiz.DecisaoRecusada):
    """O banco simulado recusou liberar o extrato."""


def _dentro_do_periodo(em: str | None, inicio: str | None, fim: str | None) -> bool:
    if not inicio and not fim:
        return True
    if not isinstance(em, str) or len(em) < 10:
        return False
    if inicio:
        alvo = em[:len(inicio)] if len(inicio) > 10 else em[:10]
        if alvo < inicio:
            return False
    if fim:
        alvo = em[:len(fim)] if len(fim) > 10 else em[:10]
        if alvo > fim:
            return False
    return True


def _recusar(pedido, motivo: str, *, registrar_log: bool = True):
    inquerito = pedido.get("inquerito") if isinstance(pedido, dict) else None
    ident = inquerito if isinstance(inquerito, str) and inquerito.strip() else "pedido sem inquérito"
    if registrar_log:
        log.registrar("cofre", "recusa", f"{ident}: {motivo}")
    raise ExtratoRecusado(motivo)


def gerar_extrato(
    decisao_assinada: dict,
    contas_permitidas: list[str] | None = None,
    *,
    chave_publica_esperada: str | None = None,
    caminho_extratos: Path | None = None,
    caminho_chave: Path | None = None,
    registrar_log: bool = True,
) -> list[dict]:
    """Devolve o extrato somente das contas e do período deferidos na decisão assinada."""
    try:
        juiz.conferir_formato_pedido(decisao_assinada)
    except juiz.DecisaoRecusada as recusa:
        _recusar(decisao_assinada, str(recusa), registrar_log=registrar_log)

    if decisao_assinada.get("deferido") is False:
        _recusar(decisao_assinada, "pedido judicial indeferido pelo juiz", registrar_log=registrar_log)

    if not juiz.verificar_assinatura(
        decisao_assinada,
        chave_publica_esperada=chave_publica_esperada,
        caminho_chave=caminho_chave,
    ):
        _recusar(
            decisao_assinada,
            "assinatura do juiz inválida ou pedido alterado depois de assinado",
            registrar_log=registrar_log,
        )

    contas = list(dict.fromkeys(decisao_assinada["contas"]))
    if contas_permitidas is not None:
        permitidas = set(contas_permitidas)
        fora = [c for c in contas if c not in permitidas]
        if fora:
            _recusar(
                decisao_assinada,
                f"conta fora da rede e do RIF: {', '.join(fora)}. Quebra genérica é anulada.",
                registrar_log=registrar_log,
            )

    inicio = decisao_assinada.get("periodo_inicio")
    fim = decisao_assinada.get("periodo_fim")
    arquivo_extratos = caminho_extratos or EXTRATOS

    por_conta = {}
    with arquivo_extratos.open(encoding="utf-8") as arquivo:
        for linha in arquivo:
            if not linha.strip():
                continue
            extrato = json.loads(linha)
            conta_id = extrato["conta_id"]
            if conta_id in contas:
                lancamentos = [
                    l for l in extrato.get("lancamentos", [])
                    if _dentro_do_periodo(l.get("em"), inicio, fim)
                ]
                por_conta[conta_id] = {"conta_id": conta_id, "lancamentos": lancamentos}

    extratos = [por_conta[c] for c in contas if c in por_conta]
    if registrar_log:
        log.registrar(
            "cofre",
            "cofre_aberto",
            f"{decisao_assinada['inquerito']}: {len(extratos)} extratos de {len(contas)} contas pedidas",
        )
    return extratos


app = FastAPI(title="Banco Simulado")


@app.post("/extratos")
def api_gerar_extrato(corpo: dict) -> dict:
    decisao = corpo.get("decisao", corpo)
    contas_permitidas = corpo.get("contas_permitidas")
    try:
        extratos = gerar_extrato(decisao, contas_permitidas)
        return {"extratos": extratos}
    except ExtratoRecusado as erro:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(erro)) from erro
