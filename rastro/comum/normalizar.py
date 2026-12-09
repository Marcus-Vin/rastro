"""Padronização dos dados extraídos e identificador do cruzamento.

ARQUIVO COMPARTILHADO (ESCOPO.md, Bloco 2, passo 4, e Parte 3, "Padronizar").
A polícia (P2), o banco (P3) e o COAF simulado (P5) usam estas mesmas funções:
mudar uma regra aqui quebra os outros sem eles perceberem. Avise o time antes.

Cada função recebe o texto como a vítima escreveu e devolve o valor
padronizado, ou None quando o texto não tem o formato do campo.
Funções puras: sem I/O e sem IA.
"""

import re
import unicodedata

from rastro.comum.bancos import BANCOS

_UUID = re.compile(r"[0-9a-f]{8}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{12}")
_UUID_NO_TEXTO = re.compile(r"(?<![0-9a-z-])" + _UUID.pattern + r"(?![0-9a-z-])")
_EMAIL = re.compile(r"[a-z0-9._%+\-]+@[a-z0-9\-]+(\.[a-z0-9\-]+)+")
_CONTA_ID = re.compile(r"([A-Za-z]{3})\s*-\s*(\d{1,4})\s*-\s*(\d{1,7})\s*-\s*([\dxX])")
_AGENCIA = re.compile(r"\bag(?:encia)?\b[\s.:]*(?:n[ro]?\b[\s.:]*)?(\d{1,4})(?:\s*-\s*[\dx](?![\d.-]))?(?!\d)")
_MARCA_CONTA = r"\b(?:c\s*/\s*c|cc|ct|conta(?:\s+corrente)?|corrente)\b[\s.:]*(?:n[ro]?\b[\s.:]*)?"
_CONTA_MARCADA = re.compile(
    _MARCA_CONTA + r"(\d[\d.]*)(?:\s*[-/]\s*([\dx])(?![\w-]|/\d)|\s+([\dx])(?![\w/-]|[.,]\d)"
    r"|[\s,)\]]*\b(?:digito|dig|dv)\b[\s.:]*([\dx])(?![\w/-]|[.,]\d))?(?![\d-])"
)
_CONTA_COM_DIGITO = re.compile(r"(?<![\d-])(\d[\d.]*)\s*-\s*([\dx])(?![\w-]|/\d)")
_AGENCIA_SOLTA = re.compile(r"(?<![\d.-])(?<!r\$)(?<!r\$ )(\d{1,4})(?![\d.-])(?!\s*(?:reais|mil)\b)")
_FORMATO_CPF = re.compile(r"\d{3}\.\d{3}\.\d{3}\s*[-/\u2010-\u2015]")
_CPF = re.compile(r"(?<!\d)\d{3}[.\s]?\d{3}[.\s]?\d{3}\s*[-/\u2010-\u2015]?\s*\d{2}(?!\d)")
_CNPJ = re.compile(r"\d{2}\.?\d{3}\.?\d{3}\s*/?\s*\d{4}\s*-?\s*\d{2}")
_NUMERO = re.compile(r"\d[\d.,]*")
_HORA_MINUTO = re.compile(r"(?<!\d)(\d{1,2})\s*(?::|h(?:oras?|rs?|s)?)\s*(\d{2})(?!\d)")
_HORA_CHEIA = re.compile(
    r"(?<![\d/:])(\d{1,2})\s*(?:h(?:oras?|rs?|s)?\b|(?=\s*(?:e\s+meia\s+)?d[aeo]\s+(?:manha|tarde|noite|madrugada)))"
)
_HORA_APOS_PREPOSICAO = re.compile(r"\b(?:a|d|pel)as?\s+(\d{1,2})(?![\d/:.,-])")
# "3 horas atrás" e "há 2 horas" são duração, não hora do dia.
_DURACAO_ANTES = re.compile(r"\b(?:ha|faz|fazem|durante)\s+(?:umas?\s+|cerca\s+de\s+|mais\s+de\s+)?$")
_DURACAO_DEPOIS = re.compile(r"(?:\s+e\s+(?:meia|\d{1,2}(?:\s*min\w*)?))?\s+(?:atras|depois)\b")
_E_MINUTOS = re.compile(r"\s*e\s+(\d{1,2})(?:\s*min\w*\b|(?=\s*(?:$|[.,;)]|d[aeo]\s+(?:manha|tarde|noite|madrugada))))")
_APROXIMADA = re.compile(
    r"por\s+volta|cerca\s+de|aproximadamente|mais\s+ou\s+menos|\bumas?\b|\bpelas?\b"
    r"|\bperto\b|\bquase\b|\bem\s+torno\b|\+\s*-|~"
)


def _sem_acento(texto: str) -> str:
    decomposto = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in decomposto if not unicodedata.combining(c))


def _sem_espaco(texto: str) -> str:
    return re.sub(r"\s+", "", texto)


def telefone(texto: str) -> str | None:
    """Só dígitos, com DDD, sem +55. `(83) 99123-4567` -> `83991234567`."""
    if _FORMATO_CPF.search(texto):
        return None
    if re.match(r"\s*\+(?!\s*55)", texto):
        return None
    texto = re.sub(r"\s*\bramal\b.*", "", texto, flags=re.IGNORECASE | re.DOTALL)
    digitos = re.sub(r"\D", "", texto)
    if re.match(r"\s*\+\s*55", texto):
        digitos = digitos[2:]
    elif digitos.startswith("55") and len(digitos) in (12, 13):
        digitos = digitos[2:]
    if digitos.startswith(("0800", "0300", "0500")):
        return digitos if len(digitos) == 11 else None
    if digitos.startswith("0") and len(digitos) in (11, 12):
        digitos = digitos[1:]
    if len(digitos) not in (10, 11) or digitos[0] == "0":
        return None
    return digitos


def cpf(texto: str) -> str | None:
    """Os 11 dígitos, sem conferir o dígito verificador. `123.456.789-09` -> `12345678909`."""
    digitos = re.sub(r"\D", "", texto)
    if len(digitos) != 11 or not _CPF.search(texto):
        return None
    return digitos


def cnpj(texto: str) -> str | None:
    """Os 14 dígitos, sem conferir o dígito verificador. `12.345.678/0001-90` -> `12345678000190`."""
    sem_rotulo = re.sub(r"\bcnpj\b[\s:.]*", "", texto, flags=re.IGNORECASE).strip()
    return re.sub(r"\D", "", sem_rotulo) if _CNPJ.fullmatch(sem_rotulo) else None


def cpf_mascarado(texto: str) -> str | None:
    """Os 6 dígitos do meio. `***.123.456-**` -> `123456`."""
    digitos = re.sub(r"\D", "", texto)
    if len(digitos) == 6:
        return digitos
    if len(digitos) == 11:
        return digitos[3:9]
    return None


def _um_so(achados: list[str]) -> str | None:
    distintos = set(achados)
    return distintos.pop() if len(distintos) == 1 else None


def email(texto: str) -> str | None:
    """Minúsculo, sem espaço. Acha o e-mail dentro do texto (`pix: a@b.com.` -> `a@b.com`)."""
    limpo = re.sub(r"\s*@\s*", "@", texto.strip()).lower()
    achado = _um_so([m.group() for m in _EMAIL.finditer(limpo)])
    if achado:
        return achado
    junto = _sem_espaco(texto).lower()
    return junto if _EMAIL.fullmatch(junto) else None


def chave_aleatoria(texto: str) -> str | None:
    """UUID em minúsculo, sem espaço, sempre com os hifens. Acha o UUID dentro do texto."""
    limpo = _sem_espaco(texto).lower()
    if not _UUID.fullmatch(limpo):
        limpo = _um_so(_UUID_NO_TEXTO.findall(texto.lower()))
        if not limpo:
            return None
    h = limpo.replace("-", "")
    return f"{h[:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:]}"


def chave_pix(texto: str) -> str | None:
    """Descobre se é e-mail, aleatória, CPF, telefone ou CNPJ.

    Só é CPF quando está escrito como CPF (`123.456.789-09` ou com a palavra
    "CPF"). Onze dígitos sem pontuação são ambíguos e seguem a regra do telefone,
    menos quando começam com zero: zero mais dez dígitos seria um fixo, e chave Pix de
    telefone é celular. Aí é CPF, e `01234567890` casa com `012.345.678-90`.
    """
    if "@" in texto:
        return email(texto)
    if _FORMATO_CPF.search(texto) or re.search(r"\bcpf\b", texto, re.IGNORECASE):
        return cpf(texto)
    if re.fullmatch(r"0\d{10}", _sem_espaco(texto)):
        return _sem_espaco(texto)
    return chave_aleatoria(texto) or telefone(texto) or cnpj(texto)


def nome(texto: str) -> str | None:
    """Maiúsculo, sem acento, sem pontuação. `M. S. Lima` -> `M S LIMA`."""
    letras = re.sub(r"[^A-Z]+", " ", _sem_acento(texto).upper()).strip()
    return letras or None


def _apelidos() -> list[tuple[str, str]]:
    pares = []
    for codigo, dados in BANCOS.items():
        for apelido in [dados["nome"], *dados["apelidos"], codigo]:
            pares.append((_chave_banco(apelido), codigo))
    return sorted(set(pares), key=lambda par: -len(par[0]))


def _chave_banco(texto: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", _sem_acento(texto).lower()).strip()


def banco(texto: str) -> str | None:
    """Apelido -> código, pela tabela de bancos.py. `bco aurora` -> `AUR`."""
    chave = _chave_banco(texto)
    for apelido, codigo in _apelidos():
        if chave == apelido:
            return codigo
    return None


def _padrao_apelido(apelido: str) -> str:
    return r"\b" + r"[\s.]+".join(map(re.escape, apelido.split())) + r"\b\.?"


_JUNTO_DEPOIS = re.compile(r"[\s.:/-]*(?:\d|ag(?:encia)?\b|c\s*/\s*c\b|cc\b|ct\b|conta\b)")
_JUNTO_ANTES = re.compile(r"(?:\b(?:conta|cc|c\s*/\s*c)\s+(?:[nd][oa]\s+)?|\d[\s.:/-]*)$")


def _citacoes(texto: str) -> list[tuple[str, int, int]]:
    """(código, início, fim) de cada banco citado; `texto` sem acento, na caixa original.

    O nome com "banco/bco/bc" sempre vale. O apelido solto (`serra`) só vale colado à
    agência ou à conta (antes ou depois), porque também é palavra comum. O código (`SER`) só vale em
    maiúsculas, e num texto todo em maiúsculas também precisa estar colado à conta
    (senão o verbo "SER" vira banco).
    """
    minusculo = texto.lower()
    caixa_alta = texto == texto.upper()
    achados: list[tuple[str, int, int]] = []
    for apelido, codigo in _apelidos():
        eh_codigo = apelido == codigo.lower()
        for m in re.finditer(_padrao_apelido(apelido), minusculo):
            if any(m.start() < fim and inicio < m.end() for _, inicio, fim in achados):
                continue
            junto = bool(_JUNTO_DEPOIS.match(minusculo, m.end()) or _JUNTO_ANTES.search(minusculo[: m.start()]))
            if eh_codigo:
                valido = texto[m.start() : m.start() + 3] == codigo and (junto or not caixa_alta)
            else:
                valido = " " in apelido or junto
            if valido:
                achados.append((codigo, m.start(), m.end()))
    return achados


def _bancos_citados(texto: str) -> set[str]:
    """Códigos dos bancos citados (ver `_citacoes`)."""
    return {codigo for codigo, _, _ in _citacoes(texto)}


def _banco_no_texto(texto: str) -> tuple[str, str] | None:
    """Acha o banco dentro de um texto maior; devolve (código, texto em minúsculas sem o banco)."""
    citacoes = _citacoes(texto)
    if not citacoes:
        return None
    resto = texto
    for _, inicio, fim in sorted(citacoes, key=lambda c: -c[1]):
        resto = resto[:inicio] + " " + resto[fim:]
    return citacoes[0][0], resto.lower()


def conta(texto: str) -> str | None:
    """`<código do banco>-<agência 4>-<conta 7>-<dígito>`.

    `banco aurora ag 1 cc 45123-9` -> `AUR-0001-0045123-9`. Aceita a conta já
    no formato. Sem hífen antes do dígito, o último algarismo é o dígito.
    """
    texto = re.sub("[\u2010-\u2015\u2212]", "-", texto)
    pronto = _CONTA_ID.fullmatch(texto.strip())
    if pronto:
        codigo = pronto.group(1).upper()
        if codigo not in BANCOS:
            return None
        return _conta_id(codigo, pronto.group(2), pronto.group(3), pronto.group(4))

    texto = _sem_acento(texto)
    if len(_bancos_citados(texto)) > 1:
        return None
    achado = _banco_no_texto(texto)
    if not achado:
        return None
    codigo, resto = achado

    agencia = _AGENCIA.search(resto)
    if agencia:
        resto = resto[: agencia.start()] + " " + resto[agencia.end() :]
        numero_agencia = agencia.group(1)
    else:
        solta = _AGENCIA_SOLTA.search(resto)
        if not solta:
            return None
        resto = resto[: solta.start()] + " " + resto[solta.end() :]
        numero_agencia = solta.group(1)

    numero = _CONTA_MARCADA.search(resto) or _CONTA_COM_DIGITO.search(resto)
    if not numero:
        return None
    if not agencia and _AGENCIA_SOLTA.search(resto[: numero.start()]):
        return None
    corpo = numero.group(1).replace(".", "")
    digito = next((g for g in numero.groups()[1:] if g), None)
    if digito is None:
        depois = resto[numero.end() :]
        if re.match(r"[^\s,;.)\]]", depois) or re.search(r"\d", re.split("[,;]", depois)[0]):
            return None
        corpo, digito = corpo[:-1], corpo[-1]
    if not corpo or len(corpo) > 7:
        return None
    return _conta_id(codigo, numero_agencia, corpo, digito)


def conta_sem_banco(texto: str) -> str | None:
    """`<agência 4>-<conta 7>-<dígito>` de uma conta escrita sem o banco.

    `agência 5, conta 496881-9` -> `0005-0496881-9`. Com um banco no texto, None
    (aí vale `conta`). Não é identificador: só serve para achar a conta completa.
    """
    if _bancos_citados(_sem_acento(re.sub("[\u2010-\u2015\u2212]", "-", texto))):
        return None
    codigo = next(iter(BANCOS))
    completa = conta(f"{BANCOS[codigo]['nome']} {texto}")
    return completa.split("-", 1)[1] if completa else None


def conta_termina_no_digito(texto: str) -> bool:
    """O texto acaba no dígito da conta, escrito à parte do número.

    `cc 45123-9`, `conta 45123 9`, `conta 45123 dv 9` e a conta já no formato: sim.
    `conta 45123` e `ag 0001-5 conta 45123`: não, o último algarismo é do número.
    """
    texto = re.sub("[\u2010-\u2015\u2212]", "-", texto).strip()
    if _CONTA_ID.fullmatch(texto):
        return True
    texto = _sem_acento(texto)
    achado = _banco_no_texto(texto)
    resto = achado[1] if achado else texto.lower()
    agencia = _AGENCIA.search(resto)
    if agencia:
        resto = resto[: agencia.start()] + " " + resto[agencia.end() :]
    resto = resto.rstrip()
    for padrao in (_CONTA_MARCADA, _CONTA_COM_DIGITO):
        for numero in padrao.finditer(resto):
            if any(grupo and numero.end(i) == len(resto) for i, grupo in enumerate(numero.groups()[1:], 2)):
                return True
    return False


def _conta_id(codigo: str, agencia: str, numero: str, digito: str) -> str:
    return f"{codigo}-{int(agencia):04d}-{int(numero):07d}-{digito.upper()}"


def valor(texto: str) -> float | None:
    """Número. `R$ 3.500,00` -> `3500.0`; `800 reais` -> `800.0`."""
    texto = re.sub(r"(?<![\d.,])(\d{1,3}(?: \d{3})+)(?=,\d{2}(?!\d))", lambda m: m.group().replace(" ", ""), texto)
    achado = _NUMERO.search(texto)
    if not achado:
        return None
    depois = texto[achado.end() :].lower()
    if re.match(r"\s*(?:x(?![a-z])|vezes\b)", depois):
        return None
    numero = achado.group().rstrip(".,")
    if re.fullmatch(r"\d{1,3}(,\d{3})+\.\d{2}", numero):
        numero = numero.replace(",", "")
    elif "," in numero:
        numero = numero.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+", numero):
        numero = numero.replace(".", "")
    try:
        resultado = float(numero)
    except ValueError:
        return None
    mil = re.match(r"\s*(?:mil\b|k\b)", depois)
    if mil:
        resultado *= 1000
        resto = re.match(r"\s*e\s+(\d{1,3}(?:,\d{1,2})?)(?![.,]?\d|\s*centavos)", depois[mil.end() :])
        if resto:
            resultado += float(resto.group(1).replace(",", "."))
    return resultado


def data_hora(texto: str) -> tuple[str, bool] | None:
    """(`HH:MM`, aproximada). `por volta das 7 da noite` -> `("19:00", True)`."""
    limpo = _sem_acento(texto).lower()
    aproximada = bool(_APROXIMADA.search(limpo))

    fixa = re.search(r"\bmei(?:(o)[\s-]*dia|a[\s-]*noite)\b", limpo)
    if fixa:
        hora = 12 if fixa.group(1) else 0
        minuto = 30 if re.match(r"\s*e\s+meia\b", limpo[fixa.end() :]) else 0
        return f"{hora:02d}:{minuto:02d}", aproximada

    achado = _HORA_MINUTO.search(limpo)
    if achado:
        hora, minuto = int(achado.group(1)), int(achado.group(2))
    else:
        achado = _HORA_CHEIA.search(limpo) or _HORA_APOS_PREPOSICAO.search(limpo)
        if not achado:
            return None
        hora, minuto = int(achado.group(1)), 0
    fim = achado.end()
    antes = limpo[: achado.start()]
    # "às 19h depois do expediente": com "às" antes, é hora do dia, não duração.
    do_dia = re.search(r"\b(?:as?|pelas?)\s+$", antes)
    if _DURACAO_ANTES.search(antes) or (not do_dia and _DURACAO_DEPOIS.match(limpo[fim:])):
        return None

    # "às 5h depois da festa da noite": o que vem depois de "depois" não descreve a hora.
    depois = "" if _DURACAO_DEPOIS.match(limpo[fim:]) else limpo[fim:]
    if minuto == 0 and re.match(r"\s*e\s+meia\b", depois):
        minuto = 30
    elif minuto == 0 and (minutos := _E_MINUTOS.match(depois)):
        minuto = int(minutos.group(1))
    periodo = re.search(r"\bd[aeo]\s+(manha|tarde|noite|madrugada)\b", depois)
    if periodo and hora <= 12:
        if periodo.group(1) in ("tarde", "noite") and hora < 12:
            hora += 12
        elif periodo.group(1) in ("manha", "madrugada") and hora == 12:
            hora = 0
        elif periodo.group(1) == "noite" and hora == 12:
            hora = 0
    if hora > 23 or minuto > 59:
        return None
    return f"{hora:02d}:{minuto:02d}", aproximada


def e2e(texto: str) -> str | None:
    """Maiúsculo, sem espaço. Os 32 caracteres do Pix: E, 8 dígitos do ISPB e mais 23 letras ou números."""
    limpo = _sem_espaco(texto).upper()
    return limpo if re.fullmatch(r"E\d{8}[0-9A-Z]{23}", limpo) else None


def frase_golpista(texto: str) -> str | None:
    """Sem regra de formato: só junta os espaços."""
    return " ".join(texto.split()) or None


_POR_CAMPO = {
    "chave_pix": chave_pix,
    "conta": conta,
    "nome": nome,
    "cpf_mascarado": cpf_mascarado,
    "banco": banco,
    "valor": valor,
    "data_hora": data_hora,
    "telefone": telefone,
    "e2e": e2e,
    "frase_golpista": frase_golpista,
}


def normalizar(campo: str, valor_original: str):
    """Despacha pelo campo de modelos.Campo. Devolve o padronizado ou None."""
    funcao = _POR_CAMPO.get(campo)
    if funcao is None or not isinstance(valor_original, str):
        return None
    return funcao(valor_original)


def identificador(campo: str, padronizado) -> str | None:
    """`chave:<valor>` para chave_pix, `conta:<conta_id>` para conta, None para o resto.

    É a única função do projeto que monta identificador. O formato não muda
    sem acordo do time.
    """
    if not padronizado or not isinstance(padronizado, str):
        return None
    if campo == "chave_pix":
        return f"chave:{padronizado}"
    if campo == "conta":
        return f"conta:{padronizado}"
    return None
