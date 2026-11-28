"""Esteira do Rastro Polícia: `python -m rastro.policia`.

Lê os BOs, chama `ler_bo` em paralelo, monta as redes e grava as saídas do P2
em `saidas/`. Roda em replay por padrão (RASTRO_MODO); em replay, BO sem cache
não sobrescreve as saídas da rodada anterior.
"""

import argparse
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import rastro.policia
from rastro.comum.ia import CacheAusente
from rastro.comum.normalizar import identificador

RAIZ = Path(__file__).resolve().parents[2]
ENTRADA = RAIZ / "dados" / "bos.jsonl"
SAIDAS = RAIZ / "saidas"
MAX_WORKERS = 8

ARQ_EXTRACAO = "policia_extracao.json"
ARQ_GRUPOS = "grupos_policia.json"
ARQ_TRAVAS = "policia_travas.json"
ARQ_IDS = "policia_ids.json"

OK = 0
COM_FALHA = 1  # saídas gravadas, mas algum BO falhou
NAO_GRAVOU = 2  # nada foi gravado (entrada, cache ou peça ausente)


class EsteiraParada(Exception):
    """A rodada não tem como continuar; a mensagem vai para o usuário."""


def carregar_bos(caminho: Path, limite: int | None = None) -> tuple[list[dict], list[tuple[str, str]]]:
    """Devolve (BOs na ordem do arquivo, falhas de leitura do arquivo).

    Com `limite`, para depois de N BOs válidos: o que vem depois não é lido.
    """
    if not caminho.is_file():
        raise EsteiraParada(
            f"entrada não encontrada: {caminho}. Use --entrada <caminho> "
            "(ex.: rastro/policia/teste/bos.jsonl)."
        )
    bos, falhas, vistos = [], [], set()
    # Só "\n" separa os BOs: o texto de um BO pode trazer U+2028 e outros separadores.
    for numero, bruta in enumerate(caminho.read_bytes().split(b"\n"), start=1):
        if limite is not None and len(bos) >= limite:
            break
        if not bruta.strip():
            continue
        onde = f"linha {numero}"
        try:
            bo = json.loads(bruta.decode("utf-8"))
        except UnicodeDecodeError:
            falhas.append((onde, "não está em UTF-8"))
            continue
        except json.JSONDecodeError as erro:
            falhas.append((onde, f"JSON inválido: {erro.msg}"))
            continue
        if not isinstance(bo, dict) or not isinstance(bo.get("id"), str) or not bo["id"]:
            falhas.append((onde, "BO sem id"))
        elif not isinstance(bo.get("texto"), str):
            falhas.append((bo["id"], "BO sem texto"))
        elif bo["id"] in vistos:
            falhas.append((bo["id"], f"id repetido na {onde}"))
        else:
            vistos.add(bo["id"])
            bos.append(bo)
    return bos, falhas


def _funcao(nome: str, arquivo: str):
    funcao = getattr(rastro.policia, nome, None)
    if funcao is None:
        raise EsteiraParada(
            f"rastro.policia.{nome} ainda não existe (falta rastro/policia/{arquivo})."
        )
    return funcao


def ler_todos(bos: list[dict], max_workers: int = MAX_WORKERS):
    """Lê os BOs em paralelo. Devolve (itens na ordem da entrada, sem_cache, falhas)."""
    ler_bo = _funcao("ler_bo", "leitura.py")

    def um(bo: dict):
        try:
            item = ler_bo(bo)
            if not isinstance(item, dict) or not isinstance(item.get("dados"), list):
                return "falha", "ler_bo não devolveu um item com a lista 'dados'"
            return "ok", item
        except CacheAusente as erro:
            return "sem_cache", str(erro)
        except Exception as erro:  # um BO que falha não derruba os outros
            return "falha", f"{type(erro).__name__}: {erro}"

    with ThreadPoolExecutor(max_workers=max_workers) as fila:
        resultados = list(fila.map(um, bos))

    itens, sem_cache, falhas = [], [], []
    for bo, (situacao, valor) in zip(bos, resultados):
        if situacao == "ok":
            itens.append(valor)
        elif situacao == "sem_cache":
            sem_cache.append(bo["id"])
        else:
            falhas.append((bo["id"], valor))
    return itens, sem_cache, falhas


def identificadores_das_redes(grupos: list[dict], itens: list[dict]) -> dict[str, list[str]]:
    """`{"G-1": ["chave:...", "conta:..."]}`: os alvos do pedido de RIF, rede a rede."""
    por_bo = {}
    for item in itens:
        ids = set()
        for dado in item["dados"]:
            if dado.get("aceito") and dado.get("papel") == "golpista":
                ident = identificador(dado.get("campo"), dado.get("padronizado"))
                if ident:
                    ids.add(ident)
        por_bo[item["id"]] = ids
    saida = {}
    for grupo in grupos:
        ids = {f"conta:{conta}" for conta in grupo.get("contas", [])}
        for bo_id in grupo["itens"]:
            ids |= por_bo.get(bo_id, set())
        saida[grupo["grupo_id"]] = sorted(ids)
    return saida


def montar_saidas(itens: list[dict]) -> dict[str, object]:
    """O conteúdo de cada arquivo de saída, pelo nome do arquivo."""
    redes = _funcao("montar_redes", "redes.py")(itens)
    grupos = redes["grupos"]
    if not isinstance(grupos, dict):
        grupos = {"sistema": "policia", "grupos": grupos}
    ids = redes.get("identificadores")
    if ids is None:
        ids = identificadores_das_redes(grupos["grupos"], itens)
    elif isinstance(ids, dict):
        ids = {grupo: sorted(valores) for grupo, valores in ids.items()}
    return {
        ARQ_EXTRACAO: {"itens": itens},
        ARQ_GRUPOS: grupos,
        ARQ_TRAVAS: redes["travas"],
        ARQ_IDS: ids,
    }


class RestauracaoIncompleta(OSError):
    """A troca falhou e nem todas as saídas voltaram; as cópias que faltam ficam no disco."""

    def __init__(self, causa: OSError, pendentes: list[tuple[Path, Path | None]]):
        super().__init__(str(causa))
        self.causa = causa
        self.pendentes = pendentes


def gravar(saidas: dict[str, object], pasta: Path) -> None:
    """Publica as saídas como um conjunto: ou entram todas, ou ficam as da rodada anterior.

    Grava tudo ao lado e guarda uma cópia das saídas atuais. Se uma troca
    falhar (ex.: arquivo aberto em outro programa no Windows), as que já
    tinham sido trocadas voltam para a cópia.
    """
    pasta.mkdir(parents=True, exist_ok=True)
    marca = f"{os.getpid()}"
    trocas = []  # (provisório, destino, cópia da saída anterior ou None)
    feitas = []
    pendentes = []  # (destino, cópia) das saídas que não voltaram
    try:
        for nome, conteudo in saidas.items():
            destino = pasta / nome
            provisorio = pasta / f"{nome}.{marca}.tmp"
            trocas.append((provisorio, destino, None))
            provisorio.write_text(
                json.dumps(conteudo, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
                newline="\n",
            )
        for indice, (provisorio, destino, _) in enumerate(trocas):
            if destino.exists():
                copia = pasta / f"{destino.name}.{marca}.ant"
                trocas[indice] = (provisorio, destino, copia)
                copia.write_bytes(destino.read_bytes())
        try:
            for troca in trocas:
                troca[0].replace(troca[1])
                feitas.append(troca)
        except OSError as erro:
            # Cada volta é tentada por si: uma que falha não impede as outras.
            for _, destino, copia in reversed(feitas):
                try:
                    if copia is None:
                        destino.unlink(missing_ok=True)
                    else:
                        copia.replace(destino)
                except OSError:
                    pendentes.append((destino, copia))
            if pendentes:
                raise RestauracaoIncompleta(erro, pendentes) from erro
            raise
    finally:
        guardadas = {copia for _, copia in pendentes}
        for provisorio, _, copia in trocas:
            provisorio.unlink(missing_ok=True)
            if copia is not None and copia not in guardadas:
                copia.unlink(missing_ok=True)


def _argumentos(argv):
    parser = argparse.ArgumentParser(
        prog="python -m rastro.policia",
        description="Lê os BOs, monta as redes e grava as saídas do Rastro Polícia.",
    )
    parser.add_argument("--entrada", type=Path, default=ENTRADA, help="arquivo .jsonl de BOs (padrão: dados/bos.jsonl)")
    parser.add_argument("--saidas", type=Path, default=SAIDAS, help="pasta das saídas (padrão: saidas/)")
    parser.add_argument("--limite", type=int, default=None, metavar="N", help="roda só os N primeiros BOs")
    parser.add_argument(
        "--workers",
        type=int,
        default=MAX_WORKERS,
        choices=range(1, MAX_WORKERS + 1),
        metavar=f"1-{MAX_WORKERS}",
        help=f"leituras em paralelo (padrão: {MAX_WORKERS}; use 4 se o erro 429 se repetir)",
    )
    argumentos = parser.parse_args(argv)
    if argumentos.limite is not None and argumentos.limite < 1:
        parser.error("--limite precisa ser 1 ou mais")
    return argumentos


def _listar(titulo: str, linhas: list[str]) -> None:
    print(titulo, file=sys.stderr)
    for linha in linhas:
        print(f"  - {linha}", file=sys.stderr)


def executar(argv=None) -> int:
    argumentos = _argumentos(argv)
    bos, falhas = carregar_bos(argumentos.entrada, argumentos.limite)
    print(f"rastro.policia: {len(bos)} BOs de {argumentos.entrada}, {argumentos.workers} em paralelo", flush=True)

    itens, sem_cache, falhas_leitura = ler_todos(bos, argumentos.workers)
    falhas += falhas_leitura
    if falhas:
        _listar(f"{len(falhas)} BO(s) com falha:", [f"{bo_id}: {motivo}" for bo_id, motivo in falhas])
    if sem_cache:
        _listar(
            f"Replay sem cache para {len(sem_cache)} BO(s); as saídas anteriores em "
            f"{argumentos.saidas} não foram alteradas:",
            sem_cache,
        )
        print(
            "Peça ao dono do P2 uma rodada com RASTRO_MODO=ao_vivo para gravar o cache desses BOs.",
            file=sys.stderr,
        )
        return NAO_GRAVOU
    if not itens:
        raise EsteiraParada("nenhum BO foi lido; nada foi gravado.")

    try:
        saidas = montar_saidas(itens)
    except EsteiraParada:
        raise
    except Exception as erro:
        raise EsteiraParada(f"montar_redes falhou ({type(erro).__name__}: {erro}); nada foi gravado.") from erro
    try:
        gravar(saidas, argumentos.saidas)
    except RestauracaoIncompleta as erro:
        linhas = [
            f"  {destino.name}: " + (f"a anterior está em {copia.name}" if copia else "apagar (não havia anterior)")
            for destino, copia in erro.pendentes
        ]
        raise EsteiraParada(
            f"não foi possível gravar as saídas em {argumentos.saidas} "
            f"({type(erro.causa).__name__}: {erro.causa}) e nem todas voltaram. "
            "As saídas estão misturadas; restaure à mão:\n" + "\n".join(linhas)
        ) from erro
    except OSError as erro:
        raise EsteiraParada(
            f"não foi possível gravar as saídas em {argumentos.saidas} ({type(erro).__name__}: {erro}); "
            "as saídas anteriores foram mantidas."
        ) from erro

    grupos = saidas[ARQ_GRUPOS]["grupos"]
    print(
        f"rastro.policia: {len(itens)} BOs lidos, {len(grupos)} redes, "
        f"{len(saidas[ARQ_TRAVAS])} travas, {len(falhas)} falhas; saídas em {argumentos.saidas}",
        flush=True,
    )
    return COM_FALHA if falhas else OK


def main(argv=None) -> int:
    try:
        return executar(argv)
    except EsteiraParada as erro:
        print(f"rastro.policia: {erro}", file=sys.stderr)
        return NAO_GRAVOU


if __name__ == "__main__":
    raise SystemExit(main())
