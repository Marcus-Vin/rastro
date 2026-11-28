"""Regras de ligação, travas e redes da polícia. Tudo sem banco de grafos."""

import pytest

from rastro.policia import redes
from rastro.policia.redes import calcular_ligacoes, montar_redes, nome_compativel


@pytest.fixture(autouse=True)
def sem_neo4j(monkeypatch):
    monkeypatch.delenv("NEO4J_URI", raising=False)


def dado(campo, padronizado, papel="golpista", aceito=True, fonte="texto", trecho=None):
    return {"campo": campo, "valor_original": padronizado, "papel": papel, "fonte": fonte,
            "trecho": trecho or f"{campo} {padronizado}", "padronizado": padronizado,
            "aceito": aceito, "motivo": "" if aceito else "recusado"}


def bo(numero, *dados):
    return {"id": f"BO-{numero:04d}", "dados": list(dados)}


def grupos(resultado):
    return [g["itens"] for g in resultado["grupos"]["grupos"]]


def travas(resultado, tipo):
    return [(t["a"], t["b"]) for t in resultado["travas"] if t["tipo"] == tipo]


CHAVE = "83991234567"
CHAVE_TROCADA = "83991234576"
MARCOS = (dado("nome", "MARCOS SILVA LIMA"), dado("banco", "AUR"))


# ---------------- nome compatível ----------------

@pytest.mark.parametrize("a, b", [
    ("M S LIMA", "MARCOS SILVA LIMA"),
    ("MARCOS LIMA", "MARCOS SILVA LIMA"),
    ("MARCOS SILVA LIMA", "M LIMA"),
    ("MARCOS LIMA", "MARCOS LIMA"),
    ("MARCOS LIMA", "MARCOS L LIMA"),  # a inicial do meio não rouba o sobrenome
])
def test_nome_compativel(a, b):
    assert nome_compativel(a, b)


@pytest.mark.parametrize("a, b", [
    ("MARCOS", "MARCOS LIMA"),  # sem sobrenome inteiro em comum
    ("M S L", "MARCOS SILVA LIMA"),  # só iniciais
    ("LIMA MARCOS", "MARCOS LIMA"),  # fora de ordem
    ("PAULO LIMA", "MARCOS LIMA"),
    ("PAULO", "JOAO PAULO SILVA"),  # primeiro pedaço não vale como sobrenome
    ("LIMA", "MARCOS LIMA"),
    ("MARCOS DE SOUZA", "MARIA DE JESUS"),  # "DE" não é sobrenome
    ("", "MARCOS LIMA"),
])
def test_nome_incompativel(a, b):
    assert not nome_compativel(a, b)


# ---------------- ligação certa ----------------

@pytest.mark.parametrize("campo, valor, motivo", [
    ("chave_pix", CHAVE, f"mesma chave Pix {CHAVE}"),
    ("conta", "AUR-0001-0045123-9", "mesma conta AUR-0001-0045123-9"),
    ("telefone", "83988887777", "mesmo telefone do golpista 83988887777"),
    ("e2e", "E12345678202610141902ABCDEF", "mesmo E2E E12345678202610141902ABCDEF"),
])
def test_mesmo_dado_padronizado_liga_como_certa(campo, valor, motivo):
    r = montar_redes([bo(1, dado(campo, valor, trecho="trecho um")), bo(2, dado(campo, valor, trecho="trecho dois"))])
    assert grupos(r) == [["BO-0001", "BO-0002"]]
    assert r["grupos"]["grupos"][0]["ligacoes"] == [
        {"a": "BO-0001", "b": "BO-0002", "tipo": "certa", "motivo": motivo, "trechos": ["trecho um", "trecho dois"]}
    ]
    assert r["travas"] == []


def test_chave_pix_igual_ao_telefone_do_golpista_liga():
    r = montar_redes([bo(1, dado("chave_pix", CHAVE)), bo(2, dado("telefone", CHAVE))])
    assert grupos(r) == [["BO-0001", "BO-0002"]]
    assert r["grupos"]["grupos"][0]["ligacoes"][0]["motivo"] == f"chave Pix igual ao telefone do golpista {CHAVE}"


def test_trecho_vem_da_melhor_fonte():
    r = montar_redes([
        bo(1, dado("chave_pix", CHAVE, trecho="no relato"), dado("chave_pix", CHAVE, fonte="comprovante_pix", trecho="no comprovante")),
        bo(2, dado("chave_pix", CHAVE, trecho="outro relato")),
    ])
    assert r["grupos"]["grupos"][0]["ligacoes"][0]["trechos"] == ["no comprovante", "outro relato"]


def test_tres_bos_em_cadeia_viram_uma_rede():
    r = montar_redes([
        bo(1, dado("chave_pix", CHAVE)),
        bo(2, dado("chave_pix", CHAVE), dado("conta", "AUR-0001-0045123-9")),
        bo(3, dado("conta", "AUR-0001-0045123-9")),
        bo(4, dado("chave_pix", "11977776666")),
    ])
    assert grupos(r) == [["BO-0001", "BO-0002", "BO-0003"]]
    assert [(l["a"], l["b"]) for l in r["grupos"]["grupos"][0]["ligacoes"]] == [("BO-0001", "BO-0002"), ("BO-0002", "BO-0003")]


def test_mesma_chave_em_muitos_bos_nao_gera_todos_os_pares():
    r = montar_redes([bo(n, dado("chave_pix", CHAVE)) for n in range(1, 31)])
    assert len(grupos(r)[0]) == 30
    assert len(r["grupos"]["grupos"][0]["ligacoes"]) == 29


# ---------------- o que não liga ----------------

def test_dado_de_vitima_ou_recusado_nao_liga():
    r = montar_redes([
        bo(1, dado("telefone", "83988776655", papel="vitima", aceito=False), dado("chave_pix", CHAVE, aceito=False)),
        bo(2, dado("telefone", "83988776655", papel="vitima", aceito=False), dado("chave_pix", CHAVE, aceito=False)),
        bo(3, dado("telefone", "83988776655", papel="vitima"), dado("chave_pix", CHAVE, papel="instituicao")),
        bo(4, dado("telefone", "83988776655", papel="vitima"), dado("chave_pix", CHAVE, papel="instituicao")),
    ])
    assert grupos(r) == [] and r["travas"] == [] and r["ids"] == {}


def test_texto_padrao_de_escrivao_nao_liga():
    frase = "a vitima foi orientada a procurar o banco e a guardar os comprovantes"
    comuns = (dado("frase_golpista", frase), dado("valor", "800"), dado("data_hora", "19:00"),
              dado("banco", "AUR"), dado("nome", "MARCOS LIMA"))
    r = montar_redes([bo(1, *comuns, dado("chave_pix", CHAVE)), bo(2, *comuns, dado("chave_pix", "11977776666"))])
    assert grupos(r) == [] and r["travas"] == []


def test_telefone_da_lista_fixa_nao_liga():
    r = montar_redes([bo(1, dado("telefone", "08007210000")), bo(2, dado("telefone", "08007210000"))])
    assert grupos(r) == []
    assert travas(r, "dado_generico") == [("BO-0001", "BO-0002")]
    assert "lista fixa" in r["travas"][0]["motivo"]


def test_telefone_em_mais_de_15_por_cento_dos_bos_nao_liga():
    central = "8332215566"
    itens = [bo(n, dado("telefone", central), dado("chave_pix", f"839912300{n:02d}")) for n in range(1, 5)]
    itens += [bo(n, dado("chave_pix", f"839912300{n:02d}")) for n in range(5, 21)]
    r = montar_redes(itens)
    assert grupos(r) == []
    assert travas(r, "dado_generico") == [("BO-0001", "BO-0002"), ("BO-0002", "BO-0003"), ("BO-0003", "BO-0004")]
    assert "4 de 20 BOs" in r["travas"][0]["motivo"]


def test_telefone_do_golpista_em_poucos_bos_liga():
    # 3 de 20 é 15%: não passa da fração; e 2 de 3 não chega ao mínimo de BOs
    itens = [bo(n, dado("telefone", "83988887777")) for n in range(1, 4)] + [bo(n) for n in range(4, 21)]
    assert grupos(montar_redes(itens)) == [["BO-0001", "BO-0002", "BO-0003"]]
    assert grupos(montar_redes(itens[:3])) == [["BO-0001", "BO-0002", "BO-0003"]]


def test_chave_pix_nunca_e_generica():
    itens = [bo(n, dado("chave_pix", CHAVE)) for n in range(1, 11)]
    assert len(grupos(montar_redes(itens))[0]) == 10


def test_generico_nao_impede_ligacao_por_outro_dado():
    r = montar_redes([bo(1, dado("telefone", "08007210000"), dado("chave_pix", CHAVE)),
                      bo(2, dado("telefone", "08007210000"), dado("chave_pix", CHAVE))])
    assert grupos(r) == [["BO-0001", "BO-0002"]] and r["travas"] == []


# ---------------- ligação provável e vizinho ----------------

def test_troca_de_digitos_com_nome_e_banco_liga_como_provavel():
    r = montar_redes([bo(1, dado("chave_pix", CHAVE, trecho="chave certa"), *MARCOS),
                      bo(2, dado("chave_pix", CHAVE_TROCADA, trecho="chave trocada"), dado("nome", "M S LIMA"), dado("banco", "AUR"))])
    assert grupos(r) == [["BO-0001", "BO-0002"]]
    assert r["grupos"]["grupos"][0]["ligacoes"] == [{
        "a": "BO-0001", "b": "BO-0002", "tipo": "provavel",
        "motivo": f"chave a 1 dígito ({CHAVE} × {CHAVE_TROCADA}), nome e banco compatíveis",
        "trechos": ["chave certa", "chave trocada"],
    }]
    assert r["travas"] == []


def test_conta_a_1_digito_com_nome_liga_como_provavel():
    r = montar_redes([bo(1, dado("conta", "AUR-0001-0045123-9"), dado("nome", "MARCOS SILVA LIMA")),
                      bo(2, dado("conta", "AUR-0001-0045132-9"), dado("nome", "MARCOS LIMA"))])
    assert grupos(r) == [["BO-0001", "BO-0002"]]
    assert r["grupos"]["grupos"][0]["ligacoes"][0]["tipo"] == "provavel"


@pytest.mark.parametrize("extras_do_vizinho, falta", [
    ((), "não traz o nome"),
    ((dado("nome", "M S LIMA"),), "não traz o banco"),
    ((dado("nome", "PAULO SOUZA"), dado("banco", "AUR")), "nomes não são compatíveis"),
    ((dado("nome", "MARCOS LIMA"), dado("banco", "LIT")), "bancos são diferentes"),
])
def test_vizinho_a_1_digito_sem_nome_e_banco_compativeis_nao_liga(extras_do_vizinho, falta):
    r = montar_redes([bo(1, dado("chave_pix", CHAVE), *MARCOS), bo(2, dado("chave_pix", CHAVE_TROCADA), *extras_do_vizinho)])
    assert grupos(r) == []
    assert travas(r, "vizinho") == [("BO-0001", "BO-0002")]
    assert falta in r["travas"][0]["motivo"]
    assert r["travas"][0]["trechos"] == [f"chave_pix {CHAVE}", f"chave_pix {CHAVE_TROCADA}"]


def test_chave_a_2_digitos_nao_e_vizinha():
    r = montar_redes([bo(1, dado("chave_pix", CHAVE), *MARCOS), bo(2, dado("chave_pix", "83991234588"), *MARCOS)])
    assert grupos(r) == [] and r["travas"] == []


def test_chave_digitada_errada_entra_na_rede_com_uma_ligacao_so():
    itens = [bo(n, dado("chave_pix", CHAVE), *MARCOS) for n in range(1, 6)]
    itens.append(bo(6, dado("chave_pix", CHAVE_TROCADA), dado("nome", "MARCOS LIMA"), dado("banco", "AUR")))
    r = montar_redes(itens)
    assert grupos(r) == [[f"BO-000{n}" for n in range(1, 7)]]
    assert [l["tipo"] for l in r["grupos"]["grupos"][0]["ligacoes"]].count("provavel") == 1
    assert r["travas"] == []


# ---------------- trava do homônimo ----------------

def test_homonimo_com_cpf_do_meio_diferente_nao_liga():
    r = montar_redes([
        bo(1, dado("nome", "MARCOS LIMA"), dado("cpf_mascarado", "123456", trecho="CPF: ***.123.456-**"), dado("chave_pix", CHAVE)),
        bo(2, dado("nome", "MARCOS LIMA"), dado("cpf_mascarado", "987654", trecho="CPF: ***.987.654-**"), dado("chave_pix", "11977776666")),
    ])
    assert grupos(r) == []
    assert r["travas"] == [{
        "a": "BO-0001", "b": "BO-0002", "tipo": "homonimo",
        "motivo": "nome compatível (MARCOS LIMA), mas o CPF do meio é diferente: 123.456 × 987.654",
        "trechos": ["CPF: ***.123.456-**", "CPF: ***.987.654-**"], "mesma_rede": False,
    }]


def test_homonimo_barra_ate_ligacao_certa():
    r = montar_redes([bo(1, dado("chave_pix", CHAVE), dado("cpf_mascarado", "123456")),
                      bo(2, dado("chave_pix", CHAVE), dado("cpf_mascarado", "987654"))])
    assert grupos(r) == []
    assert travas(r, "homonimo") == [("BO-0001", "BO-0002")]
    assert r["travas"][0]["motivo"].startswith(f"mesma chave Pix {CHAVE}, mas o CPF do meio é diferente")


def test_homonimo_barra_ligacao_provavel():
    r = montar_redes([bo(1, dado("chave_pix", CHAVE), *MARCOS, dado("cpf_mascarado", "123456")),
                      bo(2, dado("chave_pix", CHAVE_TROCADA), *MARCOS, dado("cpf_mascarado", "987654"))])
    assert grupos(r) == []
    assert travas(r, "homonimo") == [("BO-0001", "BO-0002")] and travas(r, "vizinho") == []


def test_mesmo_cpf_do_meio_nao_trava():
    r = montar_redes([bo(1, dado("chave_pix", CHAVE), dado("cpf_mascarado", "123456")),
                      bo(2, dado("chave_pix", CHAVE), dado("cpf_mascarado", "123456")),
                      bo(3, dado("chave_pix", CHAVE))])
    assert grupos(r) == [["BO-0001", "BO-0002", "BO-0003"]] and r["travas"] == []


def test_homonimo_em_cadeia_mantem_a_rede_e_marca_a_trava():
    # BO-0001 e BO-0003 têm CPF diferente; o BO-0002, sem CPF, liga com os dois.
    assert redes.HOMONIMO_EM_CADEIA == "manter"
    r = montar_redes([bo(1, dado("chave_pix", CHAVE), dado("cpf_mascarado", "123456")),
                      bo(2, dado("chave_pix", CHAVE)),
                      bo(3, dado("chave_pix", CHAVE), dado("cpf_mascarado", "987654"))])
    assert grupos(r) == [["BO-0001", "BO-0002", "BO-0003"]]
    pares = [(l["a"], l["b"]) for l in r["grupos"]["grupos"][0]["ligacoes"]]
    assert pares == [("BO-0001", "BO-0002"), ("BO-0002", "BO-0003")]
    (trava,) = r["travas"]
    assert (trava["a"], trava["b"], trava["tipo"], trava["mesma_rede"]) == ("BO-0001", "BO-0003", "homonimo", True)
    assert trava["motivo"].endswith(redes.AVISO_MESMA_REDE)


# ---------------- redes, formato e ordem ----------------

def test_redes_numeradas_da_maior_para_a_menor_com_desempate_pelo_menor_bo():
    r = montar_redes([
        bo(9, dado("chave_pix", "a@exemplo.com")), bo(8, dado("chave_pix", "a@exemplo.com")),
        bo(2, dado("chave_pix", "b@exemplo.com")), bo(5, dado("chave_pix", "b@exemplo.com")),
        bo(7, dado("conta", "LIT-0002-0099881-1")), bo(6, dado("conta", "LIT-0002-0099881-1")), bo(4, dado("conta", "LIT-0002-0099881-1")),
        bo(1, dado("chave_pix", "sozinho@exemplo.com")),
    ])
    assert [(g["grupo_id"], g["itens"]) for g in r["grupos"]["grupos"]] == [
        ("G-1", ["BO-0004", "BO-0006", "BO-0007"]),
        ("G-2", ["BO-0002", "BO-0005"]),
        ("G-3", ["BO-0008", "BO-0009"]),
    ]
    assert r["grupos"]["sistema"] == "policia"


def test_contas_e_identificadores_da_rede_para_o_rif():
    r = montar_redes([
        bo(1, dado("chave_pix", CHAVE), dado("conta", "SER-0003-0012345-6"), dado("telefone", "83988887777")),
        bo(2, dado("chave_pix", CHAVE), dado("conta", "AUR-0001-0045123-9"), dado("chave_pix", "vitima@exemplo.com", papel="vitima")),
        bo(3, dado("chave_pix", "solto@exemplo.com"), dado("conta", "LIT-0002-0099881-1")),
    ])
    assert r["grupos"]["grupos"][0]["contas"] == ["AUR-0001-0045123-9", "SER-0003-0012345-6"]
    assert r["ids"] == {"G-1": [f"chave:{CHAVE}", "conta:AUR-0001-0045123-9", "conta:SER-0003-0012345-6"]}


def test_resultado_nao_depende_da_ordem_de_entrada():
    itens = [
        bo(1, dado("chave_pix", CHAVE), *MARCOS, dado("cpf_mascarado", "123456")),
        bo(2, dado("chave_pix", CHAVE)),
        bo(3, dado("chave_pix", CHAVE_TROCADA), dado("nome", "M LIMA"), dado("banco", "AUR")),
        bo(4, dado("chave_pix", CHAVE), dado("cpf_mascarado", "987654")),
        bo(5, dado("telefone", "08007210000")), bo(6, dado("telefone", "08007210000")),
        bo(7, dado("conta", "LIT-0002-0099881-1")), bo(8, dado("conta", "LIT-0002-0099881-1")),
    ]
    assert montar_redes(itens) == montar_redes(list(reversed(itens)))


def test_entrada_vazia_e_bo_sem_dados():
    vazio = {"grupos": {"sistema": "policia", "grupos": []}, "travas": [], "ids": {}}
    assert montar_redes([]) == vazio
    assert montar_redes([{"id": "BO-0001", "dados": []}, {"id": "BO-0002"}]) == vazio


def test_calcular_ligacoes_sai_ordenado_e_com_a_menor_que_b():
    ligacoes, barradas = calcular_ligacoes([bo(3, dado("chave_pix", CHAVE)), bo(1, dado("chave_pix", CHAVE)),
                                            bo(2, dado("telefone", "190")), bo(4, dado("telefone", "190"))])
    assert [(l["a"], l["b"]) for l in ligacoes] == [("BO-0001", "BO-0003")]
    assert [(t["a"], t["b"], t["tipo"]) for t in barradas] == [("BO-0002", "BO-0004", "dado_generico")]


def test_neo4j_fora_do_ar_cai_no_networkx(monkeypatch):
    itens = [bo(1, dado("chave_pix", CHAVE)), bo(2, dado("chave_pix", CHAVE))]
    esperado = montar_redes(itens)
    monkeypatch.setenv("NEO4J_URI", "bolt://127.0.0.1:1")
    monkeypatch.setenv("NEO4J_PASSWORD", "qualquer")
    assert montar_redes(itens) == esperado
