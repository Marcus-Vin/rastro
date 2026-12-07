"""A tela consultando o Neo4j da polícia, em vez dos arquivos de `saidas/` e de `dados/bos.jsonl`.

Só vale no modo real e com NEO4J_URI definido (no `.env` ou no ambiente). Sem ele, com o banco fora
do ar ou com o banco ainda sem os BOs, a tela segue pelos arquivos: a demo não depende de Docker.
A cada abertura a tela regrava no banco o que os arquivos têm (`sincronizar`) e só então consulta.
`FONTE` guarda de onde veio cada coisa, para a barra lateral mostrar.
"""

import os

from tela import dados

FONTE = {"bos": "arquivos", "leitura": "arquivos", "redes": "memória", "aviso": ""}


def ligado() -> bool:
    try:
        from dotenv import load_dotenv
        load_dotenv(dados.RAIZ / ".env")
    except ImportError:
        pass
    return dados.modo() == "real" and bool(os.environ.get("NEO4J_URI", "").strip())


def _consultar(funcao: str, *argumentos):
    """Chama `rastro.policia.grafo.<funcao>(driver, ...)`. Com o banco fora do ar, devolve None e guarda o aviso."""
    if not ligado():
        return None
    try:
        from rastro.policia import grafo

        with grafo.conectar() as driver:
            resultado = getattr(grafo, funcao)(driver, *argumentos)
        FONTE["aviso"] = ""
        return resultado
    except Exception as erro:  # noqa: BLE001 - o banco é opcional: a tela não para por causa dele
        FONTE["aviso"] = f"Neo4j indisponível ({type(erro).__name__}); a tela usou os arquivos"
        return None


def sincronizar() -> None:
    """Leva ao banco o que os arquivos têm agora, para a esteira rodada de novo ou o corpus trocado não ficarem velhos lá.

    Os BOs escritos na tela não estão nos arquivos e seguem no banco como estavam.
    """
    _consultar("gravar_conteudo", dados.bos_dos_arquivos(), list(dados.leituras_dos_arquivos().values()))


def ids() -> set[str]:
    """Os ids dos BOs que o banco já tem, para um BO escrito na tela não tomar o id de outro."""
    return {bo["id"] for bo in _consultar("ler_bos") or []}


def guardar_bo(bo: dict) -> None:
    """Grava o BO escrito na tela antes da leitura: se a leitura falhar, ele volta para a fila na próxima abertura."""
    _consultar("gravar_conteudo", [bo], [])


def bos() -> list[dict] | None:
    lidos = _consultar("ler_bos")
    FONTE["bos"] = "Neo4j" if lidos else "arquivos"
    return lidos or None


def leituras() -> dict[str, dict] | None:
    lidas = _consultar("ler_leituras")
    FONTE["leitura"] = "Neo4j" if lidas else "arquivos"
    return {item["id"]: item for item in lidas} if lidas else None


def montagem(bos: list[dict], itens: list[dict], grupos: list[dict], travas: list[dict]) -> tuple[list[dict], list[dict]]:
    """Grava o conteúdo dos BOs e devolve as redes e travas lidas do banco.

    `grupos` e `travas` são o que o `montar_redes` acabou de calcular (e de gravar). Se o banco não
    devolver as mesmas redes, é porque a gravação falhou ou outro processo regravou: vale a memória.
    """
    FONTE["redes"] = "memória"
    if _consultar("gravar_conteudo", bos, itens) is None and FONTE["aviso"]:
        return grupos, travas
    lido = _consultar("ler_montagem", sorted(item["id"] for item in itens))
    if lido is None:
        return grupos, travas
    if {g["grupo_id"]: g["itens"] for g in lido["grupos"]} != {g["grupo_id"]: sorted(g["itens"]) for g in grupos}:
        FONTE["aviso"] = "o Neo4j está com outro grafo; a tela usou as redes da memória"
        return grupos, travas
    FONTE["redes"] = "Neo4j"
    return lido["grupos"], lido["travas"]
