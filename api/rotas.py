"""As rotas de leitura (BOs, redes, busca) e de lotes e trabalhos.

Só saem dados da polícia: nenhuma rota devolve BO `:Sigiloso` nem aresta ou nó do
RIF (`fonte = "rif"`), porque o acesso por caso ainda não existe (etapa 9). As
consultas são as de `rastro/policia/consultas.py` ou textos fixos daqui; não há
Cypher livre.
"""

from __future__ import annotations

import json
import re

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, Response, UploadFile, status
from pydantic import BaseModel, Field, field_validator

from api import agente_caso, auditoria, auth, carga, casos, entrada, fila, investigacao
from rastro.comum import normalizar
from rastro.comum.modelos import BO
from rastro.policia import consultas

rotas = APIRouter()

ORIGEM_LOTE = "api"
MAX_POR_PAGINA = 200
MAX_POR_LOTE = 1000


def _driver(request: Request):
    return request.app.state.driver()


def _autor(usuario: dict | None, fallback: str) -> str:
    return usuario["email"] if usuario is not None else fallback


def _exigir_caso(request: Request, caso_id: str, *, escrita: bool = False, gestao: bool = False):
    driver = _driver(request)
    usuario = auth.exigir_usuario(request, driver)
    auth.exigir_acesso_caso(driver, caso_id, usuario, escrita=escrita, gestao=gestao)
    return driver, usuario


def _rodar(request: Request, consulta: str, **parametros) -> list[dict]:
    return consultas.rodar(_driver(request), consulta, **parametros)


# ---------------- BOs ----------------

_LISTA_DE_BOS = (
    "MATCH (b:BO) WHERE b.texto IS NOT NULL AND NOT b:Sigiloso AND ($rede IS NULL OR b.rede = $rede) "
    "WITH b ORDER BY b.id "
    "WITH collect(b) AS todos "
    "RETURN size(todos) AS total, [b IN todos[$pular..$pular + $limite] | {id: b.id, delegacia: b.delegacia, "
    "registrado_em: b.registrado_em, rede: b.rede, lido: b.leitura IS NOT NULL}] AS itens"
)

_UM_BO = (
    "MATCH (b:BO {id: $id}) WHERE b.texto IS NOT NULL AND NOT b:Sigiloso "
    "RETURN b.id AS id, b.delegacia AS delegacia, b.registrado_em AS registrado_em, b.texto AS texto, "
    "coalesce(b.anexos_tipos, []) AS tipos, coalesce(b.anexos_textos, []) AS textos, b.rede AS rede, "
    "b.leitura AS leitura"
)


@rotas.get("/bos")
def listar_bos(request: Request, rede: str | None = None, pagina: int = Query(1, ge=1),
               por_pagina: int = Query(50, ge=1, le=MAX_POR_PAGINA)) -> dict:
    linha = _rodar(request, _LISTA_DE_BOS, rede=rede, pular=(pagina - 1) * por_pagina, limite=por_pagina)[0]
    return {"total": linha["total"], "pagina": pagina, "por_pagina": por_pagina, "itens": linha["itens"]}


@rotas.get("/bos/{bo_id}")
def abrir_bo(request: Request, bo_id: str) -> dict:
    linhas = _rodar(request, _UM_BO, id=bo_id)
    if not linhas:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{bo_id} não está no grafo")
    bo = linhas[0]
    return {
        "id": bo["id"], "delegacia": bo["delegacia"], "registrado_em": bo["registrado_em"], "texto": bo["texto"],
        "anexos": [{"tipo": tipo, "texto": texto} for tipo, texto in zip(bo["tipos"], bo["textos"])],
        "rede": bo["rede"],
        "leitura": json.loads(bo["leitura"]) if bo["leitura"] else None,
        "citacoes": _rodar(request, consultas.CITACOES_POR_BO, bos=[bo_id]),
        "ligacoes": _rodar(request, consultas.LIGACOES, bos=[bo_id]),
        "travas": _rodar(request, consultas.TRAVAS, bos=[bo_id]),
    }


# ---------------- redes ----------------

_LISTA_DE_REDES = (
    "MATCH (r:Rede) OPTIONAL MATCH (b:BO)-[:EM]->(r) WHERE NOT b:Sigiloso "
    "WITH r, count(b) AS bos, min(b.registrado_em) AS primeiro, max(b.registrado_em) AS ultimo "
    "RETURN r.id AS id, r.versao AS versao, bos, primeiro, ultimo "
    "ORDER BY bos DESC, toInteger(split(id, '-')[1])"
)

_UMA_REDE = (
    "MATCH (r:Rede {id: $rede}) OPTIONAL MATCH (b:BO)-[:EM]->(r) WHERE NOT b:Sigiloso "
    "WITH r, b ORDER BY b.id "
    "RETURN r.id AS id, r.versao AS versao, [x IN collect(b) | {id: x.id, delegacia: x.delegacia, "
    "registrado_em: x.registrado_em}] AS bos"
)


@rotas.get("/redes")
def listar_redes(request: Request) -> list[dict]:
    return _rodar(request, _LISTA_DE_REDES)


def _identificadores(citacoes: list[dict]) -> list[dict]:
    por_id: dict[str, dict] = {}
    for c in citacoes:
        item = por_id.setdefault(c["id"], {"id": c["id"], "campo": c["campo"], "valor": c["valor"],
                                           "generico": c["generico"], "bos": []})
        if c["bo"] not in item["bos"]:
            item["bos"].append(c["bo"])
    return sorted(por_id.values(), key=lambda item: (-len(item["bos"]), item["id"]))


@rotas.get("/redes/{rede_id}")
def abrir_rede(request: Request, rede_id: str) -> dict:
    linhas = _rodar(request, _UMA_REDE, rede=rede_id)
    if not linhas:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"a rede {rede_id} não está no grafo")
    rede = linhas[0]
    ids = [bo["id"] for bo in rede["bos"]]
    return {**rede,
            "identificadores": _identificadores(_rodar(request, consultas.CITACOES_POR_BO, bos=ids)),
            "ligacoes": _rodar(request, consultas.LIGACOES, bos=ids),
            "travas": _rodar(request, consultas.TRAVAS, bos=ids)}


# ---------------- busca ----------------

def _ids_procurados(texto: str) -> list[tuple[str, str]]:
    """(tipo, identificador) que o texto pode ser, padronizado como na leitura."""
    candidatos = []
    if conta := normalizar.conta(texto):
        candidatos.append(("conta", normalizar.identificador("conta", conta)))
    if e2e := normalizar.e2e(texto):
        candidatos.append(("e2e", f"e2e:{e2e}"))
    if telefone := normalizar.telefone(texto):
        candidatos.append(("telefone", f"telefone:{telefone}"))
    digitos = re.sub(r"\D", "", texto)
    if len(digitos) == 11 and normalizar.cpf(texto):
        # o CPF inteiro como chave Pix fica no formato de CPF (só dígitos seria telefone)
        formatado = f"{digitos[:3]}.{digitos[3:6]}.{digitos[6:9]}-{digitos[9:]}"
        if chave := normalizar.chave_pix(formatado):
            candidatos.append(("chave", normalizar.identificador("chave_pix", chave)))
    if chave := normalizar.chave_pix(texto):
        candidatos.append(("chave", normalizar.identificador("chave_pix", chave)))
    vistos, saida = set(), []
    for tipo, identificador in candidatos:
        if identificador not in vistos:
            vistos.add(identificador)
            saida.append((tipo, identificador))
    return saida


_PARECE_BO = re.compile(r"BO-[\w-]+", re.IGNORECASE)  # sem "@" nem ".": e-mail que começa com "bo-" é chave


def _cpf_do_meio(texto: str) -> str | None:
    digitos = re.sub(r"\D", "", texto)
    if len(digitos) == 6 or (len(digitos) == 11 and normalizar.cpf(texto)):
        return normalizar.cpf_mascarado(texto)
    return None


_LEITURAS_VISIVEIS = (
    "MATCH (b:BO) WHERE b.leitura IS NOT NULL AND NOT b:Sigiloso "
    "RETURN b.id AS bo, b.rede AS rede, b.leitura AS leitura ORDER BY bo"
)


def _bos_com_cpf(request: Request, meio: str) -> list[dict]:
    achados = []
    for linha in _rodar(request, _LEITURAS_VISIVEIS):
        for dado in json.loads(linha["leitura"]).get("dados", []):
            if dado.get("campo") == "cpf_mascarado" and dado.get("aceito") and dado.get("padronizado") == meio:
                achados.append({"bo": linha["bo"], "rede": linha["rede"], "trecho": dado.get("trecho", "")})
                break
    return achados


def _por_identificador(request: Request, procurados: list[tuple[str, str]]) -> dict:
    citacoes = _rodar(request, consultas.CITACOES_POR_ID, ids=[i for _, i in procurados]) if procurados else []
    redes = {l["bo"]: l["rede"] for l in
             _rodar(request, consultas.REDE_DOS_BOS, bos=sorted({c["bo"] for c in citacoes}))}
    return {
        "procurados": [{"tipo": tipo, "id": identificador} for tipo, identificador in procurados],
        "bos": [{"bo": c["bo"], "rede": redes.get(c["bo"]), "id": c["id"], "trecho": c["trecho"],
                 "comprovado": c["comprovado"]} for c in citacoes],
    }


@rotas.get("/busca")
def buscar(request: Request, q: str = Query(..., min_length=1, max_length=200)) -> dict:
    """Procura por BO, chave Pix, CPF, conta, telefone ou E2E. Os nomes são padronizados como na leitura."""
    texto = q.strip()
    # o id do BO vem de quem enviou o lote: vale como está ou em maiúsculas
    linhas = _rodar(request, consultas.REDE_DOS_BOS, bos=sorted({texto, texto.upper()}))
    achados = [{"bo": l["bo"], "rede": l["rede"]} for l in linhas]
    # id de BO (achado, ou "BO-..." que não está no grafo) não vira CPF do meio
    if achados or _PARECE_BO.fullmatch(texto):
        resultado = {"q": q, "tipo": "bo", "bos": achados}
        # os dígitos de um "BO-..." não são telefone, conta nem chave; um e-mail com "@" ainda pode ser chave
        if achados and ("@" in texto or not texto.upper().startswith("BO-")) and (procurados := _ids_procurados(texto)):
            resultado["identificador"] = _por_identificador(request, procurados)
        return resultado

    resultado = {"q": q, "tipo": "identificador", **_por_identificador(request, _ids_procurados(texto))}
    if meio := _cpf_do_meio(texto):
        resultado["cpf"] = {
            "cpf_do_meio": f"{meio[:3]}.{meio[3:]}",
            "aviso": "CPF do meio são 6 dígitos: não prova que é a mesma pessoa nem liga casos",
            "bos": _bos_com_cpf(request, meio),
        }
    return resultado


# ---------------- lotes e trabalhos ----------------

class Lote(BaseModel):
    bos: list[BO] = Field(min_length=1, max_length=MAX_POR_LOTE)

    @field_validator("bos")
    @classmethod
    def _sem_repetido(cls, bos: list[BO]) -> list[BO]:
        ids = [bo.id for bo in bos]
        if len(ids) != len(set(ids)):
            raise ValueError("id de BO repetido no lote")
        return bos


@rotas.post("/lotes", status_code=status.HTTP_202_ACCEPTED)
def enviar_lote(request: Request, lote: Lote) -> dict:
    """Grava os BOs no grafo e põe a leitura deles na fila. Acompanhe em `/trabalhos/{id}`."""
    driver = _driver(request)
    try:
        carga.carregar(driver, lote.bos, origem=ORIGEM_LOTE)
    except ValueError as erro:
        raise HTTPException(status.HTTP_409_CONFLICT, str(erro)) from erro
    trabalho = fila.criar(driver, [bo.id for bo in lote.bos])
    request.app.state.avisar_fila()
    return trabalho


@rotas.get("/trabalhos")
def listar_trabalhos(request: Request, limite: int = Query(50, ge=1, le=200)) -> list[dict]:
    return fila.listar(_driver(request), limite)


@rotas.get("/trabalhos/{trabalho_id}")
def abrir_trabalho(request: Request, trabalho_id: str) -> dict:
    trabalho = fila.ler(_driver(request), trabalho_id)
    if trabalho is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "trabalho não encontrado")
    return trabalho


# ---------------- envios (entrada em formato genérico) ----------------

def _ler_mapa(mapa: str | None) -> dict[str, str | None] | None:
    if mapa is None or not mapa.strip():
        return None
    try:
        dados = json.loads(mapa)
    except json.JSONDecodeError as erro:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"mapa JSON inválido: {erro.msg}") from erro
    if not isinstance(dados, dict):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "mapa precisa ser um objeto JSON")
    for k, v in dados.items():
        if not isinstance(k, str) or (v is not None and not isinstance(v, str)):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "mapa deve mapear campo (texto) para coluna (texto ou null)")
    return dados


async def _conteudo_envio(arquivo: UploadFile | None, texto: str | None) -> tuple[bytes, str | None]:
    if arquivo is not None:
        conteudo = await arquivo.read(entrada.MAX_BYTES + 1)
        return conteudo, arquivo.filename
    if texto is not None:
        return texto.encode("utf-8"), None
    raise HTTPException(status.HTTP_400_BAD_REQUEST, "envie um arquivo ou texto")


@rotas.post("/envios/analisar")
async def analisar_envio(
    arquivo: UploadFile | None = File(default=None),
    texto: str | None = Form(default=None),
    formato: str | None = Form(default=None),
    mapa: str | None = Form(default=None),
    delegacia: str | None = Form(default=None),
    registrado_em: str | None = Form(default=None),
) -> dict:
    """Detecta o formato, sugere o mapa de colunas para BO e devolve prévia da validação."""
    conteudo, nome_arquivo = await _conteudo_envio(arquivo, texto)
    mapa_usuario = _ler_mapa(mapa)
    try:
        return entrada.analisar(
            conteudo,
            nome_arquivo=nome_arquivo,
            formato=formato,
            mapa_usuario=mapa_usuario,
            delegacia_padrao=delegacia,
            registrado_em_padrao=registrado_em,
        )
    except ValueError as erro:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(erro)) from erro


@rotas.post("/envios", status_code=status.HTTP_202_ACCEPTED)
async def criar_envio(
    request: Request,
    response: Response,
    arquivo: UploadFile | None = File(default=None),
    texto: str | None = Form(default=None),
    formato: str | None = Form(default=None),
    mapa: str | None = Form(default=None),
    delegacia: str | None = Form(default=None),
    registrado_em: str | None = Form(default=None),
    enviado_por: str = Form(default="api"),
) -> dict:
    """Valida a entrada, grava (:Envio) + (:BO)-[:VEIO_DE]->(:Envio) e enfileira os BOs aceitos."""
    conteudo, nome_arquivo = await _conteudo_envio(arquivo, texto)
    mapa_usuario = _ler_mapa(mapa)
    try:
        lida = entrada.ler_entrada(conteudo, nome_arquivo=nome_arquivo, formato=formato)
        mapa_final, _ = entrada.resolver_mapa(lida.colunas, mapa_usuario)
    except ValueError as erro:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(erro)) from erro

    aceitos, recusados, linhas_por_id = entrada.validar_registros(
        lida, mapa_final, delegacia_padrao=delegacia, registrado_em_padrao=registrado_em
    )
    driver = _driver(request)
    envio, trabalho = entrada.gravar_envio(
        driver,
        lida,
        mapa_final,
        aceitos,
        recusados,
        linhas_por_id=linhas_por_id,
        enviado_por=enviado_por,
    )
    if trabalho is not None:
        request.app.state.avisar_fila()
    else:
        response.status_code = status.HTTP_200_OK
    return {"envio": envio, "trabalho": trabalho}


@rotas.get("/envios")
def listar_envios(request: Request, limite: int = Query(50, ge=1, le=200)) -> list[dict]:
    return entrada.listar_envios(_driver(request), limite)


@rotas.get("/envios/{envio_id}")
def abrir_envio(request: Request, envio_id: str) -> dict:
    envio = entrada.ler_envio(_driver(request), envio_id)
    if envio is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "envio não encontrado")
    return envio


# ---------------- triagem e casos (etapa 6) ----------------

class NovoCaso(BaseModel):
    rede_id: str | None = None
    bo_id: str | None = None
    chave_pix: str | None = None
    titulo: str | None = Field(default=None, max_length=200)
    responsavel: str | None = Field(default=None, max_length=120)
    autor: str = Field(default="investigador", min_length=1, max_length=120)


class AtualizarCaso(BaseModel):
    titulo: str | None = Field(default=None, max_length=200)
    responsavel: str | None = Field(default=None, max_length=120)
    autor: str = Field(default="investigador", min_length=1, max_length=120)


class MudancaEstado(BaseModel):
    estado: str = Field(min_length=1, max_length=40)
    motivo: str = Field(default="", max_length=500)
    autor: str = Field(default="investigador", min_length=1, max_length=120)


class NovaNota(BaseModel):
    texto: str = Field(min_length=1, max_length=4000)
    autor: str = Field(default="investigador", min_length=1, max_length=120)


@rotas.get("/triagem")
def listar_triagem(request: Request) -> list[dict]:
    """Redes sem caso aberto, ordenadas por nº de vítimas (BOs), valor citado e data do último BO."""
    return casos.listar_triagem(_driver(request))


@rotas.post("/casos", status_code=status.HTTP_201_CREATED)
def criar_caso(request: Request, corpo: NovoCaso) -> dict:
    """Abre um caso a partir de uma rede, um BO ou uma chave Pix."""
    driver = _driver(request)
    usuario = auth.exigir_usuario(request, driver)
    autor_real = _autor(usuario, corpo.autor)
    responsavel_real = corpo.responsavel or (usuario["email"] if usuario is not None else None)
    criador_uid = usuario["id"] if (usuario is not None and usuario["id"] != auth.ID_CONTA_MESTRE) else None
    try:
        return casos.criar_caso(
            driver,
            rede_id=corpo.rede_id,
            bo_id=corpo.bo_id,
            chave_pix=corpo.chave_pix,
            titulo=corpo.titulo,
            responsavel=responsavel_real,
            autor=autor_real,
            criador_usuario_id=criador_uid,
        )
    except ValueError as erro:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(erro)) from erro
    except LookupError as erro:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(erro)) from erro
    except FileExistsError as erro:
        if usuario is not None and usuario.get("papel") != "admin":
            raise HTTPException(status.HTTP_409_CONFLICT, "já existe caso aberto para esta rede") from erro
        raise HTTPException(status.HTTP_409_CONFLICT, str(erro)) from erro


@rotas.get("/casos")
def listar_casos(
    request: Request,
    estado: str | None = None,
    responsavel: str | None = None,
    limite: int = Query(50, ge=1, le=200),
) -> list[dict]:
    driver = _driver(request)
    usuario = auth.exigir_usuario(request, driver)
    try:
        if usuario is not None and usuario.get("papel") != "admin":
            return auth.listar_casos_do_usuario(
                driver, usuario, estado=estado, responsavel=responsavel, limite=limite
            )
        return casos.listar_casos(driver, estado=estado, responsavel=responsavel, limite=limite)
    except ValueError as erro:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(erro)) from erro


@rotas.get("/casos/{caso_id}")
def abrir_caso(request: Request, caso_id: str) -> dict:
    driver, _ = _exigir_caso(request, caso_id)
    caso = casos.abrir_caso(driver, caso_id)
    if caso is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"caso '{caso_id}' não encontrado")
    return caso


@rotas.patch("/casos/{caso_id}")
def atualizar_caso(request: Request, caso_id: str, corpo: AtualizarCaso) -> dict:
    driver, usuario = _exigir_caso(request, caso_id, escrita=True)
    try:
        return casos.atualizar_caso(
            driver, caso_id, titulo=corpo.titulo, responsavel=corpo.responsavel, autor=_autor(usuario, corpo.autor)
        )
    except ValueError as erro:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(erro)) from erro
    except LookupError as erro:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(erro)) from erro


@rotas.post("/casos/{caso_id}/estado")
def mudar_estado_caso(request: Request, caso_id: str, corpo: MudancaEstado) -> dict:
    driver, usuario = _exigir_caso(request, caso_id, escrita=True)
    try:
        return casos.mudar_estado(
            driver, caso_id, novo_estado=corpo.estado, motivo=corpo.motivo, autor=_autor(usuario, corpo.autor)
        )
    except ValueError as erro:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(erro)) from erro
    except LookupError as erro:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(erro)) from erro


@rotas.post("/casos/{caso_id}/notas", status_code=status.HTTP_201_CREATED)
def adicionar_nota_caso(request: Request, caso_id: str, corpo: NovaNota) -> dict:
    driver, usuario = _exigir_caso(request, caso_id, escrita=True)
    try:
        return casos.adicionar_nota(driver, caso_id, texto=corpo.texto, autor=_autor(usuario, corpo.autor))
    except ValueError as erro:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(erro)) from erro
    except LookupError as erro:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(erro)) from erro


# ---------------- RIF, pedido judicial, extrato e auditoria (etapa 7) ----------------

class PedidoRIFEntrada(BaseModel):
    delegacia: str = Field(min_length=1, max_length=160)
    procedimento_tipo: str = Field(min_length=1, max_length=40)
    procedimento_numero: str = Field(min_length=1, max_length=80)
    motivo: str | None = Field(default=None, max_length=2000)
    alvos: list[str] | None = None
    autor: str = Field(default="investigador", min_length=1, max_length=120)


class PedidoJudicialEntrada(BaseModel):
    inquerito: str = Field(min_length=1, max_length=120)
    contas: list[str] = Field(min_length=1, max_length=50)
    motivo: str = Field(min_length=1, max_length=2000)
    periodo_inicio: str | None = Field(default=None, max_length=25)
    periodo_fim: str | None = Field(default=None, max_length=25)
    autor: str = Field(default="investigador", min_length=1, max_length=120)
    contas_deferidas: list[str] | None = None
    periodo_deferido_inicio: str | None = Field(default=None, max_length=25)
    periodo_deferido_fim: str | None = Field(default=None, max_length=25)
    deferido: bool = True
    justificativa_juiz: str = Field(default="", max_length=1000)


class ExtratoEntrada(BaseModel):
    extratos: list[dict] | None = None
    solicitar_banco_simulado: bool = False
    nome_arquivo: str | None = Field(default=None, max_length=200)
    autor: str = Field(default="investigador", min_length=1, max_length=120)


@rotas.post("/casos/{caso_id}/rif", status_code=status.HTTP_201_CREATED)
def pedir_rif_caso(request: Request, caso_id: str, corpo: PedidoRIFEntrada) -> dict:
    """Envia pedido de RIF ao COAF simulado e grava o retorno sigiloso no caso."""
    driver, usuario = _exigir_caso(request, caso_id, escrita=True)
    try:
        return investigacao.pedir_rif_do_caso(
            driver,
            caso_id,
            delegacia=corpo.delegacia,
            procedimento_tipo=corpo.procedimento_tipo,
            procedimento_numero=corpo.procedimento_numero,
            motivo=corpo.motivo,
            alvos=corpo.alvos,
            autor=_autor(usuario, corpo.autor),
        )
    except ValueError as erro:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(erro)) from erro
    except LookupError as erro:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(erro)) from erro


@rotas.get("/casos/{caso_id}/rifs")
def listar_rifs_caso(request: Request, caso_id: str) -> dict:
    driver, _ = _exigir_caso(request, caso_id)
    dados = investigacao.listar_rifs_do_caso(driver, caso_id)
    if dados is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"caso '{caso_id}' não encontrado")
    return dados


@rotas.post("/casos/{caso_id}/pedidos-judiciais", status_code=status.HTTP_201_CREATED)
def criar_pedido_judicial_caso(request: Request, caso_id: str, corpo: PedidoJudicialEntrada) -> dict:
    """Envia pedido de quebra de sigilo ao juiz simulado e grava a decisão assinada."""
    driver, usuario = _exigir_caso(request, caso_id, escrita=True)
    try:
        return investigacao.pedir_quebra_sigilo(
            driver,
            caso_id,
            inquerito=corpo.inquerito,
            contas=corpo.contas,
            motivo=corpo.motivo,
            periodo_inicio=corpo.periodo_inicio,
            periodo_fim=corpo.periodo_fim,
            autor=_autor(usuario, corpo.autor),
            contas_deferidas=corpo.contas_deferidas,
            periodo_deferido_inicio=corpo.periodo_deferido_inicio,
            periodo_deferido_fim=corpo.periodo_deferido_fim,
            deferido=corpo.deferido,
            justificativa_juiz=corpo.justificativa_juiz,
        )
    except ValueError as erro:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(erro)) from erro
    except LookupError as erro:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(erro)) from erro


@rotas.get("/casos/{caso_id}/pedidos-judiciais")
def listar_pedidos_judiciais_caso(request: Request, caso_id: str) -> list[dict]:
    driver, _ = _exigir_caso(request, caso_id)
    dados = investigacao.listar_pedidos_judiciais(driver, caso_id)
    if dados is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"caso '{caso_id}' não encontrado")
    return dados


@rotas.post("/casos/{caso_id}/pedidos-judiciais/{pedido_id}/extrato", status_code=status.HTTP_201_CREATED)
def ingerir_extrato_caso(request: Request, caso_id: str, pedido_id: str, corpo: ExtratoEntrada) -> dict:
    """Confere a decisão judicial assinada e grava lançamentos autorizados como `[:PAGOU]`."""
    driver, usuario = _exigir_caso(request, caso_id, escrita=True)
    try:
        return investigacao.ingerir_extrato(
            driver,
            caso_id,
            pedido_id,
            extratos=corpo.extratos,
            solicitar_banco_simulado=corpo.solicitar_banco_simulado,
            nome_arquivo=corpo.nome_arquivo,
            autor=_autor(usuario, corpo.autor),
        )
    except ValueError as erro:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(erro)) from erro
    except PermissionError as erro:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(erro)) from erro
    except LookupError as erro:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(erro)) from erro


@rotas.get("/casos/{caso_id}/fluxo")
def consultar_fluxo_caso(request: Request, caso_id: str) -> dict:
    """Consulta o caminho do dinheiro (`[:PAGOU {sigiloso: true}]`) do caso."""
    driver, _ = _exigir_caso(request, caso_id)
    fluxo = investigacao.consultar_fluxo(driver, caso_id)
    if fluxo is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"caso '{caso_id}' não encontrado")
    return fluxo


@rotas.get("/auditoria")
def listar_auditoria(request: Request, limite: int = Query(100, ge=1, le=500)) -> dict:
    """Lista os nós `:Registro` mais recentes e o resultado da verificação da cadeia de hashes (apenas admin)."""
    driver = _driver(request)
    usuario = auth.exigir_usuario(request, driver)
    if usuario is not None and usuario.get("papel") != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "apenas administradores podem consultar a auditoria global")
    return {
        "registros": auditoria.listar(driver, limite=limite),
        "integridade": auditoria.verificar(driver),
    }


@rotas.get("/auditoria/verificar")
def verificar_auditoria(request: Request) -> dict:
    """Recalcula a cadeia inteira de hashes dos nós `:Registro` no Neo4j (apenas admin)."""
    driver = _driver(request)
    usuario = auth.exigir_usuario(request, driver)
    if usuario is not None and usuario.get("papel") != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "apenas administradores podem verificar a auditoria global")
    return auditoria.verificar(driver)


# ---------------- agente dentro do caso (etapa 8) ----------------

class PerguntaAgente(BaseModel):
    pergunta: str = Field(min_length=1, max_length=2000)
    autor: str = Field(default="investigador", min_length=1, max_length=120)


class RascunhoEntrada(BaseModel):
    tipo: str = Field(min_length=1, max_length=40)


@rotas.post("/casos/{caso_id}/agente/perguntar", status_code=status.HTTP_201_CREATED)
def perguntar_agente_caso(request: Request, caso_id: str, corpo: PerguntaAgente) -> dict:
    """Responde perguntas dentro do caso com conferência obrigatória de fontes e isolamento sigiloso."""
    driver, usuario = _exigir_caso(request, caso_id)
    try:
        return agente_caso.perguntar_no_caso(driver, caso_id, corpo.pergunta, autor=_autor(usuario, corpo.autor))
    except ValueError as erro:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(erro)) from erro
    except LookupError as erro:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(erro)) from erro


@rotas.get("/casos/{caso_id}/agente/conversas")
def listar_conversas_agente(
    request: Request,
    caso_id: str,
    limite: int = Query(50, ge=1, le=200),
) -> list[dict]:
    driver, _ = _exigir_caso(request, caso_id)
    conversas = agente_caso.listar_conversas_caso(driver, caso_id, limite=limite)
    if conversas is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"caso '{caso_id}' não encontrado")
    return conversas


@rotas.get("/casos/{caso_id}/agente/proximo-passo")
def proximo_passo_agente(request: Request, caso_id: str) -> dict:
    """Lê o estado e os registros do caso para sugerir o próximo passo sem alterar o caso."""
    driver, _ = _exigir_caso(request, caso_id)
    sugestao = agente_caso.sugerir_proximo_passo(driver, caso_id)
    if sugestao is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"caso '{caso_id}' não encontrado")
    return sugestao


@rotas.post("/casos/{caso_id}/agente/rascunhos")
def gerar_rascunho_agente(request: Request, caso_id: str, corpo: RascunhoEntrada) -> dict:
    """Gera rascunho verificado (`rif`, `juiz` ou `relatorio_final`) só com contas e trechos do caso."""
    driver, _ = _exigir_caso(request, caso_id)
    try:
        return agente_caso.gerar_rascunho(driver, caso_id, corpo.tipo)
    except ValueError as erro:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(erro)) from erro
    except LookupError as erro:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(erro)) from erro


@rotas.get("/agente/triagem")
def sugerir_triagem_agente(request: Request) -> dict:
    """Sugere a ordem da fila de triagem com explicação e fontes (a decisão final é do investigador)."""
    driver = _driver(request)
    auth.exigir_usuario(request, driver)
    return agente_caso.sugerir_triagem(driver)


# ---------------- login e acesso por caso (etapa 9) ----------------

class NovoUsuario(BaseModel):
    email: str = Field(min_length=5, max_length=160)
    nome: str = Field(min_length=1, max_length=160)
    senha: str = Field(min_length=8, max_length=200)
    papel: str = Field(default="investigador", min_length=1, max_length=30)


class LoginEntrada(BaseModel):
    email: str = Field(min_length=5, max_length=160)
    senha: str = Field(min_length=1, max_length=200)


class ConcederAcessoEntrada(BaseModel):
    email: str = Field(min_length=5, max_length=160)
    papel: str = Field(default="membro", min_length=1, max_length=30)


@rotas.get("/auth/config")
def ver_config_auth() -> dict:
    """Mostra o estado não sensível da configuração de autenticação (`config/auth.json`)."""
    return auth.config_publica()


@rotas.post("/auth/usuarios", status_code=status.HTTP_201_CREATED)
def cadastrar_usuario(request: Request, corpo: NovoUsuario) -> dict:
    driver = _driver(request)
    solicitante = auth.resolver_usuario_opcional(request, driver)
    ator_admin = bool(solicitante and solicitante.get("papel") == "admin")
    try:
        criado = auth.criar_usuario(
            driver,
            email=corpo.email,
            nome=corpo.nome,
            senha=corpo.senha,
            papel=corpo.papel,
            ator_admin=ator_admin,
        )
    except PermissionError as erro:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(erro)) from erro
    except FileExistsError as erro:
        raise HTTPException(status.HTTP_409_CONFLICT, str(erro)) from erro
    except ValueError as erro:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(erro)) from erro
    auditoria.registrar(
        driver,
        solicitante["email"] if solicitante else criado["email"],
        "usuario_criado",
        f"{criado['email']} ({criado['papel']})",
    )
    return criado


@rotas.post("/auth/login")
def fazer_login(request: Request, corpo: LoginEntrada) -> dict:
    driver = _driver(request)
    try:
        return auth.autenticar(driver, email=corpo.email, senha=corpo.senha)
    except ValueError as erro:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(erro)) from erro
    except PermissionError as erro:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(erro)) from erro


@rotas.get("/auth/eu")
def ver_usuario_autenticado(request: Request) -> dict:
    driver = _driver(request)
    usuario = auth.exigir_usuario(request, driver)
    if usuario is None:
        return {"autenticado": False, "auth_ativa": False}
    return {"autenticado": True, "auth_ativa": True, "usuario": usuario}


@rotas.get("/casos/{caso_id}/acessos")
def listar_acessos_caso(request: Request, caso_id: str) -> list[dict]:
    driver, _ = _exigir_caso(request, caso_id)
    acessos = auth.listar_acessos_caso(driver, caso_id)
    if acessos is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"caso '{caso_id}' não encontrado")
    return acessos


@rotas.post("/casos/{caso_id}/acessos", status_code=status.HTTP_201_CREATED)
def conceder_acesso_caso(request: Request, caso_id: str, corpo: ConcederAcessoEntrada) -> dict:
    driver, usuario = _exigir_caso(request, caso_id, gestao=True)
    ator = _autor(usuario, "sistema")
    try:
        res = auth.vincular_acesso_caso(driver, caso_id, corpo.email, papel=corpo.papel, concedido_por=ator)
    except ValueError as erro:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(erro)) from erro
    except LookupError as erro:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(erro)) from erro
    auditoria.registrar(driver, ator, "acesso_caso_concedido", f"{caso_id}: {res['email']} ({res['papel']})")
    return res


@rotas.delete("/casos/{caso_id}/acessos/{email}")
def revogar_acesso_caso(request: Request, caso_id: str, email: str) -> dict:
    driver, usuario = _exigir_caso(request, caso_id, gestao=True)
    try:
        removido = auth.revogar_acesso_caso(driver, caso_id, email)
    except ValueError as erro:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(erro)) from erro
    if not removido:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"acesso de '{email}' ao caso '{caso_id}' não encontrado")
    ator = _autor(usuario, "sistema")
    auditoria.registrar(driver, ator, "acesso_caso_revogado", f"{caso_id}: {email.strip().lower()}")
    return {"caso_id": caso_id, "email": email.strip().lower(), "removido": True}
