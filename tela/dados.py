"""Leitura dos arquivos que a plataforma mostra.

Modo "real": a leitura e as redes da polícia vêm do Neo4j; o resto, de `saidas/` e `dados/`. Se o grafo
ainda não tem leitura, `preparar` roda a carga e a esteira em replay.
Modo "exemplo": lê `saidas/exemplo/` (gerado por `python -m tela.gerar_exemplo`); só com RASTRO_TELA=exemplo
ou se a esteira falhar.
A variável RASTRO_TELA=exemplo|real força um dos dois.
"""

import json
import os
from functools import cache
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
SAIDAS = RAIZ / "saidas"
EXEMPLO = SAIDAS / "exemplo"
DADOS = RAIZ / "dados"


@cache
def _policia_do_grafo() -> tuple[list[dict], dict] | None:
    """(leituras, montagem) gravadas no Neo4j pela esteira, ou None sem banco ou sem leitura."""
    from dotenv import load_dotenv

    load_dotenv(RAIZ / ".env")
    if not os.environ.get("NEO4J_URI", "").strip():
        return None
    from rastro.policia import grafo

    try:
        with grafo.conectar() as driver:
            leituras = grafo.ler_leituras(driver)
            return (leituras, grafo.ler_montagem(driver)) if leituras else None
    except Exception:  # noqa: BLE001 - sem o banco, a tela abre no modo exemplo
        return None


def modo() -> str:
    forcado = os.environ.get("RASTRO_TELA", "").strip().lower()
    if forcado in ("exemplo", "real"):
        return forcado
    return "real" if _policia_do_grafo() else "exemplo"


_TENTOU = False


def preparar():
    """Sem leitura no grafo e sem RASTRO_TELA, roda a esteira em replay uma vez, para a tela abrir com o corpus real.

    Usa só respostas gravadas (não chama a API). Se a esteira não gravar a leitura da polícia, a tela
    segue no modo exemplo.
    """
    global _TENTOU
    if _TENTOU or os.environ.get("RASTRO_TELA", "").strip().lower() in ("exemplo", "real"):
        return
    _TENTOU = True
    if _policia_do_grafo():
        return
    import rodar

    ambiente = {**os.environ, "RASTRO_MODO": "replay", "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    for modulo in rodar.ETAPAS:
        rodar.executar_etapa(modulo, ambiente)
    _policia_do_grafo.cache_clear()


def _base() -> Path:
    return SAIDAS if modo() == "real" else EXEMPLO


def _ler_json(caminho: Path, padrao):
    if not caminho.exists():
        return padrao
    return json.loads(caminho.read_text(encoding="utf-8"))


def _ler_jsonl(caminho: Path) -> list:
    if not caminho.exists():
        return []
    linhas = caminho.read_text(encoding="utf-8").splitlines()
    return [json.loads(x) for x in linhas if x.strip()]


def bos() -> list[dict]:
    return _ler_jsonl((DADOS if modo() == "real" else EXEMPLO) / "bos.jsonl")


def contestacoes() -> list[dict]:
    return _ler_jsonl((DADOS if modo() == "real" else EXEMPLO) / "contestacoes.jsonl")


def lote_novo() -> list[str]:
    return _ler_json((DADOS if modo() == "real" else EXEMPLO) / "lote_novo.json", [])


def _montagem_policia() -> tuple[list[dict], dict] | None:
    return _policia_do_grafo() if modo() == "real" else None


def extracao_policia() -> dict[str, dict]:
    do_grafo = _montagem_policia()
    itens = do_grafo[0] if do_grafo else _ler_json(EXEMPLO / "policia_extracao.json", {"itens": []})["itens"]
    return {i["id"]: i for i in itens}


def extracao_banco() -> dict[str, dict]:
    return {i["id"]: i for i in _ler_json(_base() / "banco_extracao.json", {"itens": []})["itens"]}


def grupos_policia() -> list[dict]:
    do_grafo = _montagem_policia()
    return do_grafo[1]["grupos"]["grupos"] if do_grafo else _ler_json(EXEMPLO / "grupos_policia.json", {"grupos": []})["grupos"]


def travas_policia() -> list[dict]:
    do_grafo = _montagem_policia()
    return do_grafo[1]["travas"] if do_grafo else _ler_json(EXEMPLO / "policia_travas.json", [])


def banco_suspeitas() -> list[dict]:
    return _ler_json(_base() / "banco_suspeitas.json", {"contas": []})["contas"]


def banco_ids() -> dict[str, int]:
    return _ler_json(_base() / "banco_ids.json", {})


def placar() -> dict:
    return _ler_json(_base() / "placar.json", {})


def log_arquivo() -> list[dict]:
    return _ler_jsonl(_base() / "log.jsonl")


def ao_vivo_exemplo() -> dict:
    return _ler_json(EXEMPLO / "ao_vivo_exemplo.json", {})


def coaf_comunicacoes() -> list[dict]:
    """A base do COAF simulado: histórico (P1) mais o que o Rastro Banco comunicou."""
    return _ler_jsonl((DADOS if modo() == "real" else EXEMPLO) / "coaf_comunicacoes.jsonl")


def extratos_exemplo() -> list[dict]:
    """Só no modo exemplo. No modo real, o extrato só sai do cofre do P3."""
    return _ler_jsonl(EXEMPLO / "extratos.jsonl")
