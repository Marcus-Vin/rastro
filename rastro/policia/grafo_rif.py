"""Ingestão opcional: python -m rastro.policia.grafo_rif saidas/rifs.json.

No Neo4j Community, :Sigiloso é só uma convenção, sem controle de acesso
nem registro de quem lê. Por isso, RASTRO_NEO4J_RIF fica desligado na demo.
"""

import argparse
import json
from pathlib import Path

from dotenv import load_dotenv

from rastro.policia.grafo import conectar, gravar_rifs, rif_habilitado


def main() -> None:
    parser = argparse.ArgumentParser(description="Grava RIFs no Neo4j da instalação da polícia.")
    parser.add_argument("arquivo", type=Path)
    args = parser.parse_args()
    load_dotenv(Path(__file__).resolve().parents[2] / ".env")
    if not rif_habilitado():
        return

    try:
        rifs = json.loads(args.arquivo.read_text(encoding="utf-8"))
        with conectar() as driver:
            gravar_rifs(driver, rifs)
    except Exception as erro:
        parser.exit(1, f"RIF não pôde ser gravado no Neo4j ({type(erro).__name__}).\n")


if __name__ == "__main__":
    main()
