"""Rotas de triagem, casos investigativos (etapa 6) e agente dentro do caso (etapa 8)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request, status
from pydantic import BaseModel, Field

from api import agente_caso, auth, casos
from api.comum import autor_efetivo, driver_da_requisicao, exigir_caso

rotas_casos = APIRouter()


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


class PerguntaAgente(BaseModel):
    pergunta: str = Field(min_length=1, max_length=2000)
    autor: str = Field(default="investigador", min_length=1, max_length=120)


class RascunhoEntrada(BaseModel):
    tipo: str = Field(min_length=1, max_length=40)


@rotas_casos.get("/triagem")
def listar_triagem(request: Request) -> list[dict]:
    """Redes sem caso aberto, ordenadas por nº de vítimas (BOs), valor citado e data do último BO."""
    return casos.listar_triagem(driver_da_requisicao(request))


@rotas_casos.post("/casos", status_code=status.HTTP_201_CREATED)
def criar_caso(request: Request, corpo: NovoCaso) -> dict:
    """Abre um caso a partir de uma rede, um BO ou uma chave Pix."""
    driver = driver_da_requisicao(request)
    usuario = auth.exigir_usuario(request, driver)
    autor_real = autor_efetivo(usuario, corpo.autor)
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
    except FileExistsError as erro:
        if usuario is not None and usuario.get("papel") != "admin":
            raise HTTPException(status.HTTP_409_CONFLICT, "já existe caso aberto para esta rede") from erro
        raise


@rotas_casos.get("/casos")
def listar_casos(
    request: Request,
    estado: str | None = None,
    responsavel: str | None = None,
    limite: int = Query(50, ge=1, le=200),
) -> list[dict]:
    driver = driver_da_requisicao(request)
    usuario = auth.exigir_usuario(request, driver)
    if usuario is not None and usuario.get("papel") != "admin":
        return auth.listar_casos_do_usuario(
            driver, usuario, estado=estado, responsavel=responsavel, limite=limite
        )
    return casos.listar_casos(driver, estado=estado, responsavel=responsavel, limite=limite)


@rotas_casos.get("/casos/{caso_id}")
def abrir_caso(request: Request, caso_id: str) -> dict:
    driver, _ = exigir_caso(request, caso_id)
    caso = casos.abrir_caso(driver, caso_id)
    if caso is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"caso '{caso_id}' não encontrado")
    return caso


@rotas_casos.patch("/casos/{caso_id}")
def atualizar_caso(request: Request, caso_id: str, corpo: AtualizarCaso) -> dict:
    driver, usuario = exigir_caso(request, caso_id, escrita=True)
    return casos.atualizar_caso(
        driver, caso_id, titulo=corpo.titulo, responsavel=corpo.responsavel, autor=autor_efetivo(usuario, corpo.autor)
    )


@rotas_casos.post("/casos/{caso_id}/estado")
def mudar_estado_caso(request: Request, caso_id: str, corpo: MudancaEstado) -> dict:
    driver, usuario = exigir_caso(request, caso_id, escrita=True)
    return casos.mudar_estado(
        driver, caso_id, novo_estado=corpo.estado, motivo=corpo.motivo, autor=autor_efetivo(usuario, corpo.autor)
    )


@rotas_casos.post("/casos/{caso_id}/notas", status_code=status.HTTP_201_CREATED)
def adicionar_nota_caso(request: Request, caso_id: str, corpo: NovaNota) -> dict:
    driver, usuario = exigir_caso(request, caso_id, escrita=True)
    return casos.adicionar_nota(driver, caso_id, texto=corpo.texto, autor=autor_efetivo(usuario, corpo.autor))


@rotas_casos.post("/casos/{caso_id}/agente/perguntar", status_code=status.HTTP_201_CREATED)
def perguntar_agente_caso(request: Request, caso_id: str, corpo: PerguntaAgente) -> dict:
    """Responde perguntas dentro do caso com conferência obrigatória de fontes e isolamento sigiloso."""
    driver, usuario = exigir_caso(request, caso_id)
    return agente_caso.perguntar_no_caso(driver, caso_id, corpo.pergunta, autor=autor_efetivo(usuario, corpo.autor))


@rotas_casos.get("/casos/{caso_id}/agente/conversas")
def listar_conversas_agente(
    request: Request,
    caso_id: str,
    limite: int = Query(50, ge=1, le=200),
) -> list[dict]:
    driver, _ = exigir_caso(request, caso_id)
    conversas = agente_caso.listar_conversas_caso(driver, caso_id, limite=limite)
    if conversas is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"caso '{caso_id}' não encontrado")
    return conversas


@rotas_casos.get("/casos/{caso_id}/agente/proximo-passo")
def proximo_passo_agente(request: Request, caso_id: str) -> dict:
    """Lê o estado e os registros do caso para sugerir o próximo passo sem alterar o caso."""
    driver, _ = exigir_caso(request, caso_id)
    sugestao = agente_caso.sugerir_proximo_passo(driver, caso_id)
    if sugestao is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"caso '{caso_id}' não encontrado")
    return sugestao


@rotas_casos.post("/casos/{caso_id}/agente/rascunhos")
def gerar_rascunho_agente(request: Request, caso_id: str, corpo: RascunhoEntrada) -> dict:
    """Gera rascunho verificado (`rif`, `juiz` ou `relatorio_final`) só com contas e trechos do caso."""
    driver, _ = exigir_caso(request, caso_id)
    return agente_caso.gerar_rascunho(driver, caso_id, corpo.tipo)


@rotas_casos.get("/agente/triagem")
def sugerir_triagem_agente(request: Request) -> dict:
    """Sugere a ordem da fila de triagem com explicação e fontes (a decisão final é do investigador)."""
    driver = driver_da_requisicao(request)
    auth.exigir_usuario(request, driver)
    return agente_caso.sugerir_triagem(driver)
