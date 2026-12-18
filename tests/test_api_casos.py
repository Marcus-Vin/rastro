"""Testes da etapa 6: casos investigativos, triagem, estados, notas e avisos de BO novo.

Os testes sem Neo4j rodam sempre; os marcados com @COM_NEO4J só rodam com NEO4J_URI definido
e limpam os nós de teste (BO, Identificador, Rede, Trabalho, Envio, Caso, Evento).
"""

import os
import re
import time

import pytest
from fastapi.testclient import TestClient

import rastro.policia
from api import casos, fila
from api.app import app
from rastro.policia import grafo

COM_NEO4J = pytest.mark.skipif(not os.environ.get("NEO4J_URI", "").strip(), reason="NEO4J_URI não definido")


def _dado(campo, original, padronizado, trecho, papel="golpista"):
    return {
        "campo": campo, "valor_original": original, "papel": papel, "trecho": trecho,
        "fonte": "texto", "padronizado": padronizado, "aceito": True, "motivo": "",
    }


def _ler_bo_falso(bo: dict, forcar_ao_vivo: bool = False) -> dict:
    dados = []
    if chave_m := re.search(r"\S+@exemplo\.com", bo["texto"]):
        chave = chave_m.group()
        dados.append(_dado("chave_pix", chave, chave, chave))
    if valor_m := re.search(r"R\$\s*([\d.,]+)", bo["texto"]):
        dados.append(_dado("valor", valor_m.group(), valor_m.group(1), valor_m.group()))
    return {"id": bo["id"], "dados": dados}


def _esperar(cliente, trabalho_id, segundos=20):
    fim = time.monotonic() + segundos
    while time.monotonic() < fim:
        trabalho = cliente.get(f"/trabalhos/{trabalho_id}").json()
        if trabalho["estado"] in (fila.CONCLUIDO, fila.ERRO):
            return trabalho
        time.sleep(0.1)
    raise AssertionError(f"o trabalho não terminou: {trabalho}")


# ---------------- testes sem Neo4j ----------------

def test_maquina_de_estados_valida_sequencia_e_arquivamento():
    for i in range(len(casos.FLUXO) - 1):
        atual, proximo = casos.FLUXO[i], casos.FLUXO[i + 1]
        casos.validar_transicao(atual, proximo)
        casos.validar_transicao(atual, casos.ARQUIVADO)
    casos.validar_transicao("relatorio_final", casos.ARQUIVADO)

    with pytest.raises(ValueError, match="transição inválida"):
        casos.validar_transicao("triagem", "rif_pedido")
    with pytest.raises(ValueError, match="já está"):
        casos.validar_transicao("triagem", "triagem")
    with pytest.raises(ValueError, match="não pode mudar"):
        casos.validar_transicao("arquivado", "triagem")
    with pytest.raises(ValueError, match="estado inválido"):
        casos.validar_transicao("triagem", "inexistente")


def test_parse_valor_aceita_formatos_br_e_us():
    assert casos._parse_valor("R$ 1.500,50") == 1500.5
    assert casos._parse_valor("2500.75") == 2500.75
    assert casos._parse_valor("300,00") == 300.0
    assert casos._parse_valor("invalido") == 0.0

    import json
    leitura_vitima = json.dumps({
        "dados": [
            {"campo": "valor", "valor_original": "R$ 800,00", "papel": "vitima", "padronizado": "800.00", "aceito": False},
            {"campo": "valor", "valor_original": "R$ 200,00", "papel": "golpista", "padronizado": "200.00", "aceito": True},
            {"campo": "valor", "valor_original": "R$ 999,00", "papel": "golpista", "padronizado": None, "aceito": False},
        ]
    })
    assert casos._valor_da_leitura(leitura_vitima) == 1000.0


def test_rotas_de_casos_e_triagem_sem_neo4j_respondem_503(monkeypatch):
    monkeypatch.delenv("NEO4J_URI", raising=False)
    with TestClient(app) as cliente:
        assert cliente.get("/triagem").status_code == 503
        assert cliente.get("/casos").status_code == 503
        assert cliente.get("/casos/CASO-1").status_code == 503
        assert cliente.post("/casos", json={"rede_id": "G-1"}).status_code == 503
        assert cliente.patch("/casos/CASO-1", json={"titulo": "Novo"}).status_code == 503
        assert cliente.post("/casos/CASO-1/estado", json={"estado": "rede_confirmada"}).status_code == 503
        assert cliente.post("/casos/CASO-1/notas", json={"texto": "Nota"}).status_code == 503


# ---------------- testes com Neo4j ----------------

@pytest.fixture
def driver(monkeypatch):
    monkeypatch.setattr(rastro.policia, "ler_bo", _ler_bo_falso, raising=False)
    monkeypatch.setenv("RASTRO_MODO", "replay")
    monkeypatch.setenv("RASTRO_AUTH_ATIVA", "false")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with grafo.conectar() as d:
        for rotulo in (*grafo.ROTULOS_DO_P2, "Rede", "Trabalho", "Envio", "Caso", "Evento"):
            d.execute_query(f"MATCH (n:{rotulo}) DETACH DELETE n")
        try:
            yield d
        finally:
            for rotulo in (*grafo.ROTULOS_DO_P2, "Rede", "Trabalho", "Envio", "Caso", "Evento"):
                d.execute_query(f"MATCH (n:{rotulo}) DETACH DELETE n")


def _bo(bo_id: str, chave: str, valor: str, data: str = "2026-10-14") -> dict:
    return {
        "id": bo_id,
        "delegacia": "1a DP",
        "registrado_em": data,
        "texto": f"Transferi R$ {valor} no pix para {chave}.",
        "anexos": [],
    }


@COM_NEO4J
def test_fluxo_completo_da_triagem_ao_relatorio_final(driver):
    bos = [
        _bo("BO-1", "redeA@exemplo.com", "500,00", "2026-10-10"),
        _bo("BO-2", "redeA@exemplo.com", "500,00", "2026-10-11"),
        _bo("BO-3", "redeB@exemplo.com", "2.000,00", "2026-10-12"),
        _bo("BO-4", "redeB@exemplo.com", "3.000,00", "2026-10-15"),
    ]
    with TestClient(app) as cliente:
        criado = cliente.post("/lotes", json={"bos": bos}).json()
        assert _esperar(cliente, criado["id"])["estado"] == fila.CONCLUIDO

        # triagem ordena por (bos DESC, valor_total DESC, ultimo DESC)
        triagem = cliente.get("/triagem").json()
        assert len(triagem) == 2
        assert triagem[0]["valor_total"] == 5000.0
        assert triagem[1]["valor_total"] == 1000.0
        rede_top = triagem[0]["id"]

        # abre caso na rede mais prioritária
        resp = cliente.post("/casos", json={
            "rede_id": rede_top,
            "titulo": "Operação Rede B",
            "responsavel": "del.silva",
            "autor": "del.silva",
        })
        assert resp.status_code == 201
        caso = resp.json()
        caso_id = caso["id"]
        assert caso["estado"] == "triagem"
        assert caso["rede_id"] == rede_top
        assert len(caso["bos"]) == 2
        assert caso["eventos"][0]["tipo"] == "criado"

        # rede com caso aberto sai da triagem e recusa duplicação (409)
        assert [r["id"] for r in cliente.get("/triagem").json()] == [triagem[1]["id"]]
        assert cliente.post("/casos", json={"rede_id": rede_top}).status_code == 409

        # atualiza responsável e adiciona nota
        atualizado = cliente.patch(f"/casos/{caso_id}", json={"responsavel": "inv.costa", "autor": "del.silva"}).json()
        assert atualizado["responsavel"] == "inv.costa"
        nota = cliente.post(f"/casos/{caso_id}/notas", json={"texto": "Vítimas confirmaram chave", "autor": "inv.costa"})
        assert nota.status_code == 201 and nota.json()["tipo"] == "nota"

        # pular estado dá 400
        assert cliente.post(f"/casos/{caso_id}/estado", json={"estado": "rif_pedido"}).status_code == 400

        # percorre todos os estados até relatorio_final
        for proximo in casos.FLUXO[1:]:
            r = cliente.post(f"/casos/{caso_id}/estado", json={"estado": proximo, "autor": "inv.costa"})
            assert r.status_code == 200
            assert r.json()["estado"] == proximo

        final = cliente.get(f"/casos/{caso_id}").json()
        assert final["estado"] == "relatorio_final"
        assert final["proximos_estados"] == ["arquivado"]
        tipos = [ev["tipo"] for ev in final["eventos"]]
        assert tipos.count("estado") == len(casos.FLUXO) - 1
        assert "nota" in tipos and "atualizado" in tipos

        # filtro em GET /casos
        assert len(cliente.get("/casos", params={"estado": "relatorio_final", "responsavel": "inv.costa"}).json()) == 1
        assert cliente.get("/casos", params={"estado": "triagem"}).json() == []

        # arquivar devolve a rede para a triagem
        assert cliente.post(f"/casos/{caso_id}/estado", json={"estado": "arquivado"}).status_code == 200
        assert rede_top in [r["id"] for r in cliente.get("/triagem").json()]


@COM_NEO4J
def test_bo_novo_em_rede_com_caso_preserva_vinculo_e_gera_aviso(driver):
    lote1 = [
        _bo("BO-10", "golpe@exemplo.com", "1.000,00", "2026-10-10"),
        _bo("BO-11", "golpe@exemplo.com", "1.200,00", "2026-10-11"),
    ]
    lote2 = [
        _bo("BO-12", "golpe@exemplo.com", "1.800,00", "2026-10-16"),
    ]
    with TestClient(app) as cliente:
        t1 = cliente.post("/lotes", json={"bos": lote1}).json()
        assert _esperar(cliente, t1["id"])["estado"] == fila.CONCLUIDO
        rede_id = cliente.get("/redes").json()[0]["id"]

        caso = cliente.post("/casos", json={"rede_id": rede_id, "responsavel": "inv.ana"}).json()
        caso_id = caso["id"]
        assert len(caso["avisos"]) == 0

        # entra BO-12 na mesma rede; montar_redes recria :Rede e fila dispara avisar_bos_novos
        t2 = cliente.post("/lotes", json={"bos": lote2}).json()
        assert _esperar(cliente, t2["id"])["estado"] == fila.CONCLUIDO

        depois = cliente.get(f"/casos/{caso_id}").json()
        assert depois["rede_id"] is not None
        assert [b["id"] for b in depois["bos"]] == ["BO-10", "BO-11", "BO-12"]
        assert len(depois["avisos"]) == 1
        assert "BO-12" in depois["avisos"][0]["texto"]
        assert depois["avisos"][0]["detalhe"]["bos"] == ["BO-12"]

    # chamar de novo não duplica aviso
    assert casos.avisar_bos_novos(driver) == 0


@COM_NEO4J
def test_abrir_caso_por_chave_pix_e_por_bo(driver):
    bos = [
        _bo("BO-20", "chave_unica@exemplo.com", "900,00", "2026-10-10"),
        _bo("BO-21", "chave_unica@exemplo.com", "800,00", "2026-10-11"),
    ]
    with TestClient(app) as cliente:
        t = cliente.post("/lotes", json={"bos": bos}).json()
        assert _esperar(cliente, t["id"])["estado"] == fila.CONCLUIDO

        por_chave = cliente.post("/casos", json={"chave_pix": "CHAVE_UNICA@exemplo.com"})
        assert por_chave.status_code == 201
        corpo = por_chave.json()
        assert corpo["origem_tipo"] == "chave_pix"
        assert corpo["origem_id"] == "chave:chave_unica@exemplo.com"
        assert [b["id"] for b in corpo["bos"]] == ["BO-20", "BO-21"]

        por_bo = cliente.post("/casos", json={"bo_id": "BO-20"})
        assert por_bo.status_code == 201
        assert por_bo.json()["rede_id"] is not None
