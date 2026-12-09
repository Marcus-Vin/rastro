"""Aplica e confere o `esquema.cypher` (restrições e índices do grafo)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from neo4j import Driver

ARQUIVO = Path(__file__).with_name("esquema.cypher")
_NOME = re.compile(r"^CREATE (?:CONSTRAINT|INDEX) (?!IF\b)(\w+) ")


def comandos(arquivo: Path = ARQUIVO) -> list[str]:
    linhas = [linha for linha in arquivo.read_text(encoding="utf-8").splitlines()
              if not linha.strip().startswith("//")]
    return [c.strip() for c in "\n".join(linhas).split(";") if c.strip()]


def nomes(arquivo: Path = ARQUIVO) -> list[str]:
    encontrados = []
    for comando in comandos(arquivo):
        achado = _NOME.match(comando)
        if not achado:
            raise ValueError(f"Comando do esquema sem nome: {comando[:60]}")
        encontrados.append(achado.group(1))
    return encontrados


def aplicar(driver: Driver) -> None:
    for comando in comandos():
        driver.execute_query(comando)


def faltando(driver: Driver) -> list[str]:
    """Nomes do `esquema.cypher` que não estão no banco."""
    no_banco = {r["name"] for r in driver.execute_query("SHOW CONSTRAINTS YIELD name").records}
    no_banco |= {r["name"] for r in driver.execute_query("SHOW INDEXES YIELD name").records}
    return [nome for nome in nomes() if nome not in no_banco]
