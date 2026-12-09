"""O agente do grafo lendo do Neo4j: sigilo do RIF e igualdade com o grafo em memória.

Só roda com NEO4J_URI definido. Atenção: apaga os nós :BO, :Identificador, :RIF e
:Pessoa do banco apontado; use um Neo4j local descartável.
"""

import json
import os

import pytest

from rastro.policia import agente, grafo
from rastro.policia import redes
from tests.test_agente_ferramentas import ITENS, TEXTOS, bo, dado, memoria_de

pytestmark = pytest.mark.skipif(not os.environ.get("NEO4J_URI", "").strip(), reason="NEO4J_URI não definido")


def montar_redes(itens):
    """O `montar_redes` gravando no Neo4j apontado, como a esteira faz."""
    from rastro.policia import grafo as _grafo

    with _grafo.conectar() as d:
        return redes.montar_redes(itens, driver=d)


CHAVE = "chave:83991234567"
LARANJA = "conta:AUR-0001-0045123-9"
CENTRAL_DO_RIF = "conta:LIT-0002-0099881-1"
TITULAR = "pessoa:MARCOS SILVA LIMA|123456"
# O BO-0001 e o BO-0006 citam a conta que também está no RIF.
COM_CONTA = [*ITENS, bo(6, dado("conta", LARANJA.split(":", 1)[1]))]
COM_CONTA[0] = {**ITENS[0], "dados": [*ITENS[0]["dados"], dado("conta", LARANJA.split(":", 1)[1])]}

RIF = {
    "rif_id": "RIF-0001", "pedido_id": "SEIC-0001", "rede": "G-1", "bos": ["BO-0001", "BO-0002"],
    "aviso": "Relatório de inteligência. Não é prova.",
    "nos": [
        {"id": LARANJA, "tipo": "conta", "papel": "titular", "achado": "reforco",
         "origem": "rede", "rif_id": "RIF-0001", "bos": ["BO-0001"]},
        {"id": CENTRAL_DO_RIF, "tipo": "conta", "papel": "contraparte", "achado": "pista_nova",
         "origem": "veio do RIF", "rif_id": "RIF-0001", "bos": []},
        {"id": CHAVE, "tipo": "chave", "papel": "titular", "achado": "reforco",
         "origem": "rede", "rif_id": "RIF-0001", "bos": ["BO-0001", "BO-0002"]},
        {"id": TITULAR, "tipo": "pessoa", "papel": "titular", "achado": "reforco",
         "origem": "rede", "rif_id": "RIF-0001", "bos": ["BO-0001"]},
    ],
    "titulares": [{"pessoa": TITULAR, "conta": LARANJA}],
    "fluxos": [{"de": LARANJA, "para": CENTRAL_DO_RIF, "valor": 29800.0, "hipotese": False}],
    "travas": [],
}


@pytest.fixture
def driver(monkeypatch):
    monkeypatch.setenv("RASTRO_NEO4J_RIF", "1")
    limpar = "MATCH (n) WHERE n:BO OR n:Identificador OR n:RIF OR n:Pessoa DETACH DELETE n"
    with grafo.conectar() as d:
        d.execute_query(limpar)
        try:
            montar_redes(COM_CONTA)
            grafo.gravar_rifs(d, [RIF])
            yield d
        finally:
            d.execute_query(limpar)


def _as_duas(driver):
    memoria = memoria_de(COM_CONTA)
    return agente.Ferramentas(memoria, TEXTOS), agente.Ferramentas(memoria, TEXTOS, grafo=agente.GrafoNeo4j(driver))


CONSULTAS = [
    ("buscar_identificador", {"tipo": "chave", "valor": "83991234567"}),
    ("buscar_identificador", {"tipo": "conta", "valor": LARANJA.split(":", 1)[1]}),
    ("buscar_identificador", {"tipo": "conta", "valor": CENTRAL_DO_RIF.split(":", 1)[1]}),
    ("buscar_identificador", {"tipo": "telefone", "valor": "08007210000"}),
    ("buscar_cpf", {"cpf": "123.456"}),
    ("vizinhanca", {"ponto": "BO-0001", "saltos": 1}),
    ("vizinhanca", {"ponto": "BO-0001", "saltos": 2}),
    ("vizinhanca", {"ponto": LARANJA, "saltos": 2}),
    ("vizinhanca", {"ponto": CENTRAL_DO_RIF, "saltos": 2}),
    ("vizinhanca", {"ponto": "RIF-0001", "saltos": 2}),
    ("vizinhanca", {"ponto": TITULAR, "saltos": 2}),
    ("travas_de", {"bo_id": "BO-0001"}),
    ("travas_de", {"bo_id": "BO-0003"}),
]


def test_o_banco_tem_mesmo_o_rif_e_a_conta_do_bo_ficou_sigilosa(driver):
    with driver.session() as sessao:
        rotulos = sessao.run("MATCH (n {id: $id}) RETURN labels(n) AS r", id=LARANJA).single()["r"]
        caminho = sessao.run("MATCH (:BO {id: 'BO-0001'})-[:CITA]->(:Conta {id: $a})-[r]->(c {id: $b}) "
                             "RETURN type(r) AS tipo", a=LARANJA, b=CENTRAL_DO_RIF).data()
    assert "Sigiloso" in rotulos
    assert caminho  # sem filtro, 2 saltos a partir do BO chegam à conta que só o RIF conhece


@pytest.mark.parametrize("nome, entrada", CONSULTAS)
def test_neo4j_e_memoria_respondem_igual(driver, nome, entrada):
    em_memoria, no_banco = _as_duas(driver)
    assert no_banco.executar(nome, entrada) == em_memoria.executar(nome, entrada)


def test_resumo_da_rede_e_igual_nas_duas_fontes(driver):
    em_memoria, no_banco = _as_duas(driver)
    rede = em_memoria.buscar_identificador("chave", "83991234567")["redes"][0]
    assert no_banco.resumo_rede(rede) == em_memoria.resumo_rede(rede)


def test_nenhuma_consulta_devolve_dado_que_so_o_rif_tem(driver):
    _, no_banco = _as_duas(driver)
    rede = no_banco.buscar_identificador("chave", "83991234567")["redes"][0]
    pares = [(entrada, no_banco.executar(nome, entrada)) for nome, entrada in CONSULTAS]
    pares.append(({"rede_id": rede}, no_banco.resumo_rede(rede)))
    for entrada, saida in pares:
        pergunta, texto = json.dumps(entrada, ensure_ascii=False), json.dumps(saida, ensure_ascii=False)
        for proibido in (CENTRAL_DO_RIF, "RIF-0001", "SEIC-0001", "pessoa:", "29800", "veio do RIF",
                         "pista_nova", "reforco", "Sigiloso"):
            # a ferramenta repete o ponto consultado; fora isso, nada do RIF aparece
            perguntado = (proibido.rpartition(":")[2] or proibido) in pergunta
            assert perguntado or proibido not in texto
    for ponto in (CENTRAL_DO_RIF, "RIF-0001", TITULAR):
        vazio = no_banco.vizinhanca(ponto, 2)
        assert vazio["bos"] == [] and vazio["identificadores"] == []
    assert no_banco.buscar_identificador("conta", CENTRAL_DO_RIF.split(":", 1)[1])["citacoes"] == []
    # a conta que o BO cita continua visível, só com o que a polícia já sabia
    conta = no_banco.buscar_identificador("conta", LARANJA.split(":", 1)[1])
    assert sorted(c["bo"] for c in conta["citacoes"]) == ["BO-0001", "BO-0006"]
    assert set(conta["citacoes"][0]) == {"bo", "rede", "id", "campo", "generico", "comprovado", "trecho"}
