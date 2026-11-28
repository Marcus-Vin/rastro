import re
import unicodedata

from rastro.comum.bancos import BANCOS


# PROVISÓRIO: trocar por rastro.comum.normalizar
def chave_pix(texto: str) -> str | None:
    limpo = re.sub(r"\s+", "", texto).lower()
    if "@" in limpo:
        return limpo if re.fullmatch(r"[a-z0-9._%+\-]+@[a-z0-9\-]+(\.[a-z0-9\-]+)+", limpo) else None
    digitos = re.sub(r"\D", "", texto)
    if re.search(r"\d{3}\.\d{3}\.\d{3}\s*[-/\u2010-\u2015]|\bcpf\b", texto, re.IGNORECASE):
        cpf = re.search(r"(?<!\d)\d{3}[.\s]?\d{3}[.\s]?\d{3}\s*[-/\u2010-\u2015]?\s*\d{2}(?!\d)", texto)
        return digitos if len(digitos) == 11 and cpf else None
    if re.fullmatch(r"[0-9a-f]{8}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{12}", limpo):
        h = limpo.replace("-", "")
        return f"{h[:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:]}"
    if re.match(r"\s*\+\s*55", texto) or (digitos.startswith("55") and len(digitos) in (12, 13)):
        digitos = digitos[2:]
    if digitos.startswith(("0800", "0300", "0500")):
        return digitos if len(digitos) == 11 else None
    if digitos.startswith("0") and len(digitos) in (11, 12):
        digitos = digitos[1:]
    return digitos if len(digitos) in (10, 11) and digitos[0] != "0" else None


def conta(texto: str) -> str | None:
    texto = re.sub("[\u2010-\u2015\u2212]", "-", texto)
    partes = re.fullmatch(r"([A-Za-z]{3})\s*-\s*(\d{1,4})\s*-\s*(\d{1,7})\s*-\s*([\dxX])", texto.strip())
    if not partes:
        return None
    codigo, agencia, numero, digito = partes.groups()
    codigo = codigo.upper()
    if codigo in BANCOS:
        return f"{codigo}-{int(agencia):04d}-{int(numero):07d}-{digito.upper()}"
    return None


def nome(texto: str) -> str | None:
    letras = "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))
    return re.sub(r"[^A-Z]+", " ", letras.upper()).strip() or None
