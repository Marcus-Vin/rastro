"""Testes da etapa 5: entrada em formato genérico (CSV, JSON, JSONL, XLSX e texto livre).

Os testes sem Neo4j rodam sempre; os marcados com @COM_NEO4J só rodam com NEO4J_URI definido
e limpam os nós de teste (BO, Identificador, Rede, Trabalho, Envio).
"""

import io
import json
import os
import re
import time
from datetime import date

import openpyxl
import pytest
from fastapi.testclient import TestClient

import rastro.policia
from api import entrada, fila
from api.app import app
from rastro.policia import grafo

COM_NEO4J = pytest.mark.skipif(not os.environ.get("NEO4J_URI", "").strip(), reason="NEO4J_URI não definido")


def _xlsx_bytes(cabecalho: list[str], linhas: list[list]) -> bytes:
    wb = openpyxl.Workbook()
    aba = wb.active
    aba.append(cabecalho)
    for linha in linhas:
        aba.append(linha)
    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


def _dado(campo, original, padronizado, trecho, papel="golpista"):
    return {
        "campo": campo, "valor_original": original, "papel": papel, "trecho": trecho,
        "fonte": "texto", "padronizado": padronizado, "aceito": True, "motivo": "",
    }


def _ler_bo_falso(bo: dict, forcar_ao_vivo: bool = False) -> dict:
    chave_m = re.search(r"\S+@exemplo\.com", bo["texto"])
    dados = []
    if chave_m:
        chave = chave_m.group()
        dados.append(_dado("chave_pix", chave, chave, chave))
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

def test_analisar_csv_com_ponto_e_virgula_e_colunas_diferentes(monkeypatch):
    monkeypatch.delenv("NEO4J_URI", raising=False)
    csv_texto = (
        "\ufeffcodigo_ocorrencia;unidade_policial;dt_fato;narrativa_vitima;observacao_extra\n"
        "OC-10;1a DP;14/10/2026;Paguei pix para golpista@exemplo.com;nota\n"
        "OC-11;2a DP;15/10/2026;;sem texto\n"
    ).encode("utf-8")

    with TestClient(app) as cliente:
        resp = cliente.post(
            "/envios/analisar",
            files={"arquivo": ("boletins.csv", csv_texto, "text/csv")},
        )

    assert resp.status_code == 200
    corpo = resp.json()
    assert corpo["formato"] == "csv"
    assert corpo["total"] == 2
    assert corpo["mapa_sugerido"] == {
        "id": "codigo_ocorrencia",
        "delegacia": "unidade_policial",
        "registrado_em": "dt_fato",
        "texto": "narrativa_vitima",
        "anexos": None,
    }
    assert corpo["nao_mapeadas"] == ["observacao_extra"]
    assert corpo["faltando"] == []
    assert corpo["previa"]["aceitos"] == 1
    assert corpo["previa"]["recusados"] == 1
    assert corpo["previa"]["erros"][0]["linha"] == 3
    assert "texto" in corpo["previa"]["erros"][0]["motivo"]


def test_analisar_csv_com_mapa_explicito_para_colunas_arbitrarias(monkeypatch):
    monkeypatch.delenv("NEO4J_URI", raising=False)
    csv_bytes = (
        "col_a,col_b,col_c,col_d\n"
        "X-1,DP Sul,2026-10-14,Relato do golpe\n"
    ).encode("utf-8")
    mapa = {"id": "col_a", "delegacia": "col_b", "registrado_em": "col_c", "texto": "col_d"}

    with TestClient(app) as cliente:
        sem_mapa = cliente.post("/envios/analisar", files={"arquivo": ("x.csv", csv_bytes, "text/csv")}).json()
        assert set(sem_mapa["faltando"]) == {"id", "delegacia", "registrado_em", "texto"}
        assert sem_mapa["previa"]["aceitos"] == 0

        com_mapa = cliente.post(
            "/envios/analisar",
            files={"arquivo": ("x.csv", csv_bytes, "text/csv")},
            data={"mapa": json.dumps(mapa)},
        ).json()
        assert com_mapa["faltando"] == []
        assert com_mapa["previa"]["aceitos"] == 1
        assert com_mapa["previa"]["recusados"] == 0


def test_ler_e_validar_json_lista_envelope_e_objeto_unico():
    envelope = json.dumps({
        "itens": [
            {"numero_bo": "BO-1", "dp": "1a DP", "data": "14/10/2026", "relato": "Pix no golpe"},
            {"numero_bo": "BO-1", "dp": "1a DP", "data": "14/10/2026", "relato": "Repetido"},
        ]
    }, ensure_ascii=False).encode("utf-8")
    lida = entrada.ler_entrada(envelope, nome_arquivo="lote.json")
    assert lida.formato == "json"
    mapa, _ = entrada.sugerir_mapa(lida.colunas)
    aceitos, recusados, _ = entrada.validar_registros(lida, mapa)
    assert len(aceitos) == 1
    assert aceitos[0].registrado_em == "2026-10-14"
    assert len(recusados) == 1
    assert "repetido" in recusados[0]["motivo"]

    unico = json.dumps({"id": "BO-9", "delegacia": "DP", "registrado_em": "2026-10-14", "texto": "Um relato"}).encode()
    lida_unico = entrada.ler_entrada(unico)
    assert lida_unico.formato == "json"
    assert len(lida_unico.linhas) == 1


def test_ler_jsonl_isola_linha_invalida_e_mantem_validas():
    conteudo = (
        '{"id": "BO-1", "delegacia": "DP", "registrado_em": "2026-10-14", "texto": "Ok"}\n'
        '{linha quebrada\n'
        '{"id": "BO-2", "delegacia": "DP", "registrado_em": "2026-10-15", "texto": "Ok 2"}\n'
    ).encode("utf-8")
    lida = entrada.ler_entrada(conteudo, nome_arquivo="dados.jsonl")
    mapa, _ = entrada.sugerir_mapa(lida.colunas)
    aceitos, recusados, _ = entrada.validar_registros(lida, mapa)
    assert [b.id for b in aceitos] == ["BO-1", "BO-2"]
    assert len(recusados) == 1
    assert recusados[0]["linha"] == 2


def test_ler_xlsx_com_data_e_anexos():
    anexo_json = json.dumps([{"tipo": "comprovante_pix", "texto": "Chave a@exemplo.com"}])
    xlsx = _xlsx_bytes(
        ["Num BO", "Delegacia", "Data Registro", "Histórico", "Anexos"],
        [
            ["BO-X1", "3a DP", date(2026, 10, 20), "Transferi pix ao golpista", anexo_json],
            ["BO-X2", "3a DP", date(2026, 10, 21), "Anexo inválido", "nao-e-json"],
        ],
    )
    lida = entrada.ler_entrada(xlsx, nome_arquivo="ocorrencias.xlsx")
    assert lida.formato == "xlsx"
    mapa, _ = entrada.sugerir_mapa(lida.colunas)
    aceitos, recusados, _ = entrada.validar_registros(lida, mapa)
    assert len(aceitos) == 1
    assert aceitos[0].id == "BO-X1"
    assert aceitos[0].registrado_em == "2026-10-20"
    assert len(aceitos[0].anexos) == 1
    assert len(recusados) == 1
    assert recusados[0]["linha"] == 3


def test_texto_livre_gera_id_deterministico_e_aceita_padroes():
    relato = "Transferi R$ 1.500 no pix para golpista@exemplo.com."
    lida1 = entrada.ler_entrada(relato.encode("utf-8"))
    lida2 = entrada.ler_entrada(relato.encode("utf-8"))
    assert lida1.formato == "texto"
    mapa, _ = entrada.sugerir_mapa(lida1.colunas)
    aceitos1, rec1, _ = entrada.validar_registros(lida1, mapa, delegacia_padrao="DP Digital", registrado_em_padrao="14/10/2026")
    aceitos2, rec2, _ = entrada.validar_registros(lida2, mapa, delegacia_padrao="DP Digital", registrado_em_padrao="14/10/2026")
    assert rec1 == [] and rec2 == []
    assert aceitos1[0].id == aceitos2[0].id
    assert aceitos1[0].id.startswith("BO-TXT-")
    assert aceitos1[0].delegacia == "DP Digital"
    assert aceitos1[0].registrado_em == "2026-10-14"


def test_erros_de_entrada_e_rotas_sem_neo4j(monkeypatch):
    monkeypatch.delenv("NEO4J_URI", raising=False)
    with TestClient(app) as cliente:
        assert cliente.post("/envios/analisar").status_code == 400
        assert cliente.post("/envios/analisar", data={"texto": "oi", "mapa": "invalido"}).status_code == 400
        assert cliente.post(
            "/envios/analisar",
            data={"texto": "oi", "mapa": json.dumps({"campo_que_nao_existe": "texto"})},
        ).status_code == 400
        assert cliente.post(
            "/envios/analisar",
            data={"texto": "oi", "mapa": json.dumps({"texto": "coluna_inexistente"})},
        ).status_code == 400
        assert cliente.post("/envios", data={"texto": "relato válido"}).status_code == 503
        assert cliente.get("/envios").status_code == 503
        assert cliente.get("/envios/qualquer").status_code == 503


def test_recusa_cabecalho_repetido_celulas_extras_e_xlsx_descomprimido_excessivo(monkeypatch):
    with pytest.raises(ValueError, match="repetidas"):
        entrada.ler_entrada(b"id,texto,texto\n1,a,b\n", nome_arquivo="dup.csv")

    xlsx_dup = _xlsx_bytes(["id", "texto", "texto"], [["1", "a", "b"]])
    with pytest.raises(ValueError, match="repetidas"):
        entrada.ler_entrada(xlsx_dup, nome_arquivo="dup.xlsx")

    csv_extra = (
        "id,delegacia,registrado_em,texto\n"
        "BO-1,DP,2026-10-14,Relato normal\n"
        "BO-2,DP,2026-10-14,Relato com, virgula solta\n"
    ).encode("utf-8")
    lida = entrada.ler_entrada(csv_extra, nome_arquivo="extra.csv")
    mapa, _ = entrada.sugerir_mapa(lida.colunas)
    aceitos, recusados, _ = entrada.validar_registros(lida, mapa)
    assert [b.id for b in aceitos] == ["BO-1"]
    assert len(recusados) == 1
    assert recusados[0]["linha"] == 3
    assert "colunas" in recusados[0]["motivo"]

    monkeypatch.setattr(entrada, "MAX_XLSX_DESCOMPRIMIDO", 10)
    xlsx_ok = _xlsx_bytes(["id", "texto"], [["1", "a"]])
    with pytest.raises(ValueError, match="descomprimido"):
        entrada.ler_entrada(xlsx_ok, nome_arquivo="bomba.xlsx")


# ---------------- testes com Neo4j ----------------

@pytest.fixture
def driver(monkeypatch):
    monkeypatch.setattr(rastro.policia, "ler_bo", _ler_bo_falso, raising=False)
    monkeypatch.setenv("RASTRO_MODO", "replay")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with grafo.conectar() as d:
        for rotulo in (*grafo.ROTULOS_DO_P2, "Rede", "Trabalho", "Envio"):
            d.execute_query(f"MATCH (n:{rotulo}) DETACH DELETE n")
        try:
            yield d
        finally:
            for rotulo in (*grafo.ROTULOS_DO_P2, "Rede", "Trabalho", "Envio"):
                d.execute_query(f"MATCH (n:{rotulo}) DETACH DELETE n")


@COM_NEO4J
def test_csv_com_colunas_diferentes_entra_grava_envio_e_processa_na_fila(driver):
    csv_bytes = (
        "codigo;dp;dt_ocorrencia;narrativa\n"
        "CSV-1;1a DP;14/10/2026;Enviei pix para chave0@exemplo.com\n"
        "CSV-2;1a DP;15/10/2026;Tambem enviei para chave0@exemplo.com\n"
        "CSV-3;1a DP;16/10/2026;\n"
    ).encode("utf-8")
    mapa = {"id": "codigo", "delegacia": "dp", "registrado_em": "dt_ocorrencia", "texto": "narrativa"}

    with TestClient(app) as cliente:
        resp = cliente.post(
            "/envios",
            files={"arquivo": ("relatos.csv", csv_bytes, "text/csv")},
            data={"mapa": json.dumps(mapa), "enviado_por": "investigador@dp"},
        )
        assert resp.status_code == 202
        corpo = resp.json()
        envio = corpo["envio"]
        trabalho = corpo["trabalho"]

        assert envio["formato"] == "csv"
        assert envio["enviado_por"] == "investigador@dp"
        assert (envio["total"], envio["aceitos"], envio["recusados"]) == (3, 2, 1)
        assert envio["bos"] == ["CSV-1", "CSV-2"]
        assert envio["erros"][0]["linha"] == 4
        assert envio["trabalho_id"] == trabalho["id"]

        concluido = _esperar(cliente, trabalho["id"])
        assert concluido["estado"] == fila.CONCLUIDO
        assert concluido["redes"] == 1

        lista = cliente.get("/envios").json()
        assert len(lista) == 1 and lista[0]["id"] == envio["id"]
        detalhe = cliente.get(f"/envios/{envio['id']}").json()
        assert detalhe["bos"] == ["CSV-1", "CSV-2"]
        assert cliente.get("/envios/nao-existe").status_code == 404

    relacoes = driver.execute_query(
        "MATCH (b:BO)-[:VEIO_DE]->(e:Envio {id: $id}) RETURN collect(b.id) AS bos",
        id=envio["id"],
    ).records[0]["bos"]
    assert sorted(relacoes) == ["CSV-1", "CSV-2"]


@COM_NEO4J
def test_reenvio_identico_nao_duplica_bo_e_divergente_vai_para_recusados(driver):
    csv1 = (
        "id,delegacia,registrado_em,texto\n"
        "DUP-1,DP,2026-10-14,Paguei chave1@exemplo.com\n"
    ).encode("utf-8")
    csv_divergente = (
        "id,delegacia,registrado_em,texto\n"
        "DUP-1,DP,2026-10-14,OUTRO TEXTO DIFERENTE\n"
        "DUP-2,DP,2026-10-15,Paguei chave1@exemplo.com\n"
    ).encode("utf-8")

    with TestClient(app) as cliente:
        r1 = cliente.post("/envios", files={"arquivo": ("a.csv", csv1, "text/csv")})
        assert r1.status_code == 202
        _esperar(cliente, r1.json()["trabalho"]["id"])

        # reenvio idêntico: não duplica nó :BO
        r2 = cliente.post("/envios", files={"arquivo": ("a.csv", csv1, "text/csv")})
        assert r2.status_code == 202
        _esperar(cliente, r2.json()["trabalho"]["id"])
        assert driver.execute_query("MATCH (b:BO {id: 'DUP-1'}) RETURN count(b) AS n").records[0]["n"] == 1

        # divergente: DUP-1 recusado sem sobrescrever, DUP-2 aceito
        r3 = cliente.post("/envios", files={"arquivo": ("b.csv", csv_divergente, "text/csv")})
        assert r3.status_code == 202
        envio3 = r3.json()["envio"]
        assert envio3["bos"] == ["DUP-2"]
        assert envio3["recusados"] == 1
        assert envio3["erros"][0]["linha"] == 2
        assert "outro conteúdo" in envio3["erros"][0]["motivo"]
        _esperar(cliente, r3.json()["trabalho"]["id"])

    texto_salvo = driver.execute_query("MATCH (b:BO {id: 'DUP-1'}) RETURN b.texto AS t").records[0]["t"]
    assert texto_salvo == "Paguei chave1@exemplo.com"


@COM_NEO4J
def test_envio_com_todas_linhas_invalidas_nao_cria_trabalho(driver):
    csv_invalido = "id,delegacia,registrado_em,texto\n,DP,2026-10-14,Sem id\n".encode("utf-8")
    with TestClient(app) as cliente:
        resp = cliente.post("/envios", files={"arquivo": ("ruim.csv", csv_invalido, "text/csv")})
        assert resp.status_code == 200
        corpo = resp.json()
        assert corpo["trabalho"] is None
        assert corpo["envio"]["aceitos"] == 0
        assert corpo["envio"]["recusados"] == 1
    assert driver.execute_query("MATCH (t:Trabalho) RETURN count(t) AS n").records[0]["n"] == 0


@COM_NEO4J
def test_xlsx_e_texto_livre_entram_de_ponta_a_ponta(driver):
    xlsx = _xlsx_bytes(
        ["BO", "DP", "Data", "Relato"],
        [["XLS-1", "1a DP", date(2026, 10, 14), "Transferi para chave9@exemplo.com"]],
    )
    with TestClient(app) as cliente:
        r_xlsx = cliente.post("/envios", files={"arquivo": ("planilha.xlsx", xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
        assert r_xlsx.status_code == 202
        assert _esperar(cliente, r_xlsx.json()["trabalho"]["id"])["estado"] == fila.CONCLUIDO

        r_txt = cliente.post("/envios", data={"texto": "Paguei pix para chave9@exemplo.com no golpe.", "delegacia": "DP Online"})
        assert r_txt.status_code == 202
        trabalho = _esperar(cliente, r_txt.json()["trabalho"]["id"])
        assert trabalho["estado"] == fila.CONCLUIDO
        assert trabalho["redes"] == 1
