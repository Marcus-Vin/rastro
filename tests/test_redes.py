"""Regras de ligação, travas e redes da polícia. Tudo sem banco de grafos."""

import pytest

from rastro.policia import redes
from rastro.policia.redes import calcular_ligacoes, montar_redes, nome_compativel


@pytest.fixture(autouse=True)
def sem_neo4j(monkeypatch):
    monkeypatch.delenv("NEO4J_URI", raising=False)


def dado(campo, padronizado, papel="golpista", aceito=True, fonte="texto", trecho=None, comprovado=None):
    d = {"campo": campo, "valor_original": padronizado, "papel": papel, "fonte": fonte,
         "trecho": trecho or f"{campo} {padronizado}", "padronizado": padronizado,
         "aceito": aceito, "motivo": "" if aceito else "recusado"}
    if comprovado is not None:  # sem a chave, o dado vale como não comprovado
        d["comprovado"] = comprovado
    return d


def bo(numero, *dados):
    return {"id": f"BO-{numero:04d}", "dados": list(dados)}


def grupos(resultado):
    return [g["itens"] for g in resultado["grupos"]["grupos"]]


def _ligacoes(resultado):
    return [l for g in resultado["grupos"]["grupos"] for l in g["ligacoes"]]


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
        {"a": "BO-0001", "b": "BO-0002", "tipo": "certa", "motivo": motivo, "trechos": ["trecho um", "trecho dois"],
         "comprovada": False}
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


def test_regra_dos_15_conta_o_telefone_lido_em_qualquer_papel():
    # central lida como instituição em 4 BOs e como golpista em 2: 6 de 20 passa de 15%
    central = "8332215566"
    r = montar_redes([bo(1, dado("telefone", central)), bo(2, dado("telefone", central)),
                      *[bo(n, dado("telefone", central, papel="instituicao", aceito=False)) for n in range(3, 7)],
                      *[bo(n) for n in range(7, 21)]])
    assert all(len(g) == 1 for g in grupos(r))
    assert travas(r, "dado_generico") == [("BO-0001", "BO-0002")]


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
        "trechos": ["chave certa", "chave trocada"], "comprovada": False,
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


@pytest.mark.parametrize("campo, valor, motivo", [
    ("chave_pix", CHAVE, f"mesma chave Pix {CHAVE}"),
    ("conta", "AUR-0001-0045123-9", "mesma conta AUR-0001-0045123-9"),
    ("e2e", "E12345678202610141902ABCDEF", "mesmo E2E E12345678202610141902ABCDEF"),
])
def test_identificador_identico_liga_mesmo_com_cpf_diferente(campo, valor, motivo):
    r = montar_redes([bo(1, dado(campo, valor), *MARCOS, dado("cpf_mascarado", "123456", trecho="CPF: ***.123.456-**")),
                      bo(2, dado(campo, valor), *MARCOS, dado("cpf_mascarado", "987654", trecho="CPF: ***.987.654-**"))])
    assert grupos(r) == [["BO-0001", "BO-0002"]]
    (ligacao,) = _ligacoes(r)
    assert (ligacao["tipo"], ligacao["motivo"]) == ("certa", motivo)
    assert r["travas"] == [{
        "a": "BO-0001", "b": "BO-0002", "tipo": "cpf_divergente",
        "motivo": f"{motivo}, com CPF do meio diferente (123.456 × 987.654): provável erro de escrita no BO; a ligação se mantém",
        "trechos": ["CPF: ***.123.456-**", "CPF: ***.987.654-**"], "mesma_rede": True,
    }]


def test_homonimo_barra_ligacao_provavel():
    r = montar_redes([bo(1, dado("chave_pix", CHAVE), *MARCOS, dado("cpf_mascarado", "123456")),
                      bo(2, dado("chave_pix", CHAVE_TROCADA), *MARCOS, dado("cpf_mascarado", "987654"))])
    assert grupos(r) == []
    assert travas(r, "homonimo") == [("BO-0001", "BO-0002")] and travas(r, "vizinho") == []


@pytest.mark.parametrize("cpf_a, cpf_b", [("123456", "123456"), ("123456", None), (None, None)])
def test_provavel_com_cpf_igual_ou_ausente_liga(cpf_a, cpf_b):
    cpf = lambda v: [dado("cpf_mascarado", v)] if v else []
    r = montar_redes([bo(1, dado("chave_pix", CHAVE), *MARCOS, *cpf(cpf_a)),
                      bo(2, dado("chave_pix", CHAVE_TROCADA), *MARCOS, *cpf(cpf_b))])
    assert grupos(r) == [["BO-0001", "BO-0002"]]
    assert _ligacoes(r)[0]["tipo"] == "provavel" and r["travas"] == []


def test_provavel_de_conta_com_cpf_diferente_nao_liga():
    r = montar_redes([bo(1, dado("conta", "AUR-0001-0045123-9"), *MARCOS, dado("cpf_mascarado", "123456")),
                      bo(2, dado("conta", "AUR-0001-0045132-9"), *MARCOS, dado("cpf_mascarado", "987654"))])
    assert grupos(r) == [] and travas(r, "homonimo") == [("BO-0001", "BO-0002")]
    assert r["travas"][0]["mesma_rede"] is False


def test_limite_conhecido_provaveis_em_cadeia_por_bo_sem_cpf_juntam_cpfs_diferentes():
    # LIMITE CONHECIDO (dono do P2: caso de borda, a rever se o placar mostrar
    # fusão errada por este caminho). A trava do homônimo olha só o par: B, sem
    # CPF, liga como provável a A e a C, que têm CPF do meio diferente, e os três
    # ficam na mesma rede, com a trava A–C marcada `mesma_rede`. Este teste fixa
    # o comportamento atual para que uma mudança futura seja deliberada.
    r = montar_redes([bo(1, dado("chave_pix", "83991234567"), *MARCOS, dado("cpf_mascarado", "123456")),
                      bo(2, dado("chave_pix", "83991234568"), *MARCOS),
                      bo(3, dado("chave_pix", "83991234569"), *MARCOS, dado("cpf_mascarado", "987654"))])
    assert grupos(r) == [["BO-0001", "BO-0002", "BO-0003"]]
    assert [(l["a"], l["b"], l["tipo"]) for l in _ligacoes(r)] == [
        ("BO-0001", "BO-0002", "provavel"), ("BO-0002", "BO-0003", "provavel")]
    assert [(t["a"], t["b"], t["tipo"], t["mesma_rede"]) for t in r["travas"]] == [
        ("BO-0001", "BO-0003", "homonimo", True)]


def test_mesmo_cpf_do_meio_nao_trava():
    r = montar_redes([bo(1, dado("chave_pix", CHAVE), dado("cpf_mascarado", "123456")),
                      bo(2, dado("chave_pix", CHAVE), dado("cpf_mascarado", "123456")),
                      bo(3, dado("chave_pix", CHAVE))])
    assert grupos(r) == [["BO-0001", "BO-0002", "BO-0003"]] and r["travas"] == []


TELEFONE = "83988887777"


def test_mesmo_telefone_do_golpista_com_cpf_diferente_liga_sem_aviso():
    # Várias contas do mesmo golpista: titulares diferentes são normais, mesmo com nome compatível.
    r = montar_redes([bo(1, dado("telefone", TELEFONE), *MARCOS, dado("cpf_mascarado", "123456")),
                      bo(2, dado("telefone", TELEFONE), *MARCOS, dado("cpf_mascarado", "987654")),
                      bo(3, dado("telefone", TELEFONE), dado("nome", "ANA SOUZA"), dado("cpf_mascarado", "555555"))])
    assert grupos(r) == [["BO-0001", "BO-0002", "BO-0003"]]
    assert all(l["tipo"] == "certa" and l["motivo"] == f"mesmo telefone do golpista {TELEFONE}" for l in _ligacoes(r))
    assert r["travas"] == []


def test_chave_pix_igual_ao_telefone_de_outro_bo_com_cpf_diferente_nao_avisa():
    r = montar_redes([bo(1, dado("chave_pix", CHAVE), dado("cpf_mascarado", "123456")),
                      bo(2, dado("telefone", CHAVE), dado("cpf_mascarado", "987654"))])
    assert grupos(r) == [["BO-0001", "BO-0002"]] and r["travas"] == []


@pytest.mark.parametrize("campo, valor, motivo", [
    ("chave_pix", CHAVE, f"mesma chave Pix {CHAVE}"),
    ("conta", "AUR-0001-0045123-9", "mesma conta AUR-0001-0045123-9"),
    ("e2e", "E12345678202610141902ABCDEF", "mesmo E2E E12345678202610141902ABCDEF"),
])
def test_telefone_e_outro_identificador_com_cpf_diferente_avisa_pelo_outro(campo, valor, motivo):
    r = montar_redes([bo(1, dado("telefone", TELEFONE), dado(campo, valor), dado("cpf_mascarado", "123456")),
                      bo(2, dado("telefone", TELEFONE), dado(campo, valor), dado("cpf_mascarado", "987654"))])
    assert grupos(r) == [["BO-0001", "BO-0002"]]
    (aviso,) = r["travas"]
    assert aviso["tipo"] == "cpf_divergente" and aviso["mesma_rede"] is True
    assert aviso["motivo"].startswith(f"{motivo}, com CPF do meio diferente")


def test_mesmo_numero_como_chave_e_como_telefone_avisa_citando_a_chave():
    # O telefone é o dado comprovado (a ligação cita o telefone); o aviso cita a chave.
    r = montar_redes([bo(n, dado("chave_pix", CHAVE), dado("telefone", CHAVE, comprovado=True), dado("cpf_mascarado", cpf))
                      for n, cpf in ((1, "123456"), (2, "987654"))])
    (ligacao,) = _ligacoes(r)
    assert ligacao["motivo"] == f"mesmo telefone do golpista {CHAVE}"
    (aviso,) = r["travas"]
    assert aviso["tipo"] == "cpf_divergente" and aviso["motivo"].startswith(f"mesma chave Pix {CHAVE}, com CPF")


def test_caso_do_review_cpf_diferente_com_bo_do_meio_sem_cpf():
    # A e C têm a mesma chave e CPF diferente; B tem a mesma chave e não tem CPF.
    r = montar_redes([bo(1, dado("chave_pix", CHAVE), dado("cpf_mascarado", "123456")),
                      bo(2, dado("chave_pix", CHAVE)),
                      bo(3, dado("chave_pix", CHAVE), dado("cpf_mascarado", "987654"))])
    assert grupos(r) == [["BO-0001", "BO-0002", "BO-0003"]]
    ligacoes = {(l["a"], l["b"]): l["tipo"] for l in _ligacoes(r)}
    assert ligacoes[("BO-0001", "BO-0003")] == "certa"  # direta, não só pelo BO-0002
    (aviso,) = r["travas"]
    assert (aviso["a"], aviso["b"], aviso["tipo"], aviso["mesma_rede"]) == ("BO-0001", "BO-0003", "cpf_divergente", True)
    assert "provável erro de escrita no BO" in aviso["motivo"] and redes.AVISO_MESMA_REDE not in aviso["motivo"]


def test_cpf_divergente_liga_direto_mesmo_com_o_par_ja_junto_pela_arvore():
    # BO-0001 liga primeiro com BO-0002 e BO-0003; o par 0002 × 0003 (CPF diferente) liga direto assim mesmo.
    r = montar_redes([bo(1, dado("chave_pix", CHAVE)),
                      bo(2, dado("chave_pix", CHAVE), dado("cpf_mascarado", "123456")),
                      bo(3, dado("chave_pix", CHAVE), dado("cpf_mascarado", "987654"))])
    assert ("BO-0002", "BO-0003") in [(l["a"], l["b"]) for l in _ligacoes(r)]
    assert travas(r, "cpf_divergente") == [("BO-0002", "BO-0003")] and travas(r, "homonimo") == []


def test_ligado_direto_com_cpf_diferente_nao_ganha_trava_de_homonimo():
    # Mesma chave, chave a 1 dígito e nome compatível: fica só o aviso cpf_divergente.
    r = montar_redes([bo(1, dado("chave_pix", CHAVE), dado("chave_pix", "11977776666"), *MARCOS, dado("cpf_mascarado", "123456")),
                      bo(2, dado("chave_pix", CHAVE), dado("chave_pix", "11977776667"), *MARCOS, dado("cpf_mascarado", "987654"))])
    assert grupos(r) == [["BO-0001", "BO-0002"]]
    assert [t["tipo"] for t in r["travas"]] == ["cpf_divergente"]


def test_homonimo_em_cadeia_mantem_a_rede_e_marca_a_trava():
    # BO-0001 e BO-0003 são homônimos (nome compatível, CPF diferente, nenhum
    # identificador igual); o BO-0002 liga com cada um por uma chave.
    assert redes.HOMONIMO_EM_CADEIA == "manter"
    outra = "11977776666"
    r = montar_redes([bo(1, dado("chave_pix", CHAVE), dado("nome", "MARCOS LIMA"), dado("cpf_mascarado", "123456")),
                      bo(2, dado("chave_pix", CHAVE), dado("chave_pix", outra)),
                      bo(3, dado("chave_pix", outra), dado("nome", "MARCOS LIMA"), dado("cpf_mascarado", "987654"))])
    assert grupos(r) == [["BO-0001", "BO-0002", "BO-0003"]]
    assert [(l["a"], l["b"]) for l in _ligacoes(r)] == [("BO-0001", "BO-0002"), ("BO-0002", "BO-0003")]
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


# ---------------- dado comprovado ----------------

@pytest.mark.parametrize("em_a, em_b, esperado", [
    (True, True, True),
    (True, False, False),
    (False, True, False),
    (False, False, False),
    (True, None, False),  # sem a chave `comprovado` no item, vale como false
    (None, None, False),
])
def test_ligacao_certa_so_e_comprovada_com_o_dado_comprovado_nos_dois_bos(em_a, em_b, esperado):
    r = montar_redes([bo(1, dado("chave_pix", CHAVE, comprovado=em_a)), bo(2, dado("chave_pix", CHAVE, comprovado=em_b))])
    assert grupos(r) == [["BO-0001", "BO-0002"]]  # dado não comprovado liga do mesmo jeito
    assert _ligacoes(r)[0]["comprovada"] is esperado
    assert _ligacoes(r)[0]["motivo"] == f"mesma chave Pix {CHAVE}"


def test_comprovado_vale_pelo_dado_que_liga_e_nao_por_outro_dado_do_bo():
    r = montar_redes([bo(1, dado("chave_pix", CHAVE), dado("conta", "AUR-0001-0045123-9", comprovado=True)),
                      bo(2, dado("chave_pix", CHAVE, comprovado=True))])
    assert _ligacoes(r)[0]["comprovada"] is False


def test_chave_igual_ao_telefone_comprovada_nos_dois_lados():
    r = montar_redes([bo(1, dado("chave_pix", CHAVE, comprovado=True)), bo(2, dado("telefone", CHAVE, comprovado=True))])
    assert _ligacoes(r)[0]["comprovada"] is True


def test_valor_no_relato_e_no_comprovante_do_mesmo_bo_conta_como_comprovado():
    r = montar_redes([
        bo(1, dado("chave_pix", CHAVE, trecho="no relato", comprovado=True),
           dado("chave_pix", CHAVE, fonte="comprovante_pix", trecho="no comprovante", comprovado=True)),
        bo(2, dado("chave_pix", CHAVE, fonte="conversa", comprovado=True)),
    ])
    assert _ligacoes(r)[0]["comprovada"] is True
    assert _ligacoes(r)[0]["trechos"][0] == "no comprovante"


@pytest.mark.parametrize("em_a, em_b, esperado", [(True, True, True), (True, False, False), (None, None, False)])
def test_ligacao_provavel_comprovada_pelos_identificadores_dos_dois_lados(em_a, em_b, esperado):
    r = montar_redes([bo(1, dado("chave_pix", CHAVE, comprovado=em_a), *MARCOS),
                      bo(2, dado("chave_pix", CHAVE_TROCADA, comprovado=em_b), dado("nome", "M S LIMA"), dado("banco", "AUR"))])
    (ligacao,) = _ligacoes(r)
    assert ligacao["tipo"] == "provavel" and ligacao["comprovada"] is esperado
    assert ligacao["motivo"] == f"chave a 1 dígito ({CHAVE} × {CHAVE_TROCADA}), nome e banco compatíveis"


def test_par_ligado_por_dois_dados_fica_com_o_comprovado():
    r = montar_redes([bo(1, dado("chave_pix", CHAVE), dado("conta", "AUR-0001-0045123-9", comprovado=True)),
                      bo(2, dado("chave_pix", CHAVE), dado("conta", "AUR-0001-0045123-9", comprovado=True))])
    (ligacao,) = _ligacoes(r)
    assert ligacao["comprovada"] is True and ligacao["motivo"] == "mesma conta AUR-0001-0045123-9"


def test_telefone_generico_comprovado_nao_comprova_a_chave_pix():
    r = montar_redes([bo(n, dado("chave_pix", "08007210000"), dado("telefone", "08007210000", comprovado=True)) for n in (1, 2)])
    (ligacao,) = _ligacoes(r)
    assert ligacao["motivo"] == "mesma chave Pix 08007210000" and ligacao["comprovada"] is False


def test_ligacao_comprovada_cita_o_campo_comprovado():
    # A chave só está no relato; o mesmo número, como telefone, está na conversa.
    r = montar_redes([bo(n, dado("chave_pix", CHAVE, trecho="chave no relato"),
                         dado("telefone", CHAVE, fonte="conversa", trecho="telefone na conversa", comprovado=True))
                      for n in (1, 2)])
    (ligacao,) = _ligacoes(r)
    assert ligacao["comprovada"] is True
    assert ligacao["motivo"] == f"mesmo telefone do golpista {CHAVE}"
    assert ligacao["trechos"] == ["telefone na conversa", "telefone na conversa"]


def test_arvore_do_mesmo_valor_liga_primeiro_os_bos_comprovados():
    r = montar_redes([bo(1, dado("chave_pix", CHAVE)), bo(2, dado("chave_pix", CHAVE, comprovado=True)),
                      bo(3, dado("chave_pix", CHAVE, comprovado=True))])
    assert grupos(r) == [["BO-0001", "BO-0002", "BO-0003"]]
    assert [(l["a"], l["b"], l["comprovada"]) for l in _ligacoes(r)] == [
        ("BO-0001", "BO-0002", False), ("BO-0002", "BO-0003", True)]


# ---------------- duas chaves do mesmo campo no mesmo BO ----------------

DUAS_CHAVES = (dado("chave_pix", CHAVE_TROCADA, trecho="relato com erro"),
               dado("chave_pix", CHAVE, fonte="comprovante_pix", trecho="comprovante", comprovado=True))


def test_duas_chaves_no_mesmo_bo_nao_ligam_o_bo_a_ele_mesmo():
    ligacoes, travas_ = calcular_ligacoes([bo(1, *DUAS_CHAVES, *MARCOS)])
    assert ligacoes == [] and travas_ == []
    r = montar_redes([bo(1, *DUAS_CHAVES, *MARCOS), bo(2, dado("chave_pix", "11977776666"))])
    assert grupos(r) == [] and r["travas"] == []


@pytest.mark.parametrize("outra, comprovada", [(CHAVE, True), (CHAVE_TROCADA, False)])
def test_duas_chaves_no_mesmo_bo_ligam_como_certa_sem_trava(outra, comprovada):
    # O outro BO não tem nome nem banco: sem a guarda, sairia uma trava de vizinho.
    r = montar_redes([bo(1, *DUAS_CHAVES), bo(2, dado("chave_pix", outra, comprovado=True))])
    (ligacao,) = _ligacoes(r)
    assert (ligacao["a"], ligacao["b"], ligacao["tipo"]) == ("BO-0001", "BO-0002", "certa")
    assert ligacao["comprovada"] is comprovada
    assert r["travas"] == []


def test_duas_chaves_no_mesmo_bo_juntam_quem_tem_cada_uma():
    r = montar_redes([bo(1, *DUAS_CHAVES), bo(2, dado("chave_pix", CHAVE)), bo(3, dado("chave_pix", CHAVE_TROCADA))])
    assert grupos(r) == [["BO-0001", "BO-0002", "BO-0003"]]
    assert all(l["a"] != l["b"] and l["tipo"] == "certa" for l in _ligacoes(r))
    assert r["travas"] == []


def sem_banco(parcial, trecho=None):
    return {"campo": "conta", "valor_original": parcial, "papel": "golpista", "fonte": "texto",
            "trecho": trecho or f"conta {parcial}", "padronizado": "", "aceito": False,
            "motivo": "conta sem o banco", "sem_banco": parcial}


def test_conta_sem_banco_liga_pela_unica_conta_completa_igual():
    r = montar_redes([bo(1, dado("conta", "AUR-0005-0496881-9")), bo(2, sem_banco("0005-0496881-9"))])
    assert grupos(r) == [["BO-0001", "BO-0002"]]
    (ligacao,) = _ligacoes(r)
    assert ligacao["tipo"] == "certa"
    assert ligacao["motivo"] == "mesma conta AUR-0005-0496881-9 (o banco veio de outro BO)"
    assert r["ids"] == {"G-1": ["conta:AUR-0005-0496881-9"]}


def test_conta_sem_banco_nao_liga_com_contas_de_bancos_diferentes():
    r = montar_redes([bo(1, dado("conta", "AUR-0005-0496881-9")), bo(2, dado("conta", "SER-0005-0496881-9")),
                      bo(3, sem_banco("0005-0496881-9"))])
    assert grupos(r) == []


def test_conta_sem_banco_nao_liga_com_banco_que_o_bo_nao_cita():
    r = montar_redes([bo(1, dado("conta", "AUR-0005-0496881-9")),
                      bo(2, sem_banco("0005-0496881-9"), dado("banco", "SER"))])
    assert grupos(r) == []
    r = montar_redes([bo(1, dado("conta", "AUR-0005-0496881-9")),
                      bo(2, sem_banco("0005-0496881-9"), dado("banco", "AUR"))])
    assert grupos(r) == [["BO-0001", "BO-0002"]]


def test_contas_sem_banco_nao_ligam_entre_si_sem_a_conta_completa():
    r = montar_redes([bo(1, sem_banco("0005-0496881-9")), bo(2, sem_banco("0005-0496881-9"))])
    assert grupos(r) == []


def test_conta_sem_banco_de_vitima_nao_liga():
    vitima = {**sem_banco("0005-0496881-9"), "papel": "vitima"}
    r = montar_redes([bo(1, dado("conta", "AUR-0005-0496881-9")), bo(2, vitima)])
    assert grupos(r) == []


def test_conta_sem_banco_nao_escolhe_entre_bancos_diferentes_pelo_banco_do_bo():
    r = montar_redes([bo(1, dado("conta", "AUR-0005-0496881-9")), bo(2, dado("conta", "SER-0005-0496881-9")),
                      bo(3, sem_banco("0005-0496881-9"), dado("banco", "SER"))])
    assert grupos(r) == []


def test_banco_completado_nao_sustenta_ligacao_provavel():
    r = montar_redes([bo(1, dado("conta", "AUR-0005-0496881-9")),
                      bo(2, sem_banco("0005-0496881-9"), dado("nome", "MARCOS SILVA LIMA")),
                      bo(3, dado("conta", "AUR-0005-0496881-8"), dado("nome", "MARCOS SILVA LIMA"))])
    assert grupos(r) == [["BO-0001", "BO-0002"]]


def test_bo_com_conta_completada_e_a_vizinha_nao_gera_trava_de_vizinho():
    r = montar_redes([bo(1, dado("conta", "AUR-0005-0496881-9")),
                      bo(2, sem_banco("0005-0496881-9"), dado("conta", "AUR-0005-0496881-8")),
                      bo(3, dado("conta", "AUR-0005-0496881-8"))])
    assert grupos(r) == [["BO-0001", "BO-0002", "BO-0003"]]
    assert r["travas"] == []
