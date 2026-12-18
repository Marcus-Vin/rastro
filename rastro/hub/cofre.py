"""Compatibilidade: o juiz e o banco simulados agora vivem em `simulado/juiz.py` e `simulado/banco.py`."""

from pathlib import Path

from simulado import banco, juiz

RAIZ = Path(__file__).resolve().parents[2]
EXTRATOS = banco.EXTRATOS
CHAVE_JUIZ = juiz.CHAVE_JUIZ
FORA_DA_ASSINATURA = juiz.FORA_DA_ASSINATURA

CofreRecusado = juiz.DecisaoRecusada


def criar_pedido(inquerito: str, contas: list[str], motivo: str) -> dict:
    return juiz.criar_pedido(inquerito, contas, motivo)


def assinar(pedido: dict) -> dict:
    return juiz.assinar(pedido, caminho_chave=CHAVE_JUIZ)


def abrir(pedido_assinado: dict, contas_permitidas: list[str]) -> list[dict]:
    permitidas = list(contas_permitidas) if contas_permitidas is not None else []
    return banco.gerar_extrato(
        pedido_assinado,
        permitidas,
        caminho_extratos=EXTRATOS,
        caminho_chave=CHAVE_JUIZ,
    )
