"""Executa as etapas disponíveis e abre a plataforma do investigador."""

import argparse
import importlib.util
import os
from pathlib import Path
import subprocess
import sys


RAIZ = Path(__file__).resolve().parent
ETAPAS = ("api.carga", "rastro.policia", "rastro.banco", "rastro.coaf", "rastro.hub", "placar")


def executar_etapa(modulo: str, ambiente: dict[str, str]) -> None:
    """Uma etapa ausente ou com erro não impede as próximas."""
    try:
        entrada = importlib.util.find_spec(modulo)
        if entrada is not None and entrada.submodule_search_locations is not None:
            entrada = importlib.util.find_spec(f"{modulo}.__main__")
    except ModuleNotFoundError:
        entrada = None
    except Exception as erro:
        print(f"{modulo}: erro ao verificar a etapa: {erro}", flush=True)
        return

    if entrada is None:
        print(f"{modulo}: ainda não existe, pulando", flush=True)
        return

    print(f"{modulo}: executando", flush=True)
    try:
        subprocess.run(
            [sys.executable, "-m", modulo],
            cwd=RAIZ,
            env=ambiente,
            check=True,
        )
    except (subprocess.CalledProcessError, OSError) as erro:
        print(f"{modulo}: erro ao executar: {erro}; seguindo", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Roda o Rastro em replay e abre a plataforma."
    )
    parser.add_argument(
        "--so-tela", action="store_true", help="Pula as etapas e abre só a tela."
    )
    parser.add_argument(
        "--ao-vivo",
        action="store_true",
        help="Usa a API nas etapas; custa dinheiro.",
    )
    argumentos = parser.parse_args()

    ambiente = os.environ.copy()
    ambiente["RASTRO_MODO"] = "ao_vivo" if argumentos.ao_vivo else "replay"
    ambiente["PYTHONUTF8"] = "1"
    ambiente["PYTHONIOENCODING"] = "utf-8"
    print(f"RASTRO_MODO={ambiente['RASTRO_MODO']}", flush=True)
    if argumentos.ao_vivo:
        print("Aviso: o modo ao vivo chama a API e custa dinheiro.", flush=True)

    if not argumentos.so_tela:
        for modulo in ETAPAS:
            executar_etapa(modulo, ambiente)

    # A abertura (web/index.html) é uma página estática; o botão Entrar leva à plataforma, sem login.
    abertura = subprocess.Popen(
        [sys.executable, "-m", "http.server", "8000", "--bind", "127.0.0.1", "--directory", str(RAIZ / "web")],
        cwd=RAIZ,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    print("Abertura: http://localhost:8000  |  Plataforma: http://localhost:8501", flush=True)
    print("Abrindo a plataforma do investigador...", flush=True)
    try:
        subprocess.run(
            [sys.executable, "-m", "streamlit", "run", "app.py", "--server.port", "8501"],
            cwd=RAIZ,
            env=ambiente,
            check=True,
        )
    except (subprocess.CalledProcessError, OSError) as erro:
        print(f"Não foi possível abrir a tela: {erro}", flush=True)
        return 1
    finally:
        abertura.terminate()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
