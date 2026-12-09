"""Carga do corpus sintético no grafo: python -m api.carga [--dados dados/].

Só os BOs entram (`bos.jsonl`), porque a polícia não fala com o banco: as
contas e as comunicações ao COAF são dos simulados (etapa 7), e a contestação
que a vítima traz entra pela etapa 5. O extrato e o gabarito nunca são lidos.

A carga é por `MERGE`: rodar de novo não cria nem muda nada. Um BO que já está
no grafo com outro conteúdo (de outro corpus, como `dados/exemplo/`) para a carga.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import ValidationError

from api import esquema
from rastro.comum.modelos import BO

if TYPE_CHECKING:
    from neo4j import Driver

RAIZ = Path(__file__).resolve().parents[1]
DADOS = RAIZ / "dados"
ARQUIVO = "bos.jsonl"
ORIGEM = "corpus_sintetico"

# Numa transação só: o MERGE trava o id, então dois envios do mesmo BO novo com
# conteúdos diferentes não passam os dois; o segundo vê o primeiro e é desfeito.
_GRAVAR = (
    "UNWIND $bos AS b "
    "MERGE (n:BO {id: b.id}) "
    "SET n.delegacia = coalesce(n.delegacia, b.delegacia), n.registrado_em = coalesce(n.registrado_em, b.registrado_em), "
    "n.texto = coalesce(n.texto, b.texto), n.anexos_tipos = coalesce(n.anexos_tipos, b.anexos_tipos), "
    "n.anexos_textos = coalesce(n.anexos_textos, b.anexos_textos), n.origem = coalesce(n.origem, $origem) "
    "WITH n, b WHERE n.delegacia <> b.delegacia OR n.registrado_em <> b.registrado_em OR n.texto <> b.texto "
    "OR n.anexos_tipos <> b.anexos_tipos OR n.anexos_textos <> b.anexos_textos "
    "RETURN n.id AS id ORDER BY id"
)


def ler_bos(pasta: Path = DADOS) -> list[BO]:
    bos = []
    with (pasta / ARQUIVO).open(encoding="utf-8") as arquivo:
        for numero, linha in enumerate(arquivo, start=1):
            if not linha.strip():
                continue
            try:
                bos.append(BO.model_validate_json(linha))
            except ValidationError as erro:
                raise ValueError(f"{ARQUIVO}, linha {numero}: BO fora do formato de modelos.py") from erro
    ids = [bo.id for bo in bos]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{ARQUIVO}: id de BO repetido")
    return bos


def carregar(driver: Driver, bos: list[BO], origem: str = ORIGEM) -> int:
    """Grava os BOs e devolve quantos nós foram criados (0 numa carga repetida). A origem é a da primeira carga."""
    # o Neo4j não guarda lista de mapas: cada anexo vira um par tipo/texto nas duas listas
    registros = [{"id": bo.id, "delegacia": bo.delegacia, "registrado_em": bo.registrado_em, "texto": bo.texto,
                  "anexos_tipos": [a.tipo for a in bo.anexos], "anexos_textos": [a.texto for a in bo.anexos]}
                 for bo in bos]
    esquema.aplicar(driver)

    def gravar(tx) -> int:
        resultado = tx.run(_GRAVAR, bos=registros, origem=origem)
        divergentes = [r["id"] for r in resultado]
        if divergentes:  # a exceção desfaz a transação inteira
            raise ValueError(f"{len(divergentes)} BOs já estão no grafo com outro conteúdo: {', '.join(divergentes[:5])}")
        return resultado.consume().counters.nodes_created

    with driver.session() as sessao:
        return sessao.execute_write(gravar)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Carrega os BOs do corpus sintético no Neo4j.")
    parser.add_argument("--dados", type=Path, default=DADOS)
    args = parser.parse_args(argv)

    from dotenv import load_dotenv

    from rastro.policia import grafo

    load_dotenv(RAIZ / ".env")
    bos = ler_bos(args.dados)
    try:
        with grafo.conectar() as driver:
            criados = carregar(driver, bos)
    except ValueError as erro:
        parser.exit(1, f"{erro}\n")
    except Exception as erro:
        parser.exit(1, f"Os BOs não puderam ser gravados no Neo4j ({type(erro).__name__}).\n")
    print(f"{len(bos)} BOs no grafo ({criados} novos).")


if __name__ == "__main__":
    main()
