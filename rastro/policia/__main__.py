"""Esteira do Rastro Polícia: `python -m rastro.policia`.

Lê do Neo4j os BOs que ainda não foram lidos, chama `ler_bo` em paralelo,
grava cada leitura no BO e recalcula as redes com todas as leituras que já
estão no grafo, para um BO novo ligar nos antigos. Os BOs entram antes, pela
carga (`python -m api.carga`). Roda em replay por padrão (RASTRO_MODO); em
replay, BO sem cache vira falha e fica sem leitura até a próxima rodada.
"""

import argparse
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import rastro.policia
from rastro.comum.ia import CacheAusente

RAIZ = Path(__file__).resolve().parents[2]
MAX_WORKERS = 8

OK = 0
COM_FALHA = 1  # redes gravadas, mas algum BO falhou
NAO_GRAVOU = 2  # nada foi gravado (grafo fora do ar ou sem BO)


class EsteiraParada(Exception):
    """A rodada não tem como continuar; a mensagem vai para o usuário."""


def _funcao(nome: str, arquivo: str):
    funcao = getattr(rastro.policia, nome, None)
    if funcao is None:
        raise EsteiraParada(
            f"rastro.policia.{nome} ainda não existe (falta rastro/policia/{arquivo})."
        )
    return funcao


def ler_todos(bos: list[dict], max_workers: int = MAX_WORKERS):
    """Lê BOs em paralelo e devolve (itens, (id, mensagem) sem cache, falhas)."""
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
            sem_cache.append((bo["id"], valor))
        else:
            falhas.append((bo["id"], valor))
    return itens, sem_cache, falhas


def _argumentos(argv):
    parser = argparse.ArgumentParser(
        prog="python -m rastro.policia",
        description="Lê os BOs do grafo, monta as redes e grava tudo no Neo4j.",
    )
    parser.add_argument("--limite", type=int, default=None, metavar="N", help="lê só os N primeiros BOs ainda não lidos")
    parser.add_argument("--reler", action="store_true", help="lê de novo os BOs que já têm leitura")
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


def _conectar():
    from dotenv import load_dotenv

    from rastro.policia import grafo

    load_dotenv(RAIZ / ".env")
    if not os.environ.get("NEO4J_URI", "").strip():
        raise EsteiraParada("NEO4J_URI não definido: a esteira grava no Neo4j (veja o README).")
    try:
        return grafo.conectar()
    except Exception as erro:
        raise EsteiraParada(f"Neo4j fora do ar ({type(erro).__name__}: {erro}); nada foi gravado.") from erro


def rodar(driver, argumentos) -> int:
    from rastro.policia import grafo

    bos = grafo.ler_bos(driver)
    if not bos:
        raise EsteiraParada("nenhum BO no grafo; carregue antes com `python -m api.carga`.")
    a_ler = [bo for bo in bos if argumentos.reler or not bo["lido"]]
    a_ler = [{chave: valor for chave, valor in bo.items() if chave != "lido"} for bo in a_ler]
    if argumentos.limite is not None:
        a_ler = a_ler[: argumentos.limite]
    print(f"rastro.policia: {len(a_ler)} BOs para ler de {len(bos)} no grafo, {argumentos.workers} em paralelo",
          flush=True)

    itens, sem_cache, falhas = ler_todos(a_ler, argumentos.workers)
    falhas.extend((bo_id, f"sem resposta gravada: {mensagem}") for bo_id, mensagem in sem_cache)
    if falhas:
        _listar(f"{len(falhas)} BO(s) com falha:", [f"{bo_id}: {motivo}" for bo_id, motivo in falhas])
    if sem_cache:
        print(
            "Para gravar a resposta desses BOs, rode com RASTRO_MODO=ao_vivo (peça ao dono do P2).",
            file=sys.stderr,
        )
    grafo.gravar_leituras(driver, itens)

    todas = grafo.ler_leituras(driver)
    if not todas:
        raise EsteiraParada("nenhum BO do grafo tem leitura; nada foi gravado.")
    try:
        redes = _funcao("montar_redes", "redes.py")(todas, driver=driver)
    except EsteiraParada:
        raise
    except Exception as erro:
        raise EsteiraParada(
            f"montar_redes falhou ({type(erro).__name__}: {erro}); as redes anteriores foram mantidas."
        ) from erro

    print(
        f"rastro.policia: {len(itens)} BOs lidos agora, {len(todas)} no total, {len(redes['grupos']['grupos'])} redes, "
        f"{len(redes['travas'])} travas, {len(falhas)} falhas; gravado no Neo4j",
        flush=True,
    )
    return COM_FALHA if falhas else OK


def executar(argv=None) -> int:
    argumentos = _argumentos(argv)
    with _conectar() as driver:
        return rodar(driver, argumentos)


def main(argv=None) -> int:
    try:
        return executar(argv)
    except EsteiraParada as erro:
        print(f"rastro.policia: {erro}", file=sys.stderr)
        return NAO_GRAVOU


if __name__ == "__main__":
    raise SystemExit(main())
