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
