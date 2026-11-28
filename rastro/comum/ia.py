"""Ponto único para chamar a IA e gravar a resposta (ESCOPO.md, Parte 3).

Replay (padrão) só lê `cache/ia/<tarefa>/<hash>.json`; ao vivo chama a API e
grava. A chave da API vem só do `.env` e nunca entra em log, cache ou saída.
"""

import hashlib
import json
import logging
import os
import re
import threading
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel

RAIZ = Path(__file__).resolve().parents[2]
PASTA_PROMPTS = Path(__file__).resolve().parent / "prompts"
PASTA_CACHE = RAIZ / "cache" / "ia"

MODELO = "claude-haiku-5-5"
MAX_TOKENS = 4000

load_dotenv(RAIZ / ".env")

log = logging.getLogger(__name__)


RECUSA = {"dados": [], "recusa": True}


class CacheAusente(LookupError):
    """No replay, a resposta desta entrada ainda não foi gravada."""


class CacheInvalido(CacheAusente):
    """O arquivo do cache existe, mas não traz uma saída no formato da tarefa."""


class RespostaInvalida(RuntimeError):
    """A IA respondeu, mas a saída não serve: cortada ou fora do formato."""


def _envelope_ok(saida) -> bool:
    if not isinstance(saida, dict):
        return False
    if (
        saida.keys() == RECUSA.keys()
        and saida.get("dados") == []
        and saida.get("recusa") is True
    ):
        return True
    return (
        saida.keys() == {"dados"}
        and isinstance(saida["dados"], list)
        and all(isinstance(item, dict) for item in saida["dados"])
    )


def _lf(valor):
    if isinstance(valor, str):
        return valor.replace("\r\n", "\n")
    if isinstance(valor, dict):
        return {chave: _lf(item) for chave, item in valor.items()}
    if isinstance(valor, (list, tuple)):
        return [_lf(item) for item in valor]
    return valor


def ler_prompt(tarefa: str) -> str:
    return _lf((PASTA_PROMPTS / f"{tarefa}.md").read_text(encoding="utf-8"))


def calcular_hash(tarefa: str, entrada: dict, schema: type[BaseModel], prompt: str | None = None) -> str:
    """sha256 de modelo, tarefa, texto do prompt, schema JSON e entrada."""
    entrada = _lf(entrada)
    partes = {
        "modelo": MODELO,
        "tarefa": tarefa,
        "prompt": ler_prompt(tarefa) if prompt is None else prompt,
        "schema": schema.model_json_schema(),
        "entrada": entrada,
        "mensagem": montar_fonte(entrada),
    }
    texto = json.dumps(_lf(partes), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def caminho_cache(tarefa: str, hash_chamada: str) -> Path:
    return PASTA_CACHE / tarefa / f"{hash_chamada}.json"


def modo() -> str:
    return os.environ.get("RASTRO_MODO", "replay").strip().lower() or "replay"


@lru_cache(maxsize=1)
def criar_cliente():
    from anthropic import Anthropic

    return Anthropic(max_retries=5)


def _marca(entrada: dict) -> str:
    texto = json.dumps(_lf(entrada), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()[:16]


def montar_fonte(entrada: dict) -> str:
    """Mensagem do usuário: a fonte como dado, entre tags literais.

    O texto vai sem alteração. As partes são numeradas ("2 de 3") e levam um
    código da entrada, para um </fonte> escrito no BO não encerrar a leitura.
    """
    marca = _marca(entrada)
    if isinstance(entrada.get("texto"), str):
        partes = [("texto", entrada["texto"])]
        for anexo in entrada.get("anexos") or []:
            partes.append((re.sub(r"[^\w-]", "_", str(anexo.get("tipo"))), anexo.get("texto") or ""))
        corpo = "\n".join(
            f'<parte-{marca} fonte="{nome}" parte="{i} de {len(partes)}">\n{texto}\n</parte-{marca}>'
            for i, (nome, texto) in enumerate(partes, 1)
        )
    else:
        corpo = json.dumps(entrada, ensure_ascii=False, indent=2)
    return f"<fonte>\n{corpo}\n</fonte>"


def _chamar_api(prompt: str, entrada: dict, schema: type[BaseModel]) -> dict:
    from anthropic import transform_schema

    resposta = criar_cliente().beta.messages.create(
        model=MODELO,
        max_tokens=MAX_TOKENS,
        output_config={
            "effort": "low",
            "format": {"type": "json_schema", "schema": transform_schema(schema)},
        },
        system=[{"type": "text", "text": prompt, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": montar_fonte(entrada)}],
    )
    # O motivo da parada vem antes do texto: a recusa pode trazer texto nenhum, vazio ou uma frase.
    if resposta.stop_reason == "refusal":
        return dict(RECUSA)
    if resposta.stop_reason == "max_tokens":
        raise RespostaInvalida(
            f"A resposta da IA foi cortada no limite de {MAX_TOKENS} tokens (stop_reason='max_tokens')."
        )
    texto = "".join(bloco.text for bloco in resposta.content if getattr(bloco, "type", None) == "text")
    try:
        saida = json.loads(texto)
    except json.JSONDecodeError as erro:
        raise RespostaInvalida(
            f"A IA devolveu uma saída fora do formato (stop_reason={resposta.stop_reason!r})."
        ) from erro
    if not _envelope_ok(saida):
        raise RespostaInvalida(
            f"A IA devolveu uma saída fora do formato (stop_reason={resposta.stop_reason!r})."
        )
    return saida


def _ler_cache(arquivo: Path, tarefa: str, id_entrada: str) -> dict:
    try:
        saida = json.loads(arquivo.read_text(encoding="utf-8"))["saida"]
        if not _envelope_ok(saida):
            raise ValueError("envelope fora do formato")
    except (ValueError, KeyError, TypeError, AttributeError) as erro:
        raise CacheInvalido(
            f"Cache inválido: a resposta gravada da tarefa '{tarefa}' para a entrada '{id_entrada}' "
            f"({arquivo.name}) não está no formato esperado. Mostre o arquivo ao dono do P2; não apague sem conferir."
        ) from erro
    return saida


def chamar(tarefa: str, entrada: dict, schema: type[BaseModel], forcar_ao_vivo: bool = False) -> dict:
    """Devolve a resposta da IA para `entrada`, validada contra `schema`.

    Replay: lê o cache ou levanta `CacheAusente`. `RASTRO_MODO=ao_vivo`: usa a
    resposta já gravada e só chama a API (e grava) para o que falta ou está
    inválido. `forcar_ao_vivo=True`: chama a API sempre e regrava.
    Recusa do modelo vira `{"dados": [], "recusa": True}`.
    """
    entrada = _lf(entrada)
    prompt = ler_prompt(tarefa)
    hash_chamada = calcular_hash(tarefa, entrada, schema, prompt)
    arquivo = caminho_cache(tarefa, hash_chamada)
    id_entrada = entrada.get("id", "sem id")

    if not (forcar_ao_vivo or modo() == "ao_vivo"):
        if not arquivo.exists():
            raise CacheAusente(
                f"Replay sem cache: falta a resposta da tarefa '{tarefa}' para a entrada "
                f"'{id_entrada}' ({arquivo.name}). Rode esta entrada com RASTRO_MODO=ao_vivo "
                "para gravar."
            )
        return _ler_cache(arquivo, tarefa, id_entrada)

    if not forcar_ao_vivo and arquivo.exists():
        try:
            return _ler_cache(arquivo, tarefa, id_entrada)
        except CacheInvalido:
            log.warning(
                "Cache inválido da tarefa '%s' para a entrada '%s' (%s): chamando a API de novo.",
                tarefa, id_entrada, arquivo.name,
            )

    saida = _chamar_api(prompt, entrada, schema)
    if saida.get("recusa"):
        log.warning("A IA recusou a tarefa '%s' para a entrada '%s'.", tarefa, id_entrada)
    registro = {
        "tarefa": tarefa,
        "modelo": MODELO,
        "hash": hash_chamada,
        "data": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "entrada": entrada,
        "saida": saida,
    }
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    # Grava ao lado e troca no fim: gravação interrompida não estraga o cache que já existia.
    provisorio = arquivo.with_name(f"{arquivo.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        provisorio.write_text(
            json.dumps(registro, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
        provisorio.replace(arquivo)
    finally:
        provisorio.unlink(missing_ok=True)
    return saida
