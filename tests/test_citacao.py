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


def test_pedaco_de_dado_maior_recusado():
    cortado = (False, "valor é pedaço de um dado maior")
    assert conferir("chave fulano@mail.com", "ano@mail.com", "pix na chave fulano@mail.com hoje") == cortado
    assert conferir("chave fulano@mail.com", "fulano@mail", "pix na chave fulano@mail.com hoje") == cortado
    assert conferir("chave fulano@mail.com", "mail.com", "pix na chave fulano@mail.com hoje") == cortado
    assert conferir("paguei 500 reais", "5", "paguei 500 reais") == cortado
    assert conferir("Pix de R$ 1.850,00", "850,00", FONTE) == cortado
    assert conferir("conta 0161436-9", "0161436", "Agência: 0011 conta 0161436-9") == cortado
    assert conferir("fone 83 99123-4567", "4567", "fone 83 99123-4567") == cortado


def test_valor_inteiro_com_pontuacao_em_volta_aceito():
    assert conferir("joao.silva@email.com,", "joao.silva@email.com", FONTE) == (True, "")
    assert conferir("chave fulano@mail.com.", "fulano@mail.com", "pix na chave fulano@mail.com. Depois sumiu") == (True, "")
    assert conferir("(83) 99123-4567", "(83) 99123-4567", "ligou do (83) 99123-4567") == (True, "")
    assert conferir("tel:83991234567;", "83991234567", "contato tel:83991234567; sem resposta") == (True, "")
    assert conferir("Pix de R$ 1.850,00", "R$ 1.850,00", FONTE) == (True, "")
    assert conferir("Pix de R$ 1.850,00", "1.850,00", FONTE) == (True, "")
    assert conferir("joao.silva@email.com, em nome", "joao.silva@email.com", FONTE) == (True, "")


def test_valor_repetido_vale_se_uma_ocorrencia_esta_inteira():
    fonte = "chave xfulano@mail.com ou fulano@mail.com"
    assert conferir(fonte, "fulano@mail.com", fonte) == (True, "")


def test_valor_vazio_recusado():
    assert conferir("em nome de João da Silva", "", FONTE) == (False, "valor não está no trecho")


def test_trecho_cortado_no_meio_do_dado_nao_vira_dado_inteiro():
    cortado = (False, "valor é pedaço de um dado maior")
    fonte = "pix na chave fulano@mail.com hoje"
    assert conferir("ano@mail.com", "ano@mail.com", fonte) == cortado
    assert conferir("chave fulano@mail", "fulano@mail", fonte) == cortado
    assert conferir("fulano@mail.com", "fulano@mail.com", fonte) == (True, "")


def test_valor_sem_os_centavos_recusado():
    cortado = (False, "valor é pedaço de um dado maior")
    fonte = "Valor: R$ 154,42"
    assert conferir("Valor: R$ 154", "R$ 154", fonte) == cortado
    assert conferir(fonte, "154", fonte) == cortado
    assert conferir(fonte, "R$ 154,42", fonte) == (True, "")
    assert conferir("Pix de R$ 1.850,00", "1.850", FONTE) == cortado


def test_virgula_sem_espaco_depois_da_chave_e_pontuacao():
    fonte = "pix para fulano@mail.com,depois sumiu. Chave 3f9a1c2e,conta nova"
    assert conferir(fonte, "fulano@mail.com", fonte) == (True, "")
    assert conferir(fonte, "3f9a1c2e", fonte) == (True, "")


def test_valor_que_comeca_ou_termina_em_emenda_colada_recusado():
    cortado = (False, "valor é pedaço de um dado maior")
    fonte = "chave joao-pix@mail.com, conta 0161436-9, site loja.exemplo.com"
    assert conferir(fonte, "-pix@mail.com", fonte) == cortado
    assert conferir(fonte, "@mail.com", fonte) == cortado
    assert conferir(fonte, ".exemplo.com", fonte) == cortado
    assert conferir(fonte, "joao-", fonte) == cortado
    assert conferir(fonte, "0161436-", fonte) == cortado
    assert conferir(fonte, "joao-pix@mail.com", fonte) == (True, "")
    assert conferir(fonte, "0161436-9", fonte) == (True, "")


def test_sinal_solto_na_borda_do_valor_aceito():
    fonte = "ligou do +55 81 99085-0593 e do (11) 3090-4412. Pagou R$ 50."
    assert conferir(fonte, "+55 81 99085-0593", fonte) == (True, "")
    assert conferir(fonte, "(11) 3090-4412.", fonte) == (True, "")
    assert conferir(fonte, "R$ 50.", fonte) == (True, "")


def test_conta_sem_o_digito_depois_de_hifen_e_espaco_recusada():
    cortado = (False, "valor é pedaço de um dado maior")
    for fonte, numero in [
        ("ag 0011 conta 0161436- 9 do banco aurora", "0161436"),
        ("banco serra ag 0001 conta 1234- 9 em nome dele", "1234"),
        ("banco serra ag 0001 cc: 123- 9.", "123"),
        ("banco serra ag 0001, 16.143- 9 foi o destino", "16.143"),
        ("banco serra ag 0001 1234- 9", "banco serra ag 0001 1234"),
        ("banco serra ag 0001-5 conta 1234- 9", "ag 0001-5 conta 1234"),
        ("banco serra ag 1 conta 16.143- 9", "16.143"),
        ("banco serra 0001-5 1234- 9", "0001-5 1234"),
        ("ag 0001 conta Banco Serra 1234- 9", "ag 0001 conta Banco Serra 1234"),
    ]:
        assert conferir(fonte, numero, fonte, "conta") == cortado, fonte
        assert conferir(fonte, numero + "- 9", fonte, "conta") == (True, ""), fonte


def test_conta_inteira_antes_de_hifen_solto_ou_numero_comprido_aceita():
    for fonte, valor in [
        ("banco serra ag 0001 conta 1234-9 - 3 parcelas", "conta 1234-9"),
        ("banco serra ag 0001 conta 12345 - 9 pessoas viram", "12345"),
        ("banco serra conta 1234-9 ag 0001- 0593 ramal", "ag 0001"),
        ("banco serra ag 0001 conta 1234-x- 9", "1234-x"),
        ("banco serra ag 0001 conta 1234-9- 3 dias depois", "conta 1234-9"),
        ("banco serra ag 0001 conta 1234 - 9- 3 dias depois", "1234 - 9"),
        ("banco serra ag 0001 conta 1234/9- 3 dias depois", "conta 1234/9"),
        ("SER-0001-0001234-9- 3 dias depois", "SER-0001-0001234-9"),
        ("banco serra ag 0001 conta 12345 9- 3 dias depois", "conta 12345 9"),
        ("banco serra ag 0001 conta 12345 dv 9- 3 dias depois", "conta 12345 dv 9"),
        ("banco serra ag 0001 conta 12345, dígito 9- 3 dias depois", "conta 12345, dígito 9"),
        ("banco serra ag 0001 conta 12345\u20139- 3 dias depois", "conta 12345\u20139"),
        ("banco serra ag 0001 c/c 12.345-9- 3 dias depois", "banco serra ag 0001 c/c 12.345-9"),
        ("banco serra conta 1234-9 ag 0001- 5 dias depois", "conta 1234-9 ag 0001"),
        ("ag 0001 conta Banco Serra 1234/9- 3 dias depois", "ag 0001 conta Banco Serra 1234/9"),
        ("ag 0001 conta Banco Aurora 45123 9- 3 dias depois", "ag 0001 conta Banco Aurora 45123 9"),
    ]:
        assert conferir(fonte, valor, fonte, "conta") == (True, ""), fonte


def test_hifen_espaco_e_numero_so_corta_a_conta():
    for fonte, valor, campo in [
        ("pagou R$ 500- 3 parcelas", "R$ 500", "valor"),
        ("pagou 12.500- 3 parcelas", "12.500", "valor"),
        ("caiu na conta: 500- 3 parcelas", "500", "valor"),
        ("pix de 200- 2 dias depois", "200", "valor"),
        ("ligou do 81.99085.0593- 2 dias depois", "81.99085.0593", "telefone"),
        ("tel 99085- 0593", "99085- 0593", "telefone"),
        ("conta 0161436- 9", "0161436", None),
    ]:
        assert conferir(fonte, valor, fonte, campo) == (True, ""), fonte
