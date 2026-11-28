"""Esteira mínima do Rastro Banco: `python -m rastro.banco`.

Lê as contestações, chama `ler_contestacao` em paralelo e grava
`saidas/banco_extracao.json`. Roda em replay por padrão (RASTRO_MODO); em replay,
contestação sem cache não sobrescreve a saída da rodada anterior.
"""

import argparse
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from rastro.banco.leitura import ler_contestacao
from rastro.comum.ia import CacheAusente

RAIZ = Path(__file__).resolve().parents[2]
ENTRADA = RAIZ / "dados" / "contestacoes.jsonl"
SAIDAS = RAIZ / "saidas"
ARQ_EXTRACAO = "banco_extracao.json"
MAX_WORKERS = 8

OK = 0
COM_FALHA = 1  # saída gravada, mas alguma contestação falhou
NAO_GRAVOU = 2  # nada foi gravado (entrada ou cache ausente)


def carregar(caminho: Path, limite: int | None = None) -> tuple[list[dict], list[tuple[str, str]]]:
    """Devolve (contestações na ordem do arquivo, falhas de leitura do arquivo)."""
    meds, falhas, vistos = [], [], set()
    for numero, bruta in enumerate(caminho.read_bytes().split(b"\n"), start=1):
        if limite is not None and len(meds) >= limite:
            break
        if not bruta.strip():
            continue
        onde = f"linha {numero}"
        try:
            med = json.loads(bruta.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            falhas.append((onde, "linha ilegível"))
            continue
        if not isinstance(med, dict) or not isinstance(med.get("id"), str) or not med["id"]:
            falhas.append((onde, "contestação sem id"))
        elif not isinstance(med.get("texto"), str):
            falhas.append((med["id"], "contestação sem texto"))
        elif med["id"] in vistos:
            falhas.append((med["id"], f"id repetido na {onde}"))
        else:
            vistos.add(med["id"])
            meds.append(med)
    return meds, falhas


def ler_todas(meds: list[dict], max_workers: int = MAX_WORKERS):
    """Lê em paralelo. Devolve (itens na ordem da entrada, ids sem cache, falhas)."""

    def uma(med: dict):
        try:
            return "ok", ler_contestacao(med)
        except CacheAusente:
            return "sem_cache", None
        except Exception as erro:  # uma contestação que falha não derruba as outras
            return "falha", f"{type(erro).__name__}: {erro}"

    with ThreadPoolExecutor(max_workers=max_workers) as fila:
        resultados = list(fila.map(uma, meds))

    itens, sem_cache, falhas = [], [], []
    for med, (situacao, valor) in zip(meds, resultados):
        if situacao == "ok":
            itens.append(valor)
        elif situacao == "sem_cache":
            sem_cache.append(med["id"])
        else:
            falhas.append((med["id"], valor))
    return itens, sem_cache, falhas


def gravar(itens: list[dict], pasta: Path) -> Path:
    pasta.mkdir(parents=True, exist_ok=True)
    destino = pasta / ARQ_EXTRACAO
    provisorio = pasta / f"{ARQ_EXTRACAO}.{os.getpid()}.tmp"
    try:
        provisorio.write_text(
            json.dumps({"itens": itens}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
        provisorio.replace(destino)
    finally:
        provisorio.unlink(missing_ok=True)
    return destino


def _listar(titulo: str, linhas: list[str]) -> None:
    print(titulo, file=sys.stderr)
    for linha in linhas:
        print(f"  - {linha}", file=sys.stderr)


def executar(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m rastro.banco",
        description="Lê as contestações do MED e grava saidas/banco_extracao.json.",
    )
    parser.add_argument("--entrada", type=Path, default=ENTRADA, help="arquivo .jsonl de contestações")
    parser.add_argument("--saidas", type=Path, default=SAIDAS, help="pasta das saídas (padrão: saidas/)")
    parser.add_argument("--limite", type=int, default=None, metavar="N", help="roda só as N primeiras")
    parser.add_argument("--workers", type=int, default=MAX_WORKERS, choices=range(1, MAX_WORKERS + 1),
                        metavar=f"1-{MAX_WORKERS}", help="leituras em paralelo (use 4 se o erro 429 se repetir)")
    argumentos = parser.parse_args(argv)
    if argumentos.limite is not None and argumentos.limite < 1:
        parser.error("--limite precisa ser 1 ou mais")
    if not argumentos.entrada.is_file():
        print(f"rastro.banco: entrada não encontrada: {argumentos.entrada}", file=sys.stderr)
        return NAO_GRAVOU

    meds, falhas = carregar(argumentos.entrada, argumentos.limite)
    print(f"rastro.banco: {len(meds)} contestações de {argumentos.entrada}, {argumentos.workers} em paralelo", flush=True)
    itens, sem_cache, falhas_leitura = ler_todas(meds, argumentos.workers)
    falhas += falhas_leitura
    if falhas:
        _listar(f"{len(falhas)} contestação(ões) com falha:", [f"{med_id}: {motivo}" for med_id, motivo in falhas])
    if sem_cache:
        _listar(
            f"Replay sem cache para {len(sem_cache)} contestação(ões); a saída anterior em "
            f"{argumentos.saidas} não foi alterada. Para gravar o cache, rode com RASTRO_MODO=ao_vivo:",
            sem_cache[:10] + (["..."] if len(sem_cache) > 10 else []),
        )
        return NAO_GRAVOU
    if not itens:
        print("rastro.banco: nenhuma contestação lida; nada foi gravado.", file=sys.stderr)
        return NAO_GRAVOU
    destino = gravar(itens, argumentos.saidas)
    print(f"rastro.banco: {len(itens)} contestações em {destino}", flush=True)
    return COM_FALHA if falhas else OK


if __name__ == "__main__":
    sys.exit(executar())
