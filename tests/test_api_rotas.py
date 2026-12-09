"""A API da etapa 3: rotas de BOs, redes e busca, e a fila de trabalhos, com ler_bo falso (nenhuma chamada à IA).

Os testes com Neo4j só rodam com NEO4J_URI definido e apagam os BOs, identificadores, redes e trabalhos do banco apontado.
"""

import os
import re
import threading
import time

import pytest
from fastapi.testclient import TestClient

import rastro.policia
from api import carga, fila, rotas
from api.app import app
from rastro.comum.modelos import BO
from rastro.policia import grafo

COM_NEO4J = pytest.mark.skipif(not os.environ.get("NEO4J_URI", "").strip(), reason="NEO4J_URI não definido")


def _bo(numero: int) -> dict:
    return {
        "id": f"BO-{numero:04d}",
        "delegacia": "DP Teste",
        "registrado_em": f"2026-10-{numero:02d}",
        "texto": f"Paguei no pix chave{numero % 2}@exemplo.com. O golpista, CPF ***.123.45{numero % 2}-**, "
                 "ligou do 83 99123-4567.",
        "anexos": [],
    }


def _dado(campo, original, padronizado, trecho, papel="golpista"):
    return {"campo": campo, "valor_original": original, "papel": papel, "trecho": trecho, "fonte": "texto",
            "padronizado": padronizado, "aceito": True, "motivo": ""}


def ler_bo_falso(bo: dict, forcar_ao_vivo: bool = False) -> dict:
    chave = re.search(r"\S+@exemplo\.com", bo["texto"]).group()
    cpf = re.search(r"\*\*\*\.(\d{3})\.(\d{3})-\*\*", bo["texto"])
    return {"id": bo["id"], "dados": [
        _dado("chave_pix", chave, chave, f"no pix {chave}"),
        _dado("cpf_mascarado", cpf.group(), cpf.group(1) + cpf.group(2), cpf.group()),
        _dado("telefone", "83 99123-4567", "83991234567", "83 99123-4567"),
    ]}


def test_as_rotas_sem_neo4j_respondem_503(monkeypatch):
    monkeypatch.delenv("NEO4J_URI", raising=False)
    with TestClient(app) as cliente:
        for caminho in ("/bos", "/bos/BO-0001", "/redes", "/redes/G-1", "/busca?q=x", "/trabalhos"):
            resposta = cliente.get(caminho)
            assert resposta.status_code == 503, caminho
            assert resposta.json() == {"detail": "NEO4J_URI não definido"}


def test_lote_com_bo_repetido_ou_vazio_e_recusado(monkeypatch):
    monkeypatch.delenv("NEO4J_URI", raising=False)
    with TestClient(app) as cliente:
        assert cliente.post("/lotes", json={"bos": [_bo(1), _bo(1)]}).status_code == 422
        assert cliente.post("/lotes", json={"bos": []}).status_code == 422
        assert cliente.post("/lotes", json={"bos": [{"id": "BO-0001"}]}).status_code == 422


@pytest.mark.parametrize(("texto", "esperado"), [
    ("83 99123-4567", [("telefone", "telefone:83991234567"), ("chave", "chave:83991234567")]),
    ("Chave0@Exemplo.com", [("chave", "chave:chave0@exemplo.com")]),
    ("banco aurora ag 1 cc 45123-9", [("conta", "conta:AUR-0001-0045123-9")]),
    ("529.982.247-25", [("chave", "chave:52998224725")]),
    ("123.456", []),
])
def test_a_busca_padroniza_como_a_leitura(texto, esperado):
    assert rotas._ids_procurados(texto) == esperado


def test_cpf_do_meio_so_com_6_digitos_ou_cpf_inteiro():
    assert rotas._cpf_do_meio("123.456") == "123456"
    assert rotas._cpf_do_meio("529.982.247-25") == "982247"
    assert rotas._cpf_do_meio("83 99123-4567") is None


@pytest.fixture
def driver(monkeypatch):
    monkeypatch.setattr(rastro.policia, "ler_bo", ler_bo_falso, raising=False)
    monkeypatch.setenv("RASTRO_MODO", "replay")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with grafo.conectar() as d:
        for rotulo in (*grafo.ROTULOS_DO_P2, "Rede", "Trabalho"):
            d.execute_query(f"MATCH (n:{rotulo}) DETACH DELETE n")
        try:
            yield d
        finally:
            for rotulo in (*grafo.ROTULOS_DO_P2, "Rede", "Trabalho"):
                d.execute_query(f"MATCH (n:{rotulo}) DETACH DELETE n")


def _esperar(cliente, trabalho_id, segundos=20):
    fim = time.monotonic() + segundos
    while time.monotonic() < fim:
        trabalho = cliente.get(f"/trabalhos/{trabalho_id}").json()
        if trabalho["estado"] in (fila.CONCLUIDO, fila.ERRO):
            return trabalho
        time.sleep(0.1)
    raise AssertionError(f"o trabalho não terminou: {trabalho}")


def _contando(monkeypatch) -> list[str]:
    lidos = []

    def ler_bo(bo, forcar_ao_vivo=False):
        lidos.append(bo["id"])
        return ler_bo_falso(bo)

    monkeypatch.setattr(rastro.policia, "ler_bo", ler_bo)
    return lidos


@COM_NEO4J
def test_lote_enviado_e_lido_em_segundo_plano(driver):
    with TestClient(app) as cliente:
        resposta = cliente.post("/lotes", json={"bos": [_bo(n) for n in range(1, 7)]})
        assert resposta.status_code == 202
        criado = resposta.json()
        assert (criado["estado"], criado["total"], criado["feitos"]) == (fila.PENDENTE, 6, 0)
        trabalho = _esperar(cliente, criado["id"])
        assert cliente.get("/trabalhos").json()[0]["id"] == criado["id"]
    assert (trabalho["estado"], trabalho["feitos"], trabalho["falhas"], trabalho["redes"]) == (fila.CONCLUIDO, 6, [], 2)
    origens = driver.execute_query("MATCH (b:BO) RETURN collect(DISTINCT b.origem) AS o").records[0]["o"]
    assert origens == [rotas.ORIGEM_LOTE]


@COM_NEO4J
def test_lote_com_bo_de_outro_conteudo_da_409_e_nao_cria_trabalho(driver):
    carga.carregar(driver, [BO.model_validate(_bo(1))])
    outro = {**_bo(1), "texto": "outro texto"}
    with TestClient(app) as cliente:
        resposta = cliente.post("/lotes", json={"bos": [outro]})
    assert resposta.status_code == 409
    assert "BO-0001" in resposta.json()["detail"]
    assert driver.execute_query("MATCH (t:Trabalho) RETURN count(t) AS n").records[0]["n"] == 0


@COM_NEO4J
def test_trabalho_interrompido_continua_de_feitos_quando_a_api_volta(driver, monkeypatch):
    bos = [BO.model_validate(_bo(n)) for n in range(1, 7)]
    carga.carregar(driver, bos)
    trabalho = fila.criar(driver, [bo.id for bo in bos])
    parar = threading.Event()
    lidos = _contando(monkeypatch)

    def ler_e_cair(bo, forcar_ao_vivo=False):
        lidos.append(bo["id"])
        parar.set()  # a API cai enquanto lê o primeiro bloco
        return ler_bo_falso(bo)

    monkeypatch.setattr(rastro.policia, "ler_bo", ler_e_cair)
    trabalho = fila._pegar_proximo(driver)
    fila.processar(driver, trabalho, bloco=2, parar=parar)
    interrompido = fila.ler(driver, trabalho["id"])
    assert (interrompido["estado"], interrompido["feitos"]) == (fila.EM_ANDAMENTO, 2)
    assert sorted(lidos) == ["BO-0001", "BO-0002"]

    lidos = _contando(monkeypatch)
    with TestClient(app) as cliente:  # na subida, a fila pega o trabalho sem ninguém pedir
        terminado = _esperar(cliente, trabalho["id"])
    assert (terminado["estado"], terminado["feitos"], terminado["redes"]) == (fila.CONCLUIDO, 6, 2)
    assert sorted(lidos) == [f"BO-{n:04d}" for n in range(3, 7)]


@COM_NEO4J
def test_o_progresso_anda_por_bloco_e_bo_ja_lido_nao_e_relido(driver, monkeypatch):
    bos = [BO.model_validate(_bo(n)) for n in range(1, 6)]
    carga.carregar(driver, bos)
    grafo.gravar_leituras(driver, [ler_bo_falso(_bo(1))])
    trabalho = fila.criar(driver, [bo.id for bo in bos] + ["BO-0099"])
    progresso = []
    original = fila._avancar
    monkeypatch.setattr(fila, "_avancar", lambda d, i, feitos, falhas: (progresso.append(feitos),
                                                                         original(d, i, feitos, falhas)))
    lidos = _contando(monkeypatch)
    fila.processar(driver, fila._pegar_proximo(driver), bloco=2)
    terminado = fila.ler(driver, trabalho["id"])
    assert progresso == [2, 4, 6]
    assert sorted(lidos) == ["BO-0002", "BO-0003", "BO-0004", "BO-0005"]
    assert (terminado["estado"], terminado["total"], terminado["falhas"]) == (
        fila.CONCLUIDO, 6, ["BO-0099: não está no grafo"])


@COM_NEO4J
def test_bo_que_falha_fica_em_falhas_e_os_outros_seguem(driver, monkeypatch):
    def ler_com_erro(bo, forcar_ao_vivo=False):
        if bo["id"] == "BO-0002":
            raise RuntimeError("resposta inválida da IA")
        return ler_bo_falso(bo)

    monkeypatch.setattr(rastro.policia, "ler_bo", ler_com_erro)
    with TestClient(app) as cliente:
        criado = cliente.post("/lotes", json={"bos": [_bo(n) for n in range(1, 4)]}).json()
        trabalho = _esperar(cliente, criado["id"])
    assert trabalho["estado"] == fila.CONCLUIDO
    assert trabalho["falhas"] == ["BO-0002: RuntimeError: resposta inválida da IA"]


@COM_NEO4J
def test_lote_sem_nenhuma_leitura_termina_em_erro(driver, monkeypatch):
    def sem_cache(bo, forcar_ao_vivo=False):
        raise rastro.comum.ia.CacheAusente("Replay sem cache.")

    import rastro.comum.ia  # noqa: F401
    monkeypatch.setattr(rastro.policia, "ler_bo", sem_cache)
    with TestClient(app) as cliente:
        criado = cliente.post("/lotes", json={"bos": [_bo(1)]}).json()
        trabalho = _esperar(cliente, criado["id"])
    assert trabalho["estado"] == fila.ERRO
    assert trabalho["motivo"] == "nenhum BO do grafo tem leitura"
    assert trabalho["falhas"] == ["BO-0001: sem resposta gravada: Replay sem cache."]


@pytest.fixture
def com_redes(driver):
    with TestClient(app) as cliente:
        criado = cliente.post("/lotes", json={"bos": [_bo(n) for n in range(1, 7)]}).json()
        assert _esperar(cliente, criado["id"])["estado"] == fila.CONCLUIDO
        yield cliente


@COM_NEO4J
def test_lista_e_abre_bos(com_redes):
    lista = com_redes.get("/bos", params={"por_pagina": 4, "pagina": 2}).json()
    assert (lista["total"], [b["id"] for b in lista["itens"]]) == (6, ["BO-0005", "BO-0006"])
    assert all(b["lido"] and b["rede"] for b in lista["itens"])

    bo = com_redes.get("/bos/BO-0001").json()
    assert bo["texto"] == _bo(1)["texto"] and bo["rede"]
    assert {d["campo"] for d in bo["leitura"]["dados"]} == {"chave_pix", "cpf_mascarado", "telefone"}
    assert {c["id"] for c in bo["citacoes"]} == {"chave:chave1@exemplo.com", "telefone:83991234567"}
    assert com_redes.get("/bos/BO-0404").status_code == 404


@COM_NEO4J
def test_lista_e_abre_redes(com_redes):
    redes = com_redes.get("/redes").json()
    assert sorted(r["bos"] for r in redes) == [3, 3]
    rede = com_redes.get(f"/redes/{redes[0]['id']}").json()
    assert len(rede["bos"]) == 3
    assert rede["identificadores"][0]["bos"] == [b["id"] for b in rede["bos"]]
    da_rede = com_redes.get("/bos", params={"rede": redes[0]["id"]}).json()
    assert [b["id"] for b in da_rede["itens"]] == [b["id"] for b in rede["bos"]]
    assert com_redes.get("/redes/G-999").status_code == 404


@COM_NEO4J
def test_busca_por_chave_telefone_cpf_e_bo(com_redes):
    chave = com_redes.get("/busca", params={"q": "CHAVE0@exemplo.com"}).json()
    assert sorted(b["bo"] for b in chave["bos"]) == ["BO-0002", "BO-0004", "BO-0006"]

    telefone = com_redes.get("/busca", params={"q": "(83) 99123-4567"}).json()
    assert len({b["bo"] for b in telefone["bos"]}) == 6

    cpf = com_redes.get("/busca", params={"q": "123.451"}).json()
    assert cpf["bos"] == []
    assert [b["bo"] for b in cpf["cpf"]["bos"]] == ["BO-0001", "BO-0003", "BO-0005"]
    assert "não prova" in cpf["cpf"]["aviso"]

    bo = com_redes.get("/busca", params={"q": "bo-0002"}).json()
    assert bo["tipo"] == "bo" and bo["bos"][0]["bo"] == "BO-0002"
    assert com_redes.get("/busca", params={"q": "nada"}).json()["bos"] == []


@COM_NEO4J
def test_bo_sigiloso_nao_sai_em_nenhuma_rota(com_redes, driver):
    driver.execute_query("MATCH (b:BO {id: 'BO-0001'}) SET b:Sigiloso")
    assert "BO-0001" not in [b["id"] for b in com_redes.get("/bos").json()["itens"]]
    assert com_redes.get("/bos/BO-0001").status_code == 404
    assert "BO-0001" not in [b["bo"] for b in com_redes.get("/busca", params={"q": "chave1@exemplo.com"}).json()["bos"]]
    assert "BO-0001" not in [b["bo"] for b in com_redes.get("/busca", params={"q": "123.451"}).json()["cpf"]["bos"]]
    assert sorted(r["bos"] for r in com_redes.get("/redes").json()) == [2, 3]


@COM_NEO4J
def test_busca_acha_bo_com_id_de_outro_formato(driver):
    with TestClient(app) as cliente:
        criado = cliente.post("/lotes", json={"bos": [{**_bo(1), "id": "bo-2026-07"}]}).json()
        _esperar(cliente, criado["id"])
        resultado = cliente.get("/busca", params={"q": " bo-2026-07 "}).json()
    assert resultado["tipo"] == "bo" and resultado["bos"][0]["bo"] == "bo-2026-07"


@COM_NEO4J
def test_busca_de_bo_que_nao_existe_nao_vira_cpf_do_meio(driver):
    with TestClient(app) as cliente:
        criado = cliente.post("/lotes", json={"bos": [_bo(1)]}).json()
        _esperar(cliente, criado["id"])
        resultado = cliente.get("/busca", params={"q": "BO-123456"}).json()
    assert resultado == {"q": "BO-123456", "tipo": "bo", "bos": []}


@COM_NEO4J
def test_busca_por_id_de_bo_sem_prefixo_mostra_o_bo_e_os_identificadores(driver):
    with TestClient(app) as cliente:
        criado = cliente.post("/lotes", json={"bos": [{**_bo(1), "id": "83991234567"}]}).json()
        _esperar(cliente, criado["id"])
        resultado = cliente.get("/busca", params={"q": "83991234567"}).json()
    assert resultado["tipo"] == "bo" and [b["bo"] for b in resultado["bos"]] == ["83991234567"]
    assert [b["bo"] for b in resultado["identificador"]["bos"]] == ["83991234567"]


@COM_NEO4J
def test_busca_por_id_de_bo_com_ponto_nao_vira_cpf_do_meio(driver):
    with TestClient(app) as cliente:
        criado = cliente.post("/lotes", json={"bos": [{**_bo(1), "id": "BO-123.451"}]}).json()
        _esperar(cliente, criado["id"])
        resultado = cliente.get("/busca", params={"q": "BO-123.451"}).json()
    assert resultado["tipo"] == "bo" and [b["bo"] for b in resultado["bos"]] == ["BO-123.451"]
    assert "cpf" not in resultado


@COM_NEO4J
def test_busca_por_id_de_bo_com_digitos_de_telefone_nao_procura_o_telefone(driver):
    with TestClient(app) as cliente:
        criado = cliente.post("/lotes", json={"bos": [_bo(1), {**_bo(2), "id": "BO-83991234567"}]}).json()
        _esperar(cliente, criado["id"])
        resultado = cliente.get("/busca", params={"q": "BO-83991234567"}).json()
    assert resultado == {"q": "BO-83991234567", "tipo": "bo", "bos": [{"bo": "BO-83991234567", "rede": resultado["bos"][0]["rede"]}]}


@COM_NEO4J
def test_busca_por_email_que_comeca_com_bo_procura_a_chave(driver):
    bo = {**_bo(1), "texto": "Paguei no pix bo-pagamentos@exemplo.com e o golpista sumiu."}
    with TestClient(app) as cliente:
        criado = cliente.post("/lotes", json={"bos": [bo]}).json()
        _esperar(cliente, criado["id"])
        resultado = cliente.get("/busca", params={"q": "bo-pagamentos@exemplo.com"}).json()
    assert resultado["tipo"] == "identificador"
    assert {"tipo": "chave", "id": "chave:bo-pagamentos@exemplo.com"} in resultado["procurados"]


@COM_NEO4J
def test_busca_por_email_que_tambem_e_id_de_bo_mostra_o_bo_e_a_chave(driver):
    chave = "bo-pagamentos@exemplo.com"
    citando = {**_bo(1), "texto": f"Paguei no pix {chave} e o golpista sumiu."}
    with TestClient(app) as cliente:
        criado = cliente.post("/lotes", json={"bos": [citando, {**_bo(2), "id": chave}]}).json()
        _esperar(cliente, criado["id"])
        resultado = cliente.get("/busca", params={"q": chave}).json()
    assert resultado["tipo"] == "bo" and [b["bo"] for b in resultado["bos"]] == [chave]
    assert {"tipo": "chave", "id": f"chave:{chave}"} in resultado["identificador"]["procurados"]
