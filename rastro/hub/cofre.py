"""Cofre da zona vermelha (ESCOPO, Bloco 3): o extrato só sai com a assinatura do "juiz".

Este é o único módulo que lê `dados/extratos.jsonl`. O par de chaves Ed25519 do "juiz" é criado no
primeiro uso em `segredos/`, que fica fora do Git. Toda assinatura, abertura e recusa vai para o log.
"""

import json
import os
from datetime import datetime
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from rastro.hub import log

RAIZ = Path(__file__).resolve().parents[2]
EXTRATOS = RAIZ / "dados" / "extratos.jsonl"
CHAVE_JUIZ = RAIZ / "segredos" / "juiz_ed25519.pem"
FORA_DA_ASSINATURA = ("assinatura", "chave_publica")


class CofreRecusado(Exception):
    """O cofre não abre; a mensagem é o motivo."""


def _texto(valor) -> bool:
    return isinstance(valor, str) and bool(valor.strip())


def _conferir_formato(pedido) -> None:
    if not isinstance(pedido, dict):
        raise CofreRecusado("pedido em formato inválido")
    if not _texto(pedido.get("inquerito")):
        raise CofreRecusado("pedido sem inquérito")
    if not _texto(pedido.get("motivo")):
        raise CofreRecusado("pedido sem motivo")
    contas = pedido.get("contas")
    if not isinstance(contas, list) or not contas or not all(_texto(c) for c in contas):
        raise CofreRecusado("pedido sem contas: quebra genérica é anulada")


def _bytes_do_pedido(pedido: dict) -> bytes:
    limpo = {k: v for k, v in pedido.items() if k not in FORA_DA_ASSINATURA}
    return json.dumps(limpo, sort_keys=True, ensure_ascii=False).encode("utf-8")


def _chave_privada() -> Ed25519PrivateKey:
    if not CHAVE_JUIZ.exists():
        CHAVE_JUIZ.parent.mkdir(parents=True, exist_ok=True)
        pem = Ed25519PrivateKey.generate().private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
        try:
            descritor = os.open(CHAVE_JUIZ, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            pass  # outro processo criou a chave primeiro: vale a dele
        else:
            with os.fdopen(descritor, "wb") as arquivo:
                arquivo.write(pem)
    chave = serialization.load_pem_private_key(CHAVE_JUIZ.read_bytes(), password=None)
    if not isinstance(chave, Ed25519PrivateKey):
        raise ValueError(f"{CHAVE_JUIZ.name} não é uma chave Ed25519")
    return chave


def _chave_publica() -> Ed25519PublicKey | None:
    """A chave que vale é a de `segredos/`, nunca a que vem dentro do pedido."""
    return _chave_privada().public_key() if CHAVE_JUIZ.exists() else None


def _recusar(pedido, motivo: str):
    inquerito = pedido.get("inquerito") if isinstance(pedido, dict) else None
    log.registrar("cofre", "recusa", f"{inquerito if _texto(inquerito) else 'pedido sem inquérito'}: {motivo}")
    raise CofreRecusado(motivo)


def criar_pedido(inquerito: str, contas: list[str], motivo: str) -> dict:
    """A polícia monta o pedido. Ele ainda não abre nada: falta a assinatura do juiz."""
    pedido = {"inquerito": inquerito, "contas": list(contas) if isinstance(contas, (list, tuple)) else contas,
              "motivo": motivo, "criado_em": datetime.now().isoformat(timespec="seconds")}
    _conferir_formato(pedido)
    return pedido


def assinar(pedido: dict) -> dict:
    """O "juiz" assina os bytes do pedido. Devolve uma cópia com `assinatura` e `chave_publica` (hex)."""
    _conferir_formato(pedido)
    chave = _chave_privada()
    assinado = {k: v for k, v in pedido.items() if k not in FORA_DA_ASSINATURA}
    assinado["assinatura"] = chave.sign(_bytes_do_pedido(pedido)).hex()
    assinado["chave_publica"] = chave.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
    log.registrar("juiz", "pedido_assinado", f"{pedido['inquerito']}: {len(pedido['contas'])} contas")
    return assinado


def abrir(pedido_assinado: dict, contas_permitidas: list[str]) -> list[dict]:
    """Devolve o extrato só das contas do pedido, se a assinatura confere e todas são permitidas.

    `contas_permitidas` são as contas da rede da polícia mais as que o RIF apontou.
    Levanta `CofreRecusado(motivo)` e registra a recusa no log.
    """
    try:
        _conferir_formato(pedido_assinado)
    except CofreRecusado as recusa:
        _recusar(pedido_assinado, str(recusa))

    chave = _chave_publica()
    try:
        if chave is None:
            raise InvalidSignature
        chave.verify(bytes.fromhex(pedido_assinado.get("assinatura") or ""), _bytes_do_pedido(pedido_assinado))
    except (InvalidSignature, ValueError, TypeError):
        _recusar(pedido_assinado, "assinatura do juiz inválida ou pedido alterado depois de assinado")

    contas = list(dict.fromkeys(pedido_assinado["contas"]))
    permitidas = set(contas_permitidas or [])
    fora = [c for c in contas if c not in permitidas]
    if fora:
        _recusar(pedido_assinado, f"conta fora da rede e do RIF: {', '.join(fora)}. Quebra genérica é anulada.")

    por_conta = {}
    with EXTRATOS.open(encoding="utf-8") as arquivo:
        for linha in arquivo:
            if linha.strip():
                extrato = json.loads(linha)
                if extrato["conta_id"] in contas:
                    por_conta[extrato["conta_id"]] = extrato
    extratos = [por_conta[c] for c in contas if c in por_conta]
    log.registrar("cofre", "cofre_aberto",
                  f"{pedido_assinado['inquerito']}: {len(extratos)} extratos de {len(contas)} contas pedidas")
    return extratos
