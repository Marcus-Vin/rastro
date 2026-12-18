"""Juiz simulado: decide contas/período e assina a ordem de quebra de sigilo com Ed25519.

A chave privada fica somente aqui (`segredos/juiz_ed25519.pem`), fora do Git e fora da plataforma.
A plataforma da polícia e o banco simulado só conhecem a chave pública para verificar assinaturas.
"""

import json
import os
import re
from datetime import datetime
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from fastapi import FastAPI, HTTPException, status

from rastro.hub import log

RAIZ = Path(__file__).resolve().parents[1]
CHAVE_JUIZ = RAIZ / "segredos" / "juiz_ed25519.pem"
FORA_DA_ASSINATURA = ("assinatura", "chave_publica")
_ISO_DATA = re.compile(r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}(:\d{2})?)?$")


class DecisaoRecusada(Exception):
    """Pedido ou decisão judicial inválida."""


def _texto(valor) -> bool:
    return isinstance(valor, str) and bool(valor.strip())


def validar_periodo(inicio: str | None, fim: str | None) -> tuple[str | None, str | None]:
    inicio_limpo = inicio.strip() if isinstance(inicio, str) and inicio.strip() else None
    fim_limpo = fim.strip() if isinstance(fim, str) and fim.strip() else None
    for nome, valor in (("periodo_inicio", inicio_limpo), ("periodo_fim", fim_limpo)):
        if valor is not None and not _ISO_DATA.fullmatch(valor):
            raise DecisaoRecusada(f"{nome} inválido: use YYYY-MM-DD ou YYYY-MM-DDTHH:MM")
    if inicio_limpo and fim_limpo and inicio_limpo[:10] > fim_limpo[:10]:
        raise DecisaoRecusada("periodo_inicio não pode ser posterior a periodo_fim")
    return inicio_limpo, fim_limpo


def conferir_formato_pedido(pedido) -> None:
    if not isinstance(pedido, dict):
        raise DecisaoRecusada("pedido em formato inválido")
    if not _texto(pedido.get("inquerito")):
        raise DecisaoRecusada("pedido sem inquérito")
    if not _texto(pedido.get("motivo")):
        raise DecisaoRecusada("pedido sem motivo")
    contas = pedido.get("contas")
    if not isinstance(contas, list) or not contas or not all(_texto(c) for c in contas):
        raise DecisaoRecusada("pedido sem contas: quebra genérica é anulada")
    validar_periodo(pedido.get("periodo_inicio"), pedido.get("periodo_fim"))


def bytes_do_pedido(pedido: dict) -> bytes:
    limpo = {k: v for k, v in pedido.items() if k not in FORA_DA_ASSINATURA}
    return json.dumps(limpo, sort_keys=True, ensure_ascii=False).encode("utf-8")


def _chave_privada(caminho_chave: Path | None = None) -> Ed25519PrivateKey:
    destino = caminho_chave or CHAVE_JUIZ
    if not destino.exists():
        destino.parent.mkdir(parents=True, exist_ok=True)
        pem = Ed25519PrivateKey.generate().private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
        try:
            descritor = os.open(destino, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            pass
        else:
            with os.fdopen(descritor, "wb") as arquivo:
                arquivo.write(pem)
    chave = serialization.load_pem_private_key(destino.read_bytes(), password=None)
    if not isinstance(chave, Ed25519PrivateKey):
        raise ValueError(f"{destino.name} não é uma chave Ed25519")
    return chave


def chave_publica(caminho_chave: Path | None = None) -> Ed25519PublicKey | None:
    """Retorna a chave pública existente sem criar chave nova."""
    destino = caminho_chave or CHAVE_JUIZ
    return _chave_privada(destino).public_key() if destino.exists() else None


def chave_publica_hex(caminho_chave: Path | None = None) -> str | None:
    chave = chave_publica(caminho_chave)
    if chave is None:
        return None
    return chave.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()


def verificar_assinatura(
    decisao: dict,
    *,
    chave_publica_esperada: str | None = None,
    caminho_chave: Path | None = None,
) -> bool:
    """Verifica a assinatura Ed25519 contra a chave pública confiável (nunca a que veio no payload)."""
    if not isinstance(decisao, dict):
        return False
    assinatura = decisao.get("assinatura")
    if not isinstance(assinatura, str) or not assinatura:
        return False
    try:
        if chave_publica_esperada is not None:
            chave = Ed25519PublicKey.from_public_bytes(bytes.fromhex(chave_publica_esperada))
        else:
            chave = chave_publica(caminho_chave)
            if chave is None:
                return False
        chave.verify(bytes.fromhex(assinatura), bytes_do_pedido(decisao))
        return True
    except (InvalidSignature, ValueError, TypeError):
        return False


def criar_pedido(
    inquerito: str,
    contas: list[str],
    motivo: str,
    *,
    periodo_inicio: str | None = None,
    periodo_fim: str | None = None,
) -> dict:
    pedido = {
        "inquerito": inquerito,
        "contas": list(contas) if isinstance(contas, (list, tuple)) else contas,
        "motivo": motivo,
        "criado_em": datetime.now().isoformat(timespec="seconds"),
    }
    if periodo_inicio is not None:
        pedido["periodo_inicio"] = periodo_inicio
    if periodo_fim is not None:
        pedido["periodo_fim"] = periodo_fim
    conferir_formato_pedido(pedido)
    return pedido


def assinar(pedido: dict, *, caminho_chave: Path | None = None, registrar_log: bool = True) -> dict:
    """Assina os bytes canônicos do pedido/decisão com a chave Ed25519 do juiz."""
    conferir_formato_pedido(pedido)
    chave = _chave_privada(caminho_chave)
    assinado = {k: v for k, v in pedido.items() if k not in FORA_DA_ASSINATURA}
    assinado["assinatura"] = chave.sign(bytes_do_pedido(pedido)).hex()
    assinado["chave_publica"] = chave.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
    if registrar_log:
        log.registrar("juiz", "pedido_assinado", f"{pedido['inquerito']}: {len(pedido['contas'])} contas")
    return assinado


def decidir(
    pedido: dict,
    *,
    contas_deferidas: list[str] | None = None,
    periodo_inicio: str | None = None,
    periodo_fim: str | None = None,
    deferido: bool = True,
    justificativa: str = "",
    caminho_chave: Path | None = None,
    registrar_log: bool = True,
) -> dict:
    """O juiz simulado decide o pedido (pode reduzir contas ou encurtar período) e assina."""
    conferir_formato_pedido(pedido)
    pedidas = list(dict.fromkeys(pedido["contas"]))

    if contas_deferidas is not None:
        if not isinstance(contas_deferidas, list) or not contas_deferidas:
            raise DecisaoRecusada("contas_deferidas deve ter ao menos uma conta")
        extras = [c for c in contas_deferidas if c not in pedidas]
        if extras:
            raise DecisaoRecusada(f"juiz não pode deferir conta não pedida: {', '.join(extras)}")
        contas_finais = list(dict.fromkeys(contas_deferidas))
    else:
        contas_finais = pedidas

    inicio_ped, fim_ped = validar_periodo(pedido.get("periodo_inicio"), pedido.get("periodo_fim"))
    inicio_dec, fim_dec = validar_periodo(
        periodo_inicio if periodo_inicio is not None else inicio_ped,
        periodo_fim if periodo_fim is not None else fim_ped,
    )
    if inicio_ped and inicio_dec and inicio_dec[:10] < inicio_ped[:10]:
        raise DecisaoRecusada("decisão não pode ampliar periodo_inicio além do pedido")
    if fim_ped and fim_dec and fim_dec[:10] > fim_ped[:10]:
        raise DecisaoRecusada("decisão não pode ampliar periodo_fim além do pedido")

    decisao = {
        "inquerito": pedido["inquerito"],
        "motivo": pedido["motivo"],
        "contas": contas_finais,
        "deferido": bool(deferido),
        "justificativa": justificativa.strip(),
        "decidido_em": datetime.now().isoformat(timespec="seconds"),
    }
    if inicio_dec is not None:
        decisao["periodo_inicio"] = inicio_dec
    if fim_dec is not None:
        decisao["periodo_fim"] = fim_dec
    return assinar(decisao, caminho_chave=caminho_chave, registrar_log=registrar_log)


app = FastAPI(title="Juiz Simulado")


@app.get("/chave-publica")
def api_chave_publica() -> dict:
    return {"chave_publica": chave_publica_hex()}


@app.post("/decisoes")
def api_decidir(corpo: dict) -> dict:
    pedido = corpo.get("pedido", corpo)
    try:
        return decidir(
            pedido,
            contas_deferidas=corpo.get("contas_deferidas"),
            periodo_inicio=corpo.get("periodo_inicio"),
            periodo_fim=corpo.get("periodo_fim"),
            deferido=corpo.get("deferido", True),
            justificativa=corpo.get("justificativa", ""),
        )
    except DecisaoRecusada as erro:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(erro)) from erro
