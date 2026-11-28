"""Leitura de um BO: a IA propõe os dados e o código confere cada um.

ESCOPO.md, Bloco 2, passos 1 a 4. O dado recusado não some: fica na saída com
`aceito=False` e o `motivo`, porque a tela mostra o que foi descartado.
"""

import re
import unicodedata

from pydantic import ValidationError

from rastro.comum import citacao, genericos, ia, normalizar
from rastro.comum.modelos import Dado, Leitura

AVISO_RECUSA = "a IA recusou este BO; tratado como não sei"

# Ranking de confiança: comprovante > conversa > texto.
CONFIANCA = {"comprovante_pix": 3, "conversa": 2, "texto": 1}

# A frase é texto livre: frases diferentes no mesmo BO não são um erro a corrigir.
CAMPOS_SEM_RANKING = frozenset({"frase_golpista"})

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
    identificador: str | None = None  # só chave_pix e conta aceitas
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
        certo, motivo = citacao.conferir(dado.trecho, dado.valor_original, parte)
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


def _conferir(dado: Dado, bo: dict) -> DadoConferido:
    conferido = DadoConferido(**dado.model_dump())
    if not dado.valor_original.strip():
        conferido.motivo = "valor vazio"
        return conferido
    conferido.motivo = _conferir_citacao(dado, bo)
    if conferido.motivo:
        return conferido
    padronizado = normalizar.normalizar(dado.campo, dado.valor_original)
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


def _tipo_da_chave(dado: DadoConferido) -> str:
    """E-mail, chave aleatória e telefone são chaves diferentes: uma não corrige a outra."""
    if dado.campo != "chave_pix":
        return ""
    if "@" in dado.padronizado:
        return "email"
    return "aleatoria" if "-" in dado.padronizado else "telefone"


def _aplicar_ranking(dados: list[DadoConferido]) -> None:
    """No mesmo campo, valores diferentes: vale o da fonte de maior confiança.

    Só entra na disputa o dado que passou em todas as conferências.
    """
    aceitos_por_campo: dict[tuple[str, str], list[DadoConferido]] = {}
    for dado in dados:
        if dado.aceito and dado.campo not in CAMPOS_SEM_RANKING:
            aceitos_por_campo.setdefault((dado.campo, _tipo_da_chave(dado)), []).append(dado)
    for aceitos in aceitos_por_campo.values():
        melhor = max(aceitos, key=lambda d: CONFIANCA[d.fonte]).fonte
        valem = {d.padronizado for d in aceitos if d.fonte == melhor}
        for dado in aceitos:
            if dado.fonte != melhor and dado.padronizado not in valem:
                dado.aceito = False
                dado.motivo = f"corrigido por fonte melhor ({melhor})"


def _fora_do_formato(bruto) -> dict | None:
    """Item que a IA devolveu fora do schema: fica na saída, recusado."""
    if not isinstance(bruto, dict):
        return None
    item = {chave: bruto[chave] if isinstance(bruto.get(chave), str) else "" for chave in _CHAVES_DA_IA}
    return {**item, "padronizado": "", "aceito": False, "motivo": "item fora do formato combinado"}


def ler_bo(bo: dict, forcar_ao_vivo: bool = False) -> dict:
    """Lê um BO com a IA e confere cada dado. Devolve o item de `policia_extracao.json`.

    `{"id", "dados": [{campo, valor_original, papel, trecho, fonte, padronizado, aceito, motivo}]}`.
    Dado aceito de chave_pix ou conta traz também `identificador`; data_hora
    com hora aproximada traz `aproximada`. Recusa da IA vira `dados` vazio,
    com `aviso` e `recusa=True`. Replay sem cache levanta `ia.CacheAusente`.
    """
    entrada = {
        "id": bo["id"],
        "texto": bo.get("texto") or "",
        "anexos": [{"tipo": a["tipo"], "texto": a["texto"]} for a in bo.get("anexos") or []],
    }
    resposta = ia.chamar("ler_bo", entrada, Leitura, forcar_ao_vivo=forcar_ao_vivo)
    if resposta.get("recusa"):
        return {"id": bo["id"], "dados": [], "aviso": AVISO_RECUSA, "recusa": True}

    itens: list[DadoConferido | dict] = []
    for bruto in resposta.get("dados") or []:
        try:
            itens.append(_conferir(Dado.model_validate(bruto), bo))
        except ValidationError:
            recusado = _fora_do_formato(bruto)
            if recusado:
                itens.append(recusado)

    conferidos = [item for item in itens if isinstance(item, DadoConferido)]
    _aplicar_ranking(conferidos)
    for dado in conferidos:
        if dado.aceito:
            dado.identificador = normalizar.identificador(dado.campo, dado.padronizado)
    dados = [
        item.model_dump(mode="json", exclude_none=True) if isinstance(item, DadoConferido) else item
        for item in itens
    ]
    return {"id": bo["id"], "dados": dados}
