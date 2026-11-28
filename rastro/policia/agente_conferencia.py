"""Conferência, pelo código, do que o agente de análise do grafo conclui (issue #54).

A IA propõe e o código confere. Este módulo recebe a conclusão do modelo sem
confiança nenhuma e devolve cada achado com `aceito` e `motivo`. O achado
recusado fica na lista. Nada aqui liga BO, altera rede ou grava arquivo: as
sugestões saem só no retorno, sempre do tipo "jeito".

É Python puro sobre dicionários, sem IA, sem Neo4j e sem embeddings.
"""

import math
from itertools import combinations

from rastro.comum import normalizar
from rastro.policia.redes import nome_compativel

# Semelhança de roteiro só vira sugestão a partir deste score.
SCORE_MINIMO_SUGESTAO = 0.9
# No máximo este número de sugestões por consulta (as de maior score).
MAXIMO_SUGESTOES = 3
TAMANHO_MAXIMO_MOTIVO = 200

TIPOS_ACEITOS = frozenset({"mesma_rede", "parecido", "trava", "generico", "sem_contexto", "citado_em"})
TIPO_SUGESTAO = "jeito"

MOTIVO_NAO_VEIO_DO_GRAFO = "evidência não veio do grafo"
MOTIVO_HOMONIMO = "homônimo: CPF do meio diferente"
MOTIVO_GENERICO = "dado genérico não liga"
MOTIVO_SEM_EVIDENCIA = "achado sem evidência"
MOTIVO_MALFORMADO = "achado malformado"
MOTIVO_TIPO_DESCONHECIDO = "tipo de achado desconhecido"
MOTIVO_SEM_REDE = "mesma_rede sem rede do grafo nas evidências"
MOTIVO_SEM_IDENTIFICADOR = "mesma_rede sem identificador da rede citado pela entrada; nome igual não basta"
MOTIVO_BO_FORA_DA_REDE = "BO citado não está na rede da evidência"
MOTIVO_BO_NAO_CITA = "BO citado não traz o identificador nem o CPF da evidência"
MOTIVO_CPF_NAO_LIGA = "CPF não sustenta ligação; o tipo para CPF é citado_em"
MOTIVO_NOMES = "nomes incompatíveis: não dá para afirmar que é a mesma pessoa"
MOTIVO_SEM_SCORE = "par sem score de semelhança nesta conversa"
MOTIVO_SEM_TRAVA = "trava não consta no grafo"
MOTIVO_NAO_GENERICO = "o dado não consta como genérico no grafo"
MOTIVO_TEM_CONTEXTO = "o grafo tem contexto para esta entrada"

_MARCA_FONTE = "<fonte"
_TIPOS_DE_TRAVA_GENERICA = frozenset({"generico", "dado_generico"})


# ---------------- leitura defensiva ----------------

def _dict(valor) -> dict:
    return valor if isinstance(valor, dict) else {}


def _lista(valor) -> list:
    return valor if isinstance(valor, list) else []


def _textos(valor) -> list[str]:
    return [item.strip() for item in _lista(valor) if isinstance(item, str) and item.strip()]


def _texto(valor) -> str:
    return valor.strip() if isinstance(valor, str) else ""


def _strings(valor, achadas: set[str]) -> None:
    """Junta as strings de um JSON, em qualquer profundidade. Chave de dict não conta."""
    pilha = [valor]
    while pilha:
        item = pilha.pop()
        if isinstance(item, str):
            # Texto de BO vem dentro de <fonte>: é dado, e nada ali vira evidência.
            if _MARCA_FONTE not in item.lower():
                achadas.add(item.strip())
        elif isinstance(item, dict):
            pilha.extend(item.values())
        elif isinstance(item, list):
            pilha.extend(item)


# ---------------- o que o código sabe ----------------

class _Fatos:
    def __init__(self, entrada: dict, resultados: list, fatos: dict):
        entrada, fatos = _dict(entrada), _dict(fatos)
        self.tipo_entrada = _texto(entrada.get("tipo"))
        self.valor_entrada = _texto(entrada.get("valor"))
        self.bo_entrada = _texto(entrada.get("bo_id"))
        self.ids_entrada = set(_textos(entrada.get("identificadores")))
        if _texto(entrada.get("identificador")):
            self.ids_entrada.add(_texto(entrada.get("identificador")))

        self.vistos: set[str] = set()
        for resultado in _lista(resultados):
            _strings(_dict(resultado).get("saida"), self.vistos)
        # O BO consultado e os identificadores dele vieram do `ler_bo`, não do modelo.
        if self.tipo_entrada == "bo":
            self.vistos |= self.ids_entrada
            if self.bo_entrada:
                self.vistos.add(self.bo_entrada)

        self.bos_da_rede: dict[str, set[str]] = {}
        self.ids_da_rede: dict[str, set[str]] = {}
        for rede, dados in _dict(fatos.get("redes")).items():
            self.bos_da_rede[rede] = set(_textos(_dict(dados).get("bos")))
            self.ids_da_rede[rede] = set(_textos(_dict(dados).get("identificadores")))

        self.citacoes = {bo: set(_textos(ids)) for bo, ids in _dict(fatos.get("citacoes")).items()}
        self.cpf_meio = {bo: set(_textos(cpfs)) for bo, cpfs in _dict(fatos.get("cpf_meio")).items()}
        self.nomes = {bo: _textos(nomes) for bo, nomes in _dict(fatos.get("nomes")).items()}
        self.genericos = set(_textos(fatos.get("genericos")))
        self.bos_conhecidos = set(self.citacoes) | set(self.cpf_meio) | set(self.nomes)
        self.bos_conhecidos.update(*self.bos_da_rede.values())

        self.travas: dict[frozenset, list[dict]] = {}
        for trava in _lista(fatos.get("travas")):
            a, b = _texto(_dict(trava).get("a")), _texto(_dict(trava).get("b"))
            if a and b and a != b:
                self.travas.setdefault(frozenset((a, b)), []).append(trava)

        self.scores: dict[frozenset, float] = {}
        for item in _lista(fatos.get("scores")):
            item = _dict(item)
            a, b, score = _texto(item.get("a")), _texto(item.get("b")), item.get("score")
            if not a or not b or a == b:  # um BO nunca é parecido consigo mesmo
                continue
            if isinstance(score, bool) or not isinstance(score, (int, float)) or not math.isfinite(score):
                continue
            par = frozenset((a, b))
            self.scores[par] = max(float(score), self.scores.get(par, float(score)))

    def pontes_da_rede(self, rede: str) -> set[str]:
        """Os dados (pelo valor de contato) citados pelos BOs da rede, mais os identificadores dela."""
        ids = set(self.ids_da_rede.get(rede, ()))
        for bo in self.bos_da_rede.get(rede, ()):
            ids |= self.citacoes.get(bo, set())
        return {_valor_de_contato(i) for i in ids}

    def na_mesma_rede(self, a: str, b: str) -> bool:
        return any(a in bos and b in bos for bos in self.bos_da_rede.values())

    def homonimos(self, a: str, b: str) -> bool:
        """Trava do homônimo que separa, ou CPF do meio diferente fora da mesma rede."""
        for trava in self.travas.get(frozenset((a, b)), []):
            if trava.get("tipo") == "homonimo" and trava.get("mesma_rede") is not True:
                return True
        if self.na_mesma_rede(a, b):
            return False  # ligados por identificador idêntico: é o aviso `cpf_divergente`
        cpfs_a, cpfs_b = self.cpf_meio.get(a), self.cpf_meio.get(b)
        return bool(cpfs_a) and bool(cpfs_b) and not (cpfs_a & cpfs_b)

    def nomes_incompativeis(self, a: str, b: str) -> bool:
        nomes_a, nomes_b = self.nomes.get(a), self.nomes.get(b)
        if not nomes_a or not nomes_b:
            return False
        return not any(nome_compativel(x, y) for x in nomes_a for y in nomes_b)

    def tem_contexto(self) -> bool:
        """O grafo já conhece a entrada: está numa rede ou é citada por outro BO."""
        if any(self.bo_entrada in bos for bos in self.bos_da_rede.values()):
            return True
        if any(self.ids_entrada & ids for ids in self.ids_da_rede.values()):
            return True
        if any(bo != self.bo_entrada and self.ids_entrada & ids for bo, ids in self.citacoes.items()):
            return True
        if self.tipo_entrada == "cpf":
            meio = normalizar.cpf_mascarado(self.valor_entrada)
            return any(meio in cpfs for cpfs in self.cpf_meio.values())
        return False


# ---------------- achados ----------------

def _conferir_pessoa(evidencias: list[str], f: _Fatos) -> str:
    """Motivo para não aceitar "mesma pessoa" entre os BOs citados, ou ""."""
    # O BO consultado entra na comparação mesmo sem vir na evidência.
    pares = list(combinations(sorted({*evidencias, f.bo_entrada} - {""}), 2))
    if any(f.homonimos(a, b) for a, b in pares):
        return MOTIVO_HOMONIMO
    if any(f.nomes_incompativeis(a, b) for a, b in pares):
        return MOTIVO_NOMES
    return ""


def _conferir_mesma_rede(evidencias: list[str], f: _Fatos) -> str:
    if f.tipo_entrada == "cpf":
        return MOTIVO_CPF_NAO_LIGA
    redes = [e for e in evidencias if e in f.ids_da_rede]
    if not redes:
        return MOTIVO_SEM_REDE
    citados = set(evidencias) & f.ids_entrada
    genericos = {_valor_de_contato(i) for i in f.genericos}
    for rede in redes:
        # A ponte é um dado que o motor usa para ligar (chave, conta, telefone ou E2E) e que algum BO
        # da rede cita. Chave e telefone de mesmo valor são o mesmo dado, como em `redes.py`.
        da_rede = {i for i in citados if _valor_de_contato(i) in f.pontes_da_rede(rede)}
        if any(_valor_de_contato(i) not in genericos for i in da_rede):
            continue
        if da_rede or set(evidencias) & f.genericos:
            return MOTIVO_GENERICO
        return MOTIVO_SEM_IDENTIFICADOR
    # Um BO do grafo citado como prova tem de ser da rede citada; o BO consultado é o que se quer situar.
    da_rede = set().union(*(f.bos_da_rede[rede] for rede in redes))
    if any(e in f.bos_conhecidos and e != f.bo_entrada and e not in da_rede for e in evidencias):
        return MOTIVO_BO_FORA_DA_REDE
    return ""


def _valor_de_contato(identificador: str) -> str:
    """`chave:X` e `telefone:X` guardam o mesmo valor: a citação vale pelas duas formas."""
    tipo, _, valor = identificador.partition(":")
    return valor if tipo in ("chave", "telefone") else identificador


def _conferir_citado_em(evidencias: list[str], f: _Fatos) -> str:
    """Cada BO do grafo citado tem de trazer um dos identificadores (ou o CPF do meio) da evidência."""
    ids = {e for e in evidencias if ":" in e}
    if not ids:
        return ""
    procurados = {_valor_de_contato(i) for i in ids}
    for bo in evidencias:
        if bo not in f.bos_conhecidos or bo == f.bo_entrada:
            continue
        do_bo = {_valor_de_contato(i) for i in f.citacoes.get(bo, ())} | {f"cpf:{c}" for c in f.cpf_meio.get(bo, ())}
        if not do_bo & procurados:
            return MOTIVO_BO_NAO_CITA
    return ""


def _conferir_parecido(evidencias: list[str], f: _Fatos) -> str:
    citados = set(evidencias)
    for par in f.scores:
        # O próprio BO consultado não precisa vir na evidência, mas sozinho não vale.
        if par <= citados | {f.bo_entrada} and par & citados - {f.bo_entrada}:
            return ""
    return MOTIVO_SEM_SCORE


def _conferir_trava(evidencias: list[str], f: _Fatos) -> str:
    citados = set(evidencias)
    if any(par <= citados | {f.bo_entrada} and par & citados for par in f.travas):
        return ""
    return MOTIVO_SEM_TRAVA


def _conferir_generico(evidencias: list[str], f: _Fatos) -> str:
    if set(evidencias) & f.genericos:
        return ""
    for par, travas in f.travas.items():
        if par <= set(evidencias) and any(t.get("tipo") in _TIPOS_DE_TRAVA_GENERICA for t in travas):
            return ""
    return MOTIVO_NAO_GENERICO


_POR_TIPO = {
    "mesma_rede": _conferir_mesma_rede,
    "citado_em": _conferir_citado_em,
    "parecido": _conferir_parecido,
    "trava": _conferir_trava,
    "generico": _conferir_generico,
}


def _conferir_achado(achado, f: _Fatos) -> dict:
    if not isinstance(achado, dict):
        return {"tipo": "", "afirmacao": "", "evidencias": [], "aceito": False, "motivo": MOTIVO_MALFORMADO}
    tipo = _texto(achado.get("tipo"))
    brutas = achado.get("evidencias")
    evidencias = list(dict.fromkeys(_textos(brutas)))
    saida = {"tipo": tipo, "afirmacao": _texto(achado.get("afirmacao")), "evidencias": evidencias}

    def recusar(motivo: str) -> dict:
        return {**saida, "aceito": False, "motivo": motivo}

    if tipo not in TIPOS_ACEITOS:
        return recusar(MOTIVO_TIPO_DESCONHECIDO)
    if brutas is not None and (not isinstance(brutas, list) or len(_textos(brutas)) != len(brutas)):
        return recusar(MOTIVO_NAO_VEIO_DO_GRAFO)  # evidência que não é texto não veio do grafo
    if any(e not in f.vistos for e in evidencias):
        return recusar(MOTIVO_NAO_VEIO_DO_GRAFO)

    if tipo == "sem_contexto":
        if f.tem_contexto():
            return recusar(MOTIVO_TEM_CONTEXTO)
    elif not evidencias:
        return recusar(MOTIVO_SEM_EVIDENCIA)

    motivo = _POR_TIPO.get(tipo, lambda *_: "")(evidencias, f)
    if motivo:
        return recusar(motivo)

    # Só `True` afirma; qualquer outro valor que não seja `False` ou ausente é conferido também.
    if achado.get("mesma_pessoa") not in (None, False):
        motivo = _conferir_pessoa(evidencias, f)
        if motivo:
            return recusar(motivo)
    return {**saida, "aceito": True, "motivo": ""}


# ---------------- sugestões ----------------

def _conferir_sugestoes(sugestoes, f: _Fatos) -> list[dict]:
    aceitas: dict[frozenset, tuple] = {}
    for sugestao in _lista(sugestoes):
        sugestao = _dict(sugestao)
        a, b = _texto(sugestao.get("a")), _texto(sugestao.get("b"))
        par = frozenset((a, b))
        score = f.scores.get(par)
        if score is None or score < SCORE_MINIMO_SUGESTAO or f.na_mesma_rede(a, b) or par in aceitas:
            continue
        do_modelo = " ".join(_texto(sugestao.get("motivo")).split())
        motivo = f"roteiro parecido (score {score:.2f}); só sugestão ao investigador"
        if do_modelo and _MARCA_FONTE not in do_modelo.lower():
            motivo = f"{motivo}. {do_modelo}"[:TAMANHO_MAXIMO_MOTIVO]
        aceitas[par] = (-score, a, b, motivo)
    return [{"a": a, "b": b, "tipo": TIPO_SUGESTAO, "motivo": motivo}
            for _, a, b, motivo in sorted(aceitas.values())[:MAXIMO_SUGESTOES]]


def conferir(entrada: dict, conclusao: dict, resultados: list[dict], fatos: dict) -> dict:
    """Devolve {"achados": [...], "sugestoes": [...]} já conferidos, JSON puro.

    Cada achado sai como `{"tipo", "afirmacao", "evidencias", "aceito", "motivo"}`
    e o recusado fica, com `aceito=false`. Cada sugestão sai como
    `{"a", "b", "tipo": "jeito", "motivo"}`. Nada é gravado e nada é ligado.
    """
    f = _Fatos(entrada, resultados, fatos)
    conclusao = _dict(conclusao)
    return {"achados": [_conferir_achado(achado, f) for achado in _lista(conclusao.get("achados"))],
            "sugestoes": _conferir_sugestoes(conclusao.get("sugestoes"), f)}
