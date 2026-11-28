"""Telefones e e-mails genéricos: aparecem em muitos BOs sem ser do golpista.

Lista fixa, feita com bom senso (o que uma delegacia de verdade veria). A
única entrada que vem do corpus é a central do FeiraJá, o marketplace fictício
da demo (ESCOPO, Parte 3, "Dado genérico"). Só vale para telefone e e-mail: chave Pix e conta nunca são
genéricas. A regra dos 15% fica em `montar_redes`.

Os valores chegam já padronizados pelo `normalizar.py`: telefone só com
dígitos, com DDD e sem +55; e-mail minúsculo e sem espaço.
"""

CAMPOS_COM_GENERICO = frozenset({"telefone", "email"})

# Número de serviço: 0800/0300/0500 valem para o país todo; 4003/4004 são
# centrais de atendimento e podem vir com ou sem o DDD na frente.
PREFIXOS_SERVICO = ("0800", "0300", "0500", "4003", "4004")
PREFIXOS_SERVICO_COM_DDD = ("4003", "4004")

# Remetente automático: a parte antes do @ de e-mail que ninguém responde.
REMETENTES_AUTOMATICOS = frozenset(
    {"noreply", "no-reply", "no_reply", "naoresponda", "nao-responda", "nao_responda", "nao.responda"}
)

GENERICOS: set[str] = {
    # telefones públicos de três e quatro dígitos que a vítima cita no relato
    "100",  # Disque Direitos Humanos
    "145",  # Banco Central
    "151",  # Procon
    "180",  # Central de Atendimento à Mulher
    "181",  # Disque Denúncia
    "190",  # Polícia Militar
    "197",  # Polícia Civil
    "1331",  # Anatel
    # atendimento de marketplace e de plataforma de anúncio
    "1130904412",  # central do FeiraJá (marketplace fictício da demo)
    "sac@olx.com.br",
    "atendimento@olx.com.br",
    "suporte@olx.com.br",
    "sac@mercadolivre.com.br",
    "atendimento@mercadolivre.com.br",
    "suporte@mercadolivre.com.br",
    "sac@mercadopago.com.br",
    "atendimento@mercadopago.com.br",
    "sac@shopee.com.br",
    "atendimento@shopee.com.br",
    "suporte@shopee.com.br",
    "sac@webmotors.com.br",
    "atendimento@webmotors.com.br",
    "sac@enjoei.com.br",
    "atendimento@enjoei.com.br",
    "support@facebook.com",
    "support@support.facebook.com",
    "support@whatsapp.com",
    "support@instagram.com",
}


def _telefone_de_servico(padronizado: str) -> bool:
    if padronizado.startswith(PREFIXOS_SERVICO):
        return True
    return len(padronizado) == 10 and padronizado[2:].startswith(PREFIXOS_SERVICO_COM_DDD)


def eh_generico(campo: str, padronizado: str) -> bool:
    """Diz se o valor padronizado é dado genérico, que não liga BOs.

    Só `telefone` e `email` podem ser genéricos. `chave_pix`, `conta` e os
    outros campos devolvem sempre `False`, mesmo com o valor na lista.
    """
    if campo not in CAMPOS_COM_GENERICO or not padronizado:
        return False
    if padronizado in GENERICOS:
        return True
    if campo == "telefone":
        return _telefone_de_servico(padronizado)
    return padronizado.partition("@")[0] in REMETENTES_AUTOMATICOS
