"""Auditoria independente do corpus: confere o que deixaria o placar falso.

Não substitui os testes do gerador: é uma segunda opinião, escrita por quem
não gerou os dados. Use para aprovar cada entrega do corpus.

Uso: python -m placar.auditoria            (lê RASTRO_DADOS, dados/ ou dados/exemplo/)
     python -m placar.auditoria <pasta>
Sai com código 1 se houver FALHA.
"""

import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

from placar import busca_exata
from placar.comum import ler_json, ler_jsonl, pasta_dados
from placar.placar import avaliar, rede_de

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
        for nome, regra in (
            ("conta nova (<30 dias)",
             lambda c: (DATA_REFERENCIA - datetime.fromisoformat(c["aberta_em"][:10])).days < 30),
            ("repasse < 10 min", lambda c: c["repasse_mediano_min"] < 10),
        ):
            apontadas = {c["conta_id"] for c in contas if regra(c)}
            perfeito = apontadas == laranjas
            r.checar(not perfeito, f"sinal '{nome}' sozinho não separa laranjas de honestas",
                     f"sinal '{nome}' sozinho separa perfeitamente laranjas de honestas (corpus fácil demais)",
                     grave=False)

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

    # 6. Armadilhas visíveis no texto
    por_id = {x["id"]: x for x in bos + meds}
    tipos = Counter(a["tipo"] for a in gab.get("armadilhas", []))
    faltando = set(modelos.TipoArmadilha.__args__) - set(tipos)
    r.checar(not faltando, "armadilhas: os 8 tipos estão no gabarito", f"armadilhas ausentes: {sorted(faltando)}")
    for arm in gab.get("armadilhas", []):
        itens = [por_id[i] for i in arm["itens"] if i in por_id]
        if arm["tipo"] == "homonimo" and itens:
            r.checar(any(CPF_MASCARADO.search(texto_completo(x)) for x in itens),
                     "homônimo: o BO traz o CPF mascarado (a trava tem como agir)",
                     "homônimo: nenhum BO da armadilha cita CPF; a trava do homônimo não tem como agir")
        if arm["tipo"] == "texto_escrivao" and len(itens) >= 2:
            frases = Counter(f.strip() for x in itens for f in set(re.split(r"(?<=[.!?])\s+", x["texto"]))
                             if len(f) > 40)
            r.checar(any(n >= 2 for n in frases.values()), "texto de escrivão: parágrafo repetido entre BOs",
                     "texto de escrivão: não há frase longa repetida entre os BOs da armadilha", grave=False)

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
