import unicodedata

from rastro.comum.citacao import conferir

FONTE = (
    "A vítima relata que fez um Pix de R$ 1.850,00 para a chave\r\n"
    "joao.silva@email.com,   em nome de João da Silva,\n"
    "no Banco Aurora."
)


def test_citacao_valida_aceita():
    assert conferir("em nome de João da Silva", "João da Silva", FONTE) == (True, "")


def test_trecho_vazio_descartado():
    assert conferir("", "João da Silva", FONTE) == (False, "sem trecho")
    assert conferir(" \n ", "João da Silva", FONTE) == (False, "sem trecho")


def test_citacao_inexistente_descartada():
    assert conferir("para a chave maria@email.com", "maria@email.com", FONTE) == (
        False,
        "trecho não existe na fonte",
    )


def test_valor_fora_do_trecho_descartado():
    assert conferir("em nome de João da Silva", "joao.silva@email.com", FONTE) == (
        False,
        "valor não está no trecho",
    )


def test_quebra_de_linha_e_espacos_diferentes_aceito():
    trecho = "para a chave joao.silva@email.com, em nome\nde  João da Silva"
    assert conferir(trecho, "joao.silva@email.com", FONTE) == (True, "")


def test_caixa_diferente_recusado():
    assert conferir("em nome de joão da silva", "joão da silva", FONTE) == (
        False,
        "trecho não existe na fonte",
    )
    assert conferir("em nome de João da Silva", "JOÃO DA SILVA", FONTE) == (
        False,
        "valor não está no trecho",
    )


def test_pontuacao_diferente_recusado():
    assert conferir("Pix de R$ 1850,00", "1850,00", FONTE)[0] is False


def test_acento_decomposto_aceito():
    trecho = unicodedata.normalize("NFD", "em nome de João da Silva")
    assert conferir(trecho, "João da Silva", FONTE) == (True, "")
