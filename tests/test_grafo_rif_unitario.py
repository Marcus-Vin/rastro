import pytest

from rastro.policia import grafo


@pytest.mark.parametrize(("uri", "opcao", "esperado"), [
    (None, None, False),
    (None, "1", False),
    ("   ", "1", False),
    ("bolt://localhost:7687", None, False),
    ("bolt://localhost:7687", "true", False),
    ("bolt://localhost:7687", "1", True),
])
def test_rif_habilitado_exige_uri_e_opcao_explicita(monkeypatch, uri, opcao, esperado):
    for variavel, valor in (("NEO4J_URI", uri), ("RASTRO_NEO4J_RIF", opcao)):
        if valor is None:
            monkeypatch.delenv(variavel, raising=False)
        else:
            monkeypatch.setenv(variavel, valor)
    assert grafo.rif_habilitado() is esperado


class _Transacao:
    def __init__(self):
        self.parametros = {}

    def run(self, _consulta, **params):
        self.parametros.update(params)


def test_ingerir_rif_prepara_linhas_do_cypher_sem_neo4j():
    pessoa = "pessoa:MARCOS SILVA LIMA|123456"
    conta = "conta:AUR-0001-0045123-9"
    outra = "conta:AUR-0002-0045123-9"
    central = "conta:LIT-0002-0099881-1"
    chave = "chave:83991234567"
    rif_id = "RIF-0001"
    reforco = {"achado": "reforco", "origem": "rede", "bos": ["BO-0001", "BO-0004"],
               "papel": "titular", "rif_id": rif_id}
    pista = {**reforco, "achado": "pista_nova", "origem": "veio do RIF", "bos": []}
    rif = {
        "rif_id": rif_id, "pedido_id": "SEIC-0001", "aviso": "Uso restrito",
        "bos": ["BO-0001", "BO-0004"],
        "nos": [{"id": pessoa, "tipo": "pessoa", **reforco},
                {"id": conta, "tipo": "conta", **reforco},
                {"id": outra, "tipo": "conta", **pista},
                {"id": central, "tipo": "conta", **pista, "papel": "contraparte"},
                {"id": chave, "tipo": "chave", **reforco}],
        "titulares": [{"pessoa": pessoa, "conta": conta}],
        "fluxos": [{"de": origem, "para": central, "valor": 200.0, "hipotese": True} for origem in (conta, outra)],
        "travas": [{"tipo": "homonimo", "pessoa": pessoa, "bo": "BO-0004", "motivo": "CPF diferente"}],
    }
    tx = _Transacao()

    grafo._ingerir_rif(tx, rif)

    params = tx.parametros
    assert params["id"] == rif_id and params["pedido"] == rif["pedido_id"] and params["bos"] == rif["bos"]
    assert params["pessoas"] == [
        {**rif["nos"][0], "nome": "MARCOS SILVA LIMA", "cpf_meio": "123456", "bos": ["BO-0001"]}
    ]
    identificadores = {no["id"]: no for no in params["identificadores"]}
    assert identificadores[conta] == {**rif["nos"][1], "campo": "conta", "valor": conta[6:], "banco": "AUR"}
    assert identificadores[chave] == {**rif["nos"][4], "campo": "chave_pix", "valor": chave[6:], "banco": None}
    assert params["titulares"] == [{"pessoa": pessoa, "conta": conta, "achado": "reforco"}]
    assert params["fluxos"] == [
        {**fluxo, "valor": None, "achado": "pista_nova"} for fluxo in rif["fluxos"]
    ]
    assert params["travas"] == rif["travas"]
