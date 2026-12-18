"""Rotas de autenticação (login, cadastro, config) e gestão de acessos por caso (etapa 9)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field

from api import auditoria, auth
from api.comum import autor_efetivo, driver_da_requisicao, exigir_caso

rotas_auth = APIRouter()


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


@rotas_auth.get("/auth/config")
def ver_config_auth() -> dict:
    """Mostra o estado não sensível da configuração de autenticação (`config/auth.json`)."""
    return auth.config_publica()


@rotas_auth.post("/auth/usuarios", status_code=status.HTTP_201_CREATED)
def cadastrar_usuario(request: Request, corpo: NovoUsuario) -> dict:
    driver = driver_da_requisicao(request)
    solicitante = auth.resolver_usuario_opcional(request, driver)
    ator_admin = bool(solicitante and solicitante.get("papel") == "admin")
    criado = auth.criar_usuario(
        driver,
        email=corpo.email,
        nome=corpo.nome,
        senha=corpo.senha,
        papel=corpo.papel,
        ator_admin=ator_admin,
    )
    auditoria.registrar(
        driver,
        solicitante["email"] if solicitante else criado["email"],
        "usuario_criado",
        f"{criado['email']} ({criado['papel']})",
    )
    return criado


@rotas_auth.post("/auth/login")
def fazer_login(request: Request, corpo: LoginEntrada) -> dict:
    driver = driver_da_requisicao(request)
    try:
        return auth.autenticar(driver, email=corpo.email, senha=corpo.senha)
    except PermissionError as erro:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(erro)) from erro


@rotas_auth.get("/auth/eu")
def ver_usuario_autenticado(request: Request) -> dict:
    driver = driver_da_requisicao(request)
    usuario = auth.exigir_usuario(request, driver)
    if usuario is None:
        return {"autenticado": False, "auth_ativa": False}
    return {"autenticado": True, "auth_ativa": True, "usuario": usuario}


@rotas_auth.get("/casos/{caso_id}/acessos")
def listar_acessos_caso(request: Request, caso_id: str) -> list[dict]:
    driver, _ = exigir_caso(request, caso_id)
    acessos = auth.listar_acessos_caso(driver, caso_id)
    if acessos is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"caso '{caso_id}' não encontrado")
    return acessos


@rotas_auth.post("/casos/{caso_id}/acessos", status_code=status.HTTP_201_CREATED)
def conceder_acesso_caso(request: Request, caso_id: str, corpo: ConcederAcessoEntrada) -> dict:
    driver, usuario = exigir_caso(request, caso_id, gestao=True)
    ator = autor_efetivo(usuario, "sistema")
    res = auth.vincular_acesso_caso(driver, caso_id, corpo.email, papel=corpo.papel, concedido_por=ator)
    auditoria.registrar(driver, ator, "acesso_caso_concedido", f"{caso_id}: {res['email']} ({res['papel']})")
    return res


@rotas_auth.delete("/casos/{caso_id}/acessos/{email}")
def revogar_acesso_caso(request: Request, caso_id: str, email: str) -> dict:
    driver, usuario = exigir_caso(request, caso_id, gestao=True)
    removido = auth.revogar_acesso_caso(driver, caso_id, email)
    if not removido:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"acesso de '{email}' ao caso '{caso_id}' não encontrado")
    ator = autor_efetivo(usuario, "sistema")
    auditoria.registrar(driver, ator, "acesso_caso_revogado", f"{caso_id}: {email.strip().lower()}")
    return {"caso_id": caso_id, "email": email.strip().lower(), "removido": True}
