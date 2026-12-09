"""Liga os BOs lidos pelo mesmo golpista e monta as redes (ESCOPO, Bloco 2, passos 5 a 7).

Este arquivo é Python puro: decide quem liga com quem e o que fica barrado.
As redes saem do `networkx`. O banco de grafos (`grafo.py`, Neo4j) só guarda o
resultado: a esteira (`python -m rastro.policia`) grava nele, e a tela e as
consultas Cypher leem dele.

Só entram os dados aceitos e de papel golpista. Dado de vítima, de instituição
ou recusado na conferência não liga nada.
"""

from itertools import combinations
from pathlib import Path

import networkx as nx
from dotenv import load_dotenv
from rapidfuzz.distance import DamerauLevenshtein

from rastro.comum.genericos import CAMPOS_COM_GENERICO, eh_generico
from rastro.comum.normalizar import identificador

load_dotenv(Path(__file__).resolve().parents[2] / ".env")


SISTEMA = "policia"
# Sobe quando muda uma regra de ligação, de trava ou de rede: vai em cada (:Rede) do grafo.
VERSAO_REDES = 1

# Telefone ou e-mail em mais de 15% dos BOs é dado genérico e não liga.
# PONTO ABERTO: o ESCOPO também pede "em BOs de tipos de golpe diferentes", mas
# o BO não tem tipo de golpe. Até o time decidir, vale só a fração e a lista fixa.
FRACAO_GENERICO = 0.15
# Em lote pequeno, 2 BOs já passam de 15%. Abaixo deste número de BOs com o
# mesmo dado, a regra dos 15% não dispara (a lista fixa continua valendo).
MINIMO_BOS_GENERICO = 4

# CPF do meio diferente (decisão do dono do P2): uma chave Pix aponta para uma
# única conta, então identificador idêntico é o mesmo titular. A ligação certa
# sempre liga, e o CPF diferente vira o aviso `cpf_divergente` (provável erro de
# escrita no BO), que não separa. O aviso só sai para chave Pix, conta ou E2E:
# o mesmo telefone de contato com titulares de CPF diferente é normal (várias
# contas do mesmo golpista) e liga sem aviso. A trava do homônimo só barra a
# ligação provável.
AVISO_CPF_DIVERGENTE = "provável erro de escrita no BO; a ligação se mantém"

# Homônimo em cadeia: A e B têm a trava do homônimo, mas caem na mesma rede por
# ligações certas com outros BOs.
#   "manter": a rede fica (a ligação certa vale) e a trava sai com
#             `mesma_rede: true`.
# Para trocar a regra, mude só `tratar_trava_na_mesma_rede`.
HOMONIMO_EM_CADEIA = "manter"
AVISO_MESMA_REDE = " Os dois BOs estão na mesma rede por outro caminho."

_ORDEM_FONTE = {"comprovante_pix": 0, "conversa": 1, "texto": 2}
_CAMPOS_CONTATO = ("chave_pix", *sorted(CAMPOS_COM_GENERICO))
_CAMPOS_QUE_LIGAM = (*_CAMPOS_CONTATO, "conta", "e2e")
_NOME_DO_CAMPO = {"chave_pix": "chave Pix", "conta": "conta", "telefone": "telefone do golpista",
                  "email": "e-mail do golpista", "e2e": "E2E"}
_PARTICULAS = frozenset({"DA", "DE", "DO", "DAS", "DOS", "E"})


# ---------------- nome compatível ----------------

def _pedaco_bate(a: str, b: str) -> bool:
    if a == b:
        return True
    return (len(a) == 1 and b.startswith(a)) or (len(b) == 1 and a.startswith(b))


def nome_compativel(a: str, b: str) -> bool:
    """Cada pedaço do nome menor bate com um do maior, na mesma ordem.

    Uma inicial vale ("M" bate com "MARCOS"), e é preciso ao menos um sobrenome
    inteiro em comum. `M S LIMA` é compatível com `MARCOS SILVA LIMA`.
    """
    menor, maior = sorted(((a or "").split(), (b or "").split()), key=len)
    if not menor:
        return False

    def sobrenome(i: int, j: int) -> bool:
        pedaco = menor[i]
        return i > 0 and j > 0 and pedaco == maior[j] and len(pedaco) > 1 and pedaco not in _PARTICULAS

    def encaixa(i: int, j: int, achou: bool) -> bool:
        if i == len(menor):
            return achou
        return any(
            _pedaco_bate(menor[i], maior[k]) and encaixa(i + 1, k + 1, achou or sobrenome(i, k))
            for k in range(j, len(maior))
        )

    return encaixa(0, 0, False)


# ---------------- o que cada BO traz ----------------

class _BO:
    """Os dados aceitos e de papel golpista de um BO, por campo."""

    def __init__(self, bo_id: str):
        self.id = bo_id
        self.valores: dict[str, dict[str, dict]] = {}
        self._comprovados: set[tuple[str, str]] = set()
        # Contas que o BO trouxe sem o banco, completadas pela conta de outro BO.
        self.completadas: set[str] = set()
        # Todo telefone e e-mail lido no BO, de qualquer papel: só para a regra dos 15%.
        self.citados: dict[str, set[str]] = {}

    def acrescentar(self, dado: dict) -> None:
        do_campo = self.valores.setdefault(dado["campo"], {})
        valor = dado["padronizado"]
        if dado.get("comprovado") is True:
            self._comprovados.add((dado["campo"], valor))
        atual = do_campo.get(valor)
        if atual is None or _ORDEM_FONTE.get(dado.get("fonte"), 9) < _ORDEM_FONTE.get(atual.get("fonte"), 9):
            do_campo[valor] = dado

    def de(self, campo: str) -> list[str]:
        return sorted(self.valores.get(campo, {}))

    def comprovado(self, valor: str, *campos: str) -> bool:
        """O valor aparece no comprovante ou na conversa do BO (marcado pela leitura)."""
        return any((campo, valor) in self._comprovados for campo in campos)

    def trecho(self, campo: str, valor: str | None = None) -> str:
        do_campo = self.valores.get(campo, {})
        if valor is None:
            valor = min(do_campo, default=None)
        return (do_campo.get(valor) or {}).get("trecho", "")

    @property
    def bancos(self) -> set[str]:
        return set(self.de("banco")) | {conta.split("-", 1)[0] for conta in self.de("conta") if conta not in self.completadas}


def _ler_itens(itens: list[dict]) -> dict[str, _BO]:
    bos: dict[str, _BO] = {}
    for item in itens:
        bo = bos.setdefault(item["id"], _BO(item["id"]))
        for dado in item.get("dados") or []:
            if not isinstance(dado.get("padronizado"), str) or not dado["padronizado"]:
                continue
            if dado.get("campo") in CAMPOS_COM_GENERICO:
                bo.citados.setdefault(dado["campo"], set()).add(dado["padronizado"])
            if not dado.get("aceito") or dado.get("papel") != "golpista":
                continue
            bo.acrescentar(dado)
    _completar_contas_sem_banco(itens, bos)
    return dict(sorted(bos.items()))


def _completar_contas_sem_banco(itens: list[dict], bos: dict[str, _BO]) -> None:
    """A conta lida sem o banco ganha o banco da única conta completa com a mesma agência, número e dígito.

    Com contas de bancos diferentes, ou de um banco que o BO não cita, ela fica de fora.
    """
    completas: dict[str, set[str]] = {}
    for bo in bos.values():
        for conta in bo.de("conta"):
            completas.setdefault(conta.split("-", 1)[1], set()).add(conta)
    for item in itens:
        bo = bos[item["id"]]
        for dado in item.get("dados") or []:
            if dado.get("campo") != "conta" or dado.get("papel") != "golpista" or not dado.get("sem_banco"):
                continue
            candidatas = completas.get(dado["sem_banco"], set())
            if len(candidatas) != 1:
                continue
            (conta,) = candidatas
            if bo.de("banco") and conta.split("-", 1)[0] not in bo.de("banco"):
                continue
            if conta not in bo.de("conta"):
                bo.acrescentar({**dado, "padronizado": conta, "aceito": True, "comprovado": False})
                bo.completadas.add(conta)


def _cpf(valor: str) -> str:
    return f"{valor[:3]}.{valor[3:]}" if len(valor) == 6 else valor


def _cpf_diferente(a: _BO, b: _BO) -> bool:
    """Os dois têm CPF do meio e nenhum é igual."""
    cpfs_a, cpfs_b = set(a.de("cpf_mascarado")), set(b.de("cpf_mascarado"))
    return bool(cpfs_a) and bool(cpfs_b) and not (cpfs_a & cpfs_b)


def _nomes_compativeis(a: _BO, b: _BO) -> str | None:
    for nome_a in a.de("nome"):
        for nome_b in b.de("nome"):
            if nome_compativel(nome_a, nome_b):
                return min(nome_a, nome_b, key=lambda n: (len(n), n))
    return None


# ---------------- ligações e travas ----------------

class _Calculo:
    def __init__(self, bos: dict[str, _BO]):
        self.bos = bos
        self.ligacoes: dict[tuple[str, str], dict] = {}
        self.travas: dict[tuple[str, str, str], dict] = {}
        self.mesmo_dado: set[tuple[str, str]] = set()
        self._pai = {bo_id: bo_id for bo_id in bos}

    # união de conjuntos: só para não repetir ligação entre BOs que já estão juntos
    def _raiz(self, bo_id: str) -> str:
        while self._pai[bo_id] != bo_id:
            self._pai[bo_id] = self._pai[self._pai[bo_id]]
            bo_id = self._pai[bo_id]
        return bo_id

    def juntos(self, a: str, b: str) -> bool:
        return self._raiz(a) == self._raiz(b)

    def ligar(self, a: str, b: str, tipo: str, motivo: str, trecho_a: str, trecho_b: str, comprovada: bool) -> None:
        # Entre dois dados que ligam o mesmo par, fica o comprovado nos dois BOs.
        atual = self.ligacoes.get((a, b))
        if atual is None or (comprovada and not atual["comprovada"]):
            self.ligacoes[(a, b)] = {"a": a, "b": b, "tipo": tipo, "motivo": motivo,
                                     "trechos": [trecho_a, trecho_b], "comprovada": comprovada}
        self._pai[self._raiz(b)] = self._raiz(a)

    def travar(self, a: str, b: str, tipo: str, motivo: str, trecho_a: str, trecho_b: str) -> None:
        self.travas.setdefault((a, b, tipo), {"a": a, "b": b, "tipo": tipo, "motivo": motivo,
                                              "trechos": [trecho_a, trecho_b]})

    def _cpfs(self, a: str, b: str) -> str:
        return " × ".join("/".join(_cpf(c) for c in self.bos[bo].de("cpf_mascarado")) for bo in (a, b))

    def travar_homonimo(self, a: str, b: str, visto: str) -> None:
        # Par com identificador idêntico já está ligado: não há homônimo a barrar.
        if (a, b) in self.mesmo_dado:
            return
        self.travar(a, b, "homonimo", f"{visto}, mas o CPF do meio é diferente: {self._cpfs(a, b)}",
                    self.bos[a].trecho("cpf_mascarado"), self.bos[b].trecho("cpf_mascarado"))

    def avisar_cpf_divergente(self, a: str, b: str, visto: str) -> None:
        self.travar(a, b, "cpf_divergente",
                    f"{visto}, com CPF do meio diferente ({self._cpfs(a, b)}): {AVISO_CPF_DIVERGENTE}",
                    self.bos[a].trecho("cpf_mascarado"), self.bos[b].trecho("cpf_mascarado"))


def _genericos(bos: dict[str, _BO]) -> dict[tuple[str, str], str]:
    """(campo, valor) de telefone ou e-mail que não liga, com o motivo."""
    achados = {}
    for campo in sorted(CAMPOS_COM_GENERICO):
        quantos: dict[str, int] = {}
        for bo in bos.values():
            for valor in bo.citados.get(campo, ()):
                quantos[valor] = quantos.get(valor, 0) + 1
        for valor, n in sorted(quantos.items()):
            rotulo = "telefone" if campo == "telefone" else "e-mail"
            if eh_generico(campo, valor):
                achados[(campo, valor)] = f"{rotulo} {valor} está na lista fixa de dado genérico: não liga"
            elif n >= MINIMO_BOS_GENERICO and n > FRACAO_GENERICO * len(bos):
                achados[(campo, valor)] = (f"{rotulo} {valor} aparece em {n} de {len(bos)} BOs "
                                           f"(mais de {FRACAO_GENERICO:.0%}): dado genérico, não liga")
    return achados


def _motivo_certa(campo_a: str, campo_b: str, valor: str) -> str:
    if campo_a == campo_b:
        nome = _NOME_DO_CAMPO[campo_a]
        return f"{'mesma' if campo_a in ('chave_pix', 'conta') else 'mesmo'} {nome} {valor}"
    if "chave_pix" in (campo_a, campo_b):
        outro = campo_b if campo_a == "chave_pix" else campo_a
        return f"chave Pix igual ao {_NOME_DO_CAMPO[outro]} {valor}"
    return f"mesmo dado de contato do golpista {valor}"


def _ligar_certas(c: _Calculo, genericos: dict[tuple[str, str], str]) -> None:
    # Chave Pix, telefone e e-mail dividem o mesmo espaço de valores: a chave
    # pode ser o próprio telefone do golpista. Conta e E2E têm cada um o seu.
    donos: dict[tuple[int, str], dict[str, str]] = {}
    barrados: dict[tuple[str, str], list[str]] = {}
    for bo in c.bos.values():
        for campo in _CAMPOS_QUE_LIGAM:
            espaco = 0 if campo in _CAMPOS_CONTATO else _CAMPOS_QUE_LIGAM.index(campo)
            for valor in bo.de(campo):
                if (campo, valor) in genericos:
                    barrados.setdefault((campo, valor), []).append(bo.id)
                else:
                    # Em cada BO vale um campo só (genérico fica fora), de preferência o
                    # comprovado: motivo, trecho e `comprovada` falam do mesmo dado.
                    do_valor = donos.setdefault((espaco, valor), {})
                    if bo.id not in do_valor or (bo.comprovado(valor, campo) and not bo.comprovado(valor, do_valor[bo.id])):
                        do_valor[bo.id] = campo

    for (espaco, valor), campo_de in sorted(donos.items()):
        comprovado = {bo_id: c.bos[bo_id].comprovado(valor, campo) for bo_id, campo in campo_de.items()}
        # Dentro de um mesmo valor, liga só o que falta para juntar (árvore): o
        # resultado é o mesmo de ligar todos os pares, com muito menos arestas.
        # Par com CPF do meio diferente na mesma chave, conta ou E2E liga sempre
        # direto, com o aviso; no mesmo telefone, liga como qualquer outro par.
        grupo: dict[str, str] = {}

        def raiz(bo_id: str) -> str:
            while grupo[bo_id] != bo_id:
                bo_id = grupo[bo_id]
            return bo_id

        for bo_id in campo_de:
            grupo[bo_id] = bo_id
        # Primeiro os BOs em que o dado é comprovado, para a árvore não trocar uma
        # ligação comprovada por duas que não são.
        for a, b in map(sorted, combinations(sorted(campo_de, key=lambda bo_id: (not comprovado[bo_id], bo_id)), 2)):
            motivo = _motivo_certa(campo_de[a], campo_de[b], valor)
            if any(valor in c.bos[x].completadas for x in (a, b) if campo_de[x] == "conta"):
                motivo += " (o banco veio de outro BO)"
            c.mesmo_dado.add((a, b))
            campo_do_aviso = "chave_pix" if espaco == 0 else campo_de[a]
            if _cpf_diferente(c.bos[a], c.bos[b]) and all(valor in c.bos[x].de(campo_do_aviso) for x in (a, b)):
                c.avisar_cpf_divergente(a, b, _motivo_certa(campo_do_aviso, campo_do_aviso, valor))
            elif raiz(a) == raiz(b):
                continue
            grupo[raiz(b)] = raiz(a)
            c.ligar(a, b, "certa", motivo, c.bos[a].trecho(campo_de[a], valor), c.bos[b].trecho(campo_de[b], valor),
                    comprovado[a] and comprovado[b])

    for (campo, valor), quem in sorted(barrados.items()):
        for a, b in zip(sorted(quem), sorted(quem)[1:]):
            if (a, b) not in c.ligacoes:
                c.travar(a, b, "dado_generico", genericos[(campo, valor)],
                         c.bos[a].trecho(campo, valor), c.bos[b].trecho(campo, valor))


def _a_um_digito(a: str, b: str) -> bool:
    return abs(len(a) - len(b)) <= 1 and DamerauLevenshtein.distance(a, b, score_cutoff=1) == 1


def _ligar_provaveis(c: _Calculo) -> None:
    for campo in ("chave_pix", "conta"):
        rotulo = "chave" if campo == "chave_pix" else "conta"
        donos: dict[str, list[str]] = {}
        # Com as contas completadas: o BO que traz as duas já junta os dois lados.
        quem_traz: dict[str, set[str]] = {}
        for bo in c.bos.values():
            for valor in bo.de(campo):
                quem_traz.setdefault(valor, set()).add(bo.id)
                # O banco completado por outro BO não serve de prova para a ligação provável.
                if valor not in bo.completadas:
                    donos.setdefault(valor, []).append(bo.id)
        for v, w in combinations(sorted(donos), 2):
            if not _a_um_digito(v, w):
                continue
            perto = f"{rotulo} a 1 dígito ({v} × {w})"
            ligou = False
            sem_par: list[tuple[str, str, str]] = []
            for dono_v in donos[v]:
                for dono_w in donos[w]:
                    if dono_v == dono_w:
                        continue
                    (a, valor_a), (b, valor_b) = sorted([(dono_v, v), (dono_w, w)])
                    bo_a, bo_b = c.bos[a], c.bos[b]
                    if _cpf_diferente(bo_a, bo_b):
                        c.travar_homonimo(a, b, perto)
                        continue
                    faltas = []
                    if not bo_a.de("nome") or not bo_b.de("nome"):
                        faltas.append("um dos BOs não traz o nome")
                    elif not _nomes_compativeis(bo_a, bo_b):
                        faltas.append("os nomes não são compatíveis")
                    if not bo_a.bancos or not bo_b.bancos:
                        faltas.append("um dos BOs não traz o banco")
                    elif not (bo_a.bancos & bo_b.bancos):
                        faltas.append("os bancos são diferentes")
                    if faltas:
                        sem_par.append((a, b, " e ".join(faltas)))
                        continue
                    ligou = True
                    if not c.juntos(a, b):
                        c.ligar(a, b, "provavel", f"{perto}, nome e banco compatíveis",
                                bo_a.trecho(campo, valor_a), bo_b.trecho(campo, valor_b),
                                bo_a.comprovado(valor_a, campo) and bo_b.comprovado(valor_b, campo))
            # Um BO que traz as duas (relato com erro de digitação e comprovante certo)
            # já junta os dois lados por ligação certa: não há vizinho a avisar.
            if ligou or quem_traz[v] & quem_traz[w]:
                continue
            # Vizinho: um aviso por BO do lado com menos BOs, para não encher a tela.
            lado = donos[v] if len(donos[v]) <= len(donos[w]) else donos[w]
            avisados = set()
            for a, b, falta in sorted(sem_par):
                do_lado = a if a in lado else b
                if do_lado in avisados or (a, b) in c.ligacoes:
                    continue
                avisados.add(do_lado)
                valor_a, valor_b = (v, w) if v in c.bos[a].de(campo) and w in c.bos[b].de(campo) else (w, v)
                c.travar(a, b, "vizinho", f"{perto}, mas {falta}: não liga",
                         c.bos[a].trecho(campo, valor_a), c.bos[b].trecho(campo, valor_b))


def _travar_homonimos_pelo_nome(c: _Calculo) -> None:
    com_cpf = [bo for bo in c.bos.values() if bo.de("cpf_mascarado")]
    for bo_a, bo_b in combinations(com_cpf, 2):
        if (bo_a.id, bo_b.id, "homonimo") in c.travas or not _cpf_diferente(bo_a, bo_b):
            continue
        nome = _nomes_compativeis(bo_a, bo_b)
        if nome:
            c.travar_homonimo(bo_a.id, bo_b.id, f"nome compatível ({nome})")


def calcular_ligacoes(itens: list[dict]) -> tuple[list[dict], list[dict]]:
    """Devolve (ligações, travas) entre os BOs, sem montar as redes e sem banco.

    Ligação: `{"a", "b", "tipo": "certa" | "provavel", "motivo", "trechos": [2], "comprovada"}`.
    `comprovada` é true só quando o dado que sustenta a ligação é `comprovado` nos
    dois BOs. Dado não comprovado liga do mesmo jeito.
    Trava: `{"a", "b", "tipo": "homonimo" | "vizinho" | "dado_generico" | "cpf_divergente", "motivo", "trechos": [2]}`.
    `cpf_divergente` é só aviso: os dois BOs estão ligados por identificador idêntico.
    Em todas, `a` < `b`, e a lista sai ordenada.
    """
    c = _Calculo(_ler_itens(itens))
    _ligar_certas(c, _genericos(c.bos))
    _ligar_provaveis(c)
    _travar_homonimos_pelo_nome(c)
    return [c.ligacoes[k] for k in sorted(c.ligacoes)], [c.travas[k] for k in sorted(c.travas)]


# ---------------- redes ----------------

def tratar_trava_na_mesma_rede(travas: list[dict], rede_de: dict[str, str]) -> list[dict]:
    """O que fazer quando os dois BOs de uma trava caem na mesma rede por outro caminho.

    Regra (`HOMONIMO_EM_CADEIA = "manter"`): a rede não é desfeita, e a trava sai
    marcada com `mesma_rede: true` e o aviso no motivo. É o único ponto do código
    que conhece essa regra. O aviso `cpf_divergente` já nasce de uma ligação
    direta: sai com `mesma_rede: true` e o motivo como está.
    """
    saida = []
    for trava in travas:
        junta = rede_de.get(trava["a"]) is not None and rede_de.get(trava["a"]) == rede_de.get(trava["b"])
        motivo = trava["motivo"] + (AVISO_MESMA_REDE if junta and trava["tipo"] != "cpf_divergente" else "")
        saida.append({**trava, "motivo": motivo, "mesma_rede": junta})
    return saida


def componentes_networkx(bos: list[str], ligacoes: list[dict]) -> list[list[str]]:
    grafo = nx.Graph()
    grafo.add_nodes_from(bos)
    grafo.add_edges_from((lig["a"], lig["b"]) for lig in ligacoes)
    return [sorted(comp) for comp in nx.connected_components(grafo)]


def nomear_redes(componentes: list[list[str]]) -> dict[str, list[str]]:
    """`G-1`, `G-2`... do maior para o menor; no empate, pelo menor id de BO."""
    redes = sorted((sorted(comp) for comp in componentes if len(comp) >= 2), key=lambda comp: (-len(comp), comp[0]))
    return {f"G-{n}": comp for n, comp in enumerate(redes, start=1)}


def _citacoes(bos: dict[str, _BO]) -> list[dict]:
    """O que cada BO cita e pode ligar: vira (:BO)-[:CITA]->(:Identificador)."""
    genericos = _genericos(bos)
    citacoes = []
    for bo in bos.values():
        for campo in _CAMPOS_QUE_LIGAM:
            for valor in bo.de(campo):
                dado = bo.valores[campo][valor]
                citacoes.append({"bo": bo.id, "id": identificador(campo, valor) or f"{campo}:{valor}",
                                 "campo": campo, "valor": valor,
                                 "trecho": dado.get("trecho", ""), "fonte": dado.get("fonte", ""),
                                 "comprovado": bo.comprovado(valor, campo),
                                 "generico": (campo, valor) in genericos})
    return citacoes


def _gravar_no_neo4j(bos: dict[str, _BO], ligacoes: list[dict], travas: list[dict],
                     redes: dict[str, list[str]], driver) -> None:
    from rastro.policia import grafo

    grafo.gravar(driver, sorted(bos), _citacoes(bos), ligacoes, travas, redes, VERSAO_REDES)


def montar_redes(itens: list[dict], driver=None) -> dict:
    """Liga os BOs lidos por `ler_bo` e monta as redes da polícia.

    Devolve `{"grupos": <grupos_policia.json>, "travas": <policia_travas.json>,
    "ids": <policia_ids.json>}`. `ids` é `{"G-1": ["chave:...", "conta:..."]}`,
    os alvos do pedido de RIF de cada rede.

    As redes saem do `networkx`. Só com `driver` o resultado é gravado no Neo4j,
    e um erro do banco sobe (é o caminho da esteira). Sem `driver`, nada é
    gravado: a tela e o agente montam redes parciais que não podem substituir as
    do grafo. O retorno não depende do Neo4j.
    """
    bos = _ler_itens(itens)
    ligacoes, travas = calcular_ligacoes(itens)

    redes = nomear_redes(componentes_networkx(sorted(bos), ligacoes))
    if driver is not None:
        _gravar_no_neo4j(bos, ligacoes, travas, redes, driver)

    rede_de = {bo_id: grupo_id for grupo_id, itens_da_rede in redes.items() for bo_id in itens_da_rede}
    grupos, ids = [], {}
    for grupo_id, itens_da_rede in sorted(redes.items(), key=lambda par: int(par[0].split("-")[1])):
        itens_da_rede = sorted(itens_da_rede)
        identificadores = {identificador(campo, valor) for bo_id in itens_da_rede
                           for campo in ("chave_pix", "conta") for valor in bos[bo_id].de(campo)}
        ids[grupo_id] = sorted(identificadores)
        grupos.append({
            "grupo_id": grupo_id,
            "itens": itens_da_rede,
            "contas": sorted({conta for bo_id in itens_da_rede for conta in bos[bo_id].de("conta")}),
            "ligacoes": [lig for lig in ligacoes if rede_de.get(lig["a"]) == grupo_id],
        })
    return {"grupos": {"sistema": SISTEMA, "grupos": grupos},
            "travas": tratar_trava_na_mesma_rede(travas, rede_de),
            "ids": ids}
