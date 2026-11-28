"""Conferência da citação: o dado que a IA devolve só vale se o trecho existe na fonte."""

import unicodedata


def _preparar(texto: str) -> str:
    texto = unicodedata.normalize("NFC", (texto or "").replace("\r\n", "\n"))
    return " ".join(texto.split())


def conferir(trecho: str, valor_original: str, fonte: str) -> tuple[bool, str]:
    """Devolve (True, "") ou (False, motivo). A comparação é literal: caixa e pontuação contam."""
    trecho = _preparar(trecho)
    if not trecho:
        return False, "sem trecho"
    if trecho not in _preparar(fonte):
        return False, "trecho não existe na fonte"
    if _preparar(valor_original) not in trecho:
        return False, "valor não está no trecho"
    return True, ""
