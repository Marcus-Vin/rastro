# PROVISÓRIO: trocar por rastro.coaf.pedir_rif

from rastro.policia.teste.normalizar import identificador

CONTA = "AUR-0001-0045123-9"
CHAVE = "83991234567"
CONTA_CENTRAL = "LIT-0002-0099882-0"


def pedir_rif(pedido: dict) -> dict:
    procedimento = pedido.get("procedimento") or {}
    if not (procedimento.get("tipo") and procedimento.get("numero") and pedido.get("motivo")):
        return {"status": "recusado", "rif": None, "motivo": "Informe o procedimento e o motivo."}
    if not pedido.get("medidas_anteriores") or len(pedido["alvos"]) > 20:
        return {"status": "recusado", "rif": None, "motivo": "O pedido exige BOs e até 20 alvos."}
    if not {identificador("conta", CONTA), identificador("chave_pix", CHAVE)}.intersection(pedido["alvos"]):
        return {"status": "nada_encontrado", "rif": None, "motivo": "Nenhuma comunicação encontrada."}
    rif = {
        "id": pedido["id"].replace("SEIC-", "RIF-", 1),
        "modalidade": "intercambio",
        "pedido_id": pedido["id"],
        "produzido_em": "2026-11-28",
        "destinatario": pedido["delegacia"],
        "envolvidos": [{
            "nome": "MARCOS SILVA LIMA", "cpf_mascarado": "***.123.456-**",
            "contas": [CONTA], "papel": "titular", "chaves_pix": [CHAVE],
        }],
        "comunicacoes": ["COM-AUR-0007"],
        "movimentacao": {"periodo": ["2026-10-08", "2026-10-19"], "creditos": 31200.0,
                         "debitos": 31050.0, "pagadores_distintos": 41},
        "contrapartes_principais": [{"conta_id": CONTA_CENTRAL, "recebido": 29800.0, "de": [CONTA]}],
        "narrativa": "Exemplo sintético do COAF simulado.",
        "aviso": "Relatório de inteligência. Não é prova. Uso restrito ao procedimento informado.",
    }
    return {"status": "rif", "rif": rif, "motivo": ""}
