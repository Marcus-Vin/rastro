"""A API da etapa 1: esquema, rota de saúde e carga dos BOs.

Os testes com Neo4j só rodam com NEO4J_URI definido e apagam os :BO do banco apontado.
"""

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api import carga, esquema
from api.app import app

COM_NEO4J = pytest.mark.skipif(not os.environ.get("NEO4J_URI", "").strip(), reason="NEO4J_URI não definido")


def test_o_esquema_tem_nome_em_cada_comando_e_nenhum_repetido():
    nomes = esquema.nomes()
    assert len(nomes) == len(esquema.comandos()) == len(set(nomes))
    assert {"rastro_p2_bo_id", "rastro_p2_identificador_id", "rastro_trabalho_estado"} <= set(nomes)


def test_o_esquema_so_tem_restricao_simples():
    # as compostas (NODE KEY, IS NOT NULL) são do Enterprise e quebram no AuraDB Free
    assert all("NODE KEY" not in c and "NOT NULL" not in c for c in esquema.comandos())


def test_comando_do_esquema_sem_nome_e_recusado(tmp_path):
    sem_nome = tmp_path / "e.cypher"
    sem_nome.write_text("CREATE CONSTRAINT IF NOT EXISTS FOR (n:BO) REQUIRE n.id IS UNIQUE;", encoding="utf-8")
    with pytest.raises(ValueError):
        esquema.nomes(sem_nome)


def test_a_saude_sem_neo4j_responde_503(monkeypatch):
    monkeypatch.delenv("NEO4J_URI", raising=False)
    with TestClient(app) as cliente:
        resposta = cliente.get("/saude")
    assert resposta.status_code == 503
    assert resposta.json() == {"ok": False, "neo4j": "NEO4J_URI não definido"}


def test_a_saude_com_o_neo4j_fora_nao_mostra_o_endereco(monkeypatch):
    monkeypatch.setenv("NEO4J_URI", "bolt://127.0.0.1:1")
    with TestClient(app) as cliente:
        resposta = cliente.get("/saude")
    assert resposta.status_code == 503
    assert resposta.json()["ok"] is False
    assert "127.0.0.1" not in resposta.text


def test_le_os_200_bos_do_corpus_no_formato_de_modelos():
    bos = carga.ler_bos()
    assert len(bos) == 200
    assert bos[0].id == "BO-0001"


def test_bo_fora_do_formato_para_a_carga_com_a_linha(tmp_path):
    (tmp_path / "bos.jsonl").write_text('{"id": "BO-0001"}\n', encoding="utf-8")
    with pytest.raises(ValueError, match="linha 1"):
        carga.ler_bos(tmp_path)


def test_bo_repetido_para_a_carga(tmp_path):
    linha = '{"id": "BO-0001", "delegacia": "DP", "registrado_em": "2026-10-14", "texto": "x"}\n'
    (tmp_path / "bos.jsonl").write_text(linha * 2, encoding="utf-8")
    with pytest.raises(ValueError, match="repetido"):
        carga.ler_bos(tmp_path)


@pytest.fixture
def driver():
    from rastro.policia import grafo

    with grafo.conectar() as d:
        d.execute_query("MATCH (n:BO) DETACH DELETE n")
        try:
            yield d
        finally:
            d.execute_query("MATCH (n:BO) DETACH DELETE n")


def _contar(driver):
    registro = driver.execute_query(
        "MATCH (n) WITH count(n) AS nos OPTIONAL MATCH ()-[r]->() RETURN nos, count(r) AS relacoes"
    ).records[0]
    return registro["nos"], registro["relacoes"]


@COM_NEO4J
def test_a_saude_com_neo4j_aplica_o_esquema(driver):
    for nome in esquema.nomes():
        if nome.startswith("rastro_") and not nome.startswith("rastro_p2_"):
            tipo = "INDEX" if nome == "rastro_trabalho_estado" else "CONSTRAINT"
            driver.execute_query(f"DROP {tipo} {nome} IF EXISTS")
    assert esquema.faltando(driver)
    with TestClient(app) as cliente:
        resposta = cliente.get("/saude")
    assert resposta.status_code == 200
    assert resposta.json() == {"ok": True, "neo4j": "no ar", "esquema_faltando": []}


@COM_NEO4J
def test_a_carga_poe_os_200_bos_e_repetir_nao_muda_nada(driver):
    assert carga.carregar(driver, carga.ler_bos()) == 200
    antes = _contar(driver)
    assert carga.carregar(driver, carga.ler_bos()) == 0
    assert _contar(driver) == antes
    registro = driver.execute_query(
        "MATCH (b:BO) RETURN count(b) AS n, count(DISTINCT b.id) AS ids, "
        "sum(size(b.anexos_tipos)) AS anexos, collect(DISTINCT b.origem) AS origens"
    ).records[0]
    assert (registro["n"], registro["ids"], registro["origens"]) == (200, 200, [carga.ORIGEM])
    assert registro["anexos"] == sum(len(bo.anexos) for bo in carga.ler_bos())


@COM_NEO4J
def test_a_carga_nao_troca_um_bo_de_outro_corpus(driver):
    carga.carregar(driver, carga.ler_bos())
    antes = _contar(driver)
    with pytest.raises(ValueError, match="BO-0001"):
        carga.carregar(driver, carga.ler_bos(carga.DADOS / "exemplo"))
    texto = driver.execute_query("MATCH (b:BO {id: 'BO-0001'}) RETURN b.texto AS t").records[0]["t"]
    assert texto == carga.ler_bos()[0].texto
    assert _contar(driver) == antes


@COM_NEO4J
def test_a_carga_guarda_o_bo_como_esta_no_corpus(driver):
    bo = carga.ler_bos()[0]
    carga.carregar(driver, [bo])
    gravado = driver.execute_query("MATCH (b:BO {id: $id}) RETURN b", id=bo.id).records[0]["b"]
    assert (gravado["texto"], gravado["delegacia"], gravado["registrado_em"]) == (bo.texto, bo.delegacia,
                                                                                  bo.registrado_em)
    assert list(zip(gravado["anexos_tipos"], gravado["anexos_textos"])) == [(a.tipo, a.texto) for a in bo.anexos]


@COM_NEO4J
def test_a_carga_so_le_os_bos_de_dados(driver, monkeypatch, capsys):
    lidos = []
    abrir = Path.open

    def registrar(self, *args, **kwargs):
        lidos.append(Path(self).resolve())
        return abrir(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", registrar)
    carga.main(["--dados", str(carga.DADOS)])
    assert "200 BOs no grafo" in capsys.readouterr().out
    assert {p.name for p in lidos if p.is_relative_to(carga.DADOS.resolve())} == {"bos.jsonl"}


@COM_NEO4J
def test_carga_com_um_bo_divergente_nao_grava_nenhum(driver):
    novo = carga.ler_bos()[1]
    carga.carregar(driver, [carga.ler_bos()[0]])
    divergente = carga.ler_bos()[0].model_copy(update={"texto": "outro texto"})
    with pytest.raises(ValueError, match="BO-0001"):
        carga.carregar(driver, [divergente, novo])
    assert driver.execute_query("MATCH (b:BO {id: $id}) RETURN count(b) AS n", id=novo.id).records[0]["n"] == 0


@COM_NEO4J
def test_dois_envios_do_mesmo_bo_novo_com_conteudos_diferentes_so_um_passa(driver):
    import threading

    bo = carga.ler_bos()[0]
    versoes = [bo, bo.model_copy(update={"texto": "outro texto"})]
    largada = threading.Barrier(2)
    erros = []

    def enviar(versao):
        largada.wait()
        try:
            carga.carregar(driver, [versao])
        except ValueError as erro:
            erros.append(erro)

    threads = [threading.Thread(target=enviar, args=(v,)) for v in versoes]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(erros) == 1
    texto = driver.execute_query("MATCH (b:BO {id: $id}) RETURN b.texto AS t", id=bo.id).records[0]["t"]
    assert texto in (bo.texto, "outro texto")
