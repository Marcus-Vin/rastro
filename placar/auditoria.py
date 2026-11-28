"""Auditoria independente do corpus: confere o que deixaria o placar falso.

Não substitui os testes do gerador: é uma segunda opinião, escrita por quem
não gerou os dados. Use para aprovar cada entrega do corpus.

Uso: python -m placar.auditoria            (lê RASTRO_DADOS, dados/ ou dados/exemplo/)
     python -m placar.auditoria <pasta>
Sai com código 1 se houver FALHA.
"""

import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from itertools import combinations
from pathlib import Path

from placar import busca_exata
from placar.comum import ler_json, ler_jsonl, pasta_dados, pasta_saidas
from placar.placar import avaliar, padronizar_chave, rede_de

RAIZ = Path(__file__).resolve().parents[1]
FICHAS = RAIZ / "gerador" / "fichas"
DATA_REFERENCIA = datetime(2026, 11, 28)
BANCOS_REAIS = ["nubank", "itaú", "itau", "bradesco", "santander", "caixa econ", "banco do brasil",
                "banco inter", "c6 bank", "picpay", "mercado pago", "mercado livre", "olx", "sicredi",
                "sicoob", "pagbank", "pagseguro", "btg"]
PROIBIDAS = ["quadrilha", "brecha", "golpes resolvidos", "mapa de crime", "proteger o idoso"]
CPF_MASCARADO = re.compile(r"\*{3}\.\d{3}\.\d{3}-\*{2}|\d{3}\.\d{3}")


class Relatorio:
    def __init__(self) -> None:
        self.linhas: list[tuple[str, str]] = []

    def ok(self, msg): self.linhas.append(("OK", msg))
    def alerta(self, msg): self.linhas.append(("ALERTA", msg))
    def falha(self, msg): self.linhas.append(("FALHA", msg))

    def checar(self, condicao: bool, msg_ok: str, msg_ruim: str, grave: bool = True):
        if condicao:
            self.ok(msg_ok)
        elif grave:
            self.falha(msg_ruim)
        else:
            self.alerta(msg_ruim)

    @property
    def falhou(self) -> bool:
        return any(nivel == "FALHA" for nivel, _ in self.linhas)


def texto_completo(item: dict) -> str:
    return "\n".join([item.get("texto", "")] + [a.get("texto", "") for a in item.get("anexos", [])])


@dataclass
class Corpus:
    """Os arquivos de uma pasta de dados, com os mapas que as seções novas usam."""

    pasta: Path
    bos: list[dict]
    meds: list[dict]
    contas: list[dict]
    extratos: list[dict]
    gab: dict
    coaf: list[dict]
    fichas: dict[str, dict]

    def __post_init__(self) -> None:
        self.por_id = {x["id"]: x for x in self.bos + self.meds}
        self.rede = rede_de(self.gab)
        self.vitima_de = {i: v for v, itens in self.gab.get("vitimas", {}).items() for i in itens}
        self.conta = {c["conta_id"]: c for c in self.contas}
        self.laranjas = {c for rd in self.gab["redes"] for c in rd.get("contas", [])}

    def grupo(self, item: str) -> str:
        """A rede do item; um item solto forma um grupo só com a própria vítima."""
        return self.rede.get(item) or "solto:" + self.vitima_de.get(item, item)


def carregar(pasta: Path) -> Corpus:
    bos = ler_jsonl(pasta / "bos.jsonl")
    meds = ler_jsonl(pasta / "contestacoes.jsonl")
    fichas = {}
    # As fichas do gerador são do corpus de dados/; o exemplo das 9h35 repete os mesmos ids.
    if pasta.resolve() == (RAIZ / "dados").resolve():
        for x in bos + meds:
            caminho = FICHAS / f"{x['id']}.json"
            if caminho.exists():
                fichas[x["id"]] = json.loads(caminho.read_text(encoding="utf-8"))
    return Corpus(pasta, bos, meds, ler_jsonl(pasta / "contas.jsonl"), ler_jsonl(pasta / "extratos.jsonl"),
                  ler_json(pasta / "gabarito.json") or {"redes": []}, ler_jsonl(pasta / "coaf_comunicacoes.jsonl"),
                  fichas)


def comprovante(item: dict) -> dict[str, str]:
    """Os campos do comprovante Pix transcrito, nos três modelos do gerador (`gerador.mundo.comprovante`):
    valor, data, recebedor, cpf, instituicao, chave, conta (montada de banco, agência e conta) e e2e."""
    from rastro.comum.bancos import BANCOS

    for anexo in item.get("anexos", []):
        if anexo.get("tipo") != "comprovante_pix":
            continue
        texto = anexo["texto"]
        campos = {k.strip(): v.strip() for k, v in re.findall(r"^([^:\n]+): (.+)$", texto, re.M)}

        def campo(*nomes: str) -> str | None:
            return next((campos[n] for n in nomes if n in campos), None)

        def linha(padrao: str) -> str | None:
            achou = re.search(padrao, texto, re.M)
            return achou.group(0) if achou else None

        nomes = {b["nome"].lower(): cod for cod, b in BANCOS.items()}
        instituicao = campo("Instituição") or next(
            (l for l in texto.splitlines() if l.strip().lower() in nomes), None)
        saida = {"valor": campo("Valor") or linha(r"^R\$ [\d.,]+$"),
                 "data": campo("Data") or linha(r"^\d{2}/\d{2}/\d{4} \d{2}:\d{2}$"),
                 "recebedor": campo("Recebedor", "Destino", "Para"), "cpf": campo("CPF/CNPJ", "CPF"),
                 "instituicao": instituicao, "chave": campo("Chave", "Chave Pix"),
                 "e2e": campo("E2E", "ID", "ID da transação")}
        conta = re.search(r"Agência: (\d+) Conta: (\d+)-(\d)", texto)
        if conta and instituicao and instituicao.strip().lower() in nomes:
            ag, cc, dv = conta.groups()
            saida["conta"] = f"{nomes[instituicao.strip().lower()]}-{ag.zfill(4)}-{cc.zfill(7)}-{dv}"
        return {k: v for k, v in saida.items() if v}
    return {}


def ids_do_golpista(c: Corpus, item_id: str) -> set[str]:
    """`chave:` e `conta:` do golpista que o item mostra: na contestação, os campos do MED;
    no BO, o comprovante e as formas obrigatórias da ficha (o que o texto traz com certeza)."""
    x = c.por_id[item_id]
    ids = set()
    if item_id.startswith("MED-"):
        ids.add("conta:" + x["conta_recebedora"])
        if x.get("chave_pix"):
            ids.add("chave:" + padronizar_chave(x["chave_pix"]))
        return ids
    comp = comprovante(x)
    if comp.get("chave"):
        ids.add("chave:" + padronizar_chave(comp["chave"]))
    if comp.get("conta"):
        ids.add("conta:" + comp["conta"])
    ficha = c.fichas.get(item_id, {})
    formas = ficha.get("formas_obrigatorias", {})
    if "chave" in formas:
        ids.add("chave:" + padronizar_chave(formas["chave"]))
    if "conta" in formas:
        ids.add("conta:" + ficha["permitidos"]["conta"][0])
    return ids


def chave_de_nome(nome: str) -> str | None:
    """Primeiro e último nome, sem acento: é assim que uma busca por nome confunde duas pessoas."""
    simples = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode().upper()
    partes = [p for p in re.findall(r"[A-Z]+", simples) if len(p) > 1]
    return f"{partes[0]} {partes[-1]}" if len(partes) >= 2 else None


def nomes_do_golpista(c: Corpus, item_id: str) -> set[str]:
    nomes = [comprovante(c.por_id[item_id]).get("recebedor", "")]
    nomes.append(c.fichas.get(item_id, {}).get("formas_obrigatorias", {}).get("nome", ""))
    return {k for k in map(chave_de_nome, nomes) if k}


def colisoes(c: Corpus, valores_por_item: dict[str, set[str]], tipos: set[str] = frozenset()) -> list[str]:
    """Valores que aparecem em grupos diferentes do gabarito sem uma armadilha (dos `tipos`) que junte esses grupos.

    A armadilha declara o par de grupos com um item de cada ("aqui, um por grupo"), e o
    placar só conta como fusão errada o que está declarado.
    """
    itens_de: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for item, valores in valores_por_item.items():
        for v in valores:
            itens_de[v][c.grupo(item)].append(item)
    declarados = [{c.grupo(i) for i in a["itens"] if i in c.por_id}
                  for a in c.gab.get("armadilhas", []) if a["tipo"] in tipos]
    saida = []
    for v, grupos in sorted(itens_de.items()):
        for g1, g2 in combinations(sorted(grupos), 2):
            if not any(g1 in d and g2 in d for d in declarados):
                saida.append(f"{v} ({grupos[g1][0]} em {g1}, {grupos[g2][0]} em {g2})")
    return saida


def chaves_no_texto(texto: str) -> set[str]:
    """Chaves Pix escritas no texto, padronizadas: e-mail, aleatória e telefone (os 0800 ficam de fora)."""
    from gerador.montar import ALEATORIA, EMAIL, SAC, TELEFONE

    chaves = set()
    for regex in (EMAIL, ALEATORIA):
        for m in regex.finditer(texto):
            chaves.add(padronizar_chave(m.group()))
            texto = texto.replace(m.group(), " ")
    texto = SAC.sub(" ", texto)
    return chaves | {padronizar_chave(m.group()) for m in TELEFONE.finditer(texto)}


def a_um_digito(a: str, b: str) -> bool:
    """Uma troca, inclusão, remoção ou inversão de vizinhos: o erro de digitação de uma chave."""
    from rapidfuzz.distance import DamerauLevenshtein

    return a != b and DamerauLevenshtein.distance(a, b) == 1


def ngramas(texto: str, n: int = 4) -> set[tuple[str, ...]]:
    palavras = re.findall(r"\w+", texto.lower())
    return {tuple(palavras[i:i + n]) for i in range(len(palavras) - n + 1)}


def idade_em_dias(conta: dict) -> int:
    return (DATA_REFERENCIA - datetime.fromisoformat(conta["aberta_em"][:10])).days


def auditar_armadilhas(r: Relatorio, c: Corpus) -> None:
    """B. Cada armadilha do gabarito tem que existir de fato no texto ou nos sinais da conta."""
    from gerador.montar import SAC
    from rastro.comum import modelos

    tipos = Counter(a["tipo"] for a in c.gab.get("armadilhas", []))
    faltando = set(modelos.TipoArmadilha.__args__) - set(tipos)
    r.checar(not faltando, "armadilhas: os 8 tipos estão no gabarito", f"armadilhas ausentes: {sorted(faltando)}")
    dono = {padronizar_chave(k): x for x in c.contas for k in x["chaves_pix"]}
    escritas = {i: chaves_no_texto(texto_completo(x)) for i, x in c.por_id.items() if i.startswith("BO-")}
    contas_da_rede = {rd["rede_id"]: set(rd.get("contas", [])) for rd in c.gab["redes"]}

    for arm in c.gab.get("armadilhas", []):
        tipo = arm["tipo"]
        itens = [i for i in arm["itens"] if i in c.por_id]
        textos = [texto_completo(c.por_id[i]) for i in itens]
        if tipo == "homonimo" and itens:
            # A trava separa pelo CPF mascarado ou, sem ele, porque cada item mostra uma chave ou conta diferente.
            ids = [ids_do_golpista(c, i) for i in itens]
            separados = all(ids) and all(not (a & b) for a, b in combinations(ids, 2))
            r.checar(any(CPF_MASCARADO.search(t) for t in textos) or separados,
                     f"homônimo {itens}: o texto traz o CPF mascarado ou chaves e contas diferentes (a trava tem como agir)",
                     f"homônimo {itens}: sem CPF e sem chave ou conta diferente no texto; a trava do homônimo não tem como agir")
            nomes = [nomes_do_golpista(c, i) for i in itens]
            if all(nomes):
                r.checar(bool(set.intersection(*nomes)), f"homônimo: os BOs citam o mesmo nome ({sorted(set.intersection(*nomes))[0]})",
                         f"homônimo: os BOs da armadilha não citam o mesmo nome ({nomes})")
        elif tipo == "texto_escrivao" and len(itens) >= 2:
            frases = Counter(f.strip() for i in itens for f in set(re.split(r"(?<=[.!?])\s+", c.por_id[i]["texto"]))
                             if len(f) > 40)
            r.checar(any(n >= 2 for n in frases.values()), "texto de escrivão: parágrafo repetido entre BOs",
                     "texto de escrivão: não há frase longa repetida entre os BOs da armadilha", grave=False)
        elif tipo == "chave_digitada_errada":
            redes = {c.rede.get(i) for i in itens}
            contas = contas_da_rede.get(next(iter(redes)), set()) if len(redes) == 1 else set()
            achadas = sorted({(i, k, real) for i in itens for k in escritas.get(i, ()) if k not in dono
                              for real, x in dono.items() if x["conta_id"] in contas and a_um_digito(k, real)})
            r.checar(bool(achadas),
                     f"chave digitada errada: {achadas[0][0]} escreve {achadas[0][1]}, a 1 dígito de {achadas[0][2]} "
                     f"da {next(iter(redes))}" if achadas else "",
                     f"chave digitada errada: nenhum BO de {itens} escreve uma chave a 1 dígito de uma chave da "
                     f"mesma rede (redes: {sorted(map(str, redes))})")
        elif tipo == "vizinho_1_digito":
            pares = sorted({(a, ka, b, kb) for a, b in combinations(itens, 2)
                            for ka in escritas.get(a, ()) for kb in escritas.get(b, ())
                            if ka in dono and kb in dono and a_um_digito(ka, kb)
                            and dono[ka]["titular_cpf_mascarado"] != dono[kb]["titular_cpf_mascarado"]
                            and dono[ka]["banco"] != dono[kb]["banco"]})
            r.checar(bool(pares),
                     f"vizinho a 1 dígito: {pares[0][1]} ({pares[0][0]}) e {pares[0][3]} ({pares[0][2]}) "
                     "são de titulares e bancos diferentes" if pares else "",
                     f"vizinho a 1 dígito: os BOs {itens} não trazem chaves a 1 dígito de titulares e bancos diferentes")
        elif tipo == "mesmo_roteiro":
            comuns = set.intersection(*(ngramas(t) for t in textos)) if textos else set()
            redes = [c.rede.get(i) for i in itens]
            contas = [contas_da_rede.get(rd, set()) for rd in set(redes)]
            separadas = (None not in redes and len(set(redes)) == len(itens)
                         and all(not (a & b) for a, b in combinations(contas, 2)))
            r.checar(bool(comuns) and separadas,
                     f"mesmo roteiro: {len(itens)} redes com frases em comum ('{' '.join(sorted(comuns)[0])}') "
                     "e contas diferentes" if comuns else "",
                     f"mesmo roteiro: {itens} sem frase em comum ({len(comuns)} sequências de 4 palavras) "
                     f"ou sem redes e contas separadas (redes: {redes})")
        elif tipo == "dado_da_vitima":
            sem_0800 = [i for i, t in zip(itens, textos) if not SAC.search(t)]
            telefones = {i: {padronizar_chave(t) for t in c.fichas[i]["permitidos"].get("telefone_vitima", [])}
                         for i in itens if i in c.fichas}
            sem_telefone = [i for i, ts in telefones.items() if not ts & escritas.get(i, set())]
            de_golpista = [i for i, ts in telefones.items() if ts & set(dono)]
            r.checar(not (sem_0800 or sem_telefone or de_golpista),
                     f"dado da vítima: os {len(itens)} BOs trazem o 0800 do banco"
                     + (" e o telefone da própria vítima, que não é chave de ninguém" if telefones else ""),
                     f"dado da vítima: sem 0800 {sem_0800}, sem o telefone da vítima {sem_telefone}, "
                     f"telefone que é chave de uma conta {de_golpista}")
        elif tipo == "dado_generico":
            comuns = set.intersection(*(escritas.get(i, set()) for i in itens)) - set(dono) if itens else set()
            grupos = {k: {c.grupo(i) for i, ks in escritas.items() if k in ks} for k in comuns}
            espalhado = {k: g for k, g in grupos.items() if len(g) >= 3}
            k = next(iter(espalhado), None)
            r.checar(bool(espalhado),
                     f"dado genérico: {k} aparece em BOs de {len(espalhado[k])} grupos e não é chave de ninguém" if k else "",
                     f"dado genérico: nenhum telefone comum aos BOs {itens} aparece em 3 ou mais grupos "
                     f"(comuns: {sorted(comuns)})")
        elif tipo == "comerciante_honesto":
            for x in (c.conta[i] for i in arm["itens"] if i in c.conta):
                meds = [i for i in itens if i.startswith("MED-")]
                problemas = [nome for nome, ruim in (
                    ("é de uma rede", x["conta_id"] in c.laranjas),
                    ("tem menos de 1 ano", idade_em_dias(x) < 365),
                    ("tem menos de 10 pagadores em 30 dias", x["pagadores_distintos_30d"] < 10),
                    ("repassa em menos de 1 hora", x["repasse_mediano_min"] < 60),
                    # o gerador dá 1 marcação antiga a um deles, de propósito: a marcação sozinha não separa
                    ("tem mais de 1 marcação de fraude", x.get("marcacoes_fraude", 0) > 1),
                    ("a contestação é de outra conta", any(c.por_id[m]["conta_recebedora"] != x["conta_id"] for m in meds)),
                ) if ruim]
                r.checar(not problemas,
                         f"comerciante honesto: {x['conta_id']} com {idade_em_dias(x) // 365} anos, "
                         f"{x['pagadores_distintos_30d']} pagadores e repasse de {x['repasse_mediano_min']:g} min",
                         f"comerciante honesto: {x['conta_id']} {', '.join(problemas)}")


SINAIS = {
    "dias de aberta": idade_em_dias,
    "pagadores em 30 dias": lambda x: x["pagadores_distintos_30d"],
    "repasse mediano (min)": lambda x: x["repasse_mediano_min"],
    "notificações recebidas": lambda x: x.get("notificacoes_recebidas", 0),
    "marcações de fraude": lambda x: x.get("marcacoes_fraude", 0),
}


def melhor_limiar(contas: list[dict], laranjas: set[str], sinal) -> tuple[float, str, int, int]:
    """O limiar de um sinal sozinho que melhor separa as laranjas: (F1, regra, laranjas achadas, honestas apontadas)."""
    melhor = (0.0, "", 0, 0)
    for limiar in sorted({sinal(x) for x in contas}):
        for lado in ("<=", ">="):
            apontadas = {x["conta_id"] for x in contas if (sinal(x) <= limiar if lado == "<=" else sinal(x) >= limiar)}
            achadas, erradas = len(apontadas & laranjas), len(apontadas - laranjas)
            if achadas:
                precisao, alcance = achadas / len(apontadas), achadas / len(laranjas)
                f1 = 2 * precisao * alcance / (precisao + alcance)
                if f1 > melhor[0]:
                    melhor = (f1, f"{lado} {limiar:g}", achadas, erradas)
    return melhor


def auditar_sinais(r: Relatorio, c: Corpus) -> None:
    """C1. Nenhum sinal da conta, em nenhum limiar, pode entregar as laranjas sozinho; e o banco tem que ter como achar."""
    laranjas = c.laranjas & set(c.conta)
    if not laranjas:
        return
    grave = len(laranjas) >= 5  # o exemplo das 9h35 tem poucas contas: qualquer sinal separa
    melhores = []
    for nome, sinal in SINAIS.items():
        f1, regra, achadas, erradas = melhor_limiar(c.contas, laranjas, sinal)
        melhores.append(f1)
        msg = (f"sinal '{nome} {regra}' sozinho acha {achadas} de {len(laranjas)} laranjas "
               f"e aponta {erradas} honestas (F1 {f1:.2f})")
        if f1 == 1.0:
            r.checar(False, "", msg + ": separa perfeitamente (corpus fácil demais)", grave=grave)
        else:
            r.checar(f1 < 0.9, msg, msg + ": quase entrega as laranjas", grave=False)
    r.checar(max(melhores) >= 0.5, f"sinais: o banco tem como achar (melhor sinal sozinho com F1 {max(melhores):.2f})",
             f"sinais: nenhum sinal passa de F1 0,5; o banco sozinho não tem como achar as laranjas", grave=False)


def auditar_teto(r: Relatorio, c: Corpus) -> None:
    """C3. O teto de cada sistema: um oráculo que lê perfeitamente o que o texto mostra, passado pelo próprio placar.

    Polícia: junta os BOs que mostram uma chave ou conta da mesma conta paga (só redes com 2 ou mais BOs).
    Banco: comunica exatamente as laranjas e agrupa as contestações delas por conta.
    Polícia + RIF: as duas coisas, ligadas pelos RIFs prontos de dados/rifs.jsonl, como no placar.
    """
    from placar.placar import buscar_rifs, montar_cruzado, rifs_do_banco

    if not c.fichas:
        r.ok("teto: sem as fichas do gerador nesta pasta; pulado")
        return
    por_conta: dict[str, list[str]] = defaultdict(list)
    for b in c.bos:
        if b["id"] in c.fichas and ids_do_golpista(c, b["id"]):
            por_conta[c.fichas[b["id"]]["permitidos"]["conta"][0]].append(b["id"])
    policia, policia_ids = [], {}
    for conta, itens in sorted(por_conta.items()):
        if len(itens) >= 2:
            gid = f"T-{len(policia) + 1}"
            policia.append({"grupo_id": gid, "itens": sorted(itens), "contas": [conta]})
            policia_ids[gid] = [f"conta:{conta}"] + [f"chave:{k}" for k in c.conta.get(conta, {}).get("chaves_pix", [])]
    meds_por_conta: dict[str, list[str]] = defaultdict(list)
    for m in c.meds:
        if m["conta_recebedora"] in c.laranjas:
            meds_por_conta[m["conta_recebedora"]].append(m["id"])
    banco = [{"grupo_id": f"B-{n}", "itens": sorted(itens), "contas": [conta]}
             for n, (conta, itens) in enumerate(sorted(meds_por_conta.items()), 1)]
    chaves = {x["conta_id"]: x.get("chaves_pix", []) for x in c.contas}
    prontos = ler_jsonl(c.pasta / "rifs.jsonl") + rifs_do_banco(c.laranjas & set(chaves), chaves)
    cruzado = montar_cruzado(policia, banco, buscar_rifs(policia, prontos, policia_ids))
    tetos = {}
    for nome, grupos in (("polícia", policia), ("banco", banco), ("polícia + RIF", cruzado)):
        a = avaliar(nome, grupos, c.gab)
        tetos[nome] = a
        r.ok(f"teto {nome}: alcance {a['alcance']}, acerto {a['acerto']}, R-1 {a['r1_achadas']} de {a['r1_total']} vítimas")
    pol, cru = tetos["polícia"], tetos["polícia + RIF"]
    r.checar((cru["alcance"] or 0) > (pol["alcance"] or 0) and cru["r1_achadas"] * 2 >= cru["r1_total"],
             "teto: o RIF aumenta o alcance e chega a pelo menos metade das vítimas da R-1",
             "teto: o RIF não aumenta o alcance da polícia ou não chega a metade das vítimas da R-1", grave=False)


def auditar_duplicatas(r: Relatorio, c: Corpus) -> None:
    """C4. Textos quase iguais entre vítimas diferentes (fora o parágrafo de escrivão) ficam fáceis demais de ligar."""
    def corpo(x: dict) -> str:
        escrivao = c.fichas.get(x["id"], {}).get("paragrafo_escrivao")
        return x["texto"].removesuffix(" " + escrivao) if escrivao else x["texto"]

    gramas = {x["id"]: ngramas(corpo(x), 5) for x in c.bos + c.meds}
    iguais = []
    for a, b in combinations(sorted(gramas), 2):
        if gramas[a] and gramas[b] and c.vitima_de.get(a, a) != c.vitima_de.get(b, b):
            j = len(gramas[a] & gramas[b]) / len(gramas[a] | gramas[b])
            if j > 0.5:
                iguais.append(f"{a}/{b} ({j:.2f})")
    r.checar(not iguais, "textos: nenhum par de vítimas diferentes com texto quase igual",
             f"textos: {len(iguais)} pares de vítimas diferentes com texto quase igual: {', '.join(iguais[:5])}",
             grave=False)


DDDS = ({11, 12, 13, 14, 15, 16, 17, 18, 19, 21, 22, 24, 27, 28, 31, 32, 33, 34, 35, 37, 38, 71, 73, 74, 75, 77, 79}
        | set(range(41, 50)) | {51, 53, 54, 55} | set(range(61, 70)) | set(range(81, 90)) | set(range(91, 100)))
CONTA_ID = re.compile(r"(AUR|LIT|SER)-\d{4}-\d{7}-\d")
CPF_PADRAO = re.compile(r"\*{3}\.\d{3}\.\d{3}-\*{2}")


def chave_bem_formada(k: str) -> bool:
    """Celular com DDD real, e-mail no domínio reservado .example ou aleatória no formato do DICT."""
    if "@" in k:
        return re.fullmatch(r"[\w.+-]+@[\w-]+(\.[\w-]+)*\.example", k) is not None
    if re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", k):
        return True
    return re.fullmatch(r"\d{11}", k) is not None and int(k[:2]) in DDDS and k[2] == "9"


def valor_br(s: str) -> float:
    return float(re.sub(r"[^\d,]", "", s).replace(",", "."))


def data_br(s: str) -> str:
    return datetime.strptime(s.strip(), "%d/%m/%Y %H:%M").strftime("%Y-%m-%dT%H:%M")


def auditar_coerencia(r: Relatorio, c: Corpus) -> None:
    """D. Os arquivos contam a mesma história: BO e contestação da mesma vítima, comprovante e extrato, formatos."""
    from rastro.comum.bancos import BANCOS

    def resultado(nome: str, problemas: list[str], msg_ok: str) -> None:
        r.checar(not problemas, f"{nome}: {msg_ok}", f"{nome}: {len(problemas)} problemas: " + "; ".join(problemas[:5]))

    # D1. BO e contestação da mesma vítima
    problemas, pares = [], 0
    for itens in c.gab.get("vitimas", {}).values():
        bo = next((i for i in itens if i.startswith("BO-") and i in c.por_id), None)
        med = next((i for i in itens if i.startswith("MED-") and i in c.por_id), None)
        if not (bo and med):
            continue
        pares += 1
        m, comp, ficha = c.por_id[med], comprovante(c.por_id[bo]), c.fichas.get(bo)
        conferir = []
        if comp:
            conferir += [("E2E do comprovante", comp.get("e2e"), m["e2e"]),
                         ("valor do comprovante", valor_br(comp.get("valor", "0")), m["valor"]),
                         ("hora do comprovante", data_br(comp["data"]) if "data" in comp else None, m["pago_em"])]
        if ficha:
            conferir += [("valor da ficha", ficha["valor"], m["valor"]), ("hora da ficha", ficha["pago_em"], m["pago_em"]),
                         ("conta da ficha", ficha["permitidos"]["conta"][0], m["conta_recebedora"])]
        problemas += [f"{bo}/{med}: {nome} {a!r} ≠ {b!r}" for nome, a, b in conferir if a != b]
        if c.por_id[bo]["registrado_em"] < m["pago_em"][:10]:
            problemas.append(f"{bo}: registrado antes do Pix de {med}")
    resultado("mesma vítima", problemas, f"os {pares} pares de BO e contestação batem (E2E, valor, hora e conta)")

    # D2. Comprovante do BO ↔ entrada no extrato e dono da conta
    entradas = {l["e2e"]: (e["conta_id"], l) for e in c.extratos for l in e["lancamentos"] if l["tipo"] == "entrada"}
    problemas, n = [], 0
    for b in c.bos:
        comp = comprovante(b)
        if not comp:
            continue
        n += 1
        conta_id, lanc = entradas.get(comp.get("e2e"), (None, None))
        conta = c.conta.get(conta_id)
        if not (lanc and conta):
            problemas.append(f"{b['id']}: E2E fora dos extratos")
            continue
        conferir = [("valor", valor_br(comp.get("valor", "0")), lanc["valor"]),
                    ("hora", data_br(comp["data"]) if "data" in comp else None, lanc["em"]),
                    # o comprovante pode abreviar o nome do meio ("JOAO P SOUZA")
                    ("recebedor", chave_de_nome(comp.get("recebedor", "")), chave_de_nome(conta["titular_nome"])),
                    ("instituição", (comp.get("instituicao") or "").lower(), conta["banco"].lower())]
        if "cpf" in comp:
            conferir.append(("CPF", comp["cpf"], conta["titular_cpf_mascarado"]))
        if "conta" in comp:
            conferir.append(("conta", comp["conta"], conta_id))
        problemas += [f"{b['id']}: {nome} {a!r} ≠ {e!r}" for nome, a, e in conferir if a != e]
        if "chave" in comp and padronizar_chave(comp["chave"]) not in {padronizar_chave(k) for k in conta["chaves_pix"]}:
            problemas.append(f"{b['id']}: a chave do comprovante não é de {conta_id}")
    resultado("comprovantes", problemas, f"os {n} comprovantes batem com o extrato e com o dono da conta")

    # D3. Formato dos identificadores
    problemas = []
    for x in c.contas:
        cod = x["conta_id"][:3]
        if not CONTA_ID.fullmatch(x["conta_id"]) or BANCOS.get(cod, {}).get("nome") != x["banco"]:
            problemas.append(f"conta {x['conta_id']} ({x['banco']})")
        if not CPF_PADRAO.fullmatch(x["titular_cpf_mascarado"]):
            problemas.append(f"CPF {x['titular_cpf_mascarado']!r} de {x['conta_id']}")
        problemas += [f"chave {k!r} de {x['conta_id']}" for k in x["chaves_pix"] if not chave_bem_formada(k)]
    problemas += [f"conta {e['conta_id']} do extrato" for e in c.extratos if not CONTA_ID.fullmatch(e["conta_id"])]
    for m in c.meds:
        chaves = {padronizar_chave(k) for k in c.conta.get(m["conta_recebedora"], {}).get("chaves_pix", [])}
        if m.get("chave_pix") and padronizar_chave(m["chave_pix"]) not in chaves:
            problemas.append(f"{m['id']}: a chave {m['chave_pix']!r} não é de {m['conta_recebedora']}")
    resultado("formatos", problemas, "contas, CPFs e chaves Pix bem formados, e a chave de cada contestação é da conta dela")


def auditar_saidas(r: Relatorio, c: Corpus, saidas: Path) -> None:
    """E. O que os outros blocos gravaram em saidas/ fala do mesmo corpus que o placar lê."""
    arquivos = sorted(saidas.glob("grupos_*.json"))
    if not arquivos:
        r.ok(f"saídas: nenhum grupos_*.json em {saidas}")
        return
    contas = set(c.conta) | {e["conta_id"] for e in c.extratos}
    ids_grupos: dict[str, set[str]] = {}
    for arq in arquivos:
        nome = arq.stem.removeprefix("grupos_")
        dados = ler_json(arq) or {}
        grupos = dados.get("grupos", [])
        ids_grupos[nome] = {g.get("grupo_id") for g in grupos}
        itens = [i for g in grupos for i in g.get("itens", [])]
        problemas = []
        if dados.get("sistema") != nome:
            problemas.append(f"o campo sistema diz {dados.get('sistema')!r}")
        fora = sorted({i for i in itens if i not in c.por_id})
        if fora:
            problemas.append(f"{len(fora)} itens fora do corpus ({', '.join(fora[:3])})")
        repetidos = sorted(i for i, n in Counter(itens).items() if n > 1)
        if repetidos:
            problemas.append(f"{len(repetidos)} itens em mais de um grupo ({', '.join(repetidos[:3])})")
        sem_conta = sorted({x for g in grupos for x in g.get("contas", []) if x not in contas})
        if sem_conta:
            problemas.append(f"{len(sem_conta)} contas que não existem ({', '.join(sem_conta[:3])})")
        r.checar(not problemas, f"saídas: {arq.name} com {len(grupos)} grupos, todos do corpus de {c.pasta.name}/",
                 f"saídas: {arq.name}: " + "; ".join(problemas), grave=False)
    ids = ler_json(saidas / "policia_ids.json")
    if ids is not None:
        mal = [v for vs in ids.values() for v in vs if not re.fullmatch(r"(chave|conta):\S.*", str(v))]
        sem_grupo = sorted(set(ids) - ids_grupos.get("policia", set()))
        r.checar(not mal and not sem_grupo, f"saídas: policia_ids.json com {len(ids)} redes no formato chave:/conta:",
                 f"saídas: policia_ids.json com {len(mal)} ids fora do formato chave:/conta: e "
                 f"{len(sem_grupo)} redes que não estão em grupos_policia.json", grave=False)


def auditar_justica(r: Relatorio, c: Corpus) -> None:
    """A. O gabarito não pode punir quem liga certo nem esconder armadilha."""
    # A mesma chave ou conta do golpista em dois grupos nunca é armadilha: a chave a 1 dígito é outra chave.
    ids = colisoes(c, {i: ids_do_golpista(c, i) for i in c.por_id})
    r.checar(not ids, "justiça: nenhuma chave ou conta do golpista em dois grupos",
             f"justiça: {len(ids)} chaves ou contas do golpista em grupos diferentes: " + "; ".join(ids[:5]))
    nomes = colisoes(c, {i: nomes_do_golpista(c, i) for i in c.por_id}, {"homonimo"})
    r.checar(not nomes, "justiça: nenhum nome de recebedor repetido entre grupos sem armadilha de homônimo",
             f"justiça: nome de recebedor (primeiro e último) repetido em grupos diferentes, sem armadilha de "
             f"homônimo ({len(nomes)}): " + "; ".join(nomes[:5]))
    soltas = [itens for itens in c.gab.get("vitimas", {}).values()
              if len(itens) == 2 and not any(i in c.rede for i in itens) and all(i in c.por_id for i in itens)]
    if soltas:
        # Um sistema que só junta o BO e a contestação da mesma pessoa não ligou nada errado.
        res = avaliar("mesma_vitima", [{"itens": itens} for itens in soltas], c.gab)
        r.checar(res["acerto"] in (None, 1.0),
                 f"justiça: juntar o BO e a contestação da mesma vítima solta não conta como erro ({len(soltas)} vítimas)",
                 f"justiça: o placar conta como erro juntar o BO e a contestação da mesma vítima solta "
                 f"({len(soltas)} vítimas; acerto {res['acerto']} num sistema que só faz isso)")


def auditar_rifs(r: Relatorio, pasta: Path, coaf: list[dict], gab: dict, bos: list[dict],
                 laranjas: set[str], centrais: set[str]) -> None:
    from gerador.rifs import montar_rifs, serializar

    caminho = pasta / "rifs.jsonl"
    if not caminho.exists():
        r.falha(f"RIFs prontos: sem {caminho.name} (rode python -m gerador.rifs --dados {pasta})")
        return
    rifs = ler_jsonl(caminho)
    comunicadas = {c["conta_id"] for c in coaf}
    um_por_conta = sorted(x.get("conta_alvo") for x in rifs) == sorted(comunicadas)
    igual = caminho.read_text(encoding="utf-8") == serializar(montar_rifs(coaf))
    r.checar(um_por_conta and igual,
             f"RIFs prontos: {len(rifs)} RIFs, um por conta comunicada, iguais ao gerador (só o histórico do COAF)",
             f"RIFs prontos: {len(rifs)} RIFs para {len(comunicadas)} contas comunicadas; "
             f"{'iguais' if igual else 'diferentes'} do gerador (rode python -m gerador.rifs)")
    ruido = [x for x in rifs if x.get("conta_alvo") not in laranjas | centrais]
    r.checar(bool(ruido), f"RIFs prontos: {len(ruido)} de {len(rifs)} são de contas fora das redes (ruído)",
             "RIFs prontos: todos são de contas de rede (ter RIF vira o gabarito)", grave=False)
    r1 = next((rd for rd in gab["redes"] if rd["rede_id"] == "R-1"), None)
    if not (r1 and r1.get("conta_central")):
        return
    com_rif = {x.get("conta_alvo") for x in rifs} & set(r1["contas"])
    r.checar(len(com_rif) < len(r1["contas"]),
             f"RIFs prontos: {len(com_rif)} das {len(r1['contas'])} laranjas da R-1 têm RIF (não entrega a rede)",
             f"RIFs prontos: todas as {len(r1['contas'])} laranjas da R-1 têm RIF (o RIF entrega a rede)",
             grave=len(r1["contas"]) > 2)  # o exemplo das 9h35 tem só 2 laranjas, ambas comunicadas
    textos_r1 = [texto_completo(b) for b in bos if b["id"] in set(r1["itens"])]
    caminho_ana = [x["id"] for x in rifs if x.get("conta_alvo") in r1["contas"]
                   and any(cp["conta_id"] == r1["conta_central"] for cp in x.get("contrapartes_principais", []))
                   and any(k in t for e in x.get("envolvidos", []) if e.get("papel") == "titular"
                           for k in e.get("chaves_pix", []) for t in textos_r1)]
    r.checar(bool(caminho_ana),
             f"RIFs prontos: {len(caminho_ana)} RIFs de laranja da R-1 trazem a central e têm a chave citada "
             f"num BO da R-1 ({', '.join(caminho_ana)}: o caminho da Ana)",
             "RIFs prontos: nenhum RIF de laranja da R-1 com a central e a chave citada num BO da R-1 "
             "(o caminho da Ana não existe)")


def auditar(pasta: Path) -> Relatorio:
    from rastro.comum import modelos

    r = Relatorio()
    bos = ler_jsonl(pasta / "bos.jsonl")
    meds = ler_jsonl(pasta / "contestacoes.jsonl")
    contas = ler_jsonl(pasta / "contas.jsonl")
    extratos = ler_jsonl(pasta / "extratos.jsonl")
    gab = ler_json(pasta / "gabarito.json")
    if gab is None:
        r.falha(f"sem gabarito em {pasta}")
        return r

    # 1. Formatos
    erros = 0
    for lista, modelo in ((bos, modelos.BO), (meds, modelos.Contestacao),
                          (contas, modelos.Conta), (extratos, modelos.Extrato)):
        for registro in lista:
            try:
                modelo(**registro)
            except Exception:
                erros += 1
    try:
        modelos.Gabarito(**gab)
    except Exception:
        erros += 1
    r.checar(erros == 0, f"formatos: {len(bos)} BOs, {len(meds)} contestações, {len(contas)} contas, "
             f"{len(extratos)} extratos validam nos modelos", f"formatos: {erros} registros não validam")

    # 2. Cobertura do gabarito
    ids = {x["id"] for x in bos + meds}
    no_gab = Counter([i for rd in gab["redes"] for i in rd["itens"]] + gab.get("soltos", []))
    repetidos = [i for i, n in no_gab.items() if n > 1]
    r.checar(set(no_gab) == ids and not repetidos, "gabarito: todo item está em exatamente uma rede ou em soltos",
             f"gabarito: {len(ids - set(no_gab))} itens fora, {len(set(no_gab) - ids)} ids inexistentes, "
             f"{len(repetidos)} repetidos")
    if gab.get("vitimas"):
        r.ok(f"gabarito: mapa de {len(gab['vitimas'])} vítimas presente")
    else:
        r.alerta("gabarito: sem mapa `vitimas`; o alcance da R-1 sai em itens, não em vítimas")

    # 3. Vazamento pelos sinais da conta
    r1 = next((rd for rd in gab["redes"] if rd["rede_id"] == "R-1"), None)
    laranjas = {c for rd in gab["redes"] for c in rd.get("contas", [])}
    if r1 and contas:
        marcadas = {c["conta_id"] for c in contas if c.get("marcacoes_fraude", 0) > 0}
        r.checar(not set(r1["contas"]) <= marcadas,
                 f"marcações: a regra 'marcações > 0' acha {len(set(r1['contas']) & marcadas)} "
                 f"das {len(r1['contas'])} contas da R-1 (não entrega o gabarito)",
                 "marcações: a regra 'marcações > 0' sozinha acha todas as contas da R-1 (vazamento)")
        # os outros sinais, em todos os limiares: ver auditar_sinais

    # 4. Conta central só no extrato
    centrais = {rd["conta_central"] for rd in gab["redes"] if rd.get("conta_central")}
    textos = " ".join(texto_completo(x) for x in bos + meds)
    vazou = [c for c in centrais if c in textos or c in {x["conta_recebedora"] for x in meds}
             or c in {x["conta_id"] for x in contas}]
    r.checar(not vazou, f"conta central: {len(centrais)} contas só aparecem nos extratos",
             f"conta central aparece fora do extrato: {vazou}")
    if r1 and r1.get("conta_central") and extratos:
        por_conta = {e["conta_id"]: e for e in extratos}
        sem_repasse = [c for c in r1["contas"]
                       if not any(l["tipo"] == "saida" and l["contraparte"] == r1["conta_central"]
                                  for l in por_conta.get(c, {}).get("lancamentos", []))]
        r.checar(not sem_repasse, "extratos: as laranjas da R-1 repassam para a central",
                 f"extratos: laranjas da R-1 sem repasse para a central: {sem_repasse}")

    # 4b. Histórico do COAF: o RIF tem que poder levar da laranja à central, e não só isso
    coaf = ler_jsonl(pasta / "coaf_comunicacoes.jsonl")
    if r1 and r1.get("conta_central") and coaf:
        leva = [c["conta_id"] for c in coaf if c["conta_id"] in r1["contas"]
                and any(cp["conta_id"] == r1["conta_central"] for cp in c.get("contrapartes", []))]
        r.checar(bool(leva), f"COAF: {len(leva)} comunicações de laranjas da R-1 apontam a central como contraparte",
                 "COAF: nenhuma comunicação de laranja da R-1 aponta a central (o RIF não chega nela)")
        ruido = [c for c in coaf if c["conta_id"] not in laranjas | centrais]
        r.checar(bool(ruido), f"COAF: {len(ruido)} das {len(coaf)} comunicações são de contas fora das redes (ruído)",
                 "COAF: todas as comunicações são de contas de rede (comunicar vira o gabarito)", grave=False)
        # O pedido sai com as chaves que os BOs citam: a chave comunicada tem que estar escrita em algum BO.
        textos_r1 = [texto_completo(b) for b in bos if b["id"] in set(r1["itens"])]
        todos_bos = [texto_completo(b) for b in bos]
        pela_chave = [c["id"] for c in coaf if c["conta_id"] in r1["contas"]
                      and any(k in t for k in c.get("chaves_pix", []) for t in textos_r1)]
        r.checar(bool(pela_chave),
                 f"COAF: {len(pela_chave)} comunicações de contas da R-1 têm chave Pix citada num BO da R-1",
                 "COAF: nenhuma comunicação da R-1 tem chave Pix citada num BO da R-1 (o RIF da Ana fica sem caminho)")
        ruido_citado = [c["id"] for c in ruido if any(k in t for k in c.get("chaves_pix", []) for t in todos_bos)]
        r.ok(f"COAF: {len(ruido_citado)} das {len(ruido)} comunicações de ruído têm chave Pix citada em algum BO")

    # 4c. RIFs prontos (gerador/rifs.py): só do histórico, sem entregar a rede
    if coaf:
        auditar_rifs(r, pasta, coaf, gab, bos, laranjas, centrais)

    # 5. A busca exata (sem IA) não pode resolver o corpus sozinha
    if bos:
        base = avaliar("busca_exata", busca_exata.agrupar(bos)["grupos"], gab)
        msg = (f"busca exata: acerto {base['acerto']}, alcance {base['alcance']}, "
               f"fusões erradas {base['fusoes_erradas']}")
        r.checar((base["alcance"] or 0) < 0.5, msg + " (há espaço para a IA ganhar)",
                 msg + " (corpus fácil demais para o concorrente sem IA)", grave=False)

    # 6. Armadilhas: ver auditar_armadilhas

    # 7. Prazos e status das contestações
    fora_prazo, status_errado = 0, 0
    for m in meds:
        pago, aberta = datetime.fromisoformat(m["pago_em"]), datetime.fromisoformat(m["aberta_em"])
        fora_prazo += (aberta - pago).days > 80 or aberta < pago
        if m.get("status"):
            recente = (DATA_REFERENCIA - aberta).days < 7
            status_errado += recente != (m["status"] == "em_analise")
    r.checar(fora_prazo == 0, "contestações: todas dentro de 80 dias do Pix",
             f"contestações: {fora_prazo} fora do prazo de 80 dias")
    r.checar(status_errado == 0, "contestações: status coerente com a data de referência",
             f"contestações: {status_errado} com status incoerente com a data", grave=False)

    # 8. Vocabulário e marcas reais
    todo = textos.lower()
    reais = [b for b in BANCOS_REAIS if re.search(rf"\b{re.escape(b)}\b", todo)]
    proibidas = [p for p in PROIBIDAS if p in todo]
    r.checar(not reais, "marcas: nenhum banco ou marketplace real", f"marcas reais no corpus: {reais}")
    r.checar(not proibidas, "vocabulário: nenhuma palavra proibida", f"palavras proibidas: {proibidas}")

    # 9. Tamanho
    if r1:
        n_bos = sum(i.startswith("BO-") for i in r1["itens"])
        n_meds = sum(i.startswith("MED-") for i in r1["itens"])
        r.ok(f"R-1: {n_bos} BOs, {n_meds} contestações, {len(r1.get('contas', []))} contas laranja")
    soltos_bo = sum(i.startswith("BO-") for i in gab.get("soltos", []))
    bos_gab = sum(i.startswith("BO-") for i in no_gab)
    if bos_gab:
        r.ok(f"soltos: {soltos_bo / bos_gab:.0%} dos BOs do gabarito ({soltos_bo} de {bos_gab})")
    if gab.get("vitimas"):
        v = list(gab["vitimas"].values())
        ambos = sum(len(x) == 2 for x in v)
        r.ok(f"sobreposição: {ambos / len(v):.0%} das {len(v)} vítimas têm BO e contestação")

    c = carregar(pasta)
    auditar_justica(r, c)
    auditar_armadilhas(r, c)
    auditar_sinais(r, c)
    auditar_teto(r, c)
    auditar_duplicatas(r, c)
    auditar_coerencia(r, c)
    if pasta.resolve() == pasta_dados().resolve():  # saidas/ é do corpus que o placar lê
        auditar_saidas(r, c, pasta_saidas())
    return r


def main() -> int:
    pasta = Path(sys.argv[1]) if len(sys.argv) > 1 else pasta_dados()
    rel = auditar(pasta)
    print(f"Auditoria de {pasta}\n")
    for nivel, msg in rel.linhas:
        print(f"[{nivel:^6}] {msg}")
    return 1 if rel.falhou else 0


if __name__ == "__main__":
    sys.exit(main())
