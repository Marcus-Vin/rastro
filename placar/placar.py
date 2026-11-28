"""Placar: mede cada sistema contra o gabarito. É o número que prova a tese.

Lê `saidas/grupos_<sistema>.json` (o que houver) e `dados/gabarito.json`,
monta o sistema `cruzado` e grava `saidas/placar.json`.

Métricas, por sistema:
- acerto: dos pares que o sistema juntou, quantos estão na mesma rede no gabarito;
- alcance: dos pares que existem no gabarito (BOs + contestações), quantos o sistema juntou;
- fusoes_erradas: pares de armadilha "não pode juntar" que o sistema juntou, mais
  contas honestas de armadilha que ele apontou como suspeitas. Tem que ser zero;
- precisao_contas: das contas apontadas, quantas são de uma rede (só banco e cruzado);
- r1_achadas: vítimas da R-1 que o sistema pôs num grupo com outro item da R-1
  (sem o mapa `vitimas` no gabarito, conta itens).

O `cruzado` une os grupos da polícia e do banco pelas contas que bateram no hub.
Só o placar enxerga os dois lados, e só para medir. No produto, ninguém enxerga.

Uso: python -m placar.placar
"""

from itertools import combinations
from pathlib import Path

from placar.comum import Uniao, gravar_json, ler_json, ler_jsonl, pasta_dados, pasta_saidas

BOS_ANO = 2_260_000  # BOs de estelionato em 2025 (ESCOPO, "Números permitidos")
SISTEMAS = ["busca_exata", "policia", "banco", "cruzado"]
EH_ITEM = ("BO-", "MED-")


def pares(grupos: list[list[str]]) -> set[frozenset]:
    return {frozenset(p) for itens in grupos for p in combinations(sorted(set(itens)), 2)}


def rede_de(gabarito: dict) -> dict[str, str]:
    return {item: r["rede_id"] for r in gabarito["redes"] for item in r["itens"]}


def contas_de_rede(gabarito: dict) -> set[str]:
    contas = set()
    for r in gabarito["redes"]:
        contas.update(r.get("contas", []))
        if r.get("conta_central"):
            contas.add(r["conta_central"])
    return contas


def avaliar(sistema: str, grupos: list[dict], gabarito: dict,
            contas_apontadas: set[str] | None = None) -> dict:
    itens_grupos = [g["itens"] for g in grupos]
    juntos = pares(itens_grupos)
    verdade = pares([r["itens"] for r in gabarito["redes"]])
    certos = juntos & verdade
    rede = rede_de(gabarito)

    fusoes = 0
    for arm in gabarito.get("armadilhas", []):
        if not arm.get("nao_pode_juntar"):
            continue
        itens = [i for i in arm["itens"] if i.startswith(EH_ITEM)]
        contas = [i for i in arm["itens"] if not i.startswith(EH_ITEM)]
        for a, b in combinations(itens, 2):
            mesma_rede = rede.get(a) is not None and rede.get(a) == rede.get(b)
            if frozenset((a, b)) in juntos and not mesma_rede:
                fusoes += 1
        fusoes += sum(1 for c in contas if contas_apontadas and c in contas_apontadas)

    precisao = None
    if contas_apontadas is not None:
        precisao = (round(len(contas_apontadas & contas_de_rede(gabarito)) / len(contas_apontadas), 2)
                    if contas_apontadas else None)

    r1 = next((set(r["itens"]) for r in gabarito["redes"] if r["rede_id"] == "R-1"), set())
    r1_achadas = set()
    for itens in itens_grupos:
        da_r1 = r1 & set(itens)
        if len(da_r1) >= 2:
            r1_achadas |= da_r1
    # Com o mapa de vítimas no gabarito, conta pessoas: BO + contestação da mesma vítima valem 1.
    vitima_de = {item: v for v, itens in gabarito.get("vitimas", {}).items() for item in itens}
    if vitima_de:
        r1_achadas = {vitima_de.get(i, i) for i in r1_achadas}
        r1 = {vitima_de.get(i, i) for i in r1}

    return {
        "sistema": sistema,
        "acerto": round(len(certos) / len(juntos), 2) if juntos else None,
        "alcance": round(len(certos) / len(verdade), 2) if verdade else None,
        "fusoes_erradas": fusoes,
        "precisao_contas": precisao,
        "r1_achadas": len(r1_achadas),
        "r1_total": len(r1),
    }


def fracao_bos_em_rede_certa(grupos: list[dict], gabarito: dict) -> float:
    """BOs que o sistema pôs num grupo com outro item da mesma rede do gabarito."""
    rede = rede_de(gabarito)
    todos_bos = {i for i in list(rede) + gabarito.get("soltos", []) if i.startswith("BO-")}
    certos = set()
    for g in grupos:
        for item in g["itens"]:
            if item.startswith("BO-") and item in rede and any(
                    outro != item and rede.get(outro) == rede[item] for outro in g["itens"]):
                certos.add(item)
    return round(len(certos) / len(todos_bos), 2) if todos_bos else 0.0


def contas_que_bateram(hub: dict | None, contas: list[dict], candidatas: set[str]) -> set[str]:
    """Contas cujo identificador (conta:... ou chave:...) bateu no hub.

    Sem `hub_resultado.json`, usa todas as contas que os dois lados apontaram
    (só para o placar rodar antes do hub existir).
    """
    if not hub:
        return candidatas
    chave_para_conta = {}
    for c in contas:
        for chave in c.get("chaves_pix", []):
            chave_para_conta[chave.lower()] = c["conta_id"]
            chave_para_conta["".join(ch for ch in chave if ch.isdigit())] = c["conta_id"]
    bateram = set()
    for visto in hub.get("policia_ve", []):
        tipo, _, valor = visto["identificador"].partition(":")
        if tipo == "conta":
            bateram.add(valor)
        elif tipo == "chave" and valor.lower() in chave_para_conta:
            bateram.add(chave_para_conta[valor.lower()])
    return bateram


def montar_cruzado(policia: list[dict], banco: list[dict], bateram: set[str]) -> list[dict]:
    uniao = Uniao()
    contas_do_grupo: dict[str, set[str]] = {}
    for g in policia + banco:
        primeiro = g["itens"][0]
        for item in g["itens"]:
            uniao.unir(item, primeiro)
        contas_do_grupo.setdefault(primeiro, set()).update(g.get("contas", []))
    for p in policia:
        for b in banco:
            if set(p.get("contas", [])) & set(b.get("contas", [])) & bateram:
                uniao.unir(p["itens"][0], b["itens"][0])
    grupos = []
    for itens in sorted(uniao.grupos()):
        if len(itens) < 2:
            continue
        contas = set()
        for primeiro, cs in contas_do_grupo.items():
            if primeiro in itens:
                contas |= cs
        grupos.append({"grupo_id": f"G-{len(grupos) + 1}", "itens": itens,
                       "contas": sorted(contas), "ligacoes": []})
    return grupos


def calcular(gabarito: dict, saidas: Path, dados: Path) -> dict:
    grupos = {}
    for nome in SISTEMAS[:3]:
        lido = ler_json(saidas / f"grupos_{nome}.json")
        if lido is not None:
            grupos[nome] = lido["grupos"]

    suspeitas = ler_json(saidas / "banco_suspeitas.json")
    contas_banco = ({c["conta_id"] for c in suspeitas["contas"] if c.get("suspeita")} if suspeitas
                    else {c for g in grupos.get("banco", []) for c in g.get("contas", [])})

    apontadas: dict[str, set[str] | None] = {"busca_exata": None, "policia": None}
    if "banco" in grupos:
        apontadas["banco"] = contas_banco
    if "policia" in grupos and "banco" in grupos:
        candidatas = ({c for g in grupos["policia"] for c in g.get("contas", [])} & contas_banco)
        bateram = contas_que_bateram(ler_json(saidas / "hub_resultado.json"),
                                     ler_jsonl(dados / "contas.jsonl"), candidatas)
        grupos["cruzado"] = montar_cruzado(grupos["policia"], grupos["banco"], bateram)
        apontadas["cruzado"] = contas_banco | bateram

    sistemas = [avaliar(n, grupos[n], gabarito, apontadas.get(n)) for n in SISTEMAS if n in grupos]
    melhor = next((n for n in ["cruzado", "policia", "banco", "busca_exata"] if n in grupos), None)
    fracao = fracao_bos_em_rede_certa(grupos[melhor], gabarito) if melhor else 0.0
    return {
        "sistemas": sistemas,
        "projecao": {"bos_ano": BOS_ANO, "fracao_em_redes": fracao,
                     "bos_em_redes": round(BOS_ANO * fracao), "sistema_base": melhor},
    }


def tabela(placar: dict) -> str:
    def fmt(v, pct=True):
        if v is None:
            return "—"
        return f"{v:.0%}" if pct else str(v)

    linhas = [f"{'sistema':<12} {'acerto':>7} {'alcance':>8} {'fusões':>7} {'contas':>7} {'R-1':>8}"]
    for s in placar["sistemas"]:
        linhas.append(f"{s['sistema']:<12} {fmt(s['acerto']):>7} {fmt(s['alcance']):>8} "
                      f"{s['fusoes_erradas']:>7} {fmt(s['precisao_contas']):>7} "
                      f"{s['r1_achadas']:>4}/{s['r1_total']:<3}")
    p = placar["projecao"]
    linhas.append(f"\nProjeção: {p['bos_ano']:,} BOs/ano × {p['fracao_em_redes']:.0%} "
                  f"= {p['bos_em_redes']:,} BOs/ano viram redes investigáveis".replace(",", "."))
    return "\n".join(linhas)


def main() -> dict:
    dados, saidas = pasta_dados(), pasta_saidas()
    gabarito = ler_json(dados / "gabarito.json")
    if gabarito is None:
        raise SystemExit(f"Sem gabarito em {dados / 'gabarito.json'}: o placar não tem com o que comparar.")
    placar = calcular(gabarito, saidas, dados)
    gravar_json(saidas / "placar.json", placar)
    print(tabela(placar))
    return placar


if __name__ == "__main__":
    main()
