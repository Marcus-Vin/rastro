"""Confere os arquivos da demonstração, sem abrir servidores ou chamar a API.

O modo padrão confere o exemplo da tela. --real exige os blocos, as saídas e
a cobertura estrutural do cache do corpus; não executa nem certifica o replay.
Não lê .env, gabarito ou extratos do corpus.
"""

import argparse
import importlib.util
import json
from html.parser import HTMLParser
from pathlib import Path
import re
import sys
from urllib.parse import unquote, urlsplit


RAIZ = Path(__file__).resolve().parent
DEPENDENCIAS = ("streamlit", "networkx", "cryptography", "dotenv", "pydantic")
BLOCOS = {
    "leitor de BOs": "rastro/policia/leitura.py",
    "redes da polícia": "rastro/policia/redes.py",
    "esteira da polícia": "rastro/policia/__main__.py",
    "esteira do banco": "rastro/banco/__main__.py",
    "COAF simulado": "rastro/coaf/__init__.py",
    "cofre": "rastro/hub/cofre.py",
    "auditoria": "rastro/hub/log.py",
}


class RecursosHTML(HTMLParser):
    def __init__(self):
        super().__init__()
        self.recursos = set()

    def handle_starttag(self, tag, attrs):
        atributos = dict(attrs)
        if tag in ("img", "script", "source") and atributos.get("src"):
            self.recursos.add(atributos["src"])
        if tag == "link" and "stylesheet" in atributos.get("rel", "").split():
            self.recursos.add(atributos.get("href", ""))


def ler_arquivo(caminho, tipo, falhas, raiz):
    relativo = caminho.relative_to(raiz).as_posix()
    try:
        texto = caminho.read_text(encoding="utf-8")
        valor = ([json.loads(linha) for linha in texto.splitlines() if linha.strip()]
                 if caminho.suffix == ".jsonl" else json.loads(texto))
        if not isinstance(valor, tipo):
            raise ValueError("estrutura inesperada")
        return valor
    except (OSError, UnicodeError, ValueError):
        falhas.append(f"{relativo}: ausente, ilegível ou com JSON/estrutura inválidos")
        return None


def registros(valor, chave, origem, falhas):
    itens = valor.get(chave) if isinstance(valor, dict) else valor
    if not isinstance(itens, list) or not all(isinstance(i, dict) for i in itens):
        falhas.append(f"{origem}: esperada uma lista de objetos" + (f" em '{chave}'" if chave else ""))
        return []
    return itens


def referencias(bos, extracoes, grupos, lote, falhas):
    ids = [bo.get("id") for bo in bos]
    if any(not isinstance(i, str) or not i for i in ids) or len(set(map(str, ids))) != len(ids):
        falhas.append("bos.jsonl: BO sem id ou com id repetido")
    ids = {i for i in ids if isinstance(i, str)}
    extraidos = {i.get("id") for i in extracoes if isinstance(i.get("id"), str)}
    if not ids:
        falhas.append("bos.jsonl: nenhum BO disponível")
    if extraidos - ids:
        falhas.append("policia_extracao.json: há referências a BOs inexistentes")
    if ids - extraidos:
        falhas.append("policia_extracao.json: faltam leituras gravadas de BOs")
    if not all(isinstance(i.get("dados"), list) for i in extracoes):
        falhas.append("policia_extracao.json: leitura sem lista 'dados'")
    if not all(isinstance(i, str) and i in ids for i in lote):
        falhas.append("lote_novo.json: há referências inválidas a BOs")
    for grupo in grupos:
        membros = grupo.get("itens")
        ligacoes = grupo.get("ligacoes")
        if not isinstance(grupo.get("grupo_id"), str) or not isinstance(membros, list):
            falhas.append("grupos_policia.json: rede sem grupo_id ou lista 'itens'")
            continue
        if not all(isinstance(i, str) and i in extraidos for i in membros):
            falhas.append("grupos_policia.json: rede referencia BO inexistente ou sem leitura")
        if not isinstance(ligacoes, list) or not all(
            isinstance(l, dict) and l.get("a") in membros and l.get("b") in membros for l in ligacoes
        ):
            falhas.append("grupos_policia.json: ligação fora dos membros da rede")


def conferir_cache(raiz, bos, falhas, avisos):
    pasta = raiz / "cache" / "ia" / "ler_bo"
    entradas = set()
    for arquivo in pasta.glob("*.json"):
        try:
            registro = json.loads(arquivo.read_text(encoding="utf-8"))
            entrada = registro["entrada"]
            if registro["tarefa"] == "ler_bo" and isinstance(registro["saida"].get("dados"), list):
                entradas.add(json.dumps(entrada, sort_keys=True, ensure_ascii=False).replace("\\r\\n", "\\n"))
        except (OSError, UnicodeError, ValueError, KeyError, TypeError, AttributeError):
            continue
    faltam = 0
    for bo in bos:
        entrada = {"id": bo.get("id"), "texto": bo.get("texto") or "",
                   "anexos": [{"tipo": a.get("tipo"), "texto": a.get("texto")}
                              for a in bo.get("anexos") or [] if isinstance(a, dict)]}
        if json.dumps(entrada, sort_keys=True, ensure_ascii=False).replace("\\r\\n", "\\n") not in entradas:
            faltam += 1
    if faltam:
        falhas.append(f"cache/ia/ler_bo: faltam respostas compatíveis com a entrada de {faltam} BO(s)")
    avisos.append("Cache: cobertura por tarefa e entrada; hashes do modelo, prompt e schema NÃO foram conferidos.")
    avisos.append("O replay real ainda deve ser executado pelo responsável pelo motor antes da entrega.")


def verificar(raiz=RAIZ, real=False):
    raiz = Path(raiz)
    falhas, avisos = [], []
    if sys.version_info < (3, 12):
        falhas.append("Python 3.12 ou superior é necessário")
    for modulo in DEPENDENCIAS:
        if importlib.util.find_spec(modulo) is None:
            falhas.append(f"dependência ausente: {modulo}; instale requirements.txt")
    for nome in ("app.py", "rodar.py"):
        if not (raiz / nome).is_file():
            falhas.append(f"arquivo ausente: {nome}")
    abertura = raiz / "web" / "index.html"
    try:
        texto = abertura.read_text(encoding="utf-8")
        html = RecursosHTML()
        html.feed(texto)
        recursos = html.recursos | set(re.findall(r"url\(\s*['\"]?([^'\")]+)", texto))
        for recurso in sorted(recursos):
            url = urlsplit(recurso)
            if not recurso or recurso.startswith("#") or url.scheme or url.netloc:
                continue
            caminho = raiz / "web" / unquote(url.path).lstrip("/")
            if not caminho.is_file():
                falhas.append(f"recurso local ausente da abertura: {url.path}")
    except (OSError, UnicodeError):
        falhas.append("web/index.html: abertura ausente ou ilegível")

    base = raiz / "saidas" if real else raiz / "saidas" / "exemplo"
    dados = raiz / "dados" if real else base
    arquivos = {}
    for pasta, nome, tipo in (
        (dados, "bos.jsonl", list), (dados, "contestacoes.jsonl", list),
        (dados, "coaf_comunicacoes.jsonl", list), (dados, "lote_novo.json", list),
        (base, "policia_extracao.json", dict), (base, "grupos_policia.json", dict),
        (base, "policia_travas.json", list), (base, "banco_extracao.json", dict),
        (base, "banco_suspeitas.json", dict), (base, "banco_ids.json", dict),
        (base, "log.jsonl", list), (base, "placar.json", dict),
    ):
        arquivos[nome] = ler_arquivo(pasta / nome, tipo, falhas, raiz)
    bos = registros(arquivos["bos.jsonl"], None, "bos.jsonl", falhas)
    extracoes = registros(arquivos["policia_extracao.json"], "itens", "policia_extracao.json", falhas)
    grupos = registros(arquivos["grupos_policia.json"], "grupos", "grupos_policia.json", falhas)
    referencias(bos, extracoes, grupos, arquivos["lote_novo.json"] or [], falhas)
    comunicacoes = registros(arquivos["coaf_comunicacoes.jsonl"], None, "coaf_comunicacoes.jsonl", falhas)
    if not comunicacoes:
        falhas.append("coaf_comunicacoes.jsonl: sem comunicações para demonstrar o RIF")
    if not grupos:
        falhas.append("grupos_policia.json: nenhuma rede disponível para o dossiê")
    if not real:
        ler_arquivo(base / "extratos.jsonl", list, falhas, raiz)
        ler_arquivo(base / "ao_vivo_exemplo.json", dict, falhas, raiz)
        avisos.append("Exemplo: dados e resultados ilustrativos; não representam medição do corpus nem replay da IA.")
    for nome, arquivo in BLOCOS.items():
        presente = (raiz / arquivo).is_file()
        avisos.append(f"{nome}: {'arquivo presente' if presente else 'ainda ausente; usa exemplo quando disponível'}")
        if real and not presente:
            falhas.append(f"bloco necessário ao fluxo real ausente: {arquivo}")
    if real:
        conferir_cache(raiz, bos, falhas, avisos)
    return list(dict.fromkeys(falhas)), avisos


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--real", action="store_true", help="Exige arquivos do corpus e do motor; não executa o replay.")
    argumentos = parser.parse_args(argv)
    falhas, avisos = verificar(real=argumentos.real)
    print("Rastro: pré-checagem " + ("dos arquivos reais" if argumentos.real else "da demonstração de exemplo"))
    for aviso in avisos:
        print(f"INFO: {aviso}")
    for falha in falhas:
        print(f"FALTA: {falha}")
    if falhas:
        print(f"Pré-checagem incompleta: {len(falhas)} pendência(s).")
        return 1
    print("Pré-checagem estrutural concluída; nenhum servidor ou chamada à API foi iniciado.")
    print("Antes de abrir, defina RASTRO_TELA=" + ("real" if argumentos.real else "exemplo") + " no ambiente.")
    print("Abrir: python rodar.py --so-tela")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
