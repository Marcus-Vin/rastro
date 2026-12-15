"""Entrada em formato genérico: CSV, JSON, JSONL, XLSX e texto livre para BO.

Detecta o formato, lê os registros, sugere o mapa de colunas para `rastro/comum/modelos.BO`,
valida linha a linha separando aceitos e recusados com motivo, e grava `(:Envio)` e
`(:BO)-[:VEIO_DE]->(:Envio)` no Neo4j sem duplicar conteúdo idêntico.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import unicodedata
import uuid
import zipfile
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING

import openpyxl
from pydantic import ValidationError

from api import esquema
from rastro.comum.modelos import BO

if TYPE_CHECKING:
    from neo4j import Driver

FORMATOS = ("csv", "json", "jsonl", "xlsx", "texto")
CAMPOS_BO = ("id", "delegacia", "registrado_em", "texto", "anexos")
OBRIGATORIOS = ("id", "delegacia", "registrado_em", "texto")

MAX_BYTES = 10 * 1024 * 1024
MAX_XLSX_DESCOMPRIMIDO = 50 * 1024 * 1024
MAX_XLSX_ENTRADAS = 200
MAX_REGISTROS = 1000
MAX_AMOSTRA = 5

_EXTENSOES = {
    ".csv": "csv",
    ".json": "json",
    ".jsonl": "jsonl",
    ".ndjson": "jsonl",
    ".xlsx": "xlsx",
    ".txt": "texto",
}

_SINONIMOS: dict[str, tuple[str, ...]] = {
    "id": (
        "id", "bo_id", "id_bo", "numero_bo", "num_bo", "nro_bo", "numero",
        "bo", "protocolo", "ocorrencia", "numero_ocorrencia", "registro", "codigo",
    ),
    "delegacia": (
        "delegacia", "dp", "unidade", "unidade_policial", "orgao",
        "distrito", "distrito_policial", "lotacao",
    ),
    "registrado_em": (
        "registrado_em", "data", "data_registro", "data_bo", "data_fato",
        "data_ocorrencia", "criado_em", "em", "dt_registro", "dt_bo", "dt_fato",
    ),
    "texto": (
        "texto", "relato", "narrativa", "historico", "descricao",
        "fato", "fatos", "depoimento", "resumo", "conteudo", "bo_texto",
    ),
    "anexos": ("anexos", "anexo", "comprovantes", "prints"),
}

_DATA_BR = re.compile(r"^(\d{2})/(\d{2})/(\d{4})(?:[\sT].*)?$")
_DATA_ISO = re.compile(r"^(\d{4}-\d{2}-\d{2})(?:[\sT].*)?$")

_CAMPOS_ENVIO = (
    "id", "criado_em", "enviado_por", "nome_arquivo", "formato", "hash_conteudo",
    "mapa", "total", "aceitos", "recusados", "bos", "erros", "trabalho_id",
)
_RETORNO_ENVIO = "RETURN " + ", ".join(f"e.{c} AS {c}" for c in _CAMPOS_ENVIO)


@dataclass
class LinhaBruta:
    linha: int
    registro: dict | None
    erro: str | None = None


@dataclass
class EntradaLida:
    formato: str
    nome_arquivo: str
    hash_conteudo: str
    colunas: list[str]
    linhas: list[LinhaBruta]
    bruto: str


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _hoje() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def _normalizar_chave(nome: str) -> str:
    sem_acento = "".join(
        c for c in unicodedata.normalize("NFKD", nome.strip().lower())
        if not unicodedata.combining(c)
    )
    return re.sub(r"[^a-z0-9]+", "_", sem_acento).strip("_")


def _decodificar_utf8(conteudo: bytes) -> str:
    try:
        return conteudo.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    except UnicodeDecodeError as erro:
        raise ValueError("arquivo precisa estar em UTF-8") from erro


def _parece_jsonl(texto: str) -> bool:
    linhas = [l.strip() for l in texto.splitlines() if l.strip()]
    if len(linhas) < 2:
        return False
    for linha in linhas[:5]:
        try:
            item = json.loads(linha)
        except json.JSONDecodeError:
            return False
        if not isinstance(item, dict):
            return False
    return True


def _detectar_delimitador(texto: str) -> str:
    amostra = "\n".join(texto.splitlines()[:20])
    try:
        dialeto = csv.Sniffer().sniff(amostra, delimiters=",;\t")
        return dialeto.delimiter
    except csv.Error:
        primeira = texto.splitlines()[0] if texto.splitlines() else ""
        contagens = {d: primeira.count(d) for d in (";", ",", "\t")}
        melhor = max(contagens, key=contagens.get)
        return melhor if contagens[melhor] > 0 else ","


def _parece_csv(texto: str) -> bool:
    linhas = [l for l in texto.splitlines() if l.strip()]
    if len(linhas) < 2:
        return False
    delimitador = _detectar_delimitador(texto)
    leitor = csv.reader(io.StringIO("\n".join(linhas[:5])), delimiter=delimitador)
    lidas = list(leitor)
    if len(lidas) < 2 or len(lidas[0]) < 2:
        return False
    largura = len(lidas[0])
    return all(len(l) == largura for l in lidas[1:])


def detectar_formato(conteudo: bytes, nome_arquivo: str | None = None, formato: str | None = None) -> str:
    if formato:
        normalizado = formato.strip().lower()
        if normalizado == "txt":
            normalizado = "texto"
        if normalizado not in FORMATOS:
            raise ValueError(f"formato não suportado: {formato} (use {', '.join(FORMATOS)})")
        return normalizado

    if nome_arquivo:
        ext = Path(nome_arquivo).suffix.lower()
        if ext in _EXTENSOES:
            return _EXTENSOES[ext]

    if conteudo.startswith(b"PK\x03\x04"):
        return "xlsx"

    texto = _decodificar_utf8(conteudo).strip()
    if not texto:
        raise ValueError("conteúdo vazio")
    if texto[0] in "[{":
        try:
            json.loads(texto)
            return "json"
        except json.JSONDecodeError:
            pass
    if _parece_jsonl(texto):
        return "jsonl"
    if _parece_csv(texto):
        return "csv"
    return "texto"


def _colunas_unicas(registros: list[dict]) -> list[str]:
    vistas: set[str] = set()
    colunas: list[str] = []
    for registro in registros:
        for chave in registro:
            if chave not in vistas:
                vistas.add(chave)
                colunas.append(chave)
    return colunas


def _validar_cabecalho(colunas: list[str]) -> None:
    vistas: set[str] = set()
    repetidas: list[str] = []
    for col in colunas:
        if not col:
            continue
        if col in vistas and col not in repetidas:
            repetidas.append(col)
        vistas.add(col)
    if repetidas:
        raise ValueError(f"colunas repetidas no cabeçalho: {', '.join(repetidas)}")


def _ler_csv(texto: str) -> tuple[list[str], list[LinhaBruta]]:
    if not texto.strip():
        raise ValueError("CSV vazio")
    delimitador = _detectar_delimitador(texto)
    leitor = csv.reader(io.StringIO(texto), delimiter=delimitador)
    cabecalho_raw = next(leitor, None)
    if not cabecalho_raw:
        raise ValueError("CSV sem cabeçalho")
    colunas = [c.strip() for c in cabecalho_raw]
    if not any(colunas):
        raise ValueError("CSV sem nomes de coluna")
    _validar_cabecalho(colunas)

    linhas: list[LinhaBruta] = []
    for numero, valores in enumerate(leitor, start=2):
        if not any(v.strip() for v in valores):
            continue
        if len(valores) > len(colunas) and any(v.strip() for v in valores[len(colunas):]):
            linhas.append(LinhaBruta(
                linha=numero,
                registro=None,
                erro=f"linha com {len(valores)} colunas (cabeçalho tem {len(colunas)})",
            ))
            continue
        registro = {col: (valores[i].strip() if i < len(valores) else "") for i, col in enumerate(colunas) if col}
        linhas.append(LinhaBruta(linha=numero, registro=registro))
    return [c for c in colunas if c], linhas


def _ler_json(texto: str) -> tuple[list[str], list[LinhaBruta]]:
    try:
        dados = json.loads(texto)
    except json.JSONDecodeError as erro:
        raise ValueError(f"JSON inválido: {erro.msg}") from erro

    if isinstance(dados, dict):
        # desembrulha {"bos": [...]} / {"itens": [...]} quando não parece um BO único
        chaves_norm = {_normalizar_chave(k) for k in dados}
        parece_bo_unico = bool(chaves_norm & set(_SINONIMOS["texto"]))
        listas = [v for v in dados.values() if isinstance(v, list) and all(isinstance(x, dict) for x in v)]
        if not parece_bo_unico and len(listas) == 1:
            dados = listas[0]
        else:
            dados = [dados]

    if not isinstance(dados, list):
        raise ValueError("JSON precisa ser um objeto ou uma lista de objetos")

    linhas: list[LinhaBruta] = []
    dicts: list[dict] = []
    for numero, item in enumerate(dados, start=1):
        if not isinstance(item, dict):
            linhas.append(LinhaBruta(linha=numero, registro=None, erro="item precisa ser um objeto JSON"))
            continue
        dicts.append(item)
        linhas.append(LinhaBruta(linha=numero, registro=item))
    return _colunas_unicas(dicts), linhas


def _ler_jsonl(texto: str) -> tuple[list[str], list[LinhaBruta]]:
    linhas: list[LinhaBruta] = []
    dicts: list[dict] = []
    for numero, raw in enumerate(texto.splitlines(), start=1):
        if not raw.strip():
            continue
        try:
            item = json.loads(raw)
        except json.JSONDecodeError as erro:
            linhas.append(LinhaBruta(linha=numero, registro=None, erro=f"JSON inválido: {erro.msg}"))
            continue
        if not isinstance(item, dict):
            linhas.append(LinhaBruta(linha=numero, registro=None, erro="linha precisa ser um objeto JSON"))
            continue
        dicts.append(item)
        linhas.append(LinhaBruta(linha=numero, registro=item))
    return _colunas_unicas(dicts), linhas


def _valor_celula(valor) -> str:
    if valor is None:
        return ""
    if isinstance(valor, datetime):
        return valor.date().isoformat()
    if isinstance(valor, date):
        return valor.isoformat()
    return str(valor).strip()


def _validar_zip_xlsx(conteudo: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(conteudo)) as zf:
            entradas = zf.infolist()
            if len(entradas) > MAX_XLSX_ENTRADAS:
                raise ValueError("planilha XLSX excede o limite de entradas internas")
            total = sum(info.file_size for info in entradas)
            if total > MAX_XLSX_DESCOMPRIMIDO:
                raise ValueError("planilha XLSX excede o limite de tamanho descomprimido")
    except zipfile.BadZipFile as erro:
        raise ValueError("planilha XLSX inválida (BadZipFile)") from erro


def _ler_xlsx(conteudo: bytes) -> tuple[list[str], list[LinhaBruta], str]:
    _validar_zip_xlsx(conteudo)
    try:
        wb = openpyxl.load_workbook(io.BytesIO(conteudo), read_only=True, data_only=True)
    except Exception as erro:
        raise ValueError(f"planilha XLSX inválida ({type(erro).__name__})") from erro

    try:
        aba = wb.active
        iterador = aba.iter_rows(values_only=True)
        colunas: list[str] = []
        numero_cabecalho = 0
        for numero, linha in enumerate(iterador, start=1):
            celulas = [_valor_celula(v) for v in linha]
            if any(celulas):
                colunas = celulas
                numero_cabecalho = numero
                break
        if not colunas:
            raise ValueError("planilha vazia")
        _validar_cabecalho(colunas)

        linhas: list[LinhaBruta] = []
        dicts: list[dict] = []
        for numero, linha in enumerate(iterador, start=numero_cabecalho + 1):
            celulas = [_valor_celula(v) for v in linha]
            if not any(celulas):
                continue
            if len(linhas) >= MAX_REGISTROS:
                raise ValueError(f"máximo de {MAX_REGISTROS} registros por envio")
            registro = {col: (celulas[i] if i < len(celulas) else "") for i, col in enumerate(colunas) if col}
            dicts.append(registro)
            linhas.append(LinhaBruta(linha=numero, registro=registro))
        bruto = json.dumps(dicts, ensure_ascii=False)
        return [c for c in colunas if c], linhas, bruto
    finally:
        wb.close()


def ler_entrada(conteudo: bytes, nome_arquivo: str | None = None, formato: str | None = None) -> EntradaLida:
    if not conteudo:
        raise ValueError("conteúdo vazio")
    if len(conteudo) > MAX_BYTES:
        raise ValueError(f"arquivo maior que o limite de {MAX_BYTES // (1024 * 1024)} MB")

    detectado = detectar_formato(conteudo, nome_arquivo=nome_arquivo, formato=formato)
    hash_conteudo = hashlib.sha256(conteudo).hexdigest()

    if detectado == "xlsx":
        colunas, linhas, bruto = _ler_xlsx(conteudo)
    else:
        texto = _decodificar_utf8(conteudo)
        bruto = texto
        if detectado == "csv":
            colunas, linhas = _ler_csv(texto)
        elif detectado == "json":
            colunas, linhas = _ler_json(texto)
        elif detectado == "jsonl":
            colunas, linhas = _ler_jsonl(texto)
        else:
            limpo = texto.strip()
            if not limpo:
                raise ValueError("texto vazio")
            colunas = ["texto"]
            linhas = [LinhaBruta(linha=1, registro={"texto": limpo})]

    if not linhas:
        raise ValueError("nenhum registro encontrado na entrada")
    if len(linhas) > MAX_REGISTROS:
        raise ValueError(f"máximo de {MAX_REGISTROS} registros por envio (recebido: {len(linhas)})")

    return EntradaLida(
        formato=detectado,
        nome_arquivo=nome_arquivo or "",
        hash_conteudo=hash_conteudo,
        colunas=colunas,
        linhas=linhas,
        bruto=bruto,
    )


def sugerir_mapa(colunas: list[str]) -> tuple[dict[str, str | None], list[str]]:
    """Sugere o mapa `{campo_bo: coluna_origem}` por correspondência determinística de nomes."""
    norm_por_col = [(col, _normalizar_chave(col)) for col in colunas]
    mapa: dict[str, str | None] = {campo: None for campo in CAMPOS_BO}
    usadas: set[str] = set()

    # 1ª passada: correspondência exata com sinônimos
    for campo in CAMPOS_BO:
        sinonimos = _SINONIMOS[campo]
        for sinonimo in sinonimos:
            for col, norm in norm_por_col:
                if col not in usadas and norm == sinonimo:
                    mapa[campo] = col
                    usadas.add(col)
                    break
            if mapa[campo] is not None:
                break

    # 2ª passada: correspondência por token/prefixo para colunas compostas (ex.: "relato_vitima")
    for campo in CAMPOS_BO:
        if mapa[campo] is not None:
            continue
        sinonimos = _SINONIMOS[campo]
        for col, norm in norm_por_col:
            if col in usadas:
                continue
            tokens = set(norm.split("_"))
            if any(s in tokens for s in sinonimos if len(s) >= 3):
                mapa[campo] = col
                usadas.add(col)
                break

    nao_mapeadas = [col for col in colunas if col not in usadas]
    return mapa, nao_mapeadas


def _normalizar_data(valor: str) -> str:
    limpo = valor.strip()
    if m := _DATA_BR.match(limpo):
        dia, mes, ano = m.groups()
        return f"{ano}-{mes}-{dia}"
    if m := _DATA_ISO.match(limpo):
        return m.group(1)
    return limpo


def _parse_anexos(valor) -> list[dict]:
    if valor is None or valor == "":
        return []
    if isinstance(valor, list):
        return valor
    if isinstance(valor, str):
        limpo = valor.strip()
        if not limpo:
            return []
        try:
            carregado = json.loads(limpo)
        except json.JSONDecodeError as erro:
            raise ValueError("anexos precisa ser uma lista JSON válida") from erro
        if not isinstance(carregado, list):
            raise ValueError("anexos precisa ser uma lista JSON")
        return carregado
    raise ValueError("anexos fora do formato esperado")


def _valor_campo(registro: dict, coluna: str | None) -> object:
    if not coluna:
        return None
    return registro.get(coluna)


def _texto_obrigatorio(valor: object, nome: str) -> str:
    if valor is None:
        raise ValueError(f"campo obrigatório '{nome}' ausente")
    texto = str(valor).strip()
    if not texto:
        raise ValueError(f"campo obrigatório '{nome}' vazio")
    return texto


def _resumo_erro_pydantic(erro: ValidationError) -> str:
    partes = []
    for item in erro.errors():
        loc = ".".join(str(p) for p in item.get("loc", ()))
        msg = item.get("msg", "inválido")
        partes.append(f"{loc}: {msg}" if loc else msg)
    return "; ".join(partes)


def validar_registros(
    entrada: EntradaLida,
    mapa: dict[str, str | None],
    delegacia_padrao: str | None = None,
    registrado_em_padrao: str | None = None,
) -> tuple[list[BO], list[dict], dict[str, int]]:
    """Transforma e valida cada linha da entrada contra `rastro/comum/modelos.BO`."""
    aceitos: list[BO] = []
    recusados: list[dict] = []
    linhas_por_id: dict[str, int] = {}

    eh_texto_livre = entrada.formato == "texto"

    for item in entrada.linhas:
        if item.erro or item.registro is None:
            recusados.append({"linha": item.linha, "motivo": item.erro or "registro inválido"})
            continue

        reg = item.registro
        try:
            texto = _texto_obrigatorio(_valor_campo(reg, mapa.get("texto")), "texto")

            id_bruto = _valor_campo(reg, mapa.get("id"))
            if (id_bruto is None or not str(id_bruto).strip()) and eh_texto_livre:
                bo_id = f"BO-TXT-{hashlib.sha256(texto.encode('utf-8')).hexdigest()[:12].upper()}"
            else:
                bo_id = _texto_obrigatorio(id_bruto, "id")

            delegacia_bruta = _valor_campo(reg, mapa.get("delegacia"))
            if delegacia_bruta is None or not str(delegacia_bruta).strip():
                if delegacia_padrao and delegacia_padrao.strip():
                    delegacia = delegacia_padrao.strip()
                elif eh_texto_livre:
                    delegacia = "Não informada"
                else:
                    raise ValueError("campo obrigatório 'delegacia' ausente")
            else:
                delegacia = str(delegacia_bruta).strip()

            data_bruta = _valor_campo(reg, mapa.get("registrado_em"))
            if data_bruta is None or not str(data_bruta).strip():
                if registrado_em_padrao and registrado_em_padrao.strip():
                    registrado_em = _normalizar_data(registrado_em_padrao)
                elif eh_texto_livre:
                    registrado_em = _hoje()
                else:
                    raise ValueError("campo obrigatório 'registrado_em' ausente")
            else:
                registrado_em = _normalizar_data(str(data_bruta))

            anexos = _parse_anexos(_valor_campo(reg, mapa.get("anexos")))
            bo = BO.model_validate({
                "id": bo_id,
                "delegacia": delegacia,
                "registrado_em": registrado_em,
                "texto": texto,
                "anexos": anexos,
            })
        except ValidationError as erro:
            recusados.append({"linha": item.linha, "motivo": _resumo_erro_pydantic(erro)})
            continue
        except ValueError as erro:
            recusados.append({"linha": item.linha, "motivo": str(erro)})
            continue

        if bo.id in linhas_por_id:
            recusados.append({"linha": item.linha, "motivo": f"id de BO repetido no envio ({bo.id})"})
            continue

        linhas_por_id[bo.id] = item.linha
        aceitos.append(bo)

    return aceitos, recusados, linhas_por_id


def resolver_mapa(colunas: list[str], mapa_usuario: dict[str, str | None] | None) -> tuple[dict[str, str | None], list[str]]:
    sugerido, _ = sugerir_mapa(colunas)
    if mapa_usuario is None:
        mapa = sugerido
    else:
        invalidos = set(mapa_usuario) - set(CAMPOS_BO)
        if invalidos:
            raise ValueError(f"campos desconhecidos no mapa: {', '.join(sorted(invalidos))}")
        colunas_set = set(colunas)
        mapa = {campo: None for campo in CAMPOS_BO}
        for campo, col in mapa_usuario.items():
            if col is None or col == "":
                mapa[campo] = None
            else:
                if col not in colunas_set:
                    raise ValueError(f"coluna '{col}' (para '{campo}') não existe na entrada")
                mapa[campo] = col
    usadas = {c for c in mapa.values() if c}
    nao_mapeadas = [c for c in colunas if c not in usadas]
    return mapa, nao_mapeadas


def analisar(
    conteudo: bytes,
    nome_arquivo: str | None = None,
    formato: str | None = None,
    mapa_usuario: dict[str, str | None] | None = None,
    delegacia_padrao: str | None = None,
    registrado_em_padrao: str | None = None,
) -> dict:
    entrada = ler_entrada(conteudo, nome_arquivo=nome_arquivo, formato=formato)
    mapa, nao_mapeadas = resolver_mapa(entrada.colunas, mapa_usuario)
    aceitos, recusados, _ = validar_registros(
        entrada, mapa, delegacia_padrao=delegacia_padrao, registrado_em_padrao=registrado_em_padrao
    )

    if entrada.formato == "texto":
        faltando: list[str] = []
    else:
        faltando = [
            campo for campo in OBRIGATORIOS
            if not mapa.get(campo)
            and not (campo == "delegacia" and delegacia_padrao)
            and not (campo == "registrado_em" and registrado_em_padrao)
        ]

    amostra = [item.registro for item in entrada.linhas[:MAX_AMOSTRA] if item.registro is not None]
    return {
        "formato": entrada.formato,
        "nome_arquivo": entrada.nome_arquivo,
        "total": len(entrada.linhas),
        "colunas": entrada.colunas,
        "mapa_sugerido": mapa,
        "nao_mapeadas": nao_mapeadas,
        "faltando": faltando,
        "amostra": amostra,
        "previa": {
            "aceitos": len(aceitos),
            "recusados": len(recusados),
            "erros": recusados,
        },
    }


def _serializar_envio(registro: dict) -> dict:
    saida = dict(registro)
    saida["mapa"] = json.loads(saida["mapa"]) if saida.get("mapa") else {}
    saida["erros"] = json.loads(saida["erros"]) if saida.get("erros") else []
    return saida


def gravar_envio(
    driver: Driver,
    entrada: EntradaLida,
    mapa: dict[str, str | None],
    aceitos: list[BO],
    recusados: list[dict],
    linhas_por_id: dict[str, int] | None = None,
    enviado_por: str = "api",
    origem: str = "envio",
) -> tuple[dict, list[BO]]:
    """Grava `(:Envio)` e os `(:BO)-[:VEIO_DE]->(:Envio)` aceitos no Neo4j.

    BOs que já existem no grafo com o mesmo conteúdo são reaproveitados (sem duplicar)
    e ligados ao novo `:Envio`. BOs com o mesmo ID mas conteúdo diferente são movidos
    para `recusados` e não sobrescrevem o nó existente.
    """
    esquema.aplicar(driver)
    envio_id = uuid.uuid4().hex
    agora = _agora()
    registros_bo = [
        {
            "id": bo.id,
            "delegacia": bo.delegacia,
            "registrado_em": bo.registrado_em,
            "texto": bo.texto,
            "anexos_tipos": [a.tipo for a in bo.anexos],
            "anexos_textos": [a.texto for a in bo.anexos],
        }
        for bo in aceitos
    ]
    bo_por_id = {bo.id: bo for bo in aceitos}

    def _executar(tx) -> tuple[dict, list[BO]]:
        existentes: dict[str, dict] = {}
        if registros_bo:
            consulta_existentes = tx.run(
                "MATCH (n:BO) WHERE n.id IN $ids "
                "RETURN n.id AS id, n.delegacia AS delegacia, n.registrado_em AS registrado_em, "
                "n.texto AS texto, coalesce(n.anexos_tipos, []) AS anexos_tipos, "
                "coalesce(n.anexos_textos, []) AS anexos_textos",
                ids=[r["id"] for r in registros_bo],
            )
            existentes = {r["id"]: dict(r) for r in consulta_existentes}

        validos: list[dict] = []
        erros_finais = list(recusados)
        for reg in registros_bo:
            atual = existentes.get(reg["id"])
            if atual is not None and atual["texto"] is not None and (
                atual["delegacia"] != reg["delegacia"]
                or atual["registrado_em"] != reg["registrado_em"]
                or atual["texto"] != reg["texto"]
                or atual["anexos_tipos"] != reg["anexos_tipos"]
                or atual["anexos_textos"] != reg["anexos_textos"]
            ):
                erros_finais.append({
                    "linha": (linhas_por_id or {}).get(reg["id"]),
                    "bo_id": reg["id"],
                    "motivo": f"{reg['id']} já está no grafo com outro conteúdo",
                })
            else:
                validos.append(reg)

        ids_validos = [r["id"] for r in validos]
        criado = tx.run(
            "CREATE (e:Envio {id: $id, criado_em: $criado_em, enviado_por: $enviado_por, "
            "nome_arquivo: $nome_arquivo, formato: $formato, hash_conteudo: $hash_conteudo, "
            "mapa: $mapa, total: $total, aceitos: $aceitos, recusados: $recusados, "
            "bos: $bos, erros: $erros, bruto: $bruto, trabalho_id: null}) "
            + _RETORNO_ENVIO,
            id=envio_id,
            criado_em=agora,
            enviado_por=enviado_por,
            nome_arquivo=entrada.nome_arquivo,
            formato=entrada.formato,
            hash_conteudo=entrada.hash_conteudo,
            mapa=json.dumps(mapa, ensure_ascii=False),
            total=len(entrada.linhas),
            aceitos=len(ids_validos),
            recusados=len(erros_finais),
            bos=ids_validos,
            erros=json.dumps(erros_finais, ensure_ascii=False),
            bruto=entrada.bruto,
        ).single()

        if validos:
            tx.run(
                "MATCH (e:Envio {id: $envio_id}) "
                "UNWIND $bos AS b "
                "MERGE (n:BO {id: b.id}) "
                "SET n.delegacia = coalesce(n.delegacia, b.delegacia), "
                "n.registrado_em = coalesce(n.registrado_em, b.registrado_em), "
                "n.texto = coalesce(n.texto, b.texto), "
                "n.anexos_tipos = coalesce(n.anexos_tipos, b.anexos_tipos), "
                "n.anexos_textos = coalesce(n.anexos_textos, b.anexos_textos), "
                "n.origem = coalesce(n.origem, $origem) "
                "MERGE (n)-[:VEIO_DE]->(e)",
                envio_id=envio_id,
                bos=validos,
                origem=origem,
            )

        return _serializar_envio(dict(criado)), [bo_por_id[i] for i in ids_validos]

    with driver.session() as sessao:
        return sessao.execute_write(_executar)


def vincular_trabalho(driver: Driver, envio_id: str, trabalho_id: str) -> None:
    driver.execute_query(
        "MATCH (e:Envio {id: $envio_id}) SET e.trabalho_id = $trabalho_id",
        envio_id=envio_id,
        trabalho_id=trabalho_id,
    )


def listar_envios(driver: Driver, limite: int = 50) -> list[dict]:
    registros = driver.execute_query(
        "MATCH (e:Envio) " + _RETORNO_ENVIO + " ORDER BY criado_em DESC LIMIT $limite",
        limite=limite,
    ).records
    return [_serializar_envio(dict(r)) for r in registros]


def ler_envio(driver: Driver, envio_id: str) -> dict | None:
    registros = driver.execute_query(
        "MATCH (e:Envio {id: $id}) " + _RETORNO_ENVIO,
        id=envio_id,
    ).records
    return _serializar_envio(dict(registros[0])) if registros else None
