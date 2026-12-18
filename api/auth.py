"""Etapa 9: autenticação (login), arquivo de configuração local/conta mestre e controle de acesso por caso.

Configuração (`config/auth.json`, sobrescrito opcionalmente por `config/auth.local.json` e variáveis de ambiente):
- `auth_ativa` / `RASTRO_AUTH_ATIVA`: liga ou desliga a exigência de token Bearer (padrão: true).
- `permitir_cadastro` / `RASTRO_PERMITIR_CADASTRO`: permite ou bloqueia a criação aberta de contas.
- `conta_mestre`: conta administradora opcional para testes locais, com senha lida de variável de ambiente
  (`RASTRO_MESTRE_SENHA`) ou do arquivo local ignorado pelo Git (`config/auth.local.json`).

No grafo:
- `(:Usuario {id, email, nome, papel, senha_hash, ativo, criado_em})`
- `(:Usuario)-[:ACESSA {papel, concedido_por, em}]->(:Caso)`
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import HTTPException, Request, status
from neo4j import Driver

RAIZ = Path(__file__).resolve().parents[1]
CAMINHO_CONFIG_PADRAO = RAIZ / "config" / "auth.json"
CAMINHO_CONFIG_LOCAL = RAIZ / "config" / "auth.local.json"

PAPEIS_USUARIO = ("investigador", "admin")
PAPEIS_CASO = ("responsavel", "membro")
ID_CONTA_MESTRE = "USR-MESTRE"

_SEGREDO_PROCESSO = secrets.token_bytes(32)


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _parse_bool(valor: str | None) -> bool | None:
    if valor is None:
        return None
    v = valor.strip().lower()
    if v in ("1", "true", "sim", "yes", "on"):
        return True
    if v in ("0", "false", "nao", "não", "no", "off"):
        return False
    return None


def _ler_json(caminho: Path) -> dict:
    if not caminho.exists():
        return {}
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    return dados if isinstance(dados, dict) else {}


def carregar_config(caminho: Path | None = None) -> dict:
    """Lê `config/auth.json`, aplica `config/auth.local.json` (se existir) e variáveis de ambiente."""
    env_cfg = os.environ.get("RASTRO_AUTH_CONFIG", "").strip()
    if caminho is not None:
        base = _ler_json(caminho)
        local: dict = {}
    elif env_cfg:
        base = _ler_json(Path(env_cfg))
        local = {}
    else:
        base = _ler_json(CAMINHO_CONFIG_PADRAO)
        local = _ler_json(CAMINHO_CONFIG_LOCAL)

    mestre_base = base.get("conta_mestre") if isinstance(base.get("conta_mestre"), dict) else {}
    mestre_local = local.get("conta_mestre") if isinstance(local.get("conta_mestre"), dict) else {}
    mestre = {
        "ativa": True,
        "email": "admin@rastro.local",
        "nome": "Conta Mestre Local",
        "papel": "admin",
        "senha_env": "RASTRO_MESTRE_SENHA",
        **mestre_base,
        **mestre_local,
    }

    cfg = {
        "auth_ativa": True,
        "permitir_cadastro": True,
        "ttl_token_horas": 12,
        **{k: v for k, v in base.items() if k != "conta_mestre"},
        **{k: v for k, v in local.items() if k != "conta_mestre"},
        "conta_mestre": mestre,
    }

    if (b := _parse_bool(os.environ.get("RASTRO_AUTH_ATIVA"))) is not None:
        cfg["auth_ativa"] = b
    if (b := _parse_bool(os.environ.get("RASTRO_PERMITIR_CADASTRO"))) is not None:
        cfg["permitir_cadastro"] = b
    if (b := _parse_bool(os.environ.get("RASTRO_MESTRE_ATIVA"))) is not None:
        cfg["conta_mestre"]["ativa"] = b
    if email_env := os.environ.get("RASTRO_MESTRE_EMAIL", "").strip().lower():
        cfg["conta_mestre"]["email"] = email_env

    cfg["conta_mestre"]["email"] = str(cfg["conta_mestre"].get("email") or "").strip().lower()
    return cfg


def _senha_conta_mestre(cfg: dict) -> str | None:
    mestre = cfg.get("conta_mestre") or {}
    if not mestre.get("ativa"):
        return None
    nome_env = str(mestre.get("senha_env") or "RASTRO_MESTRE_SENHA").strip()
    if nome_env:
        val = os.environ.get(nome_env, "")
        if val:
            return val
    # Permite senha definida apenas em arquivo local ignorado pelo Git (nunca em config/auth.json).
    senha_local = mestre.get("senha")
    if isinstance(senha_local, str) and senha_local:
        return senha_local
    return None


def config_publica(cfg: dict | None = None) -> dict:
    c = cfg or carregar_config()
    mestre = c.get("conta_mestre") or {}
    return {
        "auth_ativa": bool(c.get("auth_ativa", True)),
        "permitir_cadastro": bool(c.get("permitir_cadastro", True)),
        "conta_mestre_ativa": bool(mestre.get("ativa") and _senha_conta_mestre(c)),
    }


# ---------------- senha e token ----------------

def hash_senha(senha: str) -> str:
    salt = secrets.token_bytes(16)
    chave = hashlib.scrypt(senha.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${chave.hex()}"


def verificar_senha(senha: str, armazenado: str) -> bool:
    if not isinstance(armazenado, str) or not armazenado.startswith("scrypt$"):
        return False
    partes = armazenado.split("$")
    if len(partes) != 3:
        return False
    try:
        salt = bytes.fromhex(partes[1])
        esperado = bytes.fromhex(partes[2])
    except ValueError:
        return False
    calculado = hashlib.scrypt(senha.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return hmac.compare_digest(calculado, esperado)


def _segredo_assinatura() -> bytes:
    env = os.environ.get("RASTRO_AUTH_SEGREDO", "").strip()
    if env:
        return env.encode("utf-8")
    return _SEGREDO_PROCESSO


def _b64u_enc(dados: bytes) -> str:
    return base64.urlsafe_b64encode(dados).rstrip(b"=").decode("ascii")


def _b64u_dec(texto: str) -> bytes:
    pad = "=" * (-len(texto) % 4)
    return base64.urlsafe_b64decode(texto + pad)


def criar_token(usuario: dict, *, ttl_horas: int = 12) -> tuple[str, int]:
    agora = int(time.time())
    exp = agora + max(1, int(ttl_horas)) * 3600
    payload = {
        "sub": usuario["id"],
        "email": usuario["email"],
        "nome": usuario["nome"],
        "papel": usuario["papel"],
        "iat": agora,
        "exp": exp,
    }
    corpo = _b64u_enc(json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
    assinatura = _b64u_enc(hmac.new(_segredo_assinatura(), corpo.encode("ascii"), hashlib.sha256).digest())
    return f"{corpo}.{assinatura}", exp


def decodificar_token(token: str) -> dict:
    if not token or "." not in token:
        raise ValueError("token inválido")
    partes = token.split(".")
    if len(partes) != 2:
        raise ValueError("token inválido")
    corpo, ass_recebida = partes
    esperada = _b64u_enc(hmac.new(_segredo_assinatura(), corpo.encode("ascii"), hashlib.sha256).digest())
    if not hmac.compare_digest(ass_recebida, esperada):
        raise ValueError("assinatura de token inválida")
    try:
        payload = json.loads(_b64u_dec(corpo).decode("utf-8"))
    except Exception as erro:  # noqa: BLE001
        raise ValueError("payload de token inválido") from erro
    if not isinstance(payload, dict) or not payload.get("sub") or not payload.get("email"):
        raise ValueError("token incompleto")
    if int(payload.get("exp") or 0) <= int(time.time()):
        raise ValueError("token expirado")
    return payload


# ---------------- usuários e login ----------------

def _normalizar_email(email: str) -> str:
    limpo = (email or "").strip().lower()
    if "@" not in limpo or "." not in limpo.split("@", 1)[-1]:
        raise ValueError("e-mail inválido")
    return limpo


def criar_usuario(
    driver: Driver,
    *,
    email: str,
    nome: str,
    senha: str,
    papel: str = "investigador",
    ator_admin: bool = False,
    config: dict | None = None,
) -> dict:
    cfg = config or carregar_config()
    if not cfg.get("permitir_cadastro", True) and not ator_admin:
        raise PermissionError("cadastro de novas contas está desativado na configuração")
    if papel not in PAPEIS_USUARIO:
        raise ValueError(f"papel inválido '{papel}'; use {', '.join(PAPEIS_USUARIO)}")
    if papel == "admin" and not ator_admin:
        raise PermissionError("apenas administradores podem criar contas com papel 'admin'")

    email_norm = _normalizar_email(email)
    nome_limpo = (nome or "").strip()
    if not nome_limpo:
        raise ValueError("nome não pode ser vazio")
    if not senha or len(senha) < 8:
        raise ValueError("senha deve ter pelo menos 8 caracteres")

    mestre = cfg.get("conta_mestre") or {}
    if mestre.get("ativa") and email_norm == mestre.get("email"):
        raise FileExistsError("este e-mail está reservado para a conta mestre")

    uid = f"USR-{uuid.uuid4().hex[:12]}"
    agora = _agora()
    shash = hash_senha(senha)

    with driver.session() as sessao:
        ja = sessao.run("MATCH (u:Usuario {email: $email}) RETURN u.id AS id", email=email_norm).single()
        if ja is not None:
            raise FileExistsError(f"já existe usuário com o e-mail '{email_norm}'")
        sessao.run(
            "CREATE (u:Usuario {id: $id, email: $email, nome: $nome, papel: $papel, "
            "senha_hash: $shash, ativo: true, criado_em: $agora})",
            id=uid,
            email=email_norm,
            nome=nome_limpo,
            papel=papel,
            shash=shash,
            agora=agora,
        )

    return {"id": uid, "email": email_norm, "nome": nome_limpo, "papel": papel, "ativo": True, "criado_em": agora}


def autenticar(driver: Driver, *, email: str, senha: str, config: dict | None = None) -> dict:
    cfg = config or carregar_config()
    email_norm = _normalizar_email(email)

    mestre = cfg.get("conta_mestre") or {}
    senha_mestre = _senha_conta_mestre(cfg)
    if mestre.get("ativa") and email_norm == mestre.get("email"):
        if not senha_mestre or not hmac.compare_digest(senha or "", senha_mestre):
            raise PermissionError("credenciais inválidas")
        usuario = {
            "id": ID_CONTA_MESTRE,
            "email": email_norm,
            "nome": str(mestre.get("nome") or "Conta Mestre"),
            "papel": "admin",
        }
        token, exp = criar_token(usuario, ttl_horas=int(cfg.get("ttl_token_horas") or 12))
        return {"access_token": token, "token_type": "bearer", "expira_em": exp, "usuario": usuario}

    with driver.session() as sessao:
        reg = sessao.run(
            "MATCH (u:Usuario {email: $email}) "
            "RETURN u.id AS id, u.email AS email, u.nome AS nome, u.papel AS papel, "
            "u.senha_hash AS senha_hash, coalesce(u.ativo, true) AS ativo",
            email=email_norm,
        ).single()

    if reg is None or not reg["ativo"] or not verificar_senha(senha or "", reg["senha_hash"] or ""):
        raise PermissionError("credenciais inválidas")

    usuario = {"id": reg["id"], "email": reg["email"], "nome": reg["nome"], "papel": reg["papel"]}
    token, exp = criar_token(usuario, ttl_horas=int(cfg.get("ttl_token_horas") or 12))
    return {"access_token": token, "token_type": "bearer", "expira_em": exp, "usuario": usuario}


def _extrair_bearer(request: Request) -> str | None:
    cab = request.headers.get("authorization") or ""
    if not cab.lower().startswith("bearer "):
        return None
    token = cab[7:].strip()
    return token or None


def resolver_usuario_opcional(request: Request, driver: Driver | None = None, config: dict | None = None) -> dict | None:
    """Se houver Bearer token válido, devolve o usuário; senão devolve None (sem lançar erro)."""
    token = _extrair_bearer(request)
    if not token:
        return None
    cfg = config or carregar_config()
    try:
        payload = decodificar_token(token)
    except ValueError:
        return None

    if payload["sub"] == ID_CONTA_MESTRE:
        mestre = cfg.get("conta_mestre") or {}
        if not mestre.get("ativa") or not _senha_conta_mestre(cfg):
            return None
        return {
            "id": ID_CONTA_MESTRE,
            "email": mestre.get("email"),
            "nome": str(mestre.get("nome") or "Conta Mestre"),
            "papel": "admin",
        }

    if driver is None:
        return {
            "id": payload["sub"],
            "email": payload["email"],
            "nome": payload.get("nome") or payload["email"],
            "papel": payload.get("papel") or "investigador",
        }

    with driver.session() as sessao:
        reg = sessao.run(
            "MATCH (u:Usuario {id: $id}) "
            "RETURN u.id AS id, u.email AS email, u.nome AS nome, u.papel AS papel, "
            "coalesce(u.ativo, true) AS ativo",
            id=payload["sub"],
        ).single()
    if reg is None or not reg["ativo"]:
        return None
    return {"id": reg["id"], "email": reg["email"], "nome": reg["nome"], "papel": reg["papel"]}


def exigir_usuario(request: Request, driver: Driver | None = None) -> dict | None:
    """Se `auth_ativa=true`, exige token Bearer válido (401); se `auth_ativa=false`, devolve None."""
    cfg = carregar_config()
    if not cfg.get("auth_ativa", True):
        return resolver_usuario_opcional(request, driver, cfg)

    token = _extrair_bearer(request)
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "autenticação obrigatória (Bearer token)")

    usuario = resolver_usuario_opcional(request, driver, cfg)
    if usuario is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "token inválido, expirado ou usuário inativo")
    return usuario


# ---------------- controle de acesso por caso ----------------

def vincular_acesso_caso(
    driver: Driver,
    caso_id: str,
    email: str,
    *,
    papel: str = "membro",
    concedido_por: str = "sistema",
) -> dict:
    if papel not in PAPEIS_CASO:
        raise ValueError(f"papel no caso inválido '{papel}'; use {', '.join(PAPEIS_CASO)}")
    email_norm = _normalizar_email(email)
    agora = _agora()
    with driver.session() as sessao:
        reg = sessao.run(
            "MATCH (c:Caso {id: $cid}) "
            "OPTIONAL MATCH (u:Usuario {email: $email}) "
            "RETURN c.id AS cid, u.id AS uid, u.nome AS nome",
            cid=caso_id,
            email=email_norm,
        ).single()
        if reg is None:
            raise LookupError(f"caso '{caso_id}' não encontrado")
        if reg["uid"] is None:
            raise LookupError(f"usuário '{email_norm}' não encontrado")
        sessao.run(
            "MATCH (u:Usuario {id: $uid}), (c:Caso {id: $cid}) "
            "MERGE (u)-[a:ACESSA]->(c) "
            "SET a.papel = $papel, a.concedido_por = $por, a.em = $agora",
            uid=reg["uid"],
            cid=caso_id,
            papel=papel,
            por=concedido_por,
            agora=agora,
        )
    return {
        "caso_id": caso_id,
        "usuario_id": reg["uid"],
        "email": email_norm,
        "nome": reg["nome"],
        "papel": papel,
        "concedido_por": concedido_por,
        "em": agora,
    }


def revogar_acesso_caso(driver: Driver, caso_id: str, email: str) -> bool:
    email_norm = _normalizar_email(email)
    with driver.session() as sessao:
        reg = sessao.run(
            "MATCH (u:Usuario {email: $email})-[a:ACESSA]->(c:Caso {id: $cid}) "
            "DELETE a RETURN count(a) AS removidos",
            email=email_norm,
            cid=caso_id,
        ).single()
    return bool(reg and reg["removidos"] > 0)


def listar_acessos_caso(driver: Driver, caso_id: str) -> list[dict] | None:
    with driver.session() as sessao:
        existe = sessao.run("MATCH (c:Caso {id: $cid}) RETURN c.id AS id", cid=caso_id).single()
        if existe is None:
            return None
        return [
            dict(r) for r in sessao.run(
                "MATCH (u:Usuario)-[a:ACESSA]->(c:Caso {id: $cid}) "
                "RETURN u.id AS usuario_id, u.email AS email, u.nome AS nome, "
                "a.papel AS papel, a.concedido_por AS concedido_por, a.em AS em "
                "ORDER BY u.email",
                cid=caso_id,
            )
        ]


def papel_no_caso(driver: Driver, caso_id: str, usuario: dict) -> str | None:
    if usuario.get("papel") == "admin":
        return "admin"
    with driver.session() as sessao:
        reg = sessao.run(
            "MATCH (u:Usuario {id: $uid})-[a:ACESSA]->(c:Caso {id: $cid}) "
            "WHERE coalesce(u.ativo, true) "
            "RETURN coalesce(a.papel, 'membro') AS papel",
            uid=usuario["id"],
            cid=caso_id,
        ).single()
    return reg["papel"] if reg is not None else None


def usuario_tem_acesso_ao_caso(driver: Driver, caso_id: str, usuario: dict) -> bool:
    return papel_no_caso(driver, caso_id, usuario) is not None


def exigir_acesso_caso(
    driver: Driver,
    caso_id: str,
    usuario: dict | None,
    *,
    escrita: bool = False,
    gestao: bool = False,
) -> None:
    """Valida acesso ao caso (`403` sem vínculo, para `leitor` em escrita ou não-responsável em gestão)."""
    if usuario is None:
        return
    papel = papel_no_caso(driver, caso_id, usuario)
    if papel is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "sem permissão para acessar este caso")
    if gestao and papel not in {"admin", "responsavel"}:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "apenas responsável ou admin pode gerenciar acessos do caso")
    if escrita and papel == "leitor":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "papel 'leitor' tem acesso somente leitura neste caso")


def listar_casos_do_usuario(
    driver: Driver,
    usuario: dict,
    *,
    estado: str | None = None,
    responsavel: str | None = None,
) -> list[dict]:
    """Lista apenas os casos aos quais o usuário tem vínculo `[:ACESSA]`."""
    from api import casos as _casos
    if estado is not None and estado not in _casos.ESTADOS:
        raise ValueError(f"estado inválido '{estado}'")
    with driver.session() as sessao:
        return [
            dict(r) for r in sessao.run(
                "MATCH (u:Usuario {id: $uid})-[:ACESSA]->(c:Caso) "
                "WHERE ($estado IS NULL OR c.estado = $estado) "
                "  AND ($responsavel IS NULL OR c.responsavel = $responsavel) "
                "OPTIONAL MATCH (c)-[:INVESTIGA]->(r:Rede) "
                "RETURN c.id AS id, c.titulo AS titulo, c.estado AS estado, "
                "c.responsavel AS responsavel, c.criado_em AS criado_em, "
                "c.atualizado_em AS atualizado_em, r.id AS rede_id "
                "ORDER BY c.atualizado_em DESC, c.id DESC",
                uid=usuario["id"],
                estado=estado,
                responsavel=responsavel,
            )
        ]
