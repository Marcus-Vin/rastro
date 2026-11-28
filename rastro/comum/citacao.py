"""Conferência da citação: o dado que a IA devolve só vale se o trecho existe na fonte."""

import unicodedata

# Sinais que emendam dois pedaços do mesmo dado (e-mail, conta, telefone, valor com milhar).
_EMENDA = "@._-"


def _preparar(texto: str) -> str:
    texto = unicodedata.normalize("NFC", (texto or "").replace("\r\n", "\n"))
    return " ".join(texto.split())


def _colado(vizinho: str, depois: str) -> bool:
    """O caractere ao lado do valor continua o dado: letra, número, ou emenda seguida de letra ou número."""
    return vizinho.isalnum() or (vizinho in _EMENDA and depois.isalnum())


def _inteiro(valor: str, trecho: str) -> bool:
    """O valor aparece no trecho ao menos uma vez sem ser um pedaço de um dado maior."""
    inicio = trecho.find(valor)
    while inicio != -1:
        fim = inicio + len(valor)
        antes = trecho[max(inicio - 2, 0):inicio][::-1].ljust(2)
        depois = trecho[fim:fim + 2].ljust(2)
        solto_antes = not valor[0].isalnum() or not _colado(antes[0], antes[1])
        solto_depois = not valor[-1].isalnum() or not _colado(depois[0], depois[1])
        if solto_antes and solto_depois:
            return True
        inicio = trecho.find(valor, inicio + 1)
    return False


def conferir(trecho: str, valor_original: str, fonte: str) -> tuple[bool, str]:
    """Devolve (True, "") ou (False, motivo). A comparação é literal: caixa e pontuação contam."""
    trecho = _preparar(trecho)
    if not trecho:
        return False, "sem trecho"
    if trecho not in _preparar(fonte):
        return False, "trecho não existe na fonte"
    valor = _preparar(valor_original)
    if not valor or valor not in trecho:
        return False, "valor não está no trecho"
    if not _inteiro(valor, trecho):
        return False, "valor é pedaço de um dado maior"
    return True, ""
