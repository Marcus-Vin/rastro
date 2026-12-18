"""Rotas de RIF, pedidos judiciais, extratos/fluxo e auditoria (etapa 7)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request, status
from pydantic import BaseModel, Field

from api import auditoria, auth, investigacao
from api.comum import autor_efetivo, driver_da_requisicao, exigir_caso

rotas_investigacao = APIRouter()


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


def _exigir_admin_auditoria(request: Request):
    driver = driver_da_requisicao(request)
    usuario = auth.exigir_usuario(request, driver)
    if usuario is not None and usuario.get("papel") != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "apenas administradores podem acessar a auditoria global")
    return driver


@rotas_investigacao.post("/casos/{caso_id}/rif", status_code=status.HTTP_201_CREATED)
def pedir_rif_caso(request: Request, caso_id: str, corpo: PedidoRIFEntrada) -> dict:
    """Envia pedido de RIF ao COAF simulado e grava o retorno sigiloso no caso."""
    driver, usuario = exigir_caso(request, caso_id, escrita=True)
    return investigacao.pedir_rif_do_caso(
        driver,
        caso_id,
        delegacia=corpo.delegacia,
        procedimento_tipo=corpo.procedimento_tipo,
        procedimento_numero=corpo.procedimento_numero,
        motivo=corpo.motivo,
        alvos=corpo.alvos,
        autor=autor_efetivo(usuario, corpo.autor),
    )


@rotas_investigacao.get("/casos/{caso_id}/rifs")
def listar_rifs_caso(request: Request, caso_id: str) -> dict:
    driver, _ = exigir_caso(request, caso_id)
    dados = investigacao.listar_rifs_do_caso(driver, caso_id)
    if dados is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"caso '{caso_id}' não encontrado")
    return dados


@rotas_investigacao.post("/casos/{caso_id}/pedidos-judiciais", status_code=status.HTTP_201_CREATED)
def criar_pedido_judicial_caso(request: Request, caso_id: str, corpo: PedidoJudicialEntrada) -> dict:
    """Envia pedido de quebra de sigilo ao juiz simulado e grava a decisão assinada."""
    driver, usuario = exigir_caso(request, caso_id, escrita=True)
    return investigacao.pedir_quebra_sigilo(
        driver,
        caso_id,
        inquerito=corpo.inquerito,
        contas=corpo.contas,
        motivo=corpo.motivo,
        periodo_inicio=corpo.periodo_inicio,
        periodo_fim=corpo.periodo_fim,
        autor=autor_efetivo(usuario, corpo.autor),
        contas_deferidas=corpo.contas_deferidas,
        periodo_deferido_inicio=corpo.periodo_deferido_inicio,
        periodo_deferido_fim=corpo.periodo_deferido_fim,
        deferido=corpo.deferido,
        justificativa_juiz=corpo.justificativa_juiz,
    )


@rotas_investigacao.get("/casos/{caso_id}/pedidos-judiciais")
def listar_pedidos_judiciais_caso(request: Request, caso_id: str) -> list[dict]:
    driver, _ = exigir_caso(request, caso_id)
    dados = investigacao.listar_pedidos_judiciais(driver, caso_id)
    if dados is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"caso '{caso_id}' não encontrado")
    return dados


@rotas_investigacao.post("/casos/{caso_id}/pedidos-judiciais/{pedido_id}/extrato", status_code=status.HTTP_201_CREATED)
def ingerir_extrato_caso(request: Request, caso_id: str, pedido_id: str, corpo: ExtratoEntrada) -> dict:
    """Confere a decisão judicial assinada e grava lançamentos autorizados como `[:PAGOU]`."""
    driver, usuario = exigir_caso(request, caso_id, escrita=True)
    return investigacao.ingerir_extrato(
        driver,
        caso_id,
        pedido_id,
        extratos=corpo.extratos,
        solicitar_banco_simulado=corpo.solicitar_banco_simulado,
        nome_arquivo=corpo.nome_arquivo,
        autor=autor_efetivo(usuario, corpo.autor),
    )


@rotas_investigacao.get("/casos/{caso_id}/fluxo")
def consultar_fluxo_caso(request: Request, caso_id: str) -> dict:
    """Consulta o caminho do dinheiro (`[:PAGOU {sigiloso: true}]`) do caso."""
    driver, _ = exigir_caso(request, caso_id)
    fluxo = investigacao.consultar_fluxo(driver, caso_id)
    if fluxo is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"caso '{caso_id}' não encontrado")
    return fluxo


@rotas_investigacao.get("/auditoria")
def listar_auditoria(request: Request, limite: int = Query(100, ge=1, le=500)) -> dict:
    """Lista os nós `:Registro` mais recentes e o resultado da verificação da cadeia de hashes (apenas admin)."""
    driver = _exigir_admin_auditoria(request)
    return {
        "registros": auditoria.listar(driver, limite=limite),
        "integridade": auditoria.verificar(driver),
    }


@rotas_investigacao.get("/auditoria/verificar")
def verificar_auditoria(request: Request) -> dict:
    """Recalcula a cadeia inteira de hashes dos nós `:Registro` no Neo4j (apenas admin)."""
    return auditoria.verificar(_exigir_admin_auditoria(request))
