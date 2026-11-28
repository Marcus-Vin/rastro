"""Leitura dos arquivos que a plataforma mostra.

Modo "real": lê `saidas/` e `dados/` (quando P1, P2 e P3 já geraram).
Modo "exemplo": lê `saidas/exemplo/` (gerado por `python -m tela.gerar_exemplo`).
A variável RASTRO_TELA=exemplo|real força um dos dois.
"""

import json
import os
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
SAIDAS = RAIZ / "saidas"
EXEMPLO = SAIDAS / "exemplo"
DADOS = RAIZ / "dados"


def modo() -> str:
    forcado = os.environ.get("RASTRO_TELA", "").strip().lower()
    if forcado in ("exemplo", "real"):
        return forcado
    return "real" if (SAIDAS / "policia_extracao.json").exists() else "exemplo"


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


def extracao_policia() -> dict[str, dict]:
    return {i["id"]: i for i in _ler_json(_base() / "policia_extracao.json", {"itens": []})["itens"]}


def extracao_banco() -> dict[str, dict]:
    return {i["id"]: i for i in _ler_json(_base() / "banco_extracao.json", {"itens": []})["itens"]}


def grupos_policia() -> list[dict]:
    return _ler_json(_base() / "grupos_policia.json", {"grupos": []})["grupos"]


def travas_policia() -> list[dict]:
    return _ler_json(_base() / "policia_travas.json", [])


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
