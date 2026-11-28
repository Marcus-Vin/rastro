"""Conferência da citação: o dado que a IA devolve só vale se o trecho existe na fonte."""

import re
import unicodedata

# Sinais que emendam dois pedaços do mesmo dado (e-mail, conta, telefone, valor com milhar).
_EMENDA = "@._-"
# Dígito da conta escrito com espaço depois do hífen: `0161436- 9`.
_DIGITO_SOLTO = re.compile(r"-\s\d(?!\d)")
_NUMERO_NO_FIM = re.compile(r"\d[\d.]*$")
_REAIS_ANTES = re.compile(r"r\$\s*$")
_MARCA_CONTA_ANTES = re.compile(
    r"\b(?:c\s*/\s*c|cc|ct|conta(?:\s+corrente)?|corrente|poupan[cç]a)\b[\s.:]*(?:n[roº°]?(?!\w)[\s.:]*)?$"
)


def _preparar(texto: str) -> str:
    texto = unicodedata.normalize("NFC", (texto or "").replace("\r\n", "\n"))
    return " ".join(texto.split())


def _colado(borda: str, vizinho: str, depois: str) -> bool:
    """O caractere ao lado do valor continua o dado.

    Continua com letra ou número, com emenda seguida de letra ou número, ou
    com vírgula entre dois números (centavos). Vírgula depois de palavra é pontuação.
    Se a própria borda do valor é uma emenda (`-pix@mail.com`, `0161436-`),
    basta o vizinho ser letra ou número.
    """
    if vizinho.isalnum():
        return borda.isalnum() or borda in _EMENDA
    if not borda.isalnum():
        return False
    if vizinho in _EMENDA:
        return depois.isalnum()
    return vizinho == "," and borda.isdigit() and depois.isdigit()


def _falta_o_digito(fonte: str, fim: int) -> bool:
    """O número que termina em `fim` é conta e o dígito dela ficou de fora.

    É conta quando vem depois de `conta`, `cc` etc. ou tem 5 algarismos ou mais.
    Número depois de `R$` é valor: `R$ 500- 3 parcelas` está inteiro.
    """
    if not _DIGITO_SOLTO.match(fonte, fim):
        return False
    janela = fonte[max(fim - 80, 0):fim]
    numero = _NUMERO_NO_FIM.search(janela)
    if not numero:
        return False
    antes = janela[: numero.start()].lower()
    if _REAIS_ANTES.search(antes):
        return False
    algarismos = sum(c.isdigit() for c in numero.group())
    return algarismos >= 5 or bool(_MARCA_CONTA_ANTES.search(antes))


def _posicoes(parte: str, todo: str):
    inicio = todo.find(parte)
    while inicio != -1:
        yield inicio
        inicio = todo.find(parte, inicio + 1)


def _inteiro(valor: str, trecho: str, fonte: str) -> bool:
    """O valor aparece ao menos uma vez sem ser pedaço de um dado maior.

    A vizinhança é olhada na fonte, não no trecho: um trecho que começa ou
    termina no meio de um dado não transforma o pedaço em dado inteiro.
    """
    for base in _posicoes(trecho, fonte):
        for dentro in _posicoes(valor, trecho):
            inicio = base + dentro
            fim = inicio + len(valor)
            antes = fonte[max(inicio - 2, 0):inicio][::-1].ljust(2)
            depois = fonte[fim:fim + 2].ljust(2)
            solto_antes = not _colado(valor[0], antes[0], antes[1])
            solto_depois = not (
                _colado(valor[-1], depois[0], depois[1])
                or _falta_o_digito(fonte, fim)
            )
            if solto_antes and solto_depois:
                return True
    return False


def conferir(trecho: str, valor_original: str, fonte: str) -> tuple[bool, str]:
    """Devolve (True, "") ou (False, motivo). A comparação é literal: caixa e pontuação contam."""
    trecho = _preparar(trecho)
    if not trecho:
        return False, "sem trecho"
    fonte = _preparar(fonte)
    if trecho not in fonte:
        return False, "trecho não existe na fonte"
    valor = _preparar(valor_original)
    if not valor or valor not in trecho:
        return False, "valor não está no trecho"
    if not _inteiro(valor, trecho, fonte):
        return False, "valor é pedaço de um dado maior"
    return True, ""
