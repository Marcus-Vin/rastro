"""Leitura de um BO: a IA propõe os dados e o código confere cada um.

ESCOPO.md, Bloco 2, passos 1 a 4. O dado recusado não some: fica na saída com
`aceito=False` e o `motivo`, porque a tela mostra o que foi descartado. O dado
aceito é marcado como comprovado (está num anexo) ou sem comprovação (só no relato).
"""

import re
import unicodedata

from pydantic import ValidationError

from rastro.comum import citacao, genericos, ia, normalizar
from rastro.comum.bancos import BANCOS
from rastro.comum.modelos import Dado, Leitura

AVISO_RECUSA = "a IA recusou este BO; tratado como não sei"

# Anexos que comprovam um dado, do mais forte para o mais fraco. O relato não comprova.
FONTES_QUE_COMPROVAM = ("comprovante_pix", "conversa")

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
# O qualificador só vale se estiver colado na hora: entre os dois, só preposição e artigo.
# Em "cerca de R$ 800 às 19:02", o "cerca de" é do valor e não da hora.
_APROXIMADA_ANTES = re.compile(
    r"(?:\bpor\s+volta|\bcerca|\baproximadamente|\bmais\s+ou\s+menos|\bumas?|\bpelas?"
    r"|\bperto|\bquase|\bem\s+torno|\+\s*-|~)(?:\s+(?:de|d[ao]s?|as|ao?|o))*\s*$"
)
_CHAVES_DA_IA = ("campo", "valor_original", "papel", "trecho", "fonte")


class DadoConferido(Dado):
    """O dado da IA depois da conferência do código."""

    padronizado: str = ""
    aceito: bool = False
    motivo: str = ""
    comprovado: bool = False
    comprovado_por: str | None = None  # "comprovante_pix" ou "conversa"
    identificador: str | None = None  # só chave_pix e conta aceitas
    sem_banco: str | None = None  # só conta recusada sem o banco: `<agência>-<conta>-<dígito>`
    aproximada: bool | None = None  # só data_hora


def _partes(bo: dict, fonte: str) -> list[str]:
    """Os textos do BO que respondem pela `fonte` indicada no dado."""
    if fonte == "texto":
        return [bo.get("texto") or ""]
    return [a.get("texto") or "" for a in bo.get("anexos") or [] if a.get("tipo") == fonte]


def _conferir_citacao(dado: Dado, bo: dict) -> str:
    partes = _partes(bo, dado.fonte)
    if not partes:
        return "fonte não existe neste BO"
    motivo = ""
    for parte in partes:
        certo, motivo = citacao.conferir(dado.trecho, dado.valor_original, parte, dado.campo)
        if certo:
            return ""
    return motivo


def _em_texto(campo: str, padronizado) -> tuple[str, bool | None]:
    """O padronizado como texto; para data_hora, também se a hora é aproximada."""
    if campo == "data_hora":
        hora, aproximada = padronizado
        return hora, aproximada
    if isinstance(padronizado, float):
        return (str(int(padronizado)) if padronizado.is_integer() else f"{padronizado:.2f}"), None
    return str(padronizado), None


def _aproximada_no_trecho(dado: Dado) -> bool:
    """A IA pode copiar só a hora e deixar o "por volta das" no trecho, colado antes do valor."""
    trecho, valor = " ".join(dado.trecho.split()), " ".join(dado.valor_original.split())
    antes = unicodedata.normalize("NFKD", trecho[: trecho.find(valor)].lower())
    antes = "".join(c for c in antes if not unicodedata.combining(c))
    return bool(_APROXIMADA_ANTES.search(antes))


def _bancos_do_golpista(dados: list[Dado], bo: dict) -> dict[str, set[str]]:
    """Códigos dos bancos que a IA leu como do golpista, por fonte, com a citação conferida.

    Vazio quando o BO traz mais de uma conta diferente: não dá para saber de qual
    delas é o banco.
    """
    contas = {
        tuple(int(numero) for numero in re.findall(r"\d+", dado.valor_original))
        for dado in dados
        if dado.campo == "conta" and dado.papel == "golpista"
    }
    if len(contas) > 1:
        return {}
    por_fonte: dict[str, set[str]] = {}
    for dado in dados:
        if dado.campo != "banco" or dado.papel != "golpista" or _conferir_citacao(dado, bo):
            continue
        codigo = normalizar.banco(dado.valor_original)
        if codigo:
            por_fonte.setdefault(dado.fonte, set()).add(codigo)
    return por_fonte


def _conta_com_banco_de_fora(dado: Dado, bancos: dict[str, set[str]]) -> str | None:
    """A IA pode copiar só agência e conta e deixar o banco fora do valor.

    O banco vem do único banco do golpista lido na mesma fonte (ou no BO, quando a
    fonte não cita banco). Com mais de um banco possível, a conta fica sem identificador.
    """
    candidatos = bancos.get(dado.fonte) or set().union(*bancos.values())
    if len(candidatos) != 1:
        return None
    (codigo,) = candidatos
    return normalizar.conta(f"{BANCOS[codigo]['nome']} {dado.valor_original}")


def _conferir(dado: Dado, bo: dict, bancos: dict[str, set[str]] | None = None) -> DadoConferido:
    conferido = DadoConferido(**dado.model_dump())
    if not dado.valor_original.strip():
        conferido.motivo = "valor vazio"
        return conferido
    conferido.motivo = _conferir_citacao(dado, bo)
    if conferido.motivo:
        return conferido
    padronizado = normalizar.normalizar(dado.campo, dado.valor_original)
    if padronizado is None and dado.campo == "conta":
        padronizado = _conta_com_banco_de_fora(dado, bancos or {})
    if padronizado is None and dado.campo == "conta":
        conferido.sem_banco = normalizar.conta_sem_banco(dado.valor_original)
        if conferido.sem_banco:
            conferido.motivo = "conta sem o banco"
            return conferido
    if padronizado is None:
        conferido.motivo = "formato inválido"
        return conferido
    conferido.padronizado, conferido.aproximada = _em_texto(dado.campo, padronizado)
    if dado.campo == "data_hora" and not conferido.aproximada:
        conferido.aproximada = _aproximada_no_trecho(dado)
    if dado.papel != "golpista":
        conferido.motivo = f"{_NOME_DO_CAMPO[dado.campo]} {_DONO[dado.papel]}: não liga casos"
        return conferido
    if genericos.eh_generico(dado.campo, conferido.padronizado):
        conferido.motivo = "dado genérico: não liga casos"
        return conferido
    conferido.aceito = True
    return conferido


def _marcar_comprovados(dados: list[DadoConferido]) -> None:
    """Comprovado é o dado aceito cujo (campo, padronizado) aparece, aceito, num anexo do BO.

    Nenhum dado é recusado aqui: o relato que discorda do comprovante continua
    aceito, só que sem comprovação.
    """
    fontes: dict[tuple[str, str], set[str]] = {}
    for dado in dados:
        if dado.aceito:
            fontes.setdefault((dado.campo, dado.padronizado), set()).add(dado.fonte)
    for dado in dados:
        if not dado.aceito:
            continue
        achadas = fontes[(dado.campo, dado.padronizado)]
        dado.comprovado_por = next((f for f in FONTES_QUE_COMPROVAM if f in achadas), None)
        dado.comprovado = dado.comprovado_por is not None


def _fora_do_formato(bruto) -> dict | None:
    """Item que a IA devolveu fora do schema: fica na saída, recusado."""
    if not isinstance(bruto, dict):
        return None
    item = {chave: bruto[chave] if isinstance(bruto.get(chave), str) else "" for chave in _CHAVES_DA_IA}
    return {**item, "padronizado": "", "aceito": False, "motivo": "item fora do formato combinado",
            "comprovado": False, "comprovado_por": None}


def _em_dict(dado: DadoConferido) -> dict:
    saida = dado.model_dump(mode="json")
    for opcional in ("identificador", "aproximada", "sem_banco"):
        if saida[opcional] is None:
            del saida[opcional]
    return saida


def ler_bo(bo: dict, forcar_ao_vivo: bool = False) -> dict:
    """Lê um BO com a IA e confere cada dado. Devolve o item de `policia_extracao.json`.

    `{"id", "dados": [{campo, valor_original, papel, trecho, fonte, padronizado, aceito, motivo,
    comprovado, comprovado_por}]}`. `comprovado` diz se o dado aceito também está num
    anexo do BO (`comprovado_por`: `comprovante_pix` ou `conversa`); o que só está no
    relato fica aceito e sem comprovação. Dado aceito de chave_pix ou conta traz também
    `identificador`; data_hora traz `aproximada`; conta recusada por vir sem o banco
    traz `sem_banco` (`<agência>-<conta>-<dígito>`), que as redes completam. Recusa da IA vira `dados` vazio,
    com `aviso` e `recusa=True`. Replay sem cache levanta `ia.CacheAusente`.
    """
    anexos = bo.get("anexos") or []
    if not isinstance(anexos, list) or not all(isinstance(a, dict) and isinstance(a.get("tipo"), str) for a in anexos):
        raise ValueError("anexo malformado: `anexos` é uma lista de {tipo, texto}, e todo anexo tem `tipo`")
    entrada = {
        "id": bo["id"],
        "texto": bo.get("texto") or "",
        "anexos": [{"tipo": a["tipo"], "texto": a.get("texto") or ""} for a in anexos],
    }
    resposta = ia.chamar("ler_bo", entrada, Leitura, forcar_ao_vivo=forcar_ao_vivo)
    if resposta.get("recusa"):
        return {"id": bo["id"], "dados": [], "aviso": AVISO_RECUSA, "recusa": True}

    propostos: list[Dado | dict] = []
    for bruto in resposta.get("dados") or []:
        try:
            propostos.append(Dado.model_validate(bruto))
        except ValidationError:
            recusado = _fora_do_formato(bruto)
            if recusado:
                propostos.append(recusado)
    bancos = _bancos_do_golpista([item for item in propostos if isinstance(item, Dado)], bo)
    itens: list[DadoConferido | dict] = [
        _conferir(item, bo, bancos) if isinstance(item, Dado) else item for item in propostos
    ]

    conferidos = [item for item in itens if isinstance(item, DadoConferido)]
    _marcar_comprovados(conferidos)
    for dado in conferidos:
        if dado.aceito:
            dado.identificador = normalizar.identificador(dado.campo, dado.padronizado)
    dados = [_em_dict(item) if isinstance(item, DadoConferido) else item for item in itens]
    return {"id": bo["id"], "dados": dados}
