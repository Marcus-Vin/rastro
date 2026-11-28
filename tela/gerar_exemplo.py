"""Gera saidas/exemplo/: dados falsos para a tela funcionar antes dos outros blocos.

Tudo aqui é inventado e pequeno (7 BOs na rede da Ana). Os números da tela
real saem do corpus do P1 e das saídas de P2 e P3. Rodar: python -m tela.gerar_exemplo
"""

import hashlib
import json
import secrets
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey

PASTA = Path(__file__).resolve().parent.parent / "saidas" / "exemplo"


def d(campo, valor_original, papel, trecho, fonte, padronizado=None, aceito=True, motivo=""):
    return {
        "campo": campo, "valor_original": valor_original, "papel": papel, "trecho": trecho,
        "fonte": fonte, "padronizado": padronizado if padronizado is not None else valor_original,
        "aceito": aceito, "motivo": motivo,
    }


# ---------------- BOs (lado da polícia) ----------------

BOS = [
    {
        "id": "BO-0001", "delegacia": "DP Mangabeira", "registrado_em": "2026-10-14",
        "texto": (
            "Boa noite. Vi no marketplace um anúncio de uma moto CG 160 2019 por R$ 3.500,00, bem abaixo "
            "do preço. Chamei o vendedor no zap e ele disse que tinha mais gente interessada e pediu um sinal "
            "de R$ 800 pra segurar a moto. Fiz o pix pra chave (83) 99123-4567, que aparecia no nome de "
            "MARCOS S LIMA, banco aurora. Depois do pix ele parou de responder e me bloqueou. Meu telefone "
            "pra contato é 83 98877-6655. Liguei no 0800 721 0000 do meu banco e mandaram fazer o BO."
        ),
        "anexos": [
            {"tipo": "comprovante_pix", "texto": (
                "COMPROVANTE DE TRANSFERÊNCIA PIX\nData: 14/10/2026 19:02\nValor: R$ 800,00\n"
                "Destino: MARCOS SILVA LIMA\nCPF: ***.123.456-**\nInstituição: BANCO AURORA\n"
                "Chave Pix: 83991234567\nID: E99000002202610141902AB12CD34")},
            {"tipo": "conversa", "texto": (
                "Vendedor: boa noite amigo, a moto ta top, unico dono\n"
                "Vendedor: tenho mais 3 interessado, se mandar o sinal hj ela é sua\n"
                "Ana: ok vou mandar\nVendedor: manda no pix (83) 99123-4567")},
        ],
    },
    {
        "id": "BO-0004", "delegacia": "DP Bancários", "registrado_em": "2026-10-16",
        "texto": (
            "comprei uma moto pela internet e era golpe. mandei 750 reais no pix 83 9 9123 4567 era um tal de "
            "Marcos Lima do banco aurora, depois sumiu"
        ),
        "anexos": [],
    },
    {
        "id": "BO-0007", "delegacia": "Central de Flagrantes", "registrado_em": "2026-10-18",
        "texto": (
            "A comunicante relata que negociou uma motocicleta anunciada em rede social e transferiu R$ 900,00 "
            "via Pix para a chave +55 83 99123-4567. Posteriormente o anunciante pediu mais um valor e passou a "
            "conta bco aurora ag 1 cc 45123-9 em nome de M. S. LIMA."
        ),
        "anexos": [],
    },
    {
        "id": "BO-0012", "delegacia": "DP Mangabeira", "registrado_em": "2026-10-20",
        "texto": (
            "Fui vitima de golpe de venda de moto. Fiz o pix de 800 pra chave 83991234576 do MARCOS S. LIMA, "
            "aurora. O cara falou que se mandar o sinal hj ela é sua."
        ),
        "anexos": [],
    },
    {
        "id": "BO-0015", "delegacia": "DP Cabedelo", "registrado_em": "2026-10-21",
        "texto": (
            "Vi a moto anunciada e o vendedor João pediu o pix no email motosjp.vendas@exemplo.com, banco "
            "litoral, no nome de JOAO PEREIRA SOUZA. Paguei 700 reais."
        ),
        "anexos": [
            {"tipo": "conversa", "texto": (
                "Vendedor: se nao cair no email manda nesse outro pix 83991234567\n"
                "Vendedor: tenho mais 3 interessado, se mandar o sinal hj ela é sua")},
        ],
    },
    {
        "id": "BO-0019", "delegacia": "DP Bayeux", "registrado_em": "2026-10-23",
        "texto": "Paguei R$ 850 de sinal de uma moto. Chave do pix: MotosJP.Vendas@exemplo.com. Banco Litoral.",
        "anexos": [
            {"tipo": "comprovante_pix", "texto": (
                "Pix enviado\nR$ 850,00\nJOAO P SOUZA\nBANCO LITORAL\nAgência: 0002 Conta: 0099881-1\n23/10/2026 21:40")},
        ],
    },
    {
        "id": "BO-0022", "delegacia": "DP Santa Rita", "registrado_em": "2026-10-25",
        "texto": (
            "O vendedor da moto (email motosjp.vendas @ exemplo.com) mandou pagar numa chave aleatória porque "
            "a dele tava com limite. Paguei 600."
        ),
        "anexos": [
            {"tipo": "comprovante_pix", "texto": (
                "Comprovante Pix\nValor R$ 600,00\nRENATA ALVES COSTA\nBanco Serra - Ag 0003 - CC 0012345-6\n"
                "Chave: 4f9c2a7e-1b3d-4c8a-9e6f-2d7b8a1c5e30")},
        ],
    },
    {
        "id": "BO-0033", "delegacia": "DP Mangabeira", "registrado_em": "2026-10-19",
        "texto": (
            "Me ofereceram uma vaga de emprego e pediram 300 reais pra taxa do uniforme. Fiz o pix pra MARCOS "
            "LIMA, banco serra, chave marcos.lima.rh@exemplo.com."
        ),
        "anexos": [
            {"tipo": "comprovante_pix", "texto": "Pix R$ 300,00\nMARCOS LIMA\nCPF: ***.987.654-**\nBANCO SERRA"},
        ],
    },
    {
        "id": "BO-0040", "delegacia": "DP Cabedelo", "registrado_em": "2026-10-22",
        "texto": "Anúncio de bicicleta elétrica. Paguei 500 no pix 11 98765-0000 da CARLA MENDES, banco litoral.",
        "anexos": [
            {"tipo": "conversa", "texto": "Vendedora: tenho mais 3 interessado, se mandar o sinal hj ela é sua"},
        ],
    },
    {
        "id": "BO-0050", "delegacia": "DP Bancários", "registrado_em": "2026-10-24",
        "texto": "Recebi uma ligação de falsa central do banco e passei meus dados. Não fiz pix.",
        "anexos": [],
    },
]

EXTRACAO_POLICIA = {"itens": [
    {"id": "BO-0001", "dados": [
        d("chave_pix", "(83) 99123-4567", "golpista", "Fiz o pix pra chave (83) 99123-4567", "texto", "83991234567"),
        d("nome", "MARCOS S LIMA", "golpista", "no nome de MARCOS S LIMA", "texto"),
        d("banco", "banco aurora", "golpista", "MARCOS S LIMA, banco aurora", "texto", "AUR"),
        d("valor", "R$ 800", "golpista", "pediu um sinal de R$ 800", "texto", "800"),
        d("telefone", "83 98877-6655", "vitima", "Meu telefone pra contato é 83 98877-6655", "texto", "83988776655",
          False, "telefone da vítima: não liga casos"),
        d("telefone", "0800 721 0000", "instituicao", "Liguei no 0800 721 0000 do meu banco", "texto", "08007210000",
          False, "telefone de instituição: não liga casos"),
        d("valor", "R$ 800,00", "golpista", "Valor: R$ 800,00", "comprovante_pix", "800"),
        d("data_hora", "14/10/2026 19:02", "golpista", "Data: 14/10/2026 19:02", "comprovante_pix", "2026-10-14T19:02"),
        d("nome", "MARCOS SILVA LIMA", "golpista", "Destino: MARCOS SILVA LIMA", "comprovante_pix"),
        d("cpf_mascarado", "***.123.456-**", "golpista", "CPF: ***.123.456-**", "comprovante_pix", "123456"),
        d("chave_pix", "83991234567", "golpista", "Chave Pix: 83991234567", "comprovante_pix"),
        d("e2e", "E99000002202610141902AB12CD34", "golpista", "ID: E99000002202610141902AB12CD34", "comprovante_pix"),
        d("frase_golpista", "se mandar o sinal hj ela é sua", "golpista",
          "tenho mais 3 interessado, se mandar o sinal hj ela é sua", "conversa"),
    ]},
    {"id": "BO-0004", "dados": [
        d("valor", "750 reais", "golpista", "mandei 750 reais", "texto", "750"),
        d("chave_pix", "83 9 9123 4567", "golpista", "no pix 83 9 9123 4567", "texto", "83991234567"),
        d("nome", "Marcos Lima", "golpista", "era um tal de Marcos Lima", "texto", "MARCOS LIMA"),
        d("banco", "banco aurora", "golpista", "Marcos Lima do banco aurora", "texto", "AUR"),
    ]},
    {"id": "BO-0007", "dados": [
        d("valor", "R$ 900,00", "golpista", "transferiu R$ 900,00", "texto", "900"),
        d("chave_pix", "+55 83 99123-4567", "golpista", "para a chave +55 83 99123-4567", "texto", "83991234567"),
        d("conta", "bco aurora ag 1 cc 45123-9", "golpista", "conta bco aurora ag 1 cc 45123-9", "texto",
          "AUR-0001-0045123-9"),
        d("nome", "M. S. LIMA", "golpista", "em nome de M. S. LIMA", "texto", "M S LIMA"),
    ]},
    {"id": "BO-0012", "dados": [
        d("valor", "800", "golpista", "Fiz o pix de 800", "texto", "800"),
        d("chave_pix", "83991234576", "golpista", "pra chave 83991234576", "texto"),
        d("nome", "MARCOS S. LIMA", "golpista", "do MARCOS S. LIMA", "texto", "MARCOS S LIMA"),
        d("banco", "aurora", "golpista", "MARCOS S. LIMA, aurora", "texto", "AUR"),
        d("frase_golpista", "se mandar o sinal hj ela é sua", "golpista", "se mandar o sinal hj ela é sua", "texto"),
    ]},
    {"id": "BO-0015", "dados": [
        d("chave_pix", "motosjp.vendas@exemplo.com", "golpista", "no email motosjp.vendas@exemplo.com", "texto"),
        d("banco", "banco litoral", "golpista", "banco litoral", "texto", "LIT"),
        d("nome", "JOAO PEREIRA SOUZA", "golpista", "no nome de JOAO PEREIRA SOUZA", "texto"),
        d("valor", "700 reais", "golpista", "Paguei 700 reais", "texto", "700"),
        d("chave_pix", "83991234567", "golpista", "manda nesse outro pix 83991234567", "conversa"),
        d("frase_golpista", "se mandar o sinal hj ela é sua", "golpista", "se mandar o sinal hj ela é sua", "conversa"),
    ]},
    {"id": "BO-0019", "dados": [
        d("valor", "R$ 850", "golpista", "Paguei R$ 850 de sinal", "texto", "850"),
        d("chave_pix", "MotosJP.Vendas@exemplo.com", "golpista", "Chave do pix: MotosJP.Vendas@exemplo.com", "texto",
          "motosjp.vendas@exemplo.com"),
        d("nome", "JOAO P SOUZA", "golpista", "JOAO P SOUZA", "comprovante_pix"),
        d("conta", "Agência: 0002 Conta: 0099881-1", "golpista", "Agência: 0002 Conta: 0099881-1", "comprovante_pix",
          "LIT-0002-0099881-1"),
    ]},
    {"id": "BO-0022", "dados": [
        d("chave_pix", "motosjp.vendas @ exemplo.com", "golpista", "(email motosjp.vendas @ exemplo.com)", "texto",
          "motosjp.vendas@exemplo.com"),
        d("valor", "600", "golpista", "Paguei 600", "texto", "600"),
        d("nome", "RENATA ALVES COSTA", "golpista", "RENATA ALVES COSTA", "comprovante_pix"),
        d("conta", "Banco Serra - Ag 0003 - CC 0012345-6", "golpista", "Banco Serra - Ag 0003 - CC 0012345-6",
          "comprovante_pix", "SER-0003-0012345-6"),
        d("chave_pix", "4f9c2a7e-1b3d-4c8a-9e6f-2d7b8a1c5e30", "golpista",
          "Chave: 4f9c2a7e-1b3d-4c8a-9e6f-2d7b8a1c5e30", "comprovante_pix"),
    ]},
    {"id": "BO-0033", "dados": [
        d("valor", "300 reais", "golpista", "pediram 300 reais", "texto", "300"),
        d("nome", "MARCOS LIMA", "golpista", "pix pra MARCOS LIMA", "texto"),
        d("banco", "banco serra", "golpista", "MARCOS LIMA, banco serra", "texto", "SER"),
        d("chave_pix", "marcos.lima.rh@exemplo.com", "golpista", "chave marcos.lima.rh@exemplo.com", "texto"),
        d("cpf_mascarado", "***.987.654-**", "golpista", "CPF: ***.987.654-**", "comprovante_pix", "987654"),
    ]},
    {"id": "BO-0040", "dados": [
        d("valor", "500", "golpista", "Paguei 500", "texto", "500"),
        d("chave_pix", "11 98765-0000", "golpista", "no pix 11 98765-0000", "texto", "11987650000"),
        d("nome", "CARLA MENDES", "golpista", "da CARLA MENDES", "texto"),
        d("frase_golpista", "se mandar o sinal hj ela é sua", "golpista", "se mandar o sinal hj ela é sua", "conversa"),
    ]},
    {"id": "BO-0050", "dados": []},
]}

LOTE_NOVO = ["BO-0001", "BO-0022", "BO-0040", "BO-0050"]

R1 = ["BO-0001", "BO-0004", "BO-0007", "BO-0012", "BO-0015", "BO-0019", "BO-0022"]


def lig(a, b, tipo, motivo, ta, tb):
    return {"a": a, "b": b, "tipo": tipo, "motivo": motivo, "trechos": [ta, tb]}


GRUPOS_POLICIA = {"sistema": "policia", "grupos": [
    {"grupo_id": "G-1", "itens": R1,
     "contas": ["AUR-0001-0045123-9", "LIT-0002-0099881-1", "SER-0003-0012345-6"],
     "ligacoes": [
         lig("BO-0001", "BO-0004", "certa", "mesma chave Pix 83991234567",
             "Fiz o pix pra chave (83) 99123-4567", "no pix 83 9 9123 4567"),
         lig("BO-0001", "BO-0007", "certa", "mesma chave Pix 83991234567",
             "Chave Pix: 83991234567", "para a chave +55 83 99123-4567"),
         lig("BO-0001", "BO-0012", "provavel",
             "chave a 1 dígito (67 × 76, troca de vizinhos), nome e banco compatíveis",
             "Chave Pix: 83991234567", "pra chave 83991234576"),
         lig("BO-0001", "BO-0015", "certa", "mesma chave Pix 83991234567",
             "Chave Pix: 83991234567", "manda nesse outro pix 83991234567"),
         lig("BO-0015", "BO-0019", "certa", "mesma chave Pix motosjp.vendas@exemplo.com",
             "no email motosjp.vendas@exemplo.com", "Chave do pix: MotosJP.Vendas@exemplo.com"),
         lig("BO-0015", "BO-0022", "certa", "mesmo e-mail do golpista motosjp.vendas@exemplo.com",
             "no email motosjp.vendas@exemplo.com", "(email motosjp.vendas @ exemplo.com)"),
     ]},
]}

TRAVAS_POLICIA = [
    {"a": "BO-0001", "b": "BO-0033", "tipo": "homonimo",
     "motivo": "nome compatível (MARCOS LIMA), mas o CPF do meio é diferente: 123.456 × 987.654",
     "trechos": ["CPF: ***.123.456-**", "CPF: ***.987.654-**"]},
    {"a": "BO-0001", "b": "BO-0040", "tipo": "jeito",
     "motivo": "mesma frase do golpista; é só sugestão ao investigador, não junta a rede sem dado em comum",
     "trechos": ["se mandar o sinal hj ela é sua", "se mandar o sinal hj ela é sua"]},
]

# ---------------- Lado do banco ----------------

CONTESTACAO_ANA = {
    "id": "MED-0007", "protocolo": "MED-2026-000123", "aberta_em": "2026-10-14T19:40",
    "e2e": "E99000002202610141902AB12CD34", "valor": 800.0, "pago_em": "2026-10-14T19:02",
    "conta_recebedora": "AUR-0001-0045123-9", "chave_pix": "83991234567",
    "texto": ("Fiz um pix de 800 reais de sinal de uma moto anunciada, o vendedor Marcos parou de responder "
              "e me bloqueou no whatsapp. Quero a devolução."),
}

EXTRACAO_BANCO = {"itens": [
    {"id": "MED-0007", "dados": [
        d("valor", "800 reais", "golpista", "Fiz um pix de 800 reais", "contestacao", "800"),
        d("nome", "Marcos", "golpista", "o vendedor Marcos parou de responder", "contestacao", "MARCOS"),
        d("frase_golpista", "parou de responder e me bloqueou", "golpista",
          "parou de responder e me bloqueou no whatsapp", "contestacao"),
    ]},
]}


def sinais(dias, pagadores, repasse, saldo, contest):
    return [
        {"sinal": "conta_nova", "texto": f"aberta há {dias} dias", "ativo": dias < 30, "peso": 1},
        {"sinal": "muitos_pagadores", "texto": f"{pagadores} pagadores distintos em 30 dias", "ativo": pagadores >= 20, "peso": 1},
        {"sinal": "repasse_rapido", "texto": f"repassa em {repasse} min", "ativo": repasse < 10, "peso": 1},
        {"sinal": "saldo_zerado", "texto": f"saldo R$ {saldo:.2f}".replace(".", ","), "ativo": saldo < 50, "peso": 1},
        {"sinal": "contestacoes", "texto": f"{contest} contestações no MED", "ativo": contest >= 3, "peso": 1},
    ]


def conta(conta_id, banco, titular, s):
    nota = sum(x["peso"] for x in s if x["ativo"])
    contest = int(s[-1]["texto"].split()[0])
    return {"conta_id": conta_id, "banco": banco, "titular_nome": titular, "nota": nota, "corte": 3,
            "suspeita": nota >= 3, "sinais": s, "contestacoes": contest}


BANCO_SUSPEITAS = {"contas": [
    conta("AUR-0001-0045123-9", "Banco Aurora", "MARCOS SILVA LIMA", sinais(6, 41, 3, 12.40, 12)),
    conta("LIT-0002-0099881-1", "Banco Litoral", "JOAO PEREIRA SOUZA", sinais(9, 28, 4, 3.10, 9)),
    conta("SER-0003-0012345-6", "Banco Serra", "RENATA ALVES COSTA", sinais(20, 17, 6, 0.0, 6)),
    conta("AUR-0001-0067890-3", "Banco Aurora", "PAULO R NUNES", sinais(4, 33, 2, 1.0, 5)),
    conta("LIT-0002-0031415-9", "Banco Litoral", "PADARIA BOM PAO LTDA", sinais(2400, 310, 2880, 8450.0, 1)),
]}

# ---------------- Hub cego (PSI de verdade, com X25519) ----------------

POLICIA_IDS = [
    "chave:83991234567", "chave:83991234576", "conta:AUR-0001-0045123-9",
    "chave:motosjp.vendas@exemplo.com", "conta:LIT-0002-0099881-1",
    "chave:4f9c2a7e-1b3d-4c8a-9e6f-2d7b8a1c5e30", "conta:SER-0003-0012345-6",
    "chave:21955554444", "conta:AUR-0001-0011111-1",
]
BANCO_IDS = {
    "conta:AUR-0001-0045123-9": 12, "chave:83991234567": 12,
    "conta:LIT-0002-0099881-1": 9, "chave:motosjp.vendas@exemplo.com": 9,
    "conta:SER-0003-0012345-6": 6, "chave:4f9c2a7e-1b3d-4c8a-9e6f-2d7b8a1c5e30": 6,
    "conta:AUR-0001-0067890-3": 5, "chave:31944443333": 5,
}


def _mul(k, u):
    return X25519PrivateKey.from_private_bytes(k).exchange(X25519PublicKey.from_public_bytes(u))


def _h(x):
    return hashlib.sha256(b"rastro-psi|" + x.encode()).digest()


def hub():
    a, b = secrets.token_bytes(32), secrets.token_bytes(32)
    pol = [(x, _mul(b, _mul(a, _h(x))).hex()) for x in POLICIA_IDS]
    ban = [(y, _mul(a, _mul(b, _h(y))).hex()) for y in BANCO_IDS]
    ban_set = {c for _, c in ban}
    batidas = [c for _, c in pol if c in ban_set]
    return {
        "policia": [c for _, c in pol],
        "banco": [c for _, c in ban],
        "batidas": batidas,
        "policia_ve": [{"cifrado": c, "identificador": x, "contestacoes": BANCO_IDS[x]}
                       for x, c in pol if c in ban_set],
        "banco_ve": {"quantos_bateram": len(batidas)},
    }


# ---------------- Zona vermelha (só o cofre abre) ----------------

CENTRAL = "SER-0003-0077001-4"


def lanc(em, tipo, valor, contraparte, e2e=None):
    return {"em": em, "tipo": tipo, "valor": valor, "contraparte": contraparte, "e2e": e2e}


EXTRATOS = [
    {"conta_id": "AUR-0001-0045123-9", "lancamentos": [
        lanc("2026-10-14T19:02", "entrada", 800.0, "pagador", "E99000002202610141902AB12CD34"),
        lanc("2026-10-14T19:05", "saida", 790.0, CENTRAL),
        lanc("2026-10-16T10:11", "entrada", 750.0, "pagador"),
        lanc("2026-10-16T10:14", "saida", 740.0, CENTRAL),
        lanc("2026-10-18T15:30", "entrada", 900.0, "pagador"),
        lanc("2026-10-18T15:33", "saida", 890.0, CENTRAL),
    ]},
    {"conta_id": "LIT-0002-0099881-1", "lancamentos": [
        lanc("2026-10-21T20:02", "entrada", 700.0, "pagador"),
        lanc("2026-10-21T20:06", "saida", 690.0, CENTRAL),
        lanc("2026-10-23T21:40", "entrada", 850.0, "pagador"),
        lanc("2026-10-23T21:44", "saida", 840.0, CENTRAL),
    ]},
    {"conta_id": "SER-0003-0012345-6", "lancamentos": [
        lanc("2026-10-25T09:15", "entrada", 600.0, "pagador"),
        lanc("2026-10-25T09:21", "saida", 590.0, CENTRAL),
    ]},
    {"conta_id": CENTRAL, "lancamentos": [
        lanc("2026-10-14T19:05", "entrada", 790.0, "AUR-0001-0045123-9"),
        lanc("2026-10-26T14:00", "saida", 3000.0, "saque em espécie"),
        lanc("2026-10-27T11:20", "saida", 1500.0, "corretora de cripto"),
    ]},
]

# ---------------- COAF simulado: a base de comunicações ----------------
# "rastro_banco": o que o Rastro Banco marcou e comunicou agora.
# "historico": o que os bancos já tinham comunicado antes (inclusive contas que o Rastro Banco não vê).


def com(cid, banco, em, tipo, conta_id, titular, cpf, periodo, creditos, debitos, pagadores, contrapartes, descricao, origem):
    return {"id": cid, "banco": banco, "comunicada_em": em, "tipo": tipo, "conta_id": conta_id,
            "titular_nome": titular, "titular_cpf_mascarado": cpf,
            "movimentacao": {"periodo": periodo, "creditos": creditos, "debitos": debitos,
                             "pagadores_distintos": pagadores},
            "contrapartes": [{"conta_id": c, "enviado": v} for c, v in contrapartes],
            "descricao": descricao, "origem": origem}


COAF_COMUNICACOES = [
    com("COM-AUR-0007", "AUR", "2026-10-20", "suspeita", "AUR-0001-0045123-9", "MARCOS SILVA LIMA", "***.123.456-**",
        ["2026-10-08", "2026-10-19"], 31200.0, 31050.0, 41, [(CENTRAL, 2420.0)],
        "Conta aberta há 6 dias recebe Pix de dezenas de pagadores distintos e repassa em minutos a uma "
        "única conta em outra instituição. Saldo mantido perto de zero.", "rastro_banco"),
    com("COM-LIT-0002", "LIT", "2026-10-27", "suspeita", "LIT-0002-0099881-1", "JOAO PEREIRA SOUZA", "***.987.654-**",
        ["2026-10-18", "2026-10-26"], 18400.0, 18320.0, 28, [(CENTRAL, 1530.0)],
        "Créditos fracionados de pessoas físicas sem relação aparente com o titular, repassados no mesmo dia.",
        "rastro_banco"),
    com("COM-SER-0011", "SER", "2026-10-29", "suspeita", "SER-0003-0012345-6", "RENATA ALVES COSTA", "***.321.987-**",
        ["2026-10-20", "2026-10-28"], 9700.0, 9690.0, 17, [(CENTRAL, 590.0)],
        "Movimentação incompatível com a renda declarada; repasses para conta de terceiro no próprio banco.",
        "historico"),
    com("COM-SER-0019", "SER", "2026-10-28", "automatica", CENTRAL, "CLAUDIO M DIAS", "***.555.210-**",
        ["2026-10-14", "2026-10-27"], 4540.0, 4500.0, 3, [("saque em espécie", 3000.0), ("corretora de cripto", 1500.0)],
        "Saque em espécie acima do limite de comunicação automática, logo depois de créditos de contas "
        "recém-abertas em outras instituições.", "historico"),
    com("COM-AUR-0031", "AUR", "2026-10-02", "suspeita", "AUR-0001-0067890-3", "PAULO R NUNES", "***.777.888-**",
        ["2026-09-20", "2026-10-01"], 14100.0, 14000.0, 33, [("LIT-0002-0055501-2", 13900.0)],
        "Conta nova com muitos pagadores distintos.", "rastro_banco"),
    com("COM-LIT-0044", "LIT", "2026-09-12", "automatica", "LIT-0002-0031415-9", "PADARIA BOM PAO LTDA", "**.***.418/0001-**",
        ["2026-09-01", "2026-09-11"], 61200.0, 60800.0, 310, [],
        "Depósito em espécie acima do limite de comunicação automática.", "historico"),
]

# ---------------- Placar (números de exemplo, não medidos) ----------------

PLACAR = {
    "exemplo": True,
    "sistemas": [
        {"sistema": "busca_exata", "acerto": 1.0, "alcance": 0.06, "fusoes_erradas": 0, "precisao_contas": None,
         "r1_achadas": 2, "r1_total": 34},
        {"sistema": "policia", "acerto": 0.97, "alcance": 0.21, "fusoes_erradas": 0, "precisao_contas": None,
         "r1_achadas": 7, "r1_total": 34},
        {"sistema": "banco", "acerto": 0.95, "alcance": 0.79, "fusoes_erradas": 0, "precisao_contas": 0.8,
         "r1_achadas": 27, "r1_total": 34},
        {"sistema": "cruzado", "acerto": 0.96, "alcance": 1.0, "fusoes_erradas": 0, "precisao_contas": 0.8,
         "r1_achadas": 34, "r1_total": 34},
    ],
    "projecao": {"bos_ano": 2260000, "fracao_em_redes": 0.41, "bos_em_redes": 926600},
}

AO_VIVO = {
    "texto": ("Comprei uma moto no face, o cara pediu 650 de sinal no pix 83-99123-4567, nome Marcos, "
              "e disse que se mandar o sinal hj ela é sua."),
    "resultado": {
        "dados": [
            d("valor", "650", "golpista", "pediu 650 de sinal", "texto", "650"),
            d("chave_pix", "83-99123-4567", "golpista", "no pix 83-99123-4567", "texto", "83991234567"),
            d("nome", "Marcos", "golpista", "nome Marcos", "texto", "MARCOS"),
            d("frase_golpista", "se mandar o sinal hj ela é sua", "golpista",
              "disse que se mandar o sinal hj ela é sua", "texto"),
        ],
        "rede_id": "G-1",
        "ligacoes": [lig("NOVO", "BO-0001", "certa", "mesma chave Pix 83991234567",
                         "no pix 83-99123-4567", "Chave Pix: 83991234567")],
        "motivo": "a chave citada já está na rede da Ana",
    },
}

# ---------------- Log encadeado ----------------


def _hash_evento(ev):
    return hashlib.sha256(json.dumps(ev, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def log():
    eventos, anterior = [], "0" * 64
    linhas = [
        ("2026-11-28T10:00:00", "policia", "lista_enviada", "9 identificadores cifrados"),
        ("2026-11-28T10:00:01", "banco", "lista_enviada", "8 identificadores cifrados"),
        ("2026-11-28T10:00:02", "hub", "cruzamento_feito", "6 em comum"),
    ]
    for seq, (em, ator, acao, detalhe) in enumerate(linhas, 1):
        ev = {"seq": seq, "em": em, "ator": ator, "acao": acao, "detalhe": detalhe, "hash_anterior": anterior}
        ev["hash"] = _hash_evento(ev)
        anterior = ev["hash"]
        eventos.append(ev)
    return eventos


def conferir_trechos():
    fontes = {b["id"]: [b["texto"]] + [a["texto"] for a in b["anexos"]] for b in BOS}
    fontes["MED-0007"] = [CONTESTACAO_ANA["texto"]]
    for ext in (EXTRACAO_POLICIA, EXTRACAO_BANCO):
        for item in ext["itens"]:
            for dado in item["dados"]:
                assert any(dado["trecho"] in f for f in fontes[item["id"]]), (item["id"], dado["trecho"])
                assert dado["valor_original"] in dado["trecho"], (item["id"], dado["valor_original"])
    for dado in AO_VIVO["resultado"]["dados"]:
        assert dado["trecho"] in AO_VIVO["texto"], dado["trecho"]


def gravar(nome, obj):
    caminho = PASTA / nome
    if nome.endswith(".jsonl"):
        texto = "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in obj)
    else:
        texto = json.dumps(obj, ensure_ascii=False, indent=1) + "\n"
    caminho.write_text(texto, encoding="utf-8", newline="\n")


def main():
    conferir_trechos()
    PASTA.mkdir(parents=True, exist_ok=True)
    gravar("bos.jsonl", BOS)
    gravar("contestacoes.jsonl", [CONTESTACAO_ANA])
    gravar("policia_extracao.json", EXTRACAO_POLICIA)
    gravar("grupos_policia.json", GRUPOS_POLICIA)
    gravar("policia_travas.json", TRAVAS_POLICIA)
    gravar("banco_extracao.json", EXTRACAO_BANCO)
    gravar("banco_suspeitas.json", BANCO_SUSPEITAS)
    gravar("hub_resultado.json", hub())
    gravar("extratos.jsonl", EXTRATOS)
    gravar("coaf_comunicacoes.jsonl", COAF_COMUNICACOES)
    gravar("placar.json", PLACAR)
    gravar("ao_vivo_exemplo.json", AO_VIVO)
    gravar("banco_ids.json", BANCO_IDS)
    gravar("lote_novo.json", LOTE_NOVO)
    gravar("log.jsonl", log())
    print(f"ok: {PASTA}")


if __name__ == "__main__":
    main()
