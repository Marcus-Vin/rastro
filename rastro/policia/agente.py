"""Agente de análise do grafo (issue #54): o que o grafo já sabe sobre um BO, CPF, chave ou conta.

    python -m rastro.policia.agente --chave 83991234567
    python -m rastro.policia.agente --cpf 123.456 | --conta AUR-0001-0045123-9 | --bo arquivo.json
    python -m rastro.policia.agente --preparar     (calcula os vetores que faltam)

A IA consulta o grafo por seis ferramentas fixas (não há Cypher livre) e termina
em `concluir`. O código confere cada achado (`agente_conferencia.conferir`): o
recusado fica na saída com `aceito=False` e o motivo. O agente só lê: nunca liga
casos, nunca junta redes e não grava em `saidas/` nem no Neo4j. Relato parecido
só vira sugestão ao investigador, no retorno de `analisar`.

No replay o grafo vem sempre de `saidas/` (extração, grupos e travas da polícia)
ou, se faltarem, do cache do `ler_bo` com as regras de `redes.py`. O Neo4j só é
consultado ao vivo, com `NEO4J_URI`. Cada turno da conversa fica em
`cache/ia/analisar_grafo/`; se o grafo mudou desde a gravação, sai `CacheAusente`.
"""

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from rastro.comum import genericos, ia, ia_conversa, normalizar
from rastro.policia import agente_conferencia, consultas, embeddings, redes

TAREFA = "analisar_grafo"
# Só o agente usa este modelo; a leitura de BO e de contestação segue no `ia.MODELO`.
MODELO = "claude-sonnet-5-5"
MAX_TURNOS = 8
MAX_SALTOS = 2
MAX_PARECIDOS = 10
PASTA_SAIDAS = ia.RAIZ / "saidas"
CAMINHO_BOS = ia.RAIZ / "dados" / "bos.jsonl"
ARQUIVOS = ("policia_extracao.json", "grupos_policia.json", "policia_travas.json")
ID_BO_NOVO = "BO-NOVO"

TIPOS_DE_ACHADO = ("mesma_rede", "citado_em", "parecido", "trava", "generico", "sem_contexto")
AVISO_SEMELHANCA = "semelhança de relato é só sugestão ao investigador: não liga BOs"
AVISO_RECUSA = "a IA recusou esta consulta; tratado como não sei"
AVISO_CORTADA = "a resposta da IA foi cortada (max_tokens); nada foi concluído"
AVISO_LIMITE = f"limite de {MAX_TURNOS} turnos atingido sem conclusão"
AVISO_SEM_CONCLUIR = "a IA não concluiu, mesmo depois de pedido"
AVISO_NEO4J_DIFERENTE = "o Neo4j está com outro grafo; a consulta usou o grafo de saidas/"
AVISO_ID_REPETIDO = "o BO novo veio com id de um BO do corpus ({}); tratado como " + ID_BO_NOVO
PEDIDO_DE_CONCLUSAO = "Chame agora a ferramenta `concluir` com os achados que as consultas sustentam."

_BO_ID = re.compile(r"BO-[\w-]+")
_VOCABULARIO = re.compile(r"quadrilha|golpes?\s+resolvidos?|brecha|mapa\s+d[eo]\s+crime|proteger\s+o\s+idoso", re.IGNORECASE)
MOTIVO_VOCABULARIO = "vocabulário fora do combinado"
# O texto de BO não fecha nem abre <fonte> ou <parte> por conta própria.
_MARCA = re.compile(r"<(/?)\s*(fonte|parte)\b", re.IGNORECASE)
_CAMPO_DO_TIPO = {"chave": ("chave_pix", "telefone"), "telefone": ("telefone", "chave_pix"), "conta": ("conta",),
                  "e2e": ("e2e",)}
_PADRONIZAR = {"chave": normalizar.chave_pix, "telefone": normalizar.telefone, "conta": normalizar.conta,
               "e2e": normalizar.e2e}


class EntradaInvalida(ValueError):
    """A entrada de `analisar` não tem o formato esperado."""


def fonte(texto) -> str:
    """Texto que veio de BO, marcado como dado: a conferência ignora o que está aqui dentro."""
    return "<fonte>" + _MARCA.sub(r"<\1 \2", str(texto or "")) + "</fonte>"


# ---------------- o grafo, nas duas fontes ----------------

def _id_do_no(campo: str, valor: str) -> str:
    return normalizar.identificador(campo, valor) or f"{campo}:{valor}"


class GrafoMemoria:
    """O grafo da polícia em memória: as mesmas linhas que as consultas do Neo4j devolvem."""

    def __init__(self, itens: list[dict], redes_do_grafo: dict[str, list[str]], ligacoes: list[dict],
                 travas: list[dict]):
        self.itens = itens
        self.bos = redes._ler_itens(itens)
        self._citacoes = [c for c in redes._citacoes(self.bos) if c.get("fonte") != "rif"]
        self.redes = {rede: sorted(bos) for rede, bos in redes_do_grafo.items()}
        self._rede_de = {bo: rede for rede, bos in self.redes.items() for bo in bos}
        self._ligacoes = ligacoes
        self.travas_completas = travas  # como em policia_travas.json, com `mesma_rede`

    @classmethod
    def de_saidas(cls, pasta: Path) -> "GrafoMemoria":
        # Só estes três arquivos, pelo nome: a pasta também guarda saídas de outras etapas.
        extracao, grupos, travas = (json.loads((pasta / nome).read_text(encoding="utf-8")) for nome in ARQUIVOS)
        return cls(extracao["itens"], {g["grupo_id"]: g["itens"] for g in grupos["grupos"]},
                   [l for g in grupos["grupos"] for l in g.get("ligacoes") or []], travas)

    @classmethod
    def do_cache(cls, caminho_bos: Path | None = None) -> "GrafoMemoria":
        """Sem `saidas/`: relê os BOs pelo cache do `ler_bo` e aplica as regras de `redes.py`.

        Não chama `montar_redes` (que grava no Neo4j) nem a IA: BO sem cache levanta `CacheAusente`.
        """
        from rastro.policia.leitura import ler_bo

        itens = []
        with (caminho_bos or CAMINHO_BOS).open(encoding="utf-8") as arquivo:
            for linha in arquivo:
                if linha.strip():
                    itens.append(ler_bo(json.loads(linha)))
        ligacoes, travas = redes.calcular_ligacoes(itens)
        do_grafo = redes.nomear_redes(redes.componentes_networkx(sorted(item["id"] for item in itens), ligacoes))
        rede_de = {bo: rede for rede, bos in do_grafo.items() for bo in bos}
        return cls(itens, do_grafo, ligacoes, redes.tratar_trava_na_mesma_rede(travas, rede_de))

    @classmethod
    def abrir(cls, pasta: Path | None = None) -> "GrafoMemoria":
        pasta = pasta or PASTA_SAIDAS
        if all((pasta / nome).exists() for nome in ARQUIVOS):
            return cls.de_saidas(pasta)
        return cls.do_cache()

    @staticmethod
    def _linha(c: dict) -> dict:
        return {"bo": c["bo"], "id": c["id"], "campo": c["campo"], "valor": c["valor"],
                "generico": bool(c["generico"]), "trecho": c["trecho"], "fonte": c["fonte"],
                "comprovado": bool(c["comprovado"])}

    def citacoes_por_id(self, ids: list[str]) -> list[dict]:
        return sorted((self._linha(c) for c in self._citacoes if c["id"] in ids), key=lambda l: (l["bo"], l["id"]))

    def citacoes_por_bo(self, bos: list[str]) -> list[dict]:
        return sorted((self._linha(c) for c in self._citacoes if c["bo"] in bos), key=lambda l: (l["bo"], l["id"]))

    def rede_dos_bos(self, bos: list[str]) -> dict[str, str | None]:
        return {bo: self._rede_de.get(bo) for bo in sorted(set(bos)) if bo in self.bos}

    def bos_da_rede(self, rede: str) -> list[str]:
        return list(self.redes.get(rede, []))

    def ligacoes(self, bos: list[str]) -> list[dict]:
        return sorted(({"a": l["a"], "b": l["b"], "tipo": l["tipo"], "motivo": l["motivo"],
                        "comprovada": bool(l.get("comprovada"))}
                       for l in self._ligacoes if l["a"] in bos or l["b"] in bos), key=lambda l: (l["a"], l["b"]))

    def travas(self, bos: list[str]) -> list[dict]:
        # No Neo4j o motivo vai sem o aviso de "mesma rede por outro caminho".
        return sorted(({"a": t["a"], "b": t["b"], "tipo": t["tipo"],
                        "motivo": t["motivo"].removesuffix(redes.AVISO_MESMA_REDE)}
                       for t in self.travas_completas if t["a"] in bos or t["b"] in bos),
                      key=lambda t: (t["a"], t["b"], t["tipo"]))

    def fatos(self) -> dict:
        """O que o código sabe, para a conferência (`agente_conferencia.conferir`)."""
        citacoes: dict[str, set[str]] = {}
        for c in self._citacoes:
            citacoes.setdefault(c["bo"], set()).add(c["id"])
        # Os identificadores da rede são os de `policia_ids.json`: chaves Pix e contas dos BOs dela.
        ids_da_rede = {rede: sorted({c["id"] for c in self._citacoes
                                     if c["bo"] in bos and c["campo"] in ("chave_pix", "conta")})
                       for rede, bos in self.redes.items()}
        return {
            "redes": {rede: {"bos": bos, "identificadores": ids_da_rede[rede]} for rede, bos in self.redes.items()},
            "citacoes": {bo: sorted(ids) for bo, ids in sorted(citacoes.items())},
            "genericos": sorted({c["id"] for c in self._citacoes if c["generico"]}),
            "travas": list(self.travas_completas),
            "cpf_meio": {bo.id: bo.de("cpf_mascarado") for bo in self.bos.values() if bo.de("cpf_mascarado")},
            "nomes": {bo.id: bo.de("nome") for bo in self.bos.values() if bo.de("nome")},
            "scores": [],
        }


class GrafoNeo4j:
    """As mesmas perguntas, pelo Neo4j (só ao vivo). Nome e CPF não estão no grafo."""

    def __init__(self, driver):
        self.driver = driver

    def citacoes_por_id(self, ids: list[str]) -> list[dict]:
        return consultas.rodar(self.driver, consultas.CITACOES_POR_ID, ids=list(ids))

    def citacoes_por_bo(self, bos: list[str]) -> list[dict]:
        return consultas.rodar(self.driver, consultas.CITACOES_POR_BO, bos=list(bos))

    def rede_dos_bos(self, bos: list[str]) -> dict[str, str | None]:
        return {l["bo"]: l["rede"] for l in consultas.rodar(self.driver, consultas.REDE_DOS_BOS, bos=list(bos))}

    def bos_da_rede(self, rede: str) -> list[str]:
        return [l["bo"] for l in consultas.rodar(self.driver, consultas.BOS_DA_REDE, rede=rede)]

    def ligacoes(self, bos: list[str]) -> list[dict]:
        return [{**l, "comprovada": bool(l["comprovada"])}
                for l in consultas.rodar(self.driver, consultas.LIGACOES, bos=list(bos))]

    def travas(self, bos: list[str]) -> list[dict]:
        return consultas.rodar(self.driver, consultas.TRAVAS, bos=list(bos))


def abrir_neo4j():
    """O grafo do Neo4j, ou `None` sem `NEO4J_URI` ou com o banco fora do ar (o banco é opcional)."""
    if not os.environ.get("NEO4J_URI", "").strip():
        return None
    from rastro.policia import grafo

    try:
        return GrafoNeo4j(grafo.conectar())
    except Exception as erro:  # noqa: BLE001 - fora do ar, vale o grafo em memória
        print(f"rastro.policia.agente: Neo4j fora do ar ({type(erro).__name__}); usando o grafo em memória",
              file=sys.stderr)
        return None


def ler_textos(caminho: Path | None = None) -> dict[str, str]:
    """`{id do BO: relato}` de `dados/bos.jsonl`."""
    textos = {}
    with (caminho or CAMINHO_BOS).open(encoding="utf-8") as arquivo:
        for linha in arquivo:
            if linha.strip():
                bo = json.loads(linha)
                textos[bo["id"]] = bo["texto"]
    return textos


# ---------------- as ferramentas ----------------

def _meio(cpf: str) -> str:
    return f"{cpf[:3]}.{cpf[3:]}"


def _digitos_do_cpf(texto) -> str:
    digitos = re.sub(r"\D", "", str(texto))
    if len(digitos) not in (6, 11):
        raise ValueError("informe os 6 dígitos do meio do CPF (ex.: 123.456) ou o CPF inteiro")
    return digitos


class Ferramentas:
    """As seis consultas do agente. Cada uma devolve JSON puro, sempre na mesma ordem.

    `grafo` responde às perguntas de citação, rede, ligação e trava (memória ou
    Neo4j). `memoria` guarda o que não está no Neo4j: nomes, CPFs do meio e o
    que a leitura recusou. Todo texto vindo de BO sai dentro de `<fonte>`.
    """

    def __init__(self, memoria: GrafoMemoria, textos: dict[str, str] | None = None, grafo=None,
                 calcular_vetor: bool = False):
        self.memoria = memoria
        self.grafo = grafo if grafo is not None else memoria
        self.textos = textos if textos is not None else {}
        self.calcular_vetor = calcular_vetor
        self.bo_novo: dict | None = None
        self.genericos_vistos: set[str] = set()
        self.scores: list[dict] = []
        self._vetores: dict | None = None

    # -- apoio --

    def _com_rede(self, bos: list[str]) -> list[dict]:
        return [{"bo": bo, "rede": rede} for bo, rede in sorted(self.grafo.rede_dos_bos(bos).items())]

    def _travas(self, bos: list[str]) -> list[dict]:
        travas = self.grafo.travas(bos)
        rede_de = self.grafo.rede_dos_bos([bo for t in travas for bo in (t["a"], t["b"])])
        return [{"a": t["a"], "b": t["b"], "tipo": t["tipo"],
                 "mesma_rede": rede_de.get(t["a"]) is not None and rede_de.get(t["a"]) == rede_de.get(t["b"]),
                 "motivo": fonte(t["motivo"])} for t in travas]

    def ids_de(self, tipo: str, valor) -> tuple[str, list[str]]:
        """(valor padronizado, nós que podem guardá-lo): chave que é telefone também está em `telefone:X`."""
        if tipo not in _CAMPO_DO_TIPO:
            raise ValueError(f"tipo desconhecido: {tipo!r}; use chave, telefone, conta ou e2e")
        padronizado = _PADRONIZAR[tipo](str(valor))
        if not padronizado:
            raise ValueError(f"{tipo} em formato não reconhecido")
        eh_telefone = padronizado.isdigit()
        ids = [_id_do_no(campo, padronizado) for campo in _CAMPO_DO_TIPO[tipo]
               if campo != "telefone" or eh_telefone]
        return padronizado, ids

    def _fora_do_grafo(self, padronizado: str) -> list[dict]:
        """BOs em que o valor aparece sem ser do golpista (da vítima, de instituição): não liga."""
        por_papel: dict[str, set[str]] = {}
        for item in self.memoria.itens:
            for dado in item.get("dados") or []:
                if dado.get("campo") in ("telefone", "chave_pix") and dado.get("padronizado") == padronizado \
                        and dado.get("papel") in ("vitima", "instituicao"):
                    por_papel.setdefault(dado["papel"], set()).add(item["id"])
        visiveis = self.grafo.rede_dos_bos(sorted({bo for bos in por_papel.values() for bo in bos}))
        return [{"papel": papel, "quantos_bos": len([bo for bo in bos if bo in visiveis]), "liga": False}
                for papel, bos in sorted(por_papel.items()) if any(bo in visiveis for bo in bos)]

    # -- ferramentas --

    def buscar_identificador(self, tipo: str, valor: str) -> dict:
        padronizado, ids = self.ids_de(tipo, valor)
        linhas = self.grafo.citacoes_por_id(ids)
        rede_de = self.grafo.rede_dos_bos([l["bo"] for l in linhas])
        citacoes = [{"bo": l["bo"], "rede": rede_de.get(l["bo"]), "id": l["id"], "campo": l["campo"],
                     "generico": l["generico"], "comprovado": l["comprovado"], "trecho": fonte(l["trecho"])}
                    for l in linhas if l["bo"] in rede_de]
        # O id canônico é o que liga (chave: ou conta:), quando algum BO o cita.
        citados = {c["id"] for c in citacoes}
        canonico = next((i for i in sorted(ids, key=lambda i: not i.startswith(("chave:", "conta:")))
                         if i in citados), ids[0])
        generico = any(c["generico"] for c in citacoes) or \
            (padronizado.isdigit() and genericos.eh_generico("telefone", padronizado))
        if generico:
            self.genericos_vistos.update(ids)
        return {"identificador": canonico, "ids_consultados": ids, "generico": generico,
                "redes": sorted({c["rede"] for c in citacoes if c["rede"] and not c["generico"]}),
                "citacoes": citacoes, "fora_do_grafo": self._fora_do_grafo(padronizado)}

    def buscar_cpf(self, cpf: str) -> dict:
        digitos = _digitos_do_cpf(cpf)
        meio = digitos[3:9] if len(digitos) == 11 else digitos
        com_cpf = sorted(bo.id for bo in self.memoria.bos.values() if meio in bo.de("cpf_mascarado"))
        visiveis = self.grafo.rede_dos_bos(com_cpf)
        com_cpf = [bo for bo in com_cpf if bo in visiveis]
        nomes = {bo: self.memoria.bos[bo].de("nome") for bo in com_cpf}
        # 6 dígitos não identificam ninguém: os BOs saem agrupados por nome compatível.
        grupos: list[list[str]] = []
        for bo in com_cpf:
            for grupo in grupos:
                if any(redes.nome_compativel(x, y) for outro in grupo for x in nomes[bo] for y in nomes[outro]):
                    grupo.append(bo)
                    break
            else:
                grupos.append([bo])
        homonimos = [t for t in self._travas(com_cpf) if t["tipo"] == "homonimo" and not t["mesma_rede"]]
        saida = {"cpf": f"cpf:{meio}", "cpf_do_meio": _meio(meio),
                 "aviso": "CPF do meio são 6 dígitos: não prova que é a mesma pessoa nem liga casos",
                 "bos": [{"bo": bo, "rede": visiveis[bo], "nomes": [fonte(n) for n in nomes[bo]],
                          "trecho": fonte(self.memoria.bos[bo].trecho("cpf_mascarado"))} for bo in com_cpf],
                 "grupos_por_nome_compativel": grupos,
                 "homonimos_travados": homonimos}
        if len(digitos) == 11:  # o CPF inteiro pode ser a chave Pix
            # No formato de CPF: só dígitos, um CPF começado em 0 seria lido como telefone.
            formatado = f"{digitos[:3]}.{digitos[3:6]}.{digitos[6:9]}-{digitos[9:]}"
            saida["como_chave_pix"] = self.buscar_identificador("chave", formatado)
        return saida

    def resumo_rede(self, rede_id: str) -> dict:
        bos = self.grafo.bos_da_rede(rede_id)
        if not bos:
            raise ValueError("rede desconhecida; use um id de rede que uma ferramenta devolveu nesta conversa")
        por_id: dict[str, set[str]] = {}
        dados_genericos = set()
        for l in self.grafo.citacoes_por_bo(bos):
            if l["generico"]:
                dados_genericos.add(l["id"])
            else:
                por_id.setdefault(l["id"], set()).add(l["bo"])
        centrais = sorted(((i, sorted(b)) for i, b in por_id.items() if len(b) >= 2), key=lambda p: (-len(p[1]), p[0]))
        ligacoes = [l for l in self.grafo.ligacoes(bos) if l["a"] in bos and l["b"] in bos]
        self.genericos_vistos.update(dados_genericos)
        return {"rede": rede_id, "bos": bos,
                "identificadores_centrais": [{"id": i, "bos": b} for i, b in centrais],
                "ligacoes": {"certas": sum(l["tipo"] == "certa" for l in ligacoes),
                             "provaveis": sum(l["tipo"] != "certa" for l in ligacoes),
                             "comprovadas": sum(l["comprovada"] for l in ligacoes)},
                "genericos_que_nao_ligam": sorted(dados_genericos),
                "travas": self._travas(bos)}

    def vizinhanca(self, ponto: str, saltos: int) -> dict:
        """1 ou 2 saltos, só por citação de BO: cada aresta e cada nó do caminho passam pelo filtro."""
        saltos = max(1, min(int(saltos), MAX_SALTOS))
        bos, ids, dados_genericos = set(), {}, set()
        fronteira_bos, fronteira_ids = ([ponto], []) if _BO_ID.fullmatch(ponto) else ([], [ponto])
        for _ in range(saltos):
            linhas = (self.grafo.citacoes_por_bo(fronteira_bos) if fronteira_bos else []) + \
                     (self.grafo.citacoes_por_id(fronteira_ids) if fronteira_ids else [])
            visiveis = self.grafo.rede_dos_bos([l["bo"] for l in linhas])
            novos_bos, novos_ids = set(), set()
            for l in linhas:
                if l["bo"] not in visiveis:
                    continue
                if l["generico"]:  # dado genérico não é ponte
                    dados_genericos.add(l["id"])
                    continue
                if l["id"] not in ids:
                    novos_ids.add(l["id"])
                ids.setdefault(l["id"], set()).add(l["bo"])
                if l["bo"] != ponto and l["bo"] not in bos:
                    novos_bos.add(l["bo"])
            bos |= novos_bos
            fronteira_bos, fronteira_ids = sorted(novos_bos), sorted(novos_ids - set(fronteira_ids))
        self.genericos_vistos.update(dados_genericos)
        return {"origem": ponto, "saltos": saltos, "bos": self._com_rede(sorted(bos)),
                "identificadores": [{"id": i, "bos": sorted(b)} for i, b in sorted(ids.items())],
                "genericos_fora_da_vizinhanca": sorted(dados_genericos)}

    def _vetores_do_corpus(self) -> dict:
        if self._vetores is None:
            ids = sorted(self.grafo.rede_dos_bos(list(self.textos)))  # só BO que o grafo mostra
            lidos = embeddings.vetores([self.textos[bo] for bo in ids], calcular=self.calcular_vetor)
            self._vetores = dict(zip(ids, lidos, strict=True))
        return self._vetores

    def bos_parecidos(self, bo_id: str, texto: str, k: int) -> dict:
        k = max(1, min(int(k), MAX_PARECIDOS))
        bo_id, texto = (bo_id or "").strip(), (texto or "").strip()
        if bo_id:
            if self.bo_novo and bo_id == self.bo_novo["id"]:
                texto = self.bo_novo["texto"]
            elif bo_id in self.textos:
                texto = self.textos[bo_id]
            else:
                raise ValueError("BO desconhecido")
        elif not texto:
            raise ValueError("informe bo_id ou texto")
        consulta = embeddings.vetor(texto, calcular=self.calcular_vetor)
        achados = embeddings.mais_parecidos(consulta, self._vetores_do_corpus(), k, fora={bo_id})
        rede_de = self.grafo.rede_dos_bos([bo for bo, _ in achados])
        if bo_id:
            self.scores.extend({"a": bo_id, "b": bo, "score": nota} for bo, nota in achados)
        return {"origem": bo_id or "texto", "aviso": AVISO_SEMELHANCA,
                "parecidos": [{"bo": bo, "score": nota, "rede": rede_de.get(bo)} for bo, nota in achados]}

    def travas_de(self, bo_id: str) -> dict:
        if bo_id not in self.grafo.rede_dos_bos([bo_id]):
            raise ValueError("BO desconhecido")
        return {"bo": bo_id, "travas": self._travas([bo_id])}

    def executar(self, nome: str, argumentos: dict) -> dict:
        """Valida a entrada (campo a mais, tipo errado ou fora do limite não roda) e chama a consulta."""
        if nome not in ENTRADAS:
            raise ValueError("ferramenta desconhecida")
        try:
            entrada = ENTRADAS[nome].model_validate(argumentos)
        except ValidationError as erro:
            campos = sorted({".".join(str(parte) for parte in e["loc"]) or "entrada" for e in erro.errors()})
            raise ValueError(f"entrada inválida para {nome}: {', '.join(campos)}") from None
        return getattr(self, nome)(**entrada.model_dump())


class _Entrada(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


_Texto = Field(max_length=200)


class _BuscarIdentificador(_Entrada):
    tipo: Literal["chave", "telefone", "conta", "e2e"]
    valor: str = _Texto


class _BuscarCpf(_Entrada):
    cpf: str = _Texto


class _ResumoRede(_Entrada):
    rede_id: str = _Texto


class _Vizinhanca(_Entrada):
    ponto: str = _Texto
    saltos: int = Field(ge=1, le=MAX_SALTOS)


class _BosParecidos(_Entrada):
    bo_id: str = _Texto
    texto: str = Field(max_length=20000)
    k: int = Field(ge=1, le=MAX_PARECIDOS)


class _TravasDe(_Entrada):
    bo_id: str = _Texto


ENTRADAS: dict[str, type[_Entrada]] = {
    "buscar_identificador": _BuscarIdentificador, "buscar_cpf": _BuscarCpf, "resumo_rede": _ResumoRede,
    "vizinhanca": _Vizinhanca, "bos_parecidos": _BosParecidos, "travas_de": _TravasDe,
}


def _ferramenta(nome: str, descricao: str, propriedades: dict) -> dict:
    return {"name": nome, "description": descricao, "strict": True,
            "input_schema": {"type": "object", "properties": propriedades,
                             "required": list(propriedades), "additionalProperties": False}}


_TEXTO = {"type": "string"}
FERRAMENTAS = [
    _ferramenta("buscar_identificador",
                "Quais BOs citam uma chave Pix, um telefone, uma conta ou um E2E, e em que rede cada um está. "
                "Diz se o identificador é genérico e se aparece só como dado de vítima ou de instituição "
                "(nos dois casos, não liga casos).",
                {"tipo": {"type": "string", "enum": ["chave", "telefone", "conta", "e2e"]}, "valor": _TEXTO}),
    _ferramenta("buscar_cpf",
                "BOs que citam um CPF do meio (os 6 dígitos visíveis do CPF mascarado), agrupados por nome "
                "compatível, e os homônimos travados. CPF não liga casos.",
                {"cpf": _TEXTO}),
    _ferramenta("resumo_rede",
                "Os BOs, os identificadores centrais, as ligações e as travas de uma rede. "
                "Use só um id de rede que outra ferramenta devolveu nesta conversa.",
                {"rede_id": _TEXTO}),
    _ferramenta("vizinhanca",
                "O que está a 1 ou 2 saltos de um BO ou de um identificador, sem passar por dado genérico.",
                {"ponto": {"type": "string", "description": "id de BO ou identificador (chave:..., conta:...)"},
                 "saltos": {"type": "integer", "enum": [1, 2]}}),
    _ferramenta("bos_parecidos",
                "BOs com relato parecido (semelhança de texto). É só sugestão: não liga casos. "
                f"Preencha bo_id OU texto e deixe o outro vazio. k é no máximo {MAX_PARECIDOS}.",
                {"bo_id": _TEXTO, "texto": _TEXTO, "k": {"type": "integer"}}),
    _ferramenta("travas_de", "As travas (motivos para NÃO juntar) em que um BO aparece.", {"bo_id": _TEXTO}),
    _ferramenta("concluir",
                "Encerra a análise com os achados e as sugestões. Chame uma única vez, no fim.",
                {"achados": {"type": "array", "items": {
                    "type": "object", "additionalProperties": False,
                    "required": ["tipo", "afirmacao", "evidencias", "mesma_pessoa"],
                    "properties": {"tipo": {"type": "string", "enum": list(TIPOS_DE_ACHADO)},
                                   "afirmacao": _TEXTO,
                                   "evidencias": {"type": "array", "items": _TEXTO},
                                   "mesma_pessoa": {"type": "boolean"}}}},
                 "sugestoes": {"type": "array", "items": {
                     "type": "object", "additionalProperties": False,
                     "required": ["a", "b", "motivo"],
                     "properties": {"a": _TEXTO, "b": _TEXTO, "motivo": _TEXTO}}}}),
]
NOMES_DE_CONSULTA = tuple(f["name"] for f in FERRAMENTAS if f["name"] != "concluir")


def _em_json(dado) -> str:
    # Chaves em ordem e listas já ordenadas: o mesmo grafo dá os mesmos bytes, e o mesmo hash.
    return json.dumps(dado, ensure_ascii=False, sort_keys=True)


# ---------------- a entrada ----------------

def _do_golpista(leitura: dict) -> dict[str, list[str]]:
    por_campo: dict[str, set[str]] = {}
    for dado in leitura.get("dados") or []:
        if dado.get("aceito") and dado.get("papel") == "golpista" and isinstance(dado.get("padronizado"), str) \
                and dado["padronizado"]:
            por_campo.setdefault(dado["campo"], set()).add(dado["padronizado"])
    return {campo: sorted(valores) for campo, valores in por_campo.items()}


def preparar_entrada(entrada: dict, ferramentas: Ferramentas, fatos: dict,
                     forcar_ao_vivo: bool = False) -> tuple[dict, dict, str]:
    """Devolve (o campo `entrada` da saída, o que a IA recebe como ponto de partida, aviso)."""
    if not isinstance(entrada, dict) or "tipo" not in entrada or "valor" not in entrada:
        raise EntradaInvalida('entrada esperada: {"tipo": "chave" | "conta" | "cpf" | "bo", "valor": ...}')
    tipo, valor = entrada["tipo"], entrada["valor"]
    base = {"tipo": tipo, "bo_id": None, "identificadores": []}
    try:
        if tipo in ("chave", "conta"):
            padronizado, ids = ferramentas.ids_de(tipo, valor)
            saida = {**base, "valor": padronizado, "identificador": ids[0]}
            return saida, {"tipo": tipo, "valor": padronizado, "identificador": ids[0]}, ""
        if tipo == "cpf":
            digitos = _digitos_do_cpf(valor)
            meio = digitos[3:9] if len(digitos) == 11 else digitos
            saida = {**base, "valor": _meio(meio), "identificador": f"cpf:{meio}"}
            # Com os 11 dígitos, a IA recebe o CPF inteiro para a ferramenta procurar também como chave Pix.
            partida = {"tipo": tipo, "cpf": digitos if len(digitos) == 11 else _meio(meio),
                       "identificador": f"cpf:{meio}"}
            return saida, partida, ""
    except ValueError as erro:
        raise EntradaInvalida(str(erro)) from erro
    if tipo != "bo":
        raise EntradaInvalida(f"tipo de entrada desconhecido: {tipo!r}")
    if not isinstance(valor, dict) or not isinstance(valor.get("id"), str) or not isinstance(valor.get("texto"), str):
        raise EntradaInvalida('BO esperado: {"id", "delegacia", "registrado_em", "texto", "anexos"}')

    bo_id, aviso = valor["id"], ""
    if bo_id in ferramentas.textos and ferramentas.textos[bo_id] == valor["texto"]:
        pass  # é o próprio BO do corpus: o grafo já o conhece
    else:
        from rastro.policia.leitura import ler_bo

        # O BO novo passa primeiro pela leitura conferida (sem cache, `CacheAusente` antes de qualquer
        # turno). O agente só recebe o que foi aceito, e o grafo não é alterado.
        do_golpista = _do_golpista(ler_bo(valor, forcar_ao_vivo=forcar_ao_vivo))
        if bo_id in ferramentas.textos:
            aviso, bo_id = AVISO_ID_REPETIDO.format(bo_id), ID_BO_NOVO
        ferramentas.bo_novo = {"id": bo_id, "texto": valor["texto"]}
        # O vetor do relato novo sai antes de qualquer turno: sem ele (replay sem vetor gravado, ou ao
        # vivo sem o fastembed) a consulta para aqui, e não no meio de uma conversa já gravada.
        embeddings.vetor(valor["texto"], calcular=ferramentas.calcular_vetor)
        fatos["citacoes"][bo_id] = sorted(_id_do_no(campo, v) for campo in redes._CAMPOS_QUE_LIGAM
                                          for v in do_golpista.get(campo, []))
        fatos["cpf_meio"][bo_id] = do_golpista.get("cpf_mascarado", [])
        fatos["nomes"][bo_id] = do_golpista.get("nome", [])
    ids = fatos["citacoes"].get(bo_id, [])
    saida = {**base, "valor": bo_id, "bo_id": bo_id, "identificador": ids[0] if ids else None, "identificadores": ids}
    partida = {"tipo": "bo", "bo_id": bo_id, "identificadores_aceitos": ids,
               "cpfs_do_meio": [f"cpf:{c}" for c in fatos["cpf_meio"].get(bo_id, [])],
               "esta_no_grafo": ferramentas.bo_novo is None}
    return saida, partida, aviso


# ---------------- o laço ----------------

def _resultado(entrada: dict, turnos: int, avisos: list[str], achados=None, sugestoes=None) -> dict:
    return {"entrada": entrada, "achados": achados or [], "sugestoes": sugestoes or [],
            "turnos": turnos, "aviso": "; ".join(a for a in avisos if a)}


def _concluir(entrada: dict, conclusao: dict, resultados: list[dict], fatos: dict) -> tuple[list, list]:
    conferido = agente_conferencia.conferir(entrada, conclusao, resultados, fatos)
    achados = [{**a, "aceito": False, "motivo": MOTIVO_VOCABULARIO}
               if a.get("aceito") and _VOCABULARIO.search(a.get("afirmacao") or "") else a
               for a in conferido["achados"]]
    return achados, conferido["sugestoes"]


def _mesmo_grafo(neo4j, memoria: GrafoMemoria) -> bool:
    """O Neo4j tem BOs e dá a cada um a mesma rede que o grafo em memória (BO que ele esconde não conta)."""
    no_banco = neo4j.rede_dos_bos(sorted(memoria.bos))
    na_memoria = memoria.rede_dos_bos(sorted(no_banco))
    return bool(no_banco) and no_banco == na_memoria


def analisar(entrada: dict, forcar_ao_vivo: bool = False, memoria: GrafoMemoria | None = None,
             textos: dict[str, str] | None = None) -> dict:
    """O que o grafo já sabe sobre a entrada, com cada achado conferido pelo código.

    `entrada`: `{"tipo": "chave" | "conta" | "cpf" | "bo", "valor": ...}`; no tipo
    "bo", `valor` é o BO inteiro. Replay por padrão: turno sem cache levanta
    `CacheAusente`. Nada é gravado em `saidas/` nem no Neo4j. `memoria` e
    `textos` existem para os testes.
    """
    ao_vivo = forcar_ao_vivo or ia.modo() == "ao_vivo"
    memoria = memoria if memoria is not None else GrafoMemoria.abrir()
    textos = textos if textos is not None else ler_textos()
    # No replay as ferramentas leem sempre o grafo em memória: o resultado entra no hash do cache.
    neo4j, aviso_neo4j = (abrir_neo4j(), "") if ao_vivo else (None, "")
    if neo4j is not None and not _mesmo_grafo(neo4j, memoria):
        # A conferência usa o grafo em memória: com outro grafo no banco, um mesmo G-n nomearia redes diferentes.
        neo4j, aviso_neo4j = None, AVISO_NEO4J_DIFERENTE
    ferramentas = Ferramentas(memoria, textos, grafo=neo4j, calcular_vetor=ao_vivo)
    fatos = memoria.fatos()
    saida_entrada, partida, aviso = preparar_entrada(entrada, ferramentas, fatos, forcar_ao_vivo)
    avisos = [aviso, aviso_neo4j]
    sistema = ia.ler_prompt(TAREFA)
    mensagens = [{"role": "user", "content": "Ponto de partida da consulta:\n" + _em_json(partida)}]
    resultados: list[dict] = []
    ja_pediu = False

    for turno in range(1, MAX_TURNOS + 1):
        resposta = ia_conversa.conversar_turno(TAREFA, sistema, FERRAMENTAS, mensagens,
                                              forcar_ao_vivo=forcar_ao_vivo, modelo=MODELO)
        motivo_parada = resposta.get("stop_reason")
        if motivo_parada == "refusal":  # antes de qualquer ferramenta deste turno
            return _resultado(saida_entrada, turno, [*avisos, AVISO_RECUSA])
        if motivo_parada == "max_tokens":
            return _resultado(saida_entrada, turno, [*avisos, AVISO_CORTADA])
        conteudo = resposta.get("content") or []
        mensagens.append({"role": "assistant", "content": conteudo})  # inteiro, com o thinking
        usos = [bloco for bloco in conteudo if bloco.get("type") == "tool_use"]

        conclusao = next((uso for uso in usos if uso["name"] == "concluir"), None)
        if conclusao is not None:
            fatos["genericos"] = sorted({*fatos["genericos"], *ferramentas.genericos_vistos})
            fatos["scores"] = list(ferramentas.scores)
            achados, sugestoes = _concluir(saida_entrada, conclusao.get("input") or {}, resultados, fatos)
            return _resultado(saida_entrada, turno, avisos, achados, sugestoes)
        if turno == MAX_TURNOS:
            break

        pedir = turno == MAX_TURNOS - 1  # o pedido de conclusão cabe dentro do limite
        if motivo_parada != "tool_use" or not usos:
            if ja_pediu:
                return _resultado(saida_entrada, turno, [*avisos, AVISO_SEM_CONCLUIR])
            ja_pediu = True
            mensagens.append({"role": "user", "content": PEDIDO_DE_CONCLUSAO})
            continue

        blocos = []
        for uso in usos:
            argumentos = uso.get("input") or {}
            try:
                dado = ferramentas.executar(uso["name"], argumentos)
            except ia.CacheAusente:
                raise
            except (ValueError, TypeError, KeyError) as erro:
                blocos.append({"type": "tool_result", "tool_use_id": uso["id"], "is_error": True,
                               "content": _em_json({"erro": str(erro)})})
                continue
            resultados.append({"ferramenta": uso["name"], "entrada": argumentos, "saida": dado})
            blocos.append({"type": "tool_result", "tool_use_id": uso["id"], "content": _em_json(dado)})
        if pedir:
            ja_pediu = True
            blocos.append({"type": "text", "text": PEDIDO_DE_CONCLUSAO})
        mensagens.append({"role": "user", "content": blocos})  # todos os resultados na mesma mensagem

    return _resultado(saida_entrada, MAX_TURNOS, [*avisos, AVISO_LIMITE])


# ---------------- linha de comando ----------------

def preparar() -> int:
    """Calcula e grava os vetores do corpus que faltam (é o único passo que carrega o modelo)."""
    textos = ler_textos()
    antes = sum(embeddings.caminho(texto).exists() for texto in textos.values())
    embeddings.vetores(list(textos.values()), calcular=True)
    print(f"rastro.policia.agente: {len(textos)} BOs, {len(textos) - antes} vetores calculados "
          f"em {embeddings.pasta_do_modelo()}")
    return len(textos) - antes


def main(argumentos: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m rastro.policia.agente", description=__doc__.splitlines()[0])
    grupo = parser.add_mutually_exclusive_group(required=True)
    grupo.add_argument("--chave", help="chave Pix (telefone, e-mail ou aleatória)")
    grupo.add_argument("--cpf", help="os 6 dígitos do meio do CPF, ex.: 123.456")
    grupo.add_argument("--conta", help="conta no formato AUR-0001-0045123-9")
    grupo.add_argument("--bo", type=Path, help="arquivo JSON com um BO novo")
    grupo.add_argument("--preparar", action="store_true", help="calcula os vetores do corpus que faltam")
    opcoes = parser.parse_args(argumentos)

    try:
        from dotenv import load_dotenv

        load_dotenv(ia.RAIZ / ".env")
    except ImportError:
        pass
    try:
        if opcoes.preparar:
            preparar()
            return 0
        if opcoes.bo:
            entrada = {"tipo": "bo", "valor": json.loads(opcoes.bo.read_text(encoding="utf-8"))}
        else:
            tipo = next(t for t in ("chave", "cpf", "conta") if getattr(opcoes, t))
            entrada = {"tipo": tipo, "valor": getattr(opcoes, tipo)}
        resultado = analisar(entrada)
    except (ia.CacheAusente, EntradaInvalida, OSError, RuntimeError) as erro:
        print(f"rastro.policia.agente: {erro}", file=sys.stderr)
        return 1
    print(json.dumps(resultado, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
