"""Log encadeado por hash (ESCOPO, Bloco 3): cada evento guarda o hash do anterior.

Formato de cada linha de `saidas/log.jsonl`: `{seq, em, ator, acao, detalhe, hash_anterior, hash}`,
com `hash` = sha256 do evento sem o campo `hash`. Só se acrescenta; `verificar()` recalcula do começo.
"""

import hashlib
import json
import threading
from datetime import datetime
from pathlib import Path

ARQUIVO = Path(__file__).resolve().parents[2] / "saidas" / "log.jsonl"
INICIO = "0" * 64

_TRAVA = threading.Lock()


def hash_evento(evento: dict) -> str:
    sem_hash = {k: v for k, v in evento.items() if k != "hash"}
    canonico = json.dumps(sem_hash, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonico.encode("utf-8")).hexdigest()


def _linhas() -> list[str]:
    if not ARQUIVO.exists():
        return []
    # Só "\n" separa eventos: splitlines() também quebraria num U+2028 colado dentro do detalhe.
    return [x for x in ARQUIVO.read_text(encoding="utf-8").split("\n") if x.strip()]


def registrar(ator: str, acao: str, detalhe: str) -> dict:
    """Acrescenta um evento ao fim da cadeia e devolve o evento gravado."""
    with _TRAVA:
        ARQUIVO.parent.mkdir(parents=True, exist_ok=True)
        linhas = _linhas()
        ultimo = json.loads(linhas[-1]) if linhas else None
        evento = {
            "seq": ultimo["seq"] + 1 if ultimo else 1,
            "em": datetime.now().isoformat(timespec="seconds"),
            "ator": ator,
            "acao": acao,
            "detalhe": detalhe,
            "hash_anterior": ultimo["hash"] if ultimo else INICIO,
        }
        evento["hash"] = hash_evento(evento)
        with ARQUIVO.open("a", encoding="utf-8", newline="\n") as arquivo:
            arquivo.write(json.dumps(evento, ensure_ascii=False) + "\n")
    return evento


def ler() -> list[dict]:
    return [json.loads(x) for x in _linhas()]


def verificar_eventos(eventos: list[dict]) -> dict:
    """Recalcula a cadeia do começo. Aponta o `seq` esperado do primeiro evento que não confere."""
    anterior = INICIO
    for posicao, evento in enumerate(eventos, 1):
        integro = (
            isinstance(evento, dict)
            and evento.get("seq") == posicao
            and evento.get("hash_anterior") == anterior
            and hash_evento(evento) == evento.get("hash")
        )
        if not integro:
            return {"ok": False, "primeiro_adulterado": posicao}
        anterior = evento["hash"]
    return {"ok": True, "primeiro_adulterado": None}


def verificar() -> dict:
    """Confere o arquivo inteiro. Linha que não é JSON conta como adulterada."""
    eventos = []
    for linha in _linhas():
        try:
            eventos.append(json.loads(linha))
        except ValueError:
            eventos.append(None)
    return verificar_eventos(eventos)
