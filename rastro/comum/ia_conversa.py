"""Conversa da IA com ferramentas, um turno por chamada, com cache e replay (issue #54).

Arquivo novo de propósito: não altera `ia.py` nem `chamar`, então o cache das
outras tarefas continua valendo. Reusa de `ia.py` o modelo, o modo, a pasta do
cache e o cliente.
"""

import hashlib
import json
import os
import threading
from datetime import datetime, timezone

from rastro.comum import ia
from rastro.comum.ia import CacheAusente

MAX_TOKENS = 16000
EFFORT = "medium"
def calcular_hash_conversa(tarefa: str, sistema: str, ferramentas: list[dict], mensagens: list[dict],
                           modelo: str | None = None) -> str:
    """sha256 de modelo, tarefa, texto do prompt, definição das ferramentas e mensagens até aqui."""
    partes = {
        "modelo": modelo or ia.MODELO,
        "tarefa": tarefa,
        "prompt": sistema,
        "ferramentas": ferramentas,
        "mensagens": mensagens,
    }
    texto = json.dumps(ia._lf(partes), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def _bloco_em_dict(bloco) -> dict:
    # Igual ao que o SDK faz quando recebe `response.content` de volta: nada é editado.
    if isinstance(bloco, dict):
        return bloco
    return bloco.model_dump(mode="json", exclude_unset=True)


def _conversar_api(sistema: str, ferramentas: list[dict], mensagens: list[dict], modelo: str | None = None) -> dict:
    modelo = modelo or ia.MODELO
    resposta = ia.criar_cliente().messages.create(
        model=modelo,
        max_tokens=MAX_TOKENS,
        thinking={"type": "adaptive"},
        output_config={"effort": EFFORT},
        system=[{"type": "text", "text": sistema, "cache_control": {"type": "ephemeral"}}],
        tools=ferramentas,
        tool_choice={"type": "auto"},
        messages=mensagens,
    )
    return {
        "content": [_bloco_em_dict(bloco) for bloco in resposta.content],
        "stop_reason": resposta.stop_reason,
        "modelo": getattr(resposta, "model", None) or modelo,
    }


def conversar_turno(tarefa: str, sistema: str, ferramentas: list[dict], mensagens: list[dict],
                    forcar_ao_vivo: bool = False, modelo: str | None = None) -> dict:
    """Um turno da IA numa conversa com ferramentas: `{"content", "stop_reason", "modelo"}`.

    `content` é o conteúdo inteiro da resposta (com os blocos de thinking), para
    voltar sem edição na mensagem seguinte. Replay: lê o cache ou levanta
    `CacheAusente` dizendo o turno. Ao vivo: chama a API e grava. Não usa nem
    altera `ia.chamar`: o cache das outras tarefas não muda.
    """
    sistema, ferramentas, mensagens = ia._lf(sistema), ia._lf(ferramentas), ia._lf(mensagens)
    modelo = modelo or ia.MODELO  # a tarefa pode usar outro modelo; o de `ia.chamar` não muda
    hash_chamada = calcular_hash_conversa(tarefa, sistema, ferramentas, mensagens, modelo)
    arquivo = ia.caminho_cache(tarefa, hash_chamada)
    turno = 1 + sum(1 for mensagem in mensagens if mensagem.get("role") == "assistant")

    if not (forcar_ao_vivo or ia.modo() == "ao_vivo"):
        if not arquivo.exists():
            raise CacheAusente(
                f"Replay sem cache: falta o turno {turno} da tarefa '{tarefa}' ({arquivo.name}). "
                "A consulta ainda não foi gravada, ou o grafo mudou desde a gravação. "
                "Rode esta consulta com RASTRO_MODO=ao_vivo para gravar."
            )
        return json.loads(arquivo.read_text(encoding="utf-8"))["saida"]

    saida = _conversar_api(sistema, ferramentas, mensagens, modelo)
    registro = {
        "tarefa": tarefa,
        "modelo": modelo,
        "hash": hash_chamada,
        "data": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "turno": turno,
        "mensagens": mensagens,
        "saida": saida,
    }
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    provisorio = arquivo.with_name(f"{arquivo.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        provisorio.write_text(
            json.dumps(registro, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
        provisorio.replace(arquivo)
    finally:
        provisorio.unlink(missing_ok=True)
    return saida
