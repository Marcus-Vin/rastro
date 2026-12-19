"""Testes da Etapa 9: login, configuração de auth (cadastro/conta mestre) e acesso por caso."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api import auth
from api.app import app
from rastro.policia import grafo


# ---------------- testes unitários (sem Neo4j) ----------------

def test_hash_e_verificacao_de_senha():
    h = auth.hash_senha("senha-segura-123")
    assert h.startswith("scrypt$")
    assert "senha-segura-123" not in h
    assert auth.verificar_senha("senha-segura-123", h) is True
    assert auth.verificar_senha("senha-errada", h) is False
    assert auth.verificar_senha("senha-segura-123", "formato-invalido") is False


def test_token_valido_adulterado_e_expirado(monkeypatch):
    monkeypatch.setenv("RASTRO_AUTH_SEGREDO", "segredo-de-teste-etapa9")
    usuario = {"id": "USR-1", "email": "ana@policia.gov.br", "nome": "Ana", "papel": "investigador"}
    token, expira = auth.criar_token(usuario, ttl_horas=2)
    assert expira > int(time.time())

    payload = auth.decodificar_token(token)
    assert payload["sub"] == "USR-1"
    assert payload["email"] == "ana@policia.gov.br"
    assert payload["papel"] == "investigador"

    # Adulteração na assinatura ou payload deve falhar
    parte1, parte2 = token.split(".")
    with pytest.raises(ValueError):
        auth.decodificar_token(f"{parte1}.{'0' * len(parte2)}")
    with pytest.raises(ValueError):
        auth.decodificar_token("token-sem-ponto")

    # Token expirado deve falhar
    monkeypatch.setattr(auth.time, "time", lambda: expira + 10)
    with pytest.raises(ValueError):
        auth.decodificar_token(token)


def test_config_padrao_e_overrides_de_arquivo_e_ambiente(tmp_path: Path, monkeypatch):
    cfg_padrao = auth.carregar_config()
    assert cfg_padrao["auth_ativa"] is True
    assert cfg_padrao["permitir_cadastro"] is True
    assert cfg_padrao["conta_mestre"]["ativa"] is True
    assert "senha" not in cfg_padrao["conta_mestre"]

    # Arquivo customizado desativando cadastro e conta mestre
    arq = tmp_path / "auth.json"
    arq.write_text(
        json.dumps({
            "auth_ativa": True,
            "permitir_cadastro": False,
            "conta_mestre": {"ativa": False, "email": "root@local"},
        }),
        encoding="utf-8",
    )
    monkeypatch.setenv("RASTRO_AUTH_CONFIG", str(arq))
    cfg = auth.carregar_config()
    assert cfg["permitir_cadastro"] is False
    assert cfg["conta_mestre"]["ativa"] is False
    assert cfg["conta_mestre"]["email"] == "root@local"

    # Variáveis de ambiente sobrescrevem o arquivo
    monkeypatch.setenv("RASTRO_PERMITIR_CADASTRO", "true")
    monkeypatch.setenv("RASTRO_MESTRE_ATIVA", "true")
    monkeypatch.setenv("RASTRO_MESTRE_EMAIL", "mestre@rastro.local")
    monkeypatch.setenv("RASTRO_MESTRE_SENHA", "super-secreta-local")
    cfg_env = auth.carregar_config()
    assert cfg_env["permitir_cadastro"] is True
    assert cfg_env["conta_mestre"]["ativa"] is True
    assert cfg_env["conta_mestre"]["email"] == "mestre@rastro.local"

    # config_publica nunca expõe a senha
    pub = auth.config_publica(cfg_env)
    assert pub["conta_mestre_ativa"] is True
    assert "super-secreta-local" not in json.dumps(pub)

    # Caminho explícito inexistente falha fechado (não reabre cadastro silenciosamente)
    monkeypatch.setenv("RASTRO_AUTH_CONFIG", str(tmp_path / "nao_existe.json"))
    with pytest.raises(FileNotFoundError):
        auth.carregar_config()


def test_login_conta_mestre_sem_precisar_de_neo4j(monkeypatch):
    monkeypatch.setenv("RASTRO_AUTH_SEGREDO", "segredo-mestre")
    monkeypatch.setenv("RASTRO_MESTRE_SENHA", "mestre-çãó-123")

    res = auth.autenticar(None, email="admin@rastro.local", senha="mestre-çãó-123")
    assert res["token_type"] == "bearer"
    assert res["usuario"]["id"] == auth.ID_CONTA_MESTRE
    assert res["usuario"]["papel"] == "admin"
    assert auth.decodificar_token(res["access_token"])["sub"] == auth.ID_CONTA_MESTRE

    with pytest.raises(PermissionError):
        auth.autenticar(None, email="admin@rastro.local", senha="senha-errada-é")

    # Sem senha configurada, recusa login da conta mestre
    monkeypatch.delenv("RASTRO_MESTRE_SENHA", raising=False)
    with pytest.raises(PermissionError):
        auth.autenticar(None, email="admin@rastro.local", senha="mestre-çãó-123")


def test_config_local_sobrescreve_padrao(tmp_path, monkeypatch):
    base = tmp_path / "auth.json"
    local = tmp_path / "auth.local.json"
    base.write_text(json.dumps({
        "auth_ativa": True,
        "permitir_cadastro": True,
        "conta_mestre": {"ativa": False, "email": "admin@rastro.local", "nome": "Mestre"},
    }), encoding="utf-8")
    local.write_text(json.dumps({
        "permitir_cadastro": False,
        "conta_mestre": {"ativa": True, "senha": "senha-do-arquivo-local"},
    }), encoding="utf-8")
    monkeypatch.setattr(auth, "CAMINHO_CONFIG_PADRAO", base)
    monkeypatch.setattr(auth, "CAMINHO_CONFIG_LOCAL", local)
    for var in ("RASTRO_AUTH_CONFIG", "RASTRO_AUTH_ATIVA", "RASTRO_PERMITIR_CADASTRO", "RASTRO_MESTRE_ATIVA", "RASTRO_MESTRE_SENHA"):
        monkeypatch.delenv(var, raising=False)

    cfg = auth.carregar_config()
    assert cfg["auth_ativa"] is True
    assert cfg["permitir_cadastro"] is False
    assert cfg["conta_mestre"]["ativa"] is True
    assert cfg["conta_mestre"]["email"] == "admin@rastro.local"
    assert cfg["conta_mestre"]["senha"] == "senha-do-arquivo-local"


def test_config_explicita_ausente_falha_fechado(tmp_path, monkeypatch):
    monkeypatch.setenv("RASTRO_AUTH_CONFIG", str(tmp_path / "nao_existe.json"))
    with pytest.raises(FileNotFoundError):
        auth.carregar_config()


def test_exception_handlers_mapeiam_erros_de_dominio(monkeypatch):
    from api import casos

    monkeypatch.setenv("RASTRO_AUTH_ATIVA", "false")
    with TestClient(app) as cliente:
        app.state.driver = lambda: object()

        for erro, esperado in (
            (ValueError("entrada inválida"), 400),
            (LookupError("caso ausente"), 404),
            (FileExistsError("caso duplicado"), 409),
            (PermissionError("sem permissão"), 403),
        ):
            monkeypatch.setattr(casos, "listar_triagem", lambda _d, e=erro: (_ for _ in ()).throw(e))
            resp = cliente.get("/triagem")
            assert resp.status_code == esperado
            assert resp.json()["detail"] == str(erro)

        # Erros de filesystem (OSError com errno) não devem vazar caminhos internos
        monkeypatch.setattr(
            casos,
            "listar_triagem",
            lambda _d: (_ for _ in ()).throw(PermissionError(13, "Permission denied", "/segredo/auth.json")),
        )
        resp_fs = cliente.get("/triagem")
        assert resp_fs.status_code == 500
        assert "/segredo/auth.json" not in resp_fs.text


def test_rota_auth_config_e_503_sem_neo4j(monkeypatch):
    monkeypatch.delenv("NEO4J_URI", raising=False)
    with TestClient(app) as cliente:
        r_cfg = cliente.get("/auth/config")
        assert r_cfg.status_code == 200
        corpo = r_cfg.json()
        assert {"auth_ativa", "permitir_cadastro", "conta_mestre_ativa"} == set(corpo.keys())

        assert cliente.post("/auth/login", json={"email": "a@b.com", "senha": "123"}).status_code == 503
        assert cliente.get("/auth/eu").status_code == 503
        assert cliente.get("/casos/CASO-1/acessos").status_code == 503


# ---------------- testes de integração com Neo4j ----------------

@pytest.fixture
def driver_neo4j(monkeypatch):
    if not os.environ.get("NEO4J_URI", "").strip():
        pytest.skip("NEO4J_URI não definido")
    monkeypatch.setenv("RASTRO_AUTH_ATIVA", "true")
    monkeypatch.setenv("RASTRO_PERMITIR_CADASTRO", "true")
    monkeypatch.setenv("RASTRO_MESTRE_ATIVA", "true")
    monkeypatch.setenv("RASTRO_MESTRE_SENHA", "mestre-teste-2026")
    monkeypatch.setenv("RASTRO_AUTH_SEGREDO", "segredo-integracao-etapa9")
    driver = grafo.conectar()
    with driver.session() as s:
        s.run("MATCH (n) DETACH DELETE n")
    yield driver
    with driver.session() as s:
        s.run("MATCH (n) DETACH DELETE n")
    driver.close()


def _criar_rede_para_caso(driver, rede_id: str = "G-1") -> None:
    with driver.session() as s:
        s.run(
            "CREATE (r:Rede {id: $rede, versao: 1}) "
            "CREATE (b:BO {id: 'BO-1', delegacia: '1ª DP', registrado_em: '2026-04-01', rede: $rede, "
            "  texto: 'Transferi R$ 1.200,00 para chave pix ana.golpe@exemplo.com.', "
            "  anexos_tipos: [], anexos_textos: []}) "
            "CREATE (i:Identificador {id: 'chave:ana.golpe@exemplo.com', campo: 'chave_pix', "
            "  valor: 'ana.golpe@exemplo.com', generico: false}) "
            "CREATE (b)-[:EM]->(r) "
            "CREATE (b)-[:CITA {fonte: 'bo', trecho: 'ana.golpe@exemplo.com', comprovado: true}]->(i)",
            rede=rede_id,
        )


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _cadastrar_e_logar(cliente: TestClient, email: str, nome: str, senha: str) -> str:
    r = cliente.post("/auth/usuarios", json={"email": email, "nome": nome, "senha": senha})
    assert r.status_code == 201
    assert "senha_hash" not in r.json()
    return cliente.post("/auth/login", json={"email": email, "senha": senha}).json()["access_token"]


def test_cadastro_login_erros_inativo_e_conta_mestre(driver_neo4j, monkeypatch):
    with TestClient(app) as cliente:
        # Sem token ou token inválido → 401
        for rota in ("/auth/eu", "/casos", "/auditoria", "/agente/triagem"):
            assert cliente.get(rota).status_code == 401
        assert cliente.get("/auth/eu", headers=_headers("token.invalido")).status_code == 401

        # Auto-cadastro como admin falha (403)
        assert cliente.post("/auth/usuarios", json={
            "email": "esperto@policia.gov.br", "nome": "Esperto", "senha": "senha-forte-123", "papel": "admin",
        }).status_code == 403

        tok_ana = _cadastrar_e_logar(cliente, "ana@policia.gov.br", "Ana", "senha-ana-123")
        assert cliente.get("/auth/eu", headers=_headers(tok_ana)).json()["usuario"]["email"] == "ana@policia.gov.br"

        # E-mail duplicado → 409; senha errada → 401
        assert cliente.post("/auth/usuarios", json={
            "email": "ANA@policia.gov.br", "nome": "Ana 2", "senha": "outra-senha-123",
        }).status_code == 409
        assert cliente.post("/auth/login", json={
            "email": "ana@policia.gov.br", "senha": "senha-errada",
        }).status_code == 401

        # Usuário inativo → 401 no login e 401 usando token anterior
        with driver_neo4j.session() as s:
            s.run("MATCH (u:Usuario {email: 'ana@policia.gov.br'}) SET u.ativo = false")
        assert cliente.post("/auth/login", json={
            "email": "ana@policia.gov.br", "senha": "senha-ana-123",
        }).status_code == 401
        assert cliente.get("/auth/eu", headers=_headers(tok_ana)).status_code == 401

        # Cadastro público desligado: anônimo leva 403, conta mestre (admin) ainda cria
        monkeypatch.setenv("RASTRO_PERMITIR_CADASTRO", "false")
        assert cliente.get("/auth/config").json()["permitir_cadastro"] is False
        assert cliente.post("/auth/usuarios", json={
            "email": "carla@policia.gov.br", "nome": "Carla", "senha": "senha-carla-123",
        }).status_code == 403

        tok_mestre = cliente.post("/auth/login", json={
            "email": "admin@rastro.local", "senha": "mestre-teste-2026",
        }).json()["access_token"]
        assert cliente.post("/auth/usuarios", headers=_headers(tok_mestre), json={
            "email": "carla@policia.gov.br", "nome": "Carla", "senha": "senha-carla-123",
        }).status_code == 201


def test_isolamento_de_caso_403_e_duplicidade_sem_vazamento(driver_neo4j):
    _criar_rede_para_caso(driver_neo4j)
    with TestClient(app) as cliente:
        tok_ana = _cadastrar_e_logar(cliente, "ana@policia.gov.br", "Ana", "senha-ana-123")
        tok_bruno = _cadastrar_e_logar(cliente, "bruno@policia.gov.br", "Bruno", "senha-bruno-123")

        r_caso = cliente.post("/casos", headers=_headers(tok_ana), json={
            "rede_id": "G-1", "titulo": "Caso da Rede G-1", "autor": "usuario_forjado",
        })
        assert r_caso.status_code == 201
        caso_id = r_caso.json()["id"]

        lista_ana = cliente.get("/casos", headers=_headers(tok_ana)).json()
        assert [c["id"] for c in lista_ana] == [caso_id]
        assert {"origem_tipo", "origem_id", "bos", "avisos", "rede_id"}.issubset(lista_ana[0].keys())
        assert cliente.get(f"/casos/{caso_id}", headers=_headers(tok_ana)).json()["eventos"][0]["autor"] == "ana@policia.gov.br"

        # Bruno sem vínculo: lista vazia, 403 em todas as rotas do caso e auditoria, 409 sem vazar caso_id
        assert cliente.get("/casos", headers=_headers(tok_bruno)).json() == []
        assert cliente.get("/auditoria", headers=_headers(tok_bruno)).status_code == 403
        r_dup = cliente.post("/casos", headers=_headers(tok_bruno), json={"rede_id": "G-1"})
        assert r_dup.status_code == 409
        assert caso_id not in r_dup.json()["detail"]

        for metodo, rota, corpo in (
            ("get", f"/casos/{caso_id}", None),
            ("patch", f"/casos/{caso_id}", {"titulo": "X"}),
            ("post", f"/casos/{caso_id}/estado", {"estado": "rede_confirmada"}),
            ("post", f"/casos/{caso_id}/notas", {"texto": "Oi"}),
            ("get", f"/casos/{caso_id}/rifs", None),
            ("get", f"/casos/{caso_id}/pedidos-judiciais", None),
            ("get", f"/casos/{caso_id}/fluxo", None),
            ("post", f"/casos/{caso_id}/agente/perguntar", {"pergunta": "resumo"}),
            ("get", f"/casos/{caso_id}/agente/conversas", None),
            ("get", f"/casos/{caso_id}/agente/proximo-passo", None),
            ("post", f"/casos/{caso_id}/agente/rascunhos", {"tipo": "rif"}),
            ("get", f"/casos/{caso_id}/acessos", None),
            ("post", f"/casos/{caso_id}/acessos", {"email": "bruno@policia.gov.br"}),
        ):
            fn = getattr(cliente, metodo)
            resp = fn(rota, headers=_headers(tok_bruno), json=corpo) if corpo else fn(rota, headers=_headers(tok_bruno))
            assert resp.status_code == 403, f"esperava 403 em {metodo.upper()} {rota}"


def test_papeis_membro_leitor_e_revogacao(driver_neo4j):
    _criar_rede_para_caso(driver_neo4j)
    with TestClient(app) as cliente:
        tok_ana = _cadastrar_e_logar(cliente, "ana@policia.gov.br", "Ana", "senha-ana-123")
        tok_bruno = _cadastrar_e_logar(cliente, "bruno@policia.gov.br", "Bruno", "senha-bruno-123")
        tok_carla = _cadastrar_e_logar(cliente, "carla@policia.gov.br", "Carla", "senha-carla-123")
        caso_id = cliente.post("/casos", headers=_headers(tok_ana), json={"rede_id": "G-1"}).json()["id"]

        # Membro acessa, pergunta ao agente (autor vem do token), mas não gerencia acessos
        assert cliente.post(
            f"/casos/{caso_id}/acessos", headers=_headers(tok_ana),
            json={"email": "bruno@policia.gov.br", "papel": "membro"},
        ).status_code == 201
        assert [c["id"] for c in cliente.get("/casos", headers=_headers(tok_bruno)).json()] == [caso_id]
        assert cliente.get(f"/casos/{caso_id}/rifs", headers=_headers(tok_bruno)).status_code == 200
        assert cliente.post(
            f"/casos/{caso_id}/agente/perguntar", headers=_headers(tok_bruno),
            json={"pergunta": "resumo do caso", "autor": "forjado"},
        ).status_code == 201
        convs = cliente.get(f"/casos/{caso_id}/agente/conversas", headers=_headers(tok_bruno)).json()
        assert convs[0]["autor"] == "bruno@policia.gov.br"
        assert cliente.post(
            f"/casos/{caso_id}/acessos", headers=_headers(tok_bruno), json={"email": "carla@policia.gov.br"},
        ).status_code == 403

        # Leitor lê, mas recebe 403 ao tentar escrever
        assert cliente.post(
            f"/casos/{caso_id}/acessos", headers=_headers(tok_ana),
            json={"email": "carla@policia.gov.br", "papel": "leitor"},
        ).status_code == 201
        assert cliente.get(f"/casos/{caso_id}", headers=_headers(tok_carla)).status_code == 200
        assert cliente.post(
            f"/casos/{caso_id}/notas", headers=_headers(tok_carla), json={"texto": "tentativa"},
        ).status_code == 403

        # Revogar acesso inexistente → 404; revogar acesso de Bruno → 200 e bloqueio imediato
        assert cliente.delete(
            f"/casos/{caso_id}/acessos/ninguem@policia.gov.br", headers=_headers(tok_ana),
        ).status_code == 404
        assert cliente.delete(
            f"/casos/{caso_id}/acessos/bruno@policia.gov.br", headers=_headers(tok_ana),
        ).status_code == 200
        assert cliente.get(f"/casos/{caso_id}", headers=_headers(tok_bruno)).status_code == 403
        assert cliente.get(f"/casos/{caso_id}/agente/conversas", headers=_headers(tok_bruno)).status_code == 403


def test_conta_mestre_auditoria_e_auth_desativada(driver_neo4j, monkeypatch):
    _criar_rede_para_caso(driver_neo4j)
    with TestClient(app) as cliente:
        tok_ana = _cadastrar_e_logar(cliente, "ana@policia.gov.br", "Ana", "senha-ana-123")
        tok_bruno = _cadastrar_e_logar(cliente, "bruno@policia.gov.br", "Bruno", "senha-bruno-123")
        tok_mestre = cliente.post("/auth/login", json={
            "email": "admin@rastro.local", "senha": "mestre-teste-2026",
        }).json()["access_token"]
        caso_id = cliente.post("/casos", headers=_headers(tok_ana), json={"rede_id": "G-1"}).json()["id"]

        assert cliente.post(
            f"/casos/{caso_id}/acessos", headers=_headers(tok_ana),
            json={"email": "bruno@policia.gov.br", "papel": "membro"},
        ).status_code == 201
        assert cliente.delete(
            f"/casos/{caso_id}/acessos/bruno@policia.gov.br", headers=_headers(tok_ana),
        ).status_code == 200

        # Admin vê o caso e a cadeia de auditoria está íntegra
        assert [c["id"] for c in cliente.get("/casos", headers=_headers(tok_mestre)).json()] == [caso_id]
        assert cliente.get(f"/casos/{caso_id}", headers=_headers(tok_mestre)).status_code == 200
        aud = cliente.get("/auditoria", headers=_headers(tok_mestre)).json()
        assert aud["integridade"]["ok"] is True
        acoes = {r["acao"] for r in aud["registros"]}
        assert {"usuario_criado", "acesso_caso_concedido", "acesso_caso_revogado"}.issubset(acoes)

        # Com auth desativada, token retido de usuário sem vínculo não bloqueia o caso
        monkeypatch.setenv("RASTRO_AUTH_ATIVA", "false")
        assert cliente.get(f"/casos/{caso_id}", headers=_headers(tok_bruno)).status_code == 200
