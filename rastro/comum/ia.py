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


class CacheAusente(LookupError):
    """No replay, a resposta desta entrada ainda não foi gravada."""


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
    partes = {
        "modelo": MODELO,
        "tarefa": tarefa,
        "prompt": ler_prompt(tarefa) if prompt is None else prompt,
        "schema": schema.model_json_schema(),
        "entrada": entrada,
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


_MARCA_FONTE = re.compile(r"<(/?)\s*fonte\s*>", re.IGNORECASE)


def _como_dado(texto: str) -> str:
    # O texto não pode fechar o <fonte> por conta própria.
    return _MARCA_FONTE.sub(r"<\1 fonte>", texto)


def montar_fonte(entrada: dict) -> str:
    """Mensagem do usuário: a fonte como dado, dentro de <fonte>...</fonte>."""
    if isinstance(entrada.get("texto"), str):
        partes = [("texto", entrada["texto"])]
        for anexo in entrada.get("anexos") or []:
            partes.append((anexo["tipo"], anexo["texto"]))
        corpo = "\n".join(
            f'<parte fonte="{nome}">\n{_como_dado(texto)}\n</parte>' for nome, texto in partes
        )
    else:
        corpo = _como_dado(json.dumps(entrada, ensure_ascii=False, indent=2))
    return f"<fonte>\n{corpo}\n</fonte>"


def _chamar_api(prompt: str, entrada: dict, schema: type[BaseModel]) -> dict:
    resposta = criar_cliente().beta.messages.parse(
        model=MODELO,
        max_tokens=MAX_TOKENS,
        output_config={"effort": "low"},
        system=[{"type": "text", "text": prompt, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": montar_fonte(entrada)}],
        output_format=schema,
    )
    if resposta.stop_reason == "refusal":
        return {"dados": [], "recusa": True}
    if resposta.parsed_output is None:
        raise RuntimeError(
            f"A IA não devolveu uma resposta válida (stop_reason={resposta.stop_reason!r})."
        )
    return resposta.parsed_output.model_dump(mode="json")


def chamar(tarefa: str, entrada: dict, schema: type[BaseModel], forcar_ao_vivo: bool = False) -> dict:
    """Devolve a resposta da IA para `entrada`, validada contra `schema`.

    Replay: lê o cache ou levanta `CacheAusente`. Ao vivo (`RASTRO_MODO=ao_vivo`
    ou `forcar_ao_vivo=True`): chama a API e grava o arquivo do cache.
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
        return json.loads(arquivo.read_text(encoding="utf-8"))["saida"]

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
