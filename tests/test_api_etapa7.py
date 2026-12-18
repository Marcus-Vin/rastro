"""Testes da Etapa 7: simulado/ (COAF, juiz, banco), RIF, pedido judicial, extrato e auditoria :Registro."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.app import app as api_app
from api import auditoria, casos, investigacao
from rastro.comum import normalizar
from rastro.policia import grafo
from simulado import banco, coaf, juiz

RAIZ = Path(__file__).resolve().parents[1]
CONTA_A = "AUR-0001-0045123-9"
CONTA_B = "LIT-0002-0099881-1"
CENTRAL = "SER-0003-0077001-4"
ALHEIA = "LIT-0011-0031870-4"


# ---------------- testes unitários (sem Neo4j) ----------------

def test_juiz_pode_reduzir_contas_e_periodo_mas_nunca_ampliar(tmp_path):
    chave = tmp_path / "segredos" / "juiz.pem"
    assert juiz.chave_publica_hex(chave) is None
    assert not chave.exists()

    pedido = juiz.criar_pedido(
        "IP 10/2026",
        [CONTA_A, CONTA_B],
        "rede G-1",
        periodo_inicio="2026-11-01",
        periodo_fim="2026-11-30",
    )
    decisao = juiz.decidir(
        pedido,
        contas_deferidas=[CONTA_A],
        periodo_inicio="2026-11-05",
        periodo_fim="2026-11-20",
        justificativa="limitado à conta principal",
        caminho_chave=chave,
        registrar_log=False,
    )
    assert decisao["contas"] == [CONTA_A]
    assert decisao["periodo_inicio"] == "2026-11-05"
    assert decisao["periodo_fim"] == "2026-11-20"
    assert decisao["deferido"] is True
    assert juiz.verificar_assinatura(decisao, caminho_chave=chave) is True

    adulterada = {**decisao, "contas": [CONTA_A, ALHEIA]}
    assert juiz.verificar_assinatura(adulterada, caminho_chave=chave) is False

    # Não pode deferir conta não pedida nem ampliar período (inclusive no mesmo dia ou com espaço).
    with pytest.raises(juiz.DecisaoRecusada, match="não pedida"):
        juiz.decidir(pedido, contas_deferidas=[CONTA_A, ALHEIA], caminho_chave=chave, registrar_log=False)
    with pytest.raises(juiz.DecisaoRecusada, match="ampliar"):
        juiz.decidir(pedido, periodo_inicio="2026-10-01", caminho_chave=chave, registrar_log=False)
    with pytest.raises(juiz.DecisaoRecusada, match="ampliar"):
        juiz.decidir(pedido, periodo_fim="2026-12-10", caminho_chave=chave, registrar_log=False)
    with pytest.raises(juiz.DecisaoRecusada, match="removido|vazio"):
        juiz.decidir(pedido, periodo_inicio="   ", caminho_chave=chave, registrar_log=False)

    pedido_hora = juiz.criar_pedido(
        "IP 10/2026", [CONTA_A], "rede G-1",
        periodo_inicio="2026-11-05T14:00", periodo_fim="2026-11-05T18:00",
    )
    with pytest.raises(juiz.DecisaoRecusada, match="ampliar"):
        juiz.decidir(pedido_hora, periodo_inicio="2026-11-05T08:00", caminho_chave=chave, registrar_log=False)
    assert juiz.dentro_do_periodo("2026-11-07T19:31", "2026-11-07T19:31:00", "2026-11-07T19:31:59") is True

    # Verifica usando apenas chave pública (.pub ou env), sem carregar a chave privada.
    assert chave.with_suffix(".pub").exists()
    pub_hex = chave.with_suffix(".pub").read_text(encoding="utf-8").strip()
    chave.unlink()
    assert juiz.verificar_assinatura(decisao, caminho_chave=chave) is True
    assert juiz.verificar_assinatura(decisao, chave_publica_esperada=pub_hex) is True


def test_banco_simulado_filtra_contas_e_periodo_e_barra_indeferido(tmp_path):
    chave = tmp_path / "segredos" / "juiz.pem"
    arquivo = tmp_path / "extratos.jsonl"
    extratos_brutos = [
        {"conta_id": CONTA_A, "lancamentos": [
            {"em": "2026-11-02T10:00", "tipo": "saida", "valor": 100.0, "contraparte": CENTRAL, "e2e": None},
            {"em": "2026-11-10T10:00", "tipo": "saida", "valor": 500.0, "contraparte": CENTRAL, "e2e": None},
            {"em": "2026-11-25T10:00", "tipo": "saida", "valor": 900.0, "contraparte": CENTRAL, "e2e": None},
        ]},
        {"conta_id": ALHEIA, "lancamentos": [
            {"em": "2026-11-10T10:00", "tipo": "saida", "valor": 999.0, "contraparte": CENTRAL, "e2e": None},
        ]},
    ]
    arquivo.write_text("".join(json.dumps(e) + "\n" for e in extratos_brutos), encoding="utf-8")

    pedido = juiz.criar_pedido("IP 10/2026", [CONTA_A], "rede G-1")
    decisao = juiz.decidir(
        pedido,
        periodo_inicio="2026-11-05",
        periodo_fim="2026-11-20",
        caminho_chave=chave,
        registrar_log=False,
    )
    resultado = banco.gerar_extrato(
        decisao, [CONTA_A], caminho_extratos=arquivo, caminho_chave=chave, registrar_log=False
    )
    assert len(resultado) == 1
    assert resultado[0]["conta_id"] == CONTA_A
    assert [l["valor"] for l in resultado[0]["lancamentos"]] == [500.0]

    indeferida = juiz.decidir(pedido, deferido=False, caminho_chave=chave, registrar_log=False)
    with pytest.raises(banco.ExtratoRecusado, match="indeferido"):
        banco.gerar_extrato(
            indeferida, [CONTA_A], caminho_extratos=arquivo, caminho_chave=chave, registrar_log=False
        )


def test_apps_simulados_respondem_como_servicos_a_parte(tmp_path, monkeypatch):
    monkeypatch.setattr(juiz, "CHAVE_JUIZ", tmp_path / "juiz.pem")
    monkeypatch.setattr(coaf, "HISTORICO", RAIZ / "dados" / "exemplo" / "coaf_comunicacoes.jsonl")
    monkeypatch.setattr(coaf, "RIFS_PRONTOS", tmp_path / "rifs.jsonl")
    monkeypatch.setattr(coaf, "RECEBIDAS", tmp_path / "recebidas.jsonl")
    monkeypatch.setattr(coaf, "registrar", lambda *a, **k: None)

    cliente_coaf = TestClient(coaf.app)
    r_coaf = cliente_coaf.post("/seic/pedidos", json={
        "id": "SEIC-1",
        "delegacia": "DP 1",
        "procedimento": {"tipo": "IP", "numero": "IP 1/2026"},
        "motivo": "rede",
        "medidas_anteriores": ["BO-1"],
        "alvos": [f"conta:{CONTA_A}"],
    })
    assert r_coaf.status_code == 200
    assert r_coaf.json()["status"] == "rif"

    cliente_juiz = TestClient(juiz.app)
    r_dec = cliente_juiz.post("/decisoes", json={
        "pedido": {"inquerito": "IP 1/2026", "contas": [CONTA_A], "motivo": "rede"},
    })
    assert r_dec.status_code == 200
    assert r_dec.json()["assinatura"]
    assert cliente_juiz.get("/chave-publica").json()["chave_publica"] == r_dec.json()["chave_publica"]


def test_plataforma_nao_le_extratos_nem_chave_privada_diretamente():
    pasta_api = RAIZ / "api"
    for arquivo in pasta_api.glob("*.py"):
        texto = arquivo.read_text(encoding="utf-8")
        assert "extratos.jsonl" not in texto, f"{arquivo.name} não pode referenciar extratos.jsonl"
        assert "juiz_ed25519.pem" not in texto, f"{arquivo.name} não pode referenciar a chave privada do juiz"


def test_rotas_etapa7_devolvem_503_sem_neo4j(monkeypatch):
    monkeypatch.delenv("NEO4J_URI", raising=False)
    with TestClient(api_app) as cliente:
        assert cliente.get("/auditoria").status_code == 503
        assert cliente.get("/auditoria/verificar").status_code == 503
        assert cliente.get("/casos/CASO-1/rifs").status_code == 503
        assert cliente.get("/casos/CASO-1/pedidos-judiciais").status_code == 503
        assert cliente.get("/casos/CASO-1/fluxo").status_code == 503


# ---------------- testes de integração com Neo4j ----------------

@pytest.fixture
def ambiente_neo4j(tmp_path, monkeypatch):
    """Cria Neo4j limpo com uma rede de 2 BOs, COAF/juiz/banco simulados isolados em tmp_path."""
    import os
    if not os.environ.get("NEO4J_URI"):
        pytest.skip("NEO4J_URI não configurado")

    monkeypatch.setenv("RASTRO_AUTH_ATIVA", "false")
    monkeypatch.setattr(coaf, "HISTORICO", RAIZ / "dados" / "exemplo" / "coaf_comunicacoes.jsonl")
    monkeypatch.setattr(coaf, "RIFS_PRONTOS", tmp_path / "rifs.jsonl")
    monkeypatch.setattr(coaf, "RECEBIDAS", tmp_path / "recebidas.jsonl")
    monkeypatch.setattr(coaf, "registrar", lambda *a, **k: None)
    monkeypatch.setattr(juiz, "CHAVE_JUIZ", tmp_path / "segredos" / "juiz.pem")

    arquivo_extratos = tmp_path / "extratos.jsonl"
    extratos_simulados = [
        {"conta_id": CONTA_A, "lancamentos": [
            {"em": "2026-11-08T10:00", "tipo": "entrada", "valor": 1500.0, "contraparte": "pagador", "e2e": "E1"},
            {"em": "2026-11-08T10:15", "tipo": "saida", "valor": 1450.0, "contraparte": CENTRAL, "e2e": "E2"},
            {"em": "2026-11-29T10:15", "tipo": "saida", "valor": 9999.0, "contraparte": CENTRAL, "e2e": "E3"},
        ]},
        {"conta_id": CENTRAL, "lancamentos": [
            {"em": "2026-11-08T10:15", "tipo": "entrada", "valor": 1450.0, "contraparte": CONTA_A, "e2e": "E2"},
        ]},
        {"conta_id": ALHEIA, "lancamentos": [
            {"em": "2026-11-08T11:00", "tipo": "saida", "valor": 8888.0, "contraparte": CENTRAL, "e2e": "E9"},
        ]},
    ]
    arquivo_extratos.write_text(
        "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in extratos_simulados), encoding="utf-8"
    )
    monkeypatch.setattr(banco, "EXTRATOS", arquivo_extratos)

    with grafo.conectar() as driver:
        driver.execute_query("MATCH (n) DETACH DELETE n")
        leitura_1 = {
            "id": "BO-E7-1",
            "dados": [
                {"campo": "conta", "padronizado": CONTA_A, "trecho": CONTA_A, "aceito": True},
                {"campo": "chave_pix", "padronizado": "83991234567", "trecho": "83991234567", "aceito": True},
                {"campo": "valor", "padronizado": 1500.0, "trecho": "R$ 1.500", "aceito": True},
            ],
        }
        leitura_2 = {
            "id": "BO-E7-2",
            "dados": [
                {"campo": "conta", "padronizado": CONTA_A, "trecho": CONTA_A, "aceito": True},
                {"campo": "valor", "padronizado": 900.0, "trecho": "R$ 900", "aceito": True},
            ],
        }
        driver.execute_query(
            "CREATE (r:Rede {id: 'G-1', versao: 1}) "
            "CREATE (b1:BO {id: 'BO-E7-1', delegacia: 'DP 1', registrado_em: '2026-11-08', "
            "  texto: 'relato 1', rede: 'G-1', leitura: $l1}) "
            "CREATE (b2:BO {id: 'BO-E7-2', delegacia: 'DP 1', registrado_em: '2026-11-10', "
            "  texto: 'relato 2', rede: 'G-1', leitura: $l2}) "
            "CREATE (i1:Identificador:Conta {id: $cid, campo: 'conta', valor: $conta, banco: 'AUR'}) "
            "CREATE (i2:Identificador {id: 'chave:83991234567', campo: 'chave_pix', valor: '83991234567'}) "
            "CREATE (b1)-[:EM]->(r) CREATE (b2)-[:EM]->(r) "
            "CREATE (b1)-[:CITA {fonte: 'bo'}]->(i1) CREATE (b2)-[:CITA {fonte: 'bo'}]->(i1) "
            "CREATE (b1)-[:CITA {fonte: 'bo'}]->(i2)",
            l1=json.dumps(leitura_1),
            l2=json.dumps(leitura_2),
            cid=f"conta:{CONTA_A}",
            conta=CONTA_A,
        )
        yield driver
        driver.execute_query("MATCH (n) DETACH DELETE n")


def test_jornada_completa_etapa7_rif_juiz_extrato_e_auditoria(ambiente_neo4j):
    with TestClient(api_app) as cliente:
        # 1. Abre o caso na rede G-1.
        r_caso = cliente.post("/casos", json={"rede_id": "G-1", "autor": "del. ana"})
        assert r_caso.status_code == 201
        caso_id = r_caso.json()["id"]

        # 2. Alvo fora do caso é recusado no pedido de RIF (400).
        r_rif_invalido = cliente.post(f"/casos/{caso_id}/rif", json={
            "delegacia": "DP Mangabeira",
            "procedimento_tipo": "IP",
            "procedimento_numero": "IP 42/2026",
            "alvos": [f"conta:{ALHEIA}"],
            "autor": "del. ana",
        })
        assert r_rif_invalido.status_code == 400

        # Pede RIF ao COAF simulado com os alvos da rede.
        r_rif = cliente.post(f"/casos/{caso_id}/rif", json={
            "delegacia": "DP Mangabeira",
            "procedimento_tipo": "IP",
            "procedimento_numero": "IP 42/2026",
            "autor": "del. ana",
        })
        assert r_rif.status_code == 201
        dados_rif = r_rif.json()
        assert dados_rif["pedido"]["status"] == "rif"
        assert dados_rif["estado_caso"] == "rif_recebido"
        assert dados_rif["rif"]["rif_id"].startswith("RIF-")
        assert "COM-AUR-0001" in dados_rif["rif"]["comunicacoes"]

        # Lista RIFs do caso (com movimentacao preservada) e linha do tempo com texto preenchido.
        r_lista_rifs = cliente.get(f"/casos/{caso_id}/rifs")
        assert r_lista_rifs.status_code == 200
        assert len(r_lista_rifs.json()["rifs"]) == 1
        assert CENTRAL in r_lista_rifs.json()["rifs"][0]["contas"]
        assert r_lista_rifs.json()["rifs"][0]["movimentacao"]["creditos"] > 0
        eventos_caso = cliente.get(f"/casos/{caso_id}").json()["eventos"]
        assert all(ev["texto"] for ev in eventos_caso)

        # Conta fora da rede e do RIF é barrada no pedido judicial (400).
        r_generico = cliente.post(f"/casos/{caso_id}/pedidos-judiciais", json={
            "inquerito": "IP 42/2026",
            "contas": [CONTA_A, ALHEIA],
            "motivo": "tentativa genérica",
        })
        assert r_generico.status_code == 400
        assert ALHEIA in r_generico.json()["detail"]

        # 3. Pedido ao juiz simulado (inclui CENTRAL descoberta pelo RIF; juiz limita período).
        r_jud = cliente.post(f"/casos/{caso_id}/pedidos-judiciais", json={
            "inquerito": "IP 42/2026",
            "contas": [CONTA_A, CENTRAL],
            "motivo": "rede G-1 + contraparte central do RIF",
            "periodo_inicio": "2026-11-01",
            "periodo_fim": "2026-11-30",
            "periodo_deferido_inicio": "2026-11-05",
            "periodo_deferido_fim": "2026-11-20",
            "justificativa_juiz": "restrito ao intervalo dos fatos",
            "autor": "del. ana",
        })
        assert r_jud.status_code == 201
        pj = r_jud.json()
        assert pj["deferido"] is True
        assert pj["estado_caso"] == "ordem_deferida"
        assert pj["periodo_fim"] == "2026-11-20"
        pedido_id = pj["id"]

        # 4. Primeiro envio manual 100% fora do escopo NÃO avança o caso para extrato_recebido.
        r_ext_extra = cliente.post(
            f"/casos/{caso_id}/pedidos-judiciais/{pedido_id}/extrato",
            json={
                "extratos": [
                    {"conta_id": ALHEIA, "lancamentos": [
                        {"em": "2026-11-08T11:00", "tipo": "saida", "valor": 8888.0, "contraparte": CENTRAL},
                    ]},
                    {"conta_id": CONTA_A, "lancamentos": [
                        {"em": "2026-11-29T10:15", "tipo": "saida", "valor": 9999.0, "contraparte": CENTRAL},
                    ]},
                ],
                "autor": "del. ana",
            },
        )
        assert r_ext_extra.status_code == 201
        extra = r_ext_extra.json()
        assert extra["aceitos"] == 0
        assert extra["estado_caso"] == "ordem_deferida"
        assert len(extra["fora_do_escopo"]) == 2
        tipos_fora = {item["tipo"] for item in extra["fora_do_escopo"]}
        assert tipos_fora == {"conta_fora_da_decisao", "lancamento_fora_do_periodo"}

        # 5. Ingestão de extrato do banco simulado (deve ignorar o lançamento de 2026-11-29).
        r_ext = cliente.post(
            f"/casos/{caso_id}/pedidos-judiciais/{pedido_id}/extrato",
            json={"solicitar_banco_simulado": True, "autor": "del. ana"},
        )
        assert r_ext.status_code == 201
        ext = r_ext.json()
        assert ext["estado_caso"] == "extrato_recebido"
        assert ext["aceitos"] == 1
        assert ext["ignorados_pagador"] == 1
        assert ext["fora_do_escopo"] == []
        assert ext["fluxo"]["destinos_principais"][0]["conta"] == CENTRAL
        assert ext["fluxo"]["destinos_principais"][0]["total_recebido"] == 1450.0

        # Segunda ordem sobreposta no mesmo caso não duplica a transferência no fluxo.
        r_jud2 = cliente.post(f"/casos/{caso_id}/pedidos-judiciais", json={
            "inquerito": "IP 42/2026",
            "contas": [CONTA_A],
            "motivo": "complementação",
            "periodo_inicio": "2026-11-05",
            "periodo_fim": "2026-11-20",
        })
        assert r_jud2.status_code == 201
        r_ext2 = cliente.post(
            f"/casos/{caso_id}/pedidos-judiciais/{r_jud2.json()['id']}/extrato",
            json={"solicitar_banco_simulado": True},
        )
        assert r_ext2.status_code == 201
        r_fluxo = cliente.get(f"/casos/{caso_id}/fluxo")
        assert r_fluxo.status_code == 200
        assert len(r_fluxo.json()["transferencias"]) == 1
        assert r_fluxo.json()["destinos_principais"][0]["total_recebido"] == 1450.0

        # 6. Auditoria :Registro no Neo4j está íntegra.
        r_aud = cliente.get("/auditoria")
        assert r_aud.status_code == 200
        assert r_aud.json()["integridade"]["ok"] is True
        assert r_aud.json()["integridade"]["total"] >= 4

        # 7. Adulterar decisao_json no Neo4j bloqueia ingestão de extrato com 403!
        ambiente_neo4j.execute_query(
            "MATCH (p:PedidoJudicial {id: $pid}) SET p.decisao_json = replace(p.decisao_json, 'IP 42/2026', 'IP 99/2026')",
            pid=pedido_id,
        )
        r_adulterado = cliente.post(
            f"/casos/{caso_id}/pedidos-judiciais/{pedido_id}/extrato",
            json={"solicitar_banco_simulado": True},
        )
        assert r_adulterado.status_code == 403

        # 8. Adulterar um :Registro no Neo4j é detectado por /auditoria/verificar.
        ambiente_neo4j.execute_query("MATCH (r:Registro {seq: 2}) SET r.detalhe = 'adulterado'")
        r_ver = cliente.get("/auditoria/verificar")
        assert r_ver.status_code == 200
        assert r_ver.json()["ok"] is False
        assert r_ver.json()["primeiro_adulterado"] == 2
