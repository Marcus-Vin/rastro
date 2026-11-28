"""Concorrente "prompt único": todos os BOs num prompt só, no modelo mais forte.

Responde à pergunta "é só um prompt?": se o pipeline do Rastro Polícia ganhar
deste concorrente no placar, a resposta é não. Só lê BOs, para comparar com o
sistema `policia`, que vê a mesma entrada.

Uso: `python -m placar.prompt_unico` (padrão `RASTRO_MODO=replay`).
"""

import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import anthropic
from pydantic import BaseModel

from rastro.comum.modelos import BO

RAIZ = Path(__file__).resolve().parent.parent
TAREFA = "prompt_unico"
MODELO = "claude-opus-5-5"
# Sem streaming, o SDK recusa max_tokens acima de ~21333 (estima 3600 s × max_tokens / 128000 > 600 s).
MAX_TOKENS = 16000
CAMINHO_PROMPT = Path(__file__).resolve().parent / "prompts" / "prompt_unico.md"


class ErroPromptUnico(Exception):
    pass


class GrupoProposto(BaseModel):
    itens: list[str]
    motivo: str


class RespostaPromptUnico(BaseModel):
    grupos: list[GrupoProposto]


# ---------- Entrada ----------

def pasta_dados() -> Path:
    """`RASTRO_DADOS`, ou `dados/` se o corpus existir, ou `dados/exemplo/`."""
    if os.environ.get("RASTRO_DADOS"):
        return Path(os.environ["RASTRO_DADOS"])
    dados = RAIZ / "dados"
    return dados if (dados / "bos.jsonl").exists() else dados / "exemplo"


def pasta_saidas() -> Path:
    return Path(os.environ.get("RASTRO_SAIDAS", RAIZ / "saidas"))


def ler_bos(caminho: Path) -> list[BO]:
    if not caminho.exists():
        raise ErroPromptUnico(f"não achei {caminho}")
    with open(caminho, encoding="utf-8") as f:
        return [BO.model_validate_json(linha) for linha in f if linha.strip()]


def _neutralizar(texto: str) -> str:
    """Impede que o texto do BO feche ou abra uma tag <fonte> falsa."""
    return texto.replace("<fonte", "&lt;fonte").replace("</fonte", "&lt;/fonte")


def montar_entrada(bos: list[BO]) -> str:
    blocos = []
    for bo in bos:
        partes = [f"Delegacia: {bo.delegacia}", f"Registrado em: {bo.registrado_em}", "", bo.texto]
        for anexo in bo.anexos:
            partes += ["", f"[anexo: {anexo.tipo}]", anexo.texto]
        corpo = _neutralizar("\n".join(partes))
        blocos.append(f'<fonte id="{bo.id}">\n{corpo}\n</fonte>')
    return "\n\n".join(blocos)


def ler_prompt() -> str:
    return CAMINHO_PROMPT.read_text(encoding="utf-8")


# ---------- Cache e replay (PROVISÓRIO: trocar por rastro.comum.ia) ----------

def _sem_crlf(texto: str) -> str:
    return texto.replace("\r\n", "\n")


def chave_cache(modelo: str, prompt: str, entrada: str) -> str:
    carga = {"modelo": modelo, "prompt": _sem_crlf(prompt), "entrada": _sem_crlf(entrada)}
    serial = json.dumps(carga, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(serial.encode("utf-8")).hexdigest()


def pasta_cache() -> Path:
    return Path(os.environ.get("RASTRO_CACHE", RAIZ / "cache" / "ia")) / TAREFA


def _modo() -> str:
    modo = os.environ.get("RASTRO_MODO", "replay")
    if modo not in ("replay", "ao_vivo"):
        raise ErroPromptUnico(f"RASTRO_MODO inválido: {modo!r} (use replay ou ao_vivo)")
    return modo


def _cliente_real():
    from anthropic import Anthropic
    from dotenv import load_dotenv

    load_dotenv(RAIZ / ".env")
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise ErroPromptUnico("falta ANTHROPIC_API_KEY no .env para o modo ao_vivo")
    return Anthropic(max_retries=5)


def chamar_modelo(cliente, prompt: str, entrada: str) -> tuple[dict, str]:
    """Devolve a saída validada e o texto bruto da resposta."""
    try:
        resposta = cliente.beta.messages.parse(
            model=MODELO,
            max_tokens=MAX_TOKENS,
            system=prompt,
            messages=[{"role": "user", "content": entrada}],
            output_format=RespostaPromptUnico,
        )
    except anthropic.APIError as erro:
        raise ErroPromptUnico(f"erro da API ({type(erro).__name__}): {erro}") from erro
    if resposta.stop_reason == "refusal":
        raise ErroPromptUnico(f"o modelo {MODELO} recusou a tarefa (stop_reason=refusal)")
    if resposta.stop_reason == "max_tokens":
        raise ErroPromptUnico(f"a resposta passou de max_tokens={MAX_TOKENS} e veio cortada")
    if resposta.parsed_output is None:
        raise ErroPromptUnico(f"a resposta não veio no formato pedido (stop_reason={resposta.stop_reason})")
    bruta = "".join(bloco.text for bloco in resposta.content if bloco.type == "text")
    return resposta.parsed_output.model_dump(), bruta


def obter_resposta(prompt: str, entrada: str, cliente=None, modo: str | None = None) -> RespostaPromptUnico:
    modo = modo or _modo()
    chave = chave_cache(MODELO, prompt, entrada)
    arquivo = pasta_cache() / f"{chave}.json"
    if arquivo.exists():
        with open(arquivo, encoding="utf-8") as f:
            return RespostaPromptUnico.model_validate(json.load(f)["saida"])
    if modo == "replay":
        raise ErroPromptUnico(
            f"modo replay e falta o cache {arquivo} "
            f"(modelo {MODELO}, {entrada.count('<fonte id=')} BOs). "
            "Rode uma vez com RASTRO_MODO=ao_vivo para gravar."
        )
    saida, saida_bruta = chamar_modelo(cliente or _cliente_real(), prompt, entrada)
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    registro = {
        "tarefa": TAREFA,
        "modelo": MODELO,
        "data": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "entrada": {"prompt": _sem_crlf(prompt), "entrada": _sem_crlf(entrada)},
        "saida": saida,
        "saida_bruta": saida_bruta,
    }
    with open(arquivo, "w", encoding="utf-8") as f:
        json.dump(registro, f, ensure_ascii=False, indent=1)
        f.write("\n")
    return RespostaPromptUnico.model_validate(saida)


# ---------- Conferência no código ----------

def conferir(resposta: RespostaPromptUnico, ids_validos: set[str]) -> tuple[list[dict], list[dict]]:
    """Descarta ids inexistentes e repetidos; mantém só grupos com 2 ou mais BOs."""
    vistos: set[str] = set()
    sozinhos: list[str] = []
    grupos: list[dict] = []
    descartes: list[dict] = []
    for proposto in resposta.grupos:
        itens: list[str] = []
        for item in proposto.itens:
            if item not in ids_validos:
                descartes.append({"item": item, "motivo": "id inexistente"})
            elif item in vistos:
                descartes.append({"item": item, "motivo": "id já está em outro grupo"})
            else:
                vistos.add(item)
                itens.append(item)
        if len(itens) >= 2:
            grupos.append({"itens": itens, "motivo": proposto.motivo})
        elif itens:
            vistos.discard(itens[0])
            sozinhos.append(itens[0])
    for item in dict.fromkeys(sozinhos):
        if item not in vistos:
            descartes.append({"item": item, "motivo": "grupo ficou com 1 BO"})
    return grupos, descartes


def montar_saida(grupos: list[dict], descartes: list[dict]) -> dict:
    saida = []
    for n, grupo in enumerate(grupos, start=1):
        primeiro, *resto = grupo["itens"]
        saida.append({
            "grupo_id": f"G-{n}",
            "itens": grupo["itens"],
            "contas": [],
            "ligacoes": [
                {"a": primeiro, "b": outro, "tipo": "certa", "motivo": grupo["motivo"], "trechos": []}
                for outro in resto
            ],
        })
    return {"sistema": TAREFA, "grupos": saida, "descartes": descartes}


def rodar(cliente=None, modo: str | None = None) -> Path:
    bos = ler_bos(pasta_dados() / "bos.jsonl")
    entrada = montar_entrada(bos)
    resposta = obter_resposta(ler_prompt(), entrada, cliente=cliente, modo=modo)
    grupos, descartes = conferir(resposta, {bo.id for bo in bos})
    destino = pasta_saidas() / f"grupos_{TAREFA}.json"
    destino.parent.mkdir(parents=True, exist_ok=True)
    with open(destino, "w", encoding="utf-8") as f:
        json.dump(montar_saida(grupos, descartes), f, ensure_ascii=False, indent=1)
        f.write("\n")
    for d in descartes:
        print(f"descartado {d['item']}: {d['motivo']}", file=sys.stderr)
    print(f"{len(grupos)} grupos de {len(bos)} BOs gravados em {destino}")
    return destino


def main() -> int:
    try:
        rodar()
    except ErroPromptUnico as erro:
        print(f"prompt_unico: {erro}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
