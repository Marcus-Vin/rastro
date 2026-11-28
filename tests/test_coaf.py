import json
from pathlib import Path

import pytest

from rastro.coaf import pedir_rif, receber_comunicacao, simulado
from rastro.coaf import log

EXEMPLO = Path(__file__).resolve().parents[1] / "dados" / "exemplo" / "coaf_comunicacoes.jsonl"
CONTA_A = "AUR-0001-0045123-9"
CONTA_B = "LIT-0002-0099881-1"
CENTRAL = "SER-0003-0077001-4"
FORA_DA_REDE = "LIT-0011-0031870-4"


@pytest.fixture(autouse=True)
def base_exemplo(monkeypatch, tmp_path):
    monkeypatch.setattr(simulado, "HISTORICO", EXEMPLO)
    monkeypatch.setattr(simulado, "RIFS_PRONTOS", tmp_path / "rifs.jsonl")
    monkeypatch.setattr(simulado, "RECEBIDAS", tmp_path / "recebidas.jsonl")
    monkeypatch.setattr(log, "ARQUIVO", tmp_path / "log.jsonl")
    monkeypatch.setattr(simulado, "registrar", log.registrar)


def _pedido(*alvos):
    return {
        "id": "SEIC-0001",
        "delegacia": "DP Mangabeira",
        "procedimento": {"tipo": "IP", "numero": "IP 123/2026"},
        "motivo": "Rede de golpe de falso anúncio",
        "medidas_anteriores": ["BO-0001", "BO-0004"],
        "alvos": list(alvos),
    }


@pytest.mark.parametrize(("alteracao", "motivo"), [
    ({"procedimento": None}, "procedimento"),
    ({"procedimento": {"tipo": "IP"}}, "procedimento"),
    ({"procedimento": {"numero": "IP 123/2026"}}, "procedimento"),
    ({"motivo": " "}, "motivo"),
    ({"medidas_anteriores": []}, "medidas anteriores"),
    ({"alvos": [f"chave:{i}" for i in range(21)]}, "20 alvos"),
])
def test_recusa_pedido(alteracao, motivo):
    resposta = pedir_rif(_pedido(f"conta:{CONTA_A}") | alteracao)

    assert resposta["status"] == "recusado"
    assert resposta["rif"] is None
    assert motivo in resposta["motivo"]


def test_nada_encontrado_para_chave_a_um_digito():
    alvos = ["chave:83991234568"] + [f"chave:ausente{i}@mail.example" for i in range(19)]
    resposta = pedir_rif(_pedido(*alvos))

    assert resposta["status"] == "nada_encontrado"
    assert resposta["rif"] is None
    assert resposta["motivo"]


def test_rif_limita_comunicacoes_e_indica_origem_das_transferencias():
    ped = _pedido(f"conta:{CONTA_A.lower()}", "chave: JP.OFERTAS.VENDAS@MAIL.EXAMPLE ",
                  "chave:+55 (83) 99123-4567")
    resposta = pedir_rif(ped)

    assert resposta["status"] == "rif"
    rif = resposta["rif"]
    assert rif["modalidade"] == "intercambio"
    assert rif["pedido_id"] == ped["id"]
    assert rif["destinatario"] == ped["delegacia"]
    assert "Não é prova" in rif["aviso"]
    assert set(rif["comunicacoes"]) == {"COM-AUR-0001", "COM-LIT-0001", "COM-SER-0002"}
    assert {c for e in rif["envolvidos"] for c in e["contas"]} == {CONTA_A, CONTA_B, CENTRAL}
    assert rif["contrapartes_principais"] == [{"conta_id": CENTRAL, "recebido": 6780.0, "de": [CONTA_A, CONTA_B]}]
    assert {k for e in rif["envolvidos"] for k in e["chaves_pix"]} == {
        "83991234567", "jp.ofertas.vendas@mail.example",
    }
    assert rif["movimentacao"] == {
        "periodo": ["2026-11-08", "2026-11-25"],
        "creditos": 16160.0, "debitos": 15760.0, "pagadores_distintos": 11,
    }


def test_comunicacao_recebida_amplia_base_sem_expandir_para_segundo_salto():
    com = {
        "id": "COM-SER-NOVA",
        "banco": "SER",
        "comunicada_em": "2026-11-28",
        "tipo": "suspeita",
        "conta_id": CENTRAL,
        "titular_nome": "MARCOS SILVA LIMA",
        "titular_cpf_mascarado": "***.845.130-**",
        "chaves_pix": ["nova@mail.example"],
        "movimentacao": {"periodo": ["2026-11-27", "2026-11-28"], "creditos": 800.0,
                         "debitos": 700.0, "pagadores_distintos": 1},
        "contrapartes": [{"conta_id": FORA_DA_REDE, "enviado": 700.0}],
        "descricao": f"Conta repassa para {FORA_DA_REDE}.",
    }
    assert receber_comunicacao(com) == {"status": "recebida", "id": "COM-SER-NOVA"}
    assert pedir_rif(_pedido("chave:nova@mail.example"))["status"] == "rif"

    rif = pedir_rif(_pedido("chave:+55 (83) 99123-4567"))["rif"]

    assert set(rif["comunicacoes"]) == {"COM-AUR-0001", "COM-SER-0002", "COM-SER-NOVA"}
    assert rif["contrapartes_principais"] == [{"conta_id": CENTRAL, "recebido": 4530.0, "de": [CONTA_A]}]
    assert FORA_DA_REDE not in json.dumps(rif)
    homonimos = [e for e in rif["envolvidos"] if e["nome"] == "MARCOS SILVA LIMA"]
    assert {e["cpf_mascarado"]: e["contas"] for e in homonimos} == {
        "***.123.456-**": [CONTA_A], "***.845.130-**": [CENTRAL],
    }


def test_alvo_por_chave_traz_contraparte_de_comunicacao_da_conta_sem_chave():
    receber_comunicacao({
        "id": "COM-AUR-SEM-CHAVE",
        "conta_id": CONTA_A,
        "titular_nome": "MARCOS SILVA LIMA",
        "titular_cpf_mascarado": "***.123.456-**",
        "contrapartes": [{"conta_id": FORA_DA_REDE, "enviado": 700.0}],
    })

    resposta = pedir_rif(_pedido("chave:83991234567"))

    assert resposta["status"] == "rif"
    rif = resposta["rif"]
    assert set(rif["comunicacoes"]) == {"COM-AUR-0001", "COM-AUR-SEM-CHAVE", "COM-SER-0002", "COM-LIT-0002"}
    assert rif["contrapartes_principais"] == [
        {"conta_id": CENTRAL, "recebido": 4530.0, "de": [CONTA_A]},
        {"conta_id": FORA_DA_REDE, "recebido": 700.0, "de": [CONTA_A]},
    ]


def test_log_registra_apenas_eventos_sem_conteudo():
    ped = _pedido(f"conta:{CONTA_A}")
    pedir_rif(ped)
    pedir_rif(ped | {"motivo": ""})
    pedir_rif(_pedido("chave:ausente@mail.example"))

    eventos = [json.loads(linha) for linha in log.ARQUIVO.read_text(encoding="utf-8").splitlines()]
    assert [e["acao"] for e in eventos] == [
        "pedido_rif", "rif_entregue", "pedido_rif", "rif_recusado", "pedido_rif", "rif_nada_encontrado",
    ]
    assert all(e["em"] and e["ator"] and not e["detalhe"] for e in eventos)
    assert [e["hash_anterior"] for e in eventos[1:]] == [e["hash"] for e in eventos[:-1]]


@pytest.fixture
def rifs_prontos():
    aviso = "Relatório de inteligência. Não é prova. COAF simulado: resposta pré-calculada."
    comum = {
        "modalidade": "intercambio", "pre_calculado": True, "pedido_id": None,
        "destinatario": None, "produzido_em": "2026-11-27", "aviso": aviso,
        "narrativa": "Resumo sintético das comunicações.",
    }
    titular_a = {
        "nome": "MARCOS SILVA LIMA", "cpf_mascarado": "***.123.456-**", "contas": [CONTA_A],
        "chaves_pix": ["83990001234"], "papel": "titular",
    }
    central = {
        "nome": "RENATO GOMES FARIAS", "cpf_mascarado": "***.845.130-**", "contas": [CENTRAL],
        "chaves_pix": ["central@mail.example"], "papel": "contraparte_comunicada",
    }
    titular_b = {
        "nome": "JOAO PEREIRA SOUZA", "cpf_mascarado": "***.554.210-**", "contas": [CONTA_B],
        "chaves_pix": ["titular.b@mail.example"], "papel": "titular",
    }
    rifs = [
        dict(
            comum, id="RIF-0001", conta_alvo=CONTA_A, envolvidos=[titular_a, central],
            comunicacoes=["COM-AUR-0001", "COM-SER-0002"],
            movimentacao={"periodo": ["2026-11-08", "2026-11-19"], "creditos": 4590.0,
                         "debitos": 4530.0, "pagadores_distintos": 6},
            contrapartes_principais=[{"conta_id": CENTRAL, "recebido": 4530.0, "de": [CONTA_A]}],
        ),
        dict(
            comum, id="RIF-0002", conta_alvo=CONTA_B,
            envolvidos=[titular_b, central, dict(titular_a, papel="contraparte_comunicada")],
            comunicacoes=["COM-LIT-0001", "COM-SER-0002", "COM-AUR-0001"],
            movimentacao={"periodo": ["2026-11-20", "2026-11-23"], "creditos": 2280.0,
                         "debitos": 2250.0, "pagadores_distintos": 3},
            contrapartes_principais=[
                {"conta_id": CENTRAL, "recebido": 2000.0, "de": [CONTA_B]},
                {"conta_id": CONTA_A, "recebido": 250.0, "de": [CONTA_B]},
            ],
        ),
    ]
    simulado.RIFS_PRONTOS.write_text(
        "".join(json.dumps(rif, ensure_ascii=False) + "\n" for rif in rifs), encoding="utf-8",
    )
    return rifs


@pytest.mark.parametrize("alvo", [f"conta:{CONTA_A.lower()}", "chave:+55 (83) 99000-1234"])
def test_rif_pronto_casa_por_conta_alvo_ou_chave_do_titular(rifs_prontos, alvo):
    pedido = _pedido(alvo)
    resposta = pedir_rif(pedido)

    assert resposta["status"] == "rif"
    rif = resposta["rif"]
    assert rif["rifs_prontos"] == ["RIF-0001"]
    assert rif["pre_calculado"] is True
    assert rif["pedido_id"] == pedido["id"]
    assert rif["destinatario"] == pedido["delegacia"]
    assert rif["aviso"] == rifs_prontos[0]["aviso"]


@pytest.mark.parametrize("alvo", [
    "chave:83990001235", "chave:central@mail.example", f"conta:{CENTRAL}", "chave:83991234567",
])
def test_rif_pronto_nao_casa_por_aproximacao_nem_por_contraparte(rifs_prontos, alvo):
    resposta = pedir_rif(_pedido(alvo))

    assert resposta["status"] == "nada_encontrado"
    assert resposta["rif"] is None


def test_junta_dois_rifs_prontos_sem_repetir_dados(rifs_prontos):
    resposta = pedir_rif(_pedido("chave:83990001234", f"conta:{CONTA_A}", "chave: TITULAR.B@MAIL.EXAMPLE "))

    assert resposta["status"] == "rif"
    rif = resposta["rif"]
    assert rif["rifs_prontos"] == ["RIF-0001", "RIF-0002"]
    assert rif["comunicacoes"] == ["COM-AUR-0001", "COM-SER-0002", "COM-LIT-0001"]
    assert len(rif["envolvidos"]) == 3
    assert {e["contas"][0]: e["papel"] for e in rif["envolvidos"]} == {
        CONTA_A: "titular", CONTA_B: "titular", CENTRAL: "contraparte_comunicada",
    }
    assert rif["contrapartes_principais"] == [
        {"conta_id": CENTRAL, "recebido": 6530.0, "de": [CONTA_A, CONTA_B]},
        {"conta_id": CONTA_A, "recebido": 250.0, "de": [CONTA_B]},
    ]
    assert rif["movimentacao"] == {
        "periodo": ["2026-11-08", "2026-11-23"], "creditos": 6870.0,
        "debitos": 6780.0, "pagadores_distintos": 9,
    }


def test_sem_arquivo_de_rifs_prontos_calcula_pelo_historico():
    resposta = pedir_rif(_pedido("chave:83991234567"))

    assert resposta["status"] == "rif"
    assert "rifs_prontos" not in resposta["rif"]
    assert resposta["rif"]["comunicacoes"] == ["COM-AUR-0001", "COM-SER-0002"]


def test_comunicacao_recebida_entra_no_rif_mesmo_com_arquivo_de_prontos(rifs_prontos):
    receber_comunicacao({
        "id": "COM-LIT-NOVA",
        "conta_id": CONTA_B,
        "chaves_pix": ["recebida@mail.example"],
        "movimentacao": {"periodo": ["2026-11-27", "2026-11-28"], "creditos": 800.0,
                         "debitos": 700.0, "pagadores_distintos": 1},
        "contrapartes": [{"conta_id": CENTRAL, "enviado": 700.0}],
    })

    recebido = pedir_rif(_pedido("chave:recebida@mail.example"))
    misto = pedir_rif(_pedido(f"conta:{CONTA_A}", "chave:recebida@mail.example"))

    assert recebido["status"] == misto["status"] == "rif"
    assert recebido["rif"]["comunicacoes"] == ["COM-LIT-NOVA"]
    rif = misto["rif"]
    assert rif["rifs_prontos"] == ["RIF-0001"]
    assert rif["comunicacoes"] == ["COM-AUR-0001", "COM-SER-0002", "COM-LIT-NOVA"]
    assert rif["contrapartes_principais"] == [{"conta_id": CENTRAL, "recebido": 5230.0, "de": [CONTA_A, CONTA_B]}]
    assert rif["movimentacao"]["creditos"] == 5390.0


@pytest.mark.parametrize("usar_prontos", [False, True])
def test_comunicacao_repetida_nao_dobra_movimentacao(rifs_prontos, monkeypatch, usar_prontos):
    if not usar_prontos:
        monkeypatch.setattr(simulado, "RIFS_PRONTOS", simulado.RIFS_PRONTOS.with_name("ausente.jsonl"))
    pedido = _pedido(f"conta:{CONTA_A}")
    antes = pedir_rif(pedido)["rif"]
    com = {
        "id": "COM-AUR-0001",
        "conta_id": CONTA_A,
        "movimentacao": {"creditos": 800.0, "pagadores_distintos": 1},
    }
    receber_comunicacao(com)
    nova = dict(com, id="COM-AUR-NOVA")
    receber_comunicacao(nova)
    receber_comunicacao(nova)

    rif = pedir_rif(pedido)["rif"]

    assert rif["comunicacoes"] == [*antes["comunicacoes"], "COM-AUR-NOVA"]
    assert rif["movimentacao"]["creditos"] == antes["movimentacao"]["creditos"] + 800.0
    assert rif["movimentacao"]["pagadores_distintos"] == antes["movimentacao"]["pagadores_distintos"] + 1


def test_recusa_formato_invalido_e_nao_conta_alvos_repetidos_no_limite():
    pedido = _pedido(f"conta:{CONTA_A}")
    for alvos in ([123], f"conta:{CONTA_A}"):
        resposta = pedir_rif(pedido | {"alvos": alvos})
        assert resposta["status"] == "recusado"
        assert resposta["rif"] is None
        assert "lista" in resposta["motivo"]

    assert pedir_rif(pedido | {"alvos": pedido["alvos"] * 21})["status"] == "rif"
    assert receber_comunicacao({"conta_id": CONTA_A})["status"] == "recusado"
    assert not simulado.RECEBIDAS.exists()
