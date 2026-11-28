"""Junta os textos escritos (gerador/textos/) com as fichas e os campos estruturados (issue #1).

Rodar: python -m gerador.montar

Para cada ficha com texto escrito, confere:
- toda forma obrigatória aparece literalmente no texto (e na conversa, quando pedida);
- nenhum identificador (telefone, e-mail, chave aleatória, conta, CPF mascarado) fora de `permitidos`;
- nenhum banco real nem palavra proibida; contestação com até 2.000 caracteres.

Escreve dados/bos.jsonl e dados/contestacoes.jsonl só com os textos aceitos.
Sai com código 1 se algum texto for recusado.
"""

import json
import re
import sys
from pathlib import Path

from rastro.comum.bancos import BANCOS
from rastro.comum.modelos import BO, Contestacao

RAIZ = Path(__file__).resolve().parents[1]
FICHAS = RAIZ / "gerador" / "fichas"
TEXTOS = RAIZ / "gerador" / "textos"
SEM_TEXTO = RAIZ / "gerador" / "saida" / "contestacoes_sem_texto.jsonl"
DADOS = RAIZ / "dados"

EMAIL = re.compile(r"[\w.+-]+\s?@\s?[\w-]+(?:\.[\w-]+)+")
ALEATORIA = re.compile(r"\b[0-9a-f]{8}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{12}\b", re.IGNORECASE)
TELEFONE = re.compile(r"(?<![\d*])(?:\+?55\s?)?\(?\d{2}\)?[\s.]?(?:9[\s.]?)?\d{4}[\s.-]?\d{4}(?!\d)")
SAC = re.compile(r"\b0800[\s.-]?\d{3}[\s.-]?\d{4}\b")
COD_DO_APELIDO = {a.lower(): cod for cod, b in BANCOS.items() for a in [b["nome"], *b["apelidos"]]}
_APELIDOS = "|".join(re.escape(a) for a in sorted(COD_DO_APELIDO, key=len, reverse=True))
CONTA_ID = re.compile(r"\b(" + "|".join(BANCOS) + r")-(\d{4})-(\d{7})-(\d)\b")
# banco e agência são opcionais, mas, quando aparecem junto da conta, têm que bater com a ficha
CONTA = re.compile(
    r"(?:\b(?P<banco>" + _APELIDOS + r")\b[\s,]*)?"
    r"(?:\b(?:ag[eê]ncia|ag)\.?\s*:?\s*(?P<ag>\d{1,4})[\s,]*)?"
    r"\b(?:cc|conta|c/c)\s*:?\s*(?P<cc>\d{3,7})-(?P<dv>\d)\b",
    re.IGNORECASE,
)
CPF = re.compile(r"\*{3}\.\d{3}\.\d{3}-\*{2}")
BANCOS_REAIS = re.compile(
    r"\b(ita[uú]|bradesco|santander|caixa econ[oô]mica|banco do brasil|nubank|banco inter|c6 bank|btg|sicredi|sicoob|"
    r"picpay|mercado pago|mercado livre|olx|pagbank|pagseguro|banrisul|neon|whatsapp|instagram|facebook)\b",
    re.IGNORECASE,
)
PROIBIDAS = re.compile(r"quadrilha|brecha|golpes resolvidos|mapa de crime|proteger o idoso", re.IGNORECASE)


def digitos(s: str) -> str:
    d = re.sub(r"\D", "", s)
    return d[2:] if len(d) in (12, 13) and d.startswith("55") else d


def contem(texto: str, forma: str) -> bool:
    """A forma aparece inteira: 'R$ 800' não vale dentro de 'R$ 8000', nem uma chave dentro de outra maior."""
    antes = r"(?<![\w.@])" if forma[:1].isalnum() else ""
    depois = r"(?![\w@]|[.,]\d)" if forma[-1:].isalnum() else ""
    return re.search(antes + re.escape(forma) + depois, texto) is not None


def problemas(texto: str, obrigatorias: list[str], permitidos: dict) -> list[str]:
    erros = [f"falta a forma obrigatória {f!r}" for f in obrigatorias if not contem(texto, f)]
    chaves = {k.lower().replace("-", "") for k in permitidos.get("chave", [])}
    fones = {digitos(x) for k in ("chave", "telefone_vitima", "sac", "central_feiraja") for x in permitidos.get(k, [])}
    contas = [cid.split("-") for cid in permitidos.get("conta", [])]

    def conta_permitida(cod, ag, cc, dv) -> bool:
        return any(int(cc) == int(c) and dv == d and (ag is None or int(ag) == int(a)) and (cod is None or cod == b)
                   for b, a, c, d in contas)

    sobra = texto
    for m in EMAIL.finditer(texto):
        if re.sub(r"\s", "", m.group()).lower() not in chaves:
            erros.append(f"e-mail fora da ficha: {m.group()!r}")
        sobra = sobra.replace(m.group(), " ")
    for m in ALEATORIA.finditer(sobra):
        if m.group().lower().replace("-", "") not in chaves:
            erros.append(f"chave aleatória fora da ficha: {m.group()!r}")
        sobra = sobra.replace(m.group(), " ")
    for m in SAC.finditer(sobra):
        if digitos(m.group()) not in fones:
            erros.append(f"0800 fora da ficha: {m.group()!r}")
        sobra = sobra.replace(m.group(), " ")
    for m in CONTA_ID.finditer(sobra):
        if not conta_permitida(*m.groups()):
            erros.append(f"conta fora da ficha: {m.group()!r}")
        sobra = sobra.replace(m.group(), " ")
    for m in CONTA.finditer(sobra):
        cod = COD_DO_APELIDO[m["banco"].lower()] if m["banco"] else None
        if not conta_permitida(cod, m["ag"], m["cc"], m["dv"]):
            erros.append(f"conta fora da ficha: {m.group()!r}")
        sobra = sobra.replace(m.group(), " ")
    for m in TELEFONE.finditer(sobra):
        if digitos(m.group()) not in fones:
            erros.append(f"telefone fora da ficha: {m.group()!r}")
    for m in CPF.finditer(texto):
        if m.group() not in permitidos.get("cpf", []):
            erros.append(f"CPF fora da ficha: {m.group()!r}")
    if BANCOS_REAIS.search(texto):
        erros.append(f"nome real: {BANCOS_REAIS.search(texto).group()!r}")
    if PROIBIDAS.search(texto):
        erros.append(f"palavra proibida: {PROIBIDAS.search(texto).group()!r}")
    return erros


def ler(caminho: Path) -> str | None:
    return caminho.read_text(encoding="utf-8").replace("\r\n", "\n").strip() if caminho.exists() else None


def montar():
    estruturadas = {}
    for linha in SEM_TEXTO.read_text(encoding="utf-8").splitlines():
        c = json.loads(linha)
        estruturadas[c["id"]] = c
    bos, meds, recusas, faltando = [], [], {}, 0
    for caminho in sorted(FICHAS.glob("*.json")):
        f = json.loads(caminho.read_text(encoding="utf-8"))
        texto = ler(TEXTOS / f"{f['id']}.txt")
        if texto is None:
            faltando += 1
            continue
        erros = problemas(texto, list(f["formas_obrigatorias"].values()), f["permitidos"])
        anexos = []
        for a in f.get("anexos", []):
            if a.get("escrever"):
                conversa = ler(TEXTOS / f"{f['id']}.conversa.txt")
                if conversa is None:
                    erros.append("falta a conversa")
                    continue
                erros += [f"conversa: {e}" for e in problemas(conversa, a["obrigatorias"], f["permitidos"])]
                anexos.append(dict(tipo="conversa", texto=conversa))
            else:
                anexos.append(dict(tipo=a["tipo"], texto=a["texto"]))
        if f["tipo"] == "contestacao" and len(texto) > f.get("limite_caracteres", 2000):
            erros.append("texto acima de 2.000 caracteres")
        if erros:
            recusas[f["id"]] = erros
            continue
        if f["tipo"] == "bo":
            if f.get("paragrafo_escrivao"):
                texto = f"{texto} {f['paragrafo_escrivao']}"
            bos.append(BO(id=f["id"], delegacia=f["delegacia"], registrado_em=f["registrado_em"], texto=texto,
                          anexos=anexos).model_dump())
        else:
            reg = dict(estruturadas[f["id"]], texto=texto)
            Contestacao.model_validate(reg)
            meds.append(reg)
    DADOS.joinpath("bos.jsonl").write_text("".join(json.dumps(b, ensure_ascii=False) + "\n" for b in bos), encoding="utf-8")
    DADOS.joinpath("contestacoes.jsonl").write_text("".join(json.dumps(m, ensure_ascii=False) + "\n" for m in meds),
                                                    encoding="utf-8")
    print(f"aceitos: {len(bos)} BOs e {len(meds)} contestações | recusados: {len(recusas)} | sem texto ainda: {faltando}")
    for i, erros in recusas.items():
        for e in erros:
            print(f"  {i}: {e}")
    return not recusas


if __name__ == "__main__":
    sys.exit(0 if montar() else 1)
