"""Lista fixa de dado genérico: telefone e e-mail que não ligam BOs."""

import re

import pytest

from rastro.comum.genericos import GENERICOS, eh_generico


@pytest.mark.parametrize(
    "telefone",
    ["08007210000", "03007890000", "05001234567", "40031234", "40041234", "1140041234", "8340031234"],
)
def test_numero_de_servico_eh_generico(telefone):
    assert eh_generico("telefone", telefone)


@pytest.mark.parametrize("telefone", ["83991234567", "11987654321", "8332214004", "83940041234"])
def test_celular_e_fixo_comuns_nao_sao_genericos(telefone):
    assert not eh_generico("telefone", telefone)


def test_valor_da_lista_eh_generico():
    assert eh_generico("telefone", "190")
    assert eh_generico("email", "sac@olx.com.br")


def test_remetente_automatico_eh_generico():
    assert eh_generico("email", "noreply@qualquerloja.com.br")
    assert not eh_generico("email", "golpe.moto@mail.com")


@pytest.mark.parametrize("campo", ["chave_pix", "conta"])
@pytest.mark.parametrize("valor", ["08007210000", "sac@olx.com.br", "40041234", "190", "AUR-0001-0045123-9"])
def test_chave_pix_e_conta_nunca_sao_genericas(campo, valor):
    assert not eh_generico(campo, valor)


def test_outros_campos_e_valor_vazio_nao_sao_genericos():
    assert not eh_generico("nome", "190")
    assert not eh_generico("telefone", "")


def test_lista_ja_esta_padronizada():
    for valor in GENERICOS:
        assert re.fullmatch(r"\d+|[a-z0-9._-]+@[a-z0-9.-]+", valor), valor


def test_central_de_marketplace_eh_generica():
    assert eh_generico("telefone", "1130904412")
    assert not eh_generico("chave_pix", "1130904412")
