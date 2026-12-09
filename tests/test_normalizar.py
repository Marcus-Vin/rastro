import typing

import pytest

from rastro.comum import modelos
from rastro.comum import normalizar as n

UUID = "3f2a9c1e-7b4d-4e8a-9c11-0a1b2c3d4e5f"


@pytest.mark.parametrize("texto, esperado", [
    ("(83) 99123-4567", "83991234567"),
    ("83 9 9123 4567", "83991234567"),
    ("+55 83 99123-4567", "83991234567"),
    ("5583991234567", "83991234567"),
    ("083 99123-4567", "83991234567"),
    ("(83) 3222-1234", "8332221234"),
    ("0800 721 0000", "08007210000"),
    ("0300 789 0000", "03007890000"),
    ("03007890000", "03007890000"),
    ("0300-789-0000", "03007890000"),
    ("0500 123 4567", "05001234567"),
    ("05001234567", "05001234567"),
    ("0500.123.4567", "05001234567"),
    ("0800 721 000", None),
    ("0300 789 000", None),
    ("0500 123 45678", None),
    ("(083) 99123-4567", "83991234567"),
    ("0 83 99123-4567", "83991234567"),
    ("99123-4567", None),
    ("+55 99123-4567", None),
    ("(55) 99123-4567", "55991234567"),
    ("sem telefone", None),
    ("", None),
])
def test_telefone(texto, esperado):
    assert n.telefone(texto) == esperado


@pytest.mark.parametrize("texto, esperado", [
    ("***.123.456-**", "123456"),
    ("XXX.123.456-XX", "123456"),
    ("111.123.456-22", "123456"),
    ("***.12.456-**", None),
    ("cpf", None),
])
def test_cpf_mascarado(texto, esperado):
    assert n.cpf_mascarado(texto) == esperado


def test_email():
    assert n.email("Golpe.Moto @ Mail.com") == "golpe.moto@mail.com"
    assert n.email("golpe.moto") is None
    assert n.email("a@b") is None


def test_chave_aleatoria():
    assert n.chave_aleatoria(UUID.upper()) == UUID
    assert n.chave_aleatoria(" " + UUID.replace("-", " - ")) == UUID
    assert n.chave_aleatoria(UUID.replace("-", "")) == UUID
    assert n.chave_aleatoria("3f2a9c1e-7b4d") is None


@pytest.mark.parametrize("texto, esperado", [
    ("(83) 99123-4567", "83991234567"),
    ("+55 83 99123-4567", "83991234567"),
    ("Golpe.Moto @ Mail.com", "golpe.moto@mail.com"),
    (UUID.upper(), UUID),
    ("minha chave", None),
    ("123.456.789", None),
])
def test_chave_pix(texto, esperado):
    assert n.chave_pix(texto) == esperado


@pytest.mark.parametrize("texto, esperado", [
    ("123.456.789-09", "12345678909"),
    ("123.456.789/09", "12345678909"),
    ("123.456.789 - 09", "12345678909"),
    ("839.912.345-67", "83991234567"),
    ("CPF 12345678909", "12345678909"),
    ("cpf: 123.456.789-09", "12345678909"),
    ("chave Pix CPF 12345678909", "12345678909"),
])
def test_chave_pix_escrita_como_cpf_devolve_os_11_digitos(texto, esperado):
    assert n.chave_pix(texto) == esperado
    assert n.normalizar("chave_pix", texto) == esperado
    assert n.identificador("chave_pix", n.normalizar("chave_pix", texto)) == f"chave:{esperado}"


@pytest.mark.parametrize("texto", ["123.456.789-0", "123.456.789/0", "123.456.789-091", "123.456.789-"])
def test_chave_pix_com_cara_de_cpf_e_digitos_errados_e_none(texto):
    assert n.chave_pix(texto) is None
    assert n.normalizar("chave_pix", texto) is None
    assert n.telefone(texto) is None


def test_chave_pix_com_a_palavra_cpf_sem_11_digitos_e_none():
    assert n.chave_pix("CPF ***.123.456-** ref 12345") is None
    assert n.chave_pix("CPF 123456") is None
    assert n.chave_pix("cpf (83) 3222-1234") is None


@pytest.mark.parametrize("texto, esperado", [
    ("123.456.789-09", "12345678909"),
    ("123.456.789/09", "12345678909"),
    ("CPF 12345678909", "12345678909"),
    ("12345678909", "12345678909"),
    ("***.123.456-**", None),
    ("123.456.789", None),
    ("123 456 789 09", "12345678909"),
    ("CPF ***.123.456-** ref 12345", None),
    ("sem cpf", None),
])
def test_cpf(texto, esperado):
    assert n.cpf(texto) == esperado


def test_chave_pix_de_11_digitos_sem_pontuacao_segue_como_telefone():
    assert n.chave_pix("83991234567") == "83991234567"
    assert n.normalizar("chave_pix", "83 99123-4567") == "83991234567"


@pytest.mark.parametrize("texto", ["123.456.789-09", "839.912.345-67", "839.912.345/67"])
def test_telefone_recusa_pontuacao_de_cpf(texto):
    assert n.telefone(texto) is None
    assert n.normalizar("telefone", texto) is None


@pytest.mark.parametrize("texto, esperado", [
    ("M. S. Lima", "M S LIMA"),
    ("Márcio  Ângelo", "MARCIO ANGELO"),
    ("  joão d'ávila-conceição ", "JOAO D AVILA CONCEICAO"),
    ("...", None),
])
def test_nome(texto, esperado):
    assert n.nome(texto) == esperado


@pytest.mark.parametrize("texto, esperado", [
    ("bco aurora", "AUR"),
    ("Banco Aurora", "AUR"),
    ("BANCO  AURORA", "AUR"),
    ("Bco. Litoral", "LIT"),
    ("serra", "SER"),
    ("AUR", "AUR"),
    ("banco inexistente", None),
    ("", None),
])
def test_banco(texto, esperado):
    assert n.banco(texto) == esperado


@pytest.mark.parametrize("texto, esperado", [
    ("banco aurora ag 1 cc 45123-9", "AUR-0001-0045123-9"),
    ("Banco Aurora, agência 0001, conta corrente 45.123-9", "AUR-0001-0045123-9"),
    ("Bco. Aurora Ag: 0001 C/C: 0045123-9", "AUR-0001-0045123-9"),
    ("ag 1 conta 45123-9 do banco aurora", "AUR-0001-0045123-9"),
    ("conta 45123-9 agência 1 aurora", "AUR-0001-0045123-9"),
    ("aurora 0001 45123-9", "AUR-0001-0045123-9"),
    ("banco aurora ag 1 cc 451239", "AUR-0001-0045123-9"),
    ("banco aurora ag 0001- 2 cc 45123-9", "AUR-0001-0045123-9"),
    ("banco aurora ag 0001-2 cc 45123-9", "AUR-0001-0045123-9"),
    ("banco aurora ag 1 cc 45.123–9", "AUR-0001-0045123-9"),
    ("AUR–0001–0045123—9", "AUR-0001-0045123-9"),
    ("banco aurora ag 0001 - 4.512-9", "AUR-0001-0004512-9"),
    ("banco aurora ag 0001—cc 45123-9", "AUR-0001-0045123-9"),
    ("Banco Aurora ag 1 cc 0045123/9", "AUR-0001-0045123-9"),
    ("Banco Aurora ag 1 cc 0045123 9", "AUR-0001-0045123-9"),
    ("Banco Aurora ag 1 cc 0045123 / 9", "AUR-0001-0045123-9"),
    ("banco aurora 0001/45123-9", "AUR-0001-0045123-9"),
    ("Banco Aurora ag 1 cc 0045123 99", None),
    ("Banco Aurora ag 1 cc 0045123/99", None),
    ("Banco Aurora ag 1 cc 0045123:9", None),
    ("banco aurora ag 1 cc 45123-9/titular", "AUR-0001-0045123-9"),
    ("banco aurora ag 1 cc 451239 1.500 reais", None),
    ("Banco Aurora ou LIT ag 1 cc 45123-9", None),
    ("Aurora ag 1 cc 45123-9 e Litoral ag 2 cc 99881-1", None),
    ("Banco Aurora (ag 1, cc 45123) dígito X", "AUR-0001-0045123-X"),
    ("Pode ser Banco Aurora ag 1 cc 45123-9", "AUR-0001-0045123-9"),
    ("Banco Aurora (ag 1, cc 451239)", "AUR-0001-0045123-9"),
    ("Banco Aurora ag 1 conta 0045123 dígito 9", "AUR-0001-0045123-9"),
    ("Banco Aurora ag 1 conta 0045123 dv 9", "AUR-0001-0045123-9"),
    ("Banco Aurora ag 1 conta 0045123, digito 9", "AUR-0001-0045123-9"),
    ("Banco Aurora ag 1 conta 0045123 e 9", None),
    ("Banco Aurora ag 1 cc 0045123 x9", None),
    ("Banco Aurora ag 1 cc 0045123 R$9", None),
    ("Banco Aurora ag 1 cc 45123_9", None),
    ("Banco Aurora ag 1 cc 0045123-9 e Banco Litoral ag 2 cc 99881-1", None),
    ("Banco Aurora 12/03 cc 451239", None),
    ("Banco Aurora R$ 500 cc 451239", None),
    ("Banco Aurora 500 reais cc 451239", None),
    ("banco aurora ag 1 cc 45123 X", "AUR-0001-0045123-X"),
    ("banco aurora ag 1 cc 45123/9/2026", None),
    ("banco aurora ag 1 45123-9/2026", None),
    ("banco aurora ag 1 cc 45123 9, dia 3", "AUR-0001-0045123-9"),
    ("banco aurora ag 1 cc 451239, 1.500 reais", "AUR-0001-0045123-9"),
    ("banco aurora ag 1 dia 12/3 45123-9", "AUR-0001-0045123-9"),
    ("bco litoral ag 2 cc 99881-x", "LIT-0002-0099881-X"),
    ("AUR-0001-0045123-9", "AUR-0001-0045123-9"),
    ("aur-1-45123-9", "AUR-0001-0045123-9"),
    ("XYZ-0001-0045123-9", None),
    ("ag 1 cc 45123-9", None),
    ("banco aurora", None),
    ("banco aurora ag 1", None),
    ("não lembro a conta", None),
])
def test_conta(texto, esperado):
    assert n.conta(texto) == esperado


@pytest.mark.parametrize("texto, esperado", [
    ("R$ 3.500,00", 3500.0),
    ("800 reais", 800.0),
    ("R$800", 800.0),
    ("1.234.567,89", 1234567.89),
    ("3500.00", 3500.0),
    ("1.500", 1500.0),
    ("2 mil reais", 2000.0),
    ("3,5 mil", 3500.0),
    ("2 mil e 500", 2500.0),
    ("2 mil e 50 centavos", 2000.0),
    ("2k", 2000.0),
    ("1 500,00", 1500.0),
    ("1,500.00", 1500.0),
    ("10x de 200", None),
    ("10x200", None),
    ("2 mil e 500,50", 2500.5),
    ("3 vezes de 150 reais", None),
    ("muito dinheiro", None),
])
def test_valor(texto, esperado):
    assert n.valor(texto) == esperado


@pytest.mark.parametrize("texto, esperado", [
    ("19:02", ("19:02", False)),
    ("por volta das 7 da noite", ("19:00", True)),
    ("14/10/2026 19:02", ("19:02", False)),
    ("2026-10-14T19:02", ("19:02", False)),
    ("19h02", ("19:02", False)),
    ("às 19h", ("19:00", False)),
    ("7h30 da noite", ("19:30", False)),
    ("lá pelas 3 da tarde", ("15:00", True)),
    ("umas 9 e meia da manhã", ("09:30", True)),
    ("dia 14/10 por volta das 10 horas", ("10:00", True)),
    ("meio-dia", ("12:00", False)),
    ("perto da meia noite", ("00:00", True)),
    ("meio dia e meia", ("12:30", False)),
    ("meia noite e meia", ("00:30", False)),
    ("19 horas e 30 minutos", ("19:30", False)),
    ("19h e 30", ("19:30", False)),
    ("7 horas e 15 min da noite", ("19:15", False)),
    ("3 horas atrás", None),
    ("há 2 horas", None),
    ("faz umas 3 horas", None),
    ("2 horas depois", None),
    ("às 19h depois do expediente", ("19:00", False)),
    ("às 5h depois da festa da noite anterior", ("05:00", False)),
    ("2 horas e 30 minutos atrás", None),
    ("2h30 atrás", None),
    ("14/10/2026", None),
    ("25:00", None),
    ("ontem", None),
])
def test_data_hora(texto, esperado):
    assert n.data_hora(texto) == esperado


@pytest.mark.parametrize("texto, esperado", [
    ("12.345.678/0001-90", "12345678000190"),
    ("12345678000190", "12345678000190"),
    ("CNPJ 12.345.678/0001-90", "12345678000190"),
    ("cnpj: 12345678000190", "12345678000190"),
    ("1234567800019", None),
    ("123456780001901", None),
])
def test_chave_pix_em_cnpj(texto, esperado):
    assert n.chave_pix(texto) == esperado


@pytest.mark.parametrize("texto, esperado", [
    ("+1 202 555 0147", None),
    ("+351 912 345 678", None),
    ("+55 83 99123-4567", "83991234567"),
    ("(83) 99123-4567 ramal 12", "83991234567"),
])
def test_telefone_estrangeiro_e_ramal(texto, esperado):
    assert n.telefone(texto) == esperado


def test_e2e():
    assert n.e2e("e99000001 2026 1014 1902 abc123def45") == "E99000001202610141902ABC123DEF45"
    assert n.e2e("990000012026") is None
    assert n.e2e("E-12") is None
    assert n.e2e("ENDERECO1") is None
    assert n.e2e("EXEMPLO123") is None
    assert n.e2e("e1234 5678") is None
    assert n.e2e("E99000001202610141902ABC123DEF4") is None
    assert n.e2e("E99000001202610141902ABC123DEF456") is None


def test_normalizar_despacha_por_campo():
    assert n.normalizar("telefone", "(83) 99123-4567") == "83991234567"
    assert n.normalizar("chave_pix", "Golpe.Moto @ Mail.com") == "golpe.moto@mail.com"
    assert n.normalizar("conta", "banco aurora ag 1 cc 45123-9") == "AUR-0001-0045123-9"
    assert n.normalizar("nome", "M. S. Lima") == "M S LIMA"
    assert n.normalizar("cpf_mascarado", "***.123.456-**") == "123456"
    assert n.normalizar("banco", "bco aurora") == "AUR"
    assert n.normalizar("valor", "R$ 3.500,00") == 3500.0
    assert n.normalizar("data_hora", "19:02") == ("19:02", False)
    assert n.normalizar("e2e", "e99000001202610141902abc123def45") == "E99000001202610141902ABC123DEF45"
    assert n.normalizar("frase_golpista", " faz o  pix agora ") == "faz o pix agora"


def test_normalizar_devolve_none_para_texto_sem_formato():
    for campo in ("telefone", "chave_pix", "conta", "cpf_mascarado", "banco",
                  "valor", "data_hora", "e2e", "nome"):
        assert n.normalizar(campo, "???") is None, campo
    assert n.normalizar("frase_golpista", "   ") is None
    assert n.normalizar("campo_que_nao_existe", "x") is None
    assert n.normalizar("telefone", None) is None


def test_normalizar_cobre_todos_os_campos_do_modelo():
    assert set(typing.get_args(modelos.Campo)) == set(n._POR_CAMPO)


def test_identificador():
    assert n.identificador("chave_pix", "83991234567") == "chave:83991234567"
    assert n.identificador("conta", "AUR-0001-0045123-9") == "conta:AUR-0001-0045123-9"
    assert n.identificador("telefone", "83991234567") is None
    assert n.identificador("nome", "M S LIMA") is None
    assert n.identificador("chave_pix", None) is None
    assert n.identificador("conta", "") is None


def test_formatos_diferentes_dao_o_mesmo_identificador():
    a = n.identificador("chave_pix", n.normalizar("chave_pix", "(83) 99123-4567"))
    b = n.identificador("chave_pix", n.normalizar("chave_pix", "+55 83 9 9123 4567"))
    assert a == b == "chave:83991234567"
    c = n.identificador("conta", n.normalizar("conta", "Banco Aurora ag. 0001 c/c 45123-9"))
    d = n.identificador("conta", n.normalizar("conta", "AUR-0001-0045123-9"))
    assert c == d == "conta:AUR-0001-0045123-9"


@pytest.mark.parametrize(
    "texto, esperado",
    [
        ("cc 45123-9", True),
        ("45123 - x", True),
        ("conta 45123 9", True),
        ("conta 45123 dv 9", True),
        ("conta 45123/9", True),
        ("conta 45123\u20139", True),
        ("AUR-0001-0045123-9", True),
        ("banco aurora ag 0001 c/c 45.123-9", True),
        ("conta 45123-9 ag 0001", True),
        ("conta Banco Serra 1234/9", True),
        ("conta Banco Aurora 45123 9", True),
        ("cc Litoral nº 45123 dv 9", True),
        ("conta 45123-9 banco serra", True),
        ("conta Banco Serra 1234", False),
        ("conta do banco aurora ag 0001-5 45123", False),
        ("conta 45123", False),
        ("0161436", False),
        ("16.143", False),
        ("ag 0001-5 conta 45123", False),
        ("0001-5 45123", False),
        ("banco aurora ag 0001 conta 45123", False),
    ],
)
def test_conta_termina_no_digito(texto, esperado):
    assert n.conta_termina_no_digito(texto) is esperado


@pytest.mark.parametrize("texto, esperado", [
    ("ag 0001 cc 45123-9 para ser usado", None),
    ("na serra, ag 1 cc 45123-9", None),
    ("o litoral de João Pessoa, banco aurora ag 1 cc 45123-9", "AUR-0001-0045123-9"),
    ("BANCO AURORA AG 1 CC 45123-9 PARA SER RAPIDO", "AUR-0001-0045123-9"),
    ("aurora ag 1 cc 45123-9", "AUR-0001-0045123-9"),
    ("SER AG 3 CC 12345-6", "SER-0003-0012345-6"),
])
def test_conta_palavra_comum_nao_vira_banco(texto, esperado):
    """Issue #57: o verbo "ser" e a palavra "serra" soltos não citam o Banco Serra."""
    assert n.conta(texto) == esperado


@pytest.mark.parametrize("texto, esperado", [
    ("e-mail fulano@mail.com", "fulano@mail.com"),
    ("pix: fulano@mail.com", "fulano@mail.com"),
    ("fulano@mail.com.", "fulano@mail.com"),
    ("s.vendas @ mail.example", "s.vendas@mail.example"),
    ("a@mail.com ou b@mail.com", None),
    ("chave aleatória a1b2c3d4-e5f6-7890-abcd-ef1234567890", "a1b2c3d4-e5f6-7890-abcd-ef1234567890"),
])
def test_chave_pix_com_rotulo_no_valor(texto, esperado):
    """Issue #58: o rótulo junto da chave não entra na chave."""
    assert n.chave_pix(texto) == esperado


@pytest.mark.parametrize("texto", ["01234567890", "012.345.678-90", "CPF 01234567890"])
def test_chave_pix_cpf_com_zero_na_frente(texto):
    """Issue #59: as três formas do mesmo CPF dão o mesmo identificador."""
    assert n.chave_pix(texto) == "01234567890"


@pytest.mark.parametrize(
    "texto, esperado",
    [
        ("agência 5, conta 496881-9", "0005-0496881-9"),
        ("agência 0026 conta 0401506-3", "0026-0401506-3"),
        ("ag 3 conta 421497-2", "0003-0421497-2"),
        ("banco aurora ag 1 cc 45123-9", None),
        ("AUR-0001-0045123-9", None),
        ("237878-2", None),
        ("conta 161436-9", None),
    ],
)
def test_conta_sem_banco(texto, esperado):
    assert n.conta_sem_banco(texto) == esperado
