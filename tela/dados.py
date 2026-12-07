"""Leitura dos arquivos que a plataforma mostra.

Modo "real": lê `saidas/` e `dados/`. Se `saidas/` ainda não existe, `preparar` roda a esteira em replay.
Modo "exemplo": lê `saidas/exemplo/` (gerado por `python -m tela.gerar_exemplo`); só com RASTRO_TELA=exemplo
ou se a esteira falhar.
A variável RASTRO_TELA=exemplo|real força um dos dois.
No modo real e com NEO4J_URI, os BOs e a leitura da polícia vêm do Neo4j (`tela/banco_grafo.py`);
se o banco ainda não os tem, vêm dos arquivos e a tela os grava no banco.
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


_TENTOU = False


def preparar():
    """Sem `saidas/` e sem RASTRO_TELA, roda a esteira em replay uma vez, para a tela abrir com o corpus real.

    Usa só respostas gravadas (não chama a API). Se a esteira não gravar a leitura da polícia, a tela
    segue no modo exemplo.
    """
    global _TENTOU
    if _TENTOU or os.environ.get("RASTRO_TELA", "").strip().lower() in ("exemplo", "real"):
        return
    _TENTOU = True
    if (SAIDAS / "policia_extracao.json").exists():
        return
    import rodar

    ambiente = {**os.environ, "RASTRO_MODO": "replay", "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    for modulo in rodar.ETAPAS:
        rodar.executar_etapa(modulo, ambiente)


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
    from tela import banco_grafo

    do_banco = banco_grafo.bos()
    if do_banco:
        return do_banco
    return bos_dos_arquivos()


def bos_dos_arquivos() -> list[dict]:
    return _ler_jsonl((DADOS if modo() == "real" else EXEMPLO) / "bos.jsonl")


def contestacoes() -> list[dict]:
    return _ler_jsonl((DADOS if modo() == "real" else EXEMPLO) / "contestacoes.jsonl")


def lote_novo() -> list[str]:
    return _ler_json((DADOS if modo() == "real" else EXEMPLO) / "lote_novo.json", [])


def extracao_policia() -> dict[str, dict]:
    from tela import banco_grafo

    do_banco = banco_grafo.leituras()
    if do_banco:
        return do_banco
    return leituras_dos_arquivos()


def leituras_dos_arquivos() -> dict[str, dict]:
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
