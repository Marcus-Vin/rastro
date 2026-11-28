"""Caminhos e leitura de arquivos compartilhados pelo placar."""

import json
import os
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def pasta_dados() -> Path:
    """`RASTRO_DADOS`, ou `dados/` se o corpus existir, ou `dados/exemplo/`."""
    if os.environ.get("RASTRO_DADOS"):
        return Path(os.environ["RASTRO_DADOS"])
    dados = RAIZ / "dados"
    return dados if (dados / "bos.jsonl").exists() else dados / "exemplo"


def pasta_saidas() -> Path:
    return Path(os.environ.get("RASTRO_SAIDAS", RAIZ / "saidas"))


def ler_jsonl(caminho: Path) -> list[dict]:
    if not caminho.exists():
        return []
    with open(caminho, encoding="utf-8") as f:
        return [json.loads(linha) for linha in f if linha.strip()]


def ler_json(caminho: Path):
    if not caminho.exists():
        return None
    with open(caminho, encoding="utf-8") as f:
        return json.load(f)


def gravar_json(caminho: Path, dados) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with open(caminho, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=1)
        f.write("\n")


class Uniao:
    """Union-find simples para juntar itens em grupos."""

    def __init__(self) -> None:
        self.pai: dict[str, str] = {}

    def achar(self, x: str) -> str:
        self.pai.setdefault(x, x)
        while self.pai[x] != x:
            self.pai[x] = self.pai[self.pai[x]]
            x = self.pai[x]
        return x

    def unir(self, a: str, b: str) -> None:
        self.pai[self.achar(a)] = self.achar(b)

    def grupos(self) -> list[list[str]]:
        comp: dict[str, list[str]] = {}
        for x in self.pai:
            comp.setdefault(self.achar(x), []).append(x)
        return [sorted(v) for v in comp.values()]
