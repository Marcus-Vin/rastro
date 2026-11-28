"""Leitura de uma contestação do MED: a IA propõe os dados e o código confere cada um.

ESCOPO.md, Bloco 3, passo 1. É a mesma conferência do `ler_bo` do P2, com as peças
de `rastro/comum`. O dado recusado não some: fica na saída com `aceito=False` e o
`motivo`. Os campos que o sistema do banco já registra (conta, chave, E2E e valor)
entram sem passar pela IA.
"""

from pydantic import ValidationError

from rastro.comum import citacao, genericos, ia, normalizar
from rastro.comum.modelos import Dado, Leitura

TAREFA = "ler_contestacao"
FONTE = "contestacao"
AVISO_RECUSA = "a IA recusou esta contestação; tratada como não sei"

_NOME_DO_CAMPO = {
    "chave_pix": "chave Pix",
    "conta": "conta",
    "nome": "nome",
    "cpf_mascarado": "CPF",
    "banco": "banco",
    "valor": "valor",
    "data_hora": "data e hora",
    "telefone": "telefone",
    "e2e": "E2E",
    "frase_golpista": "frase",
}
_DONO = {"vitima": "da vítima", "instituicao": "de instituição"}
_CHAVES_DA_IA = ("campo", "valor_original", "papel", "trecho", "fonte")
# Campo do registro do MED -> campo do dado, na ordem em que entram na saída.
_ESTRUTURADOS = (("conta_recebedora", "conta"), ("chave_pix", "chave_pix"), ("e2e", "e2e"), ("valor", "valor"))


def _em_texto(campo: str, padronizado) -> str:
    if campo == "data_hora":
        return padronizado[0]
    if isinstance(padronizado, float):
        return str(int(padronizado)) if padronizado.is_integer() else f"{padronizado:.2f}"
    return str(padronizado)


def _item(dado: dict, padronizado: str = "", motivo: str = "", comprovado: bool = False) -> dict:
    item = {**dado, "padronizado": padronizado, "aceito": not motivo, "motivo": motivo, "comprovado": comprovado}
    if item["aceito"]:
        identificador = normalizar.identificador(dado["campo"], padronizado)
        if identificador:
            item["identificador"] = identificador
    return item


def _conferir(dado: Dado, relato: str) -> dict:
    """Confere um dado da IA contra o relato. O primeiro motivo que falhar fica em `motivo`."""
    bruto = dado.model_dump(mode="json")
    if not dado.valor_original.strip():
        return _item(bruto, motivo="valor vazio")
    if dado.fonte != FONTE:
        return _item(bruto, motivo="fonte não existe nesta contestação")
    certo, motivo = citacao.conferir(dado.trecho, dado.valor_original, relato, dado.campo)
    if not certo:
        return _item(bruto, motivo=motivo)
    padronizado = normalizar.normalizar(dado.campo, dado.valor_original)
    if padronizado is None:
        return _item(bruto, motivo="formato inválido")
    padronizado = _em_texto(dado.campo, padronizado)
    if dado.papel != "golpista":
        return _item(bruto, padronizado, f"{_NOME_DO_CAMPO[dado.campo]} {_DONO[dado.papel]}: não liga casos")
    if genericos.eh_generico(dado.campo, padronizado):
        return _item(bruto, padronizado, "dado genérico: não liga casos")
    return _item(bruto, padronizado)


def _fora_do_formato(bruto) -> dict | None:
    """Item que a IA devolveu fora do schema: fica na saída, recusado."""
    if not isinstance(bruto, dict):
        return None
    dado = {chave: bruto[chave] if isinstance(bruto.get(chave), str) else "" for chave in _CHAVES_DA_IA}
    return _item(dado, motivo="item fora do formato combinado")


def _estruturados(med: dict) -> list[dict]:
    """Os dados que o sistema do banco registrou no MED: comprovados, sem trecho e sem IA."""
    dados = []
    for chave, campo in _ESTRUTURADOS:
        valor = med.get(chave)
        if valor is None or valor == "":
            continue
        original = _em_texto(campo, valor)
        dado = {"campo": campo, "valor_original": original, "papel": "golpista", "trecho": "", "fonte": FONTE}
        padronizado = normalizar.normalizar(campo, original)
        if padronizado is None:
            dados.append(_item(dado, motivo="formato inválido"))
        else:
            dados.append(_item(dado, _em_texto(campo, padronizado), comprovado=True))
    return dados


def ler_contestacao(med: dict, forcar_ao_vivo: bool = False) -> dict:
    """Lê uma contestação com a IA e confere cada dado. Devolve o item de `banco_extracao.json`.

    `{"id", "dados": [{campo, valor_original, papel, trecho, fonte, padronizado, aceito, motivo,
    comprovado}]}`. Primeiro vêm os campos estruturados do MED (`comprovado=True`, `trecho`
    vazio), depois os dados do relato (`comprovado=False`: não há anexo). Dado aceito de
    chave_pix ou conta traz também `identificador`. Recusa da IA mantém só os estruturados,
    com `aviso` e `recusa=True`. Replay sem cache levanta `ia.CacheAusente`.
    """
    relato = med.get("texto") or ""
    # `ia.montar_fonte` chama de "texto" a parte principal; o relato vai como parte
    # "contestacao" para a citação ser conferida contra a fonte certa.
    entrada = {"id": med["id"], "texto": "", "anexos": [{"tipo": FONTE, "texto": relato}]}
    dados = _estruturados(med)
    resposta = ia.chamar(TAREFA, entrada, Leitura, forcar_ao_vivo=forcar_ao_vivo)
    if resposta.get("recusa"):
        return {"id": med["id"], "dados": dados, "aviso": AVISO_RECUSA, "recusa": True}

    for bruto in resposta.get("dados") or []:
        try:
            dados.append(_conferir(Dado.model_validate(bruto), relato))
        except ValidationError:
            recusado = _fora_do_formato(bruto)
            if recusado:
                dados.append(recusado)
    return {"id": med["id"], "dados": dados}
