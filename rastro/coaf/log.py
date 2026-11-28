import hashlib
import json
from datetime import datetime
from pathlib import Path

ARQUIVO = Path(__file__).resolve().parents[2] / "saidas" / "log.jsonl"


# PROVISÓRIO: trocar por rastro.hub.log
def registrar(ator: str, acao: str, detalhe: str) -> dict:
    ARQUIVO.parent.mkdir(parents=True, exist_ok=True)
    with ARQUIVO.open("a+", encoding="utf-8") as arquivo:
        arquivo.seek(0)
        ultimo = None
        for linha in arquivo:
            if linha.strip():
                ultimo = json.loads(linha)
        evento = {
            "seq": ultimo["seq"] + 1 if ultimo else 1,
            "em": datetime.now().isoformat(timespec="seconds"),
            "ator": ator,
            "acao": acao,
            "detalhe": detalhe,
            "hash_anterior": ultimo["hash"] if ultimo else "0" * 64,
        }
        canonico = json.dumps(evento, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        evento["hash"] = hashlib.sha256(canonico.encode("utf-8")).hexdigest()
        arquivo.write(json.dumps(evento, ensure_ascii=False) + "\n")
    return evento
