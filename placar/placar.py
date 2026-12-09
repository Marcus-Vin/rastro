"""Placar: mede cada sistema contra o gabarito. É o número que prova a tese.

Lê `saidas/grupos_<sistema>.json` (o que houver) e `dados/gabarito.json`,
monta o sistema `cruzado` e grava `saidas/placar.json`. Com `NEO4J_URI`, as
redes da polícia e os identificadores de cada uma vêm do grafo, não de
`grupos_policia.json` e `policia_ids.json`.

Métricas, por sistema:
- acerto: dos pares que o sistema juntou, quantos estão na mesma rede no gabarito. O BO e a
  contestação da mesma vítima solta não contam nem a favor nem contra: é a mesma pessoa, não uma rede;
- alcance: dos pares que existem no gabarito (BOs + contestações), quantos o sistema juntou;
- fusoes_erradas: pares de armadilha "não pode juntar" que o sistema juntou, mais
  contas honestas de armadilha que ele apontou como suspeitas. Tem que ser zero;
- precisao_contas: das contas apontadas, quantas são de uma rede (só banco e cruzado);
- r1_achadas: vítimas da R-1 que o sistema pôs num grupo com outro item da R-1
  (sem o mapa `vitimas` no gabarito, conta itens).

A projeção usa o melhor sistema disponível e conta só os BOs de grupos limpos: um BO
num grupo misturado (com item de outra rede, item solto ou par de armadilha) não está
numa rede investigável.

O `cruzado` é "polícia + RIF": une os grupos da polícia e do banco que o mesmo RIF
liga. Lê `saidas/rifs.json` se o consumidor do RIF já gravou (e casa cada RIF com a
rede pelo pedido em `saidas/coaf_pedidos.json`, se houver); senão, busca nos RIFs
prontos de `dados/rifs.jsonl` (gerador/rifs.py) os que batem com os identificadores
de `saidas/policia_ids.json` (chave Pix incluída), como o `pedir_rif` faz na demo.
Sem `dados/rifs.jsonl`, simula o COAF com `dados/coaf_comunicacoes.jsonl`. Nos dois
casos, as contas que o banco comunicou entram na base.
Só o placar enxerga os dois lados, e só para medir. No produto, ninguém enxerga.

Uso: python -m placar.placar
"""

import os
import re
from itertools import combinations
from pathlib import Path

from placar.comum import RAIZ, Uniao, gravar_json, ler_json, ler_jsonl, pasta_dados, pasta_saidas

try:
    from rastro.comum.normalizar import chave_pix as _chave_pix_comum
except ImportError:
    _chave_pix_comum = None

BOS_ANO = 2_260_000  # BOs de estelionato em 2025 (ESCOPO, "Números permitidos")
SISTEMAS = ["busca_exata", "prompt_unico", "policia", "banco", "cruzado"]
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


def pares_da_mesma_vitima_solta(gabarito: dict) -> set[frozenset]:
    """BO + contestação de uma vítima sem rede: juntar é certo, mas não é rede. Fica de fora do acerto."""
    rede = rede_de(gabarito)
    return {frozenset(itens) for itens in gabarito.get("vitimas", {}).values()
            if len(itens) == 2 and not any(i in rede for i in itens)}


def avaliar(sistema: str, grupos: list[dict], gabarito: dict,
            contas_apontadas: set[str] | None = None) -> dict:
    itens_grupos = [g["itens"] for g in grupos]
    juntos = pares(itens_grupos) - pares_da_mesma_vitima_solta(gabarito)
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


def grupo_limpo(itens: list[str], gabarito: dict) -> bool:
    """Grupo sem item de outra rede, sem item solto e sem par de armadilha "não pode juntar"."""
    rede = rede_de(gabarito)
    casos = {i for i in itens if i.startswith(EH_ITEM)}
    if len({rede.get(i) for i in casos}) > 1 or any(i not in rede for i in casos):
        return False
    for arm in gabarito.get("armadilhas", []):
        if not arm.get("nao_pode_juntar"):
            continue
        dentro = [i for i in arm["itens"] if i.startswith(EH_ITEM) and i in casos]
        if any(rede.get(a) != rede.get(b) for a, b in combinations(dentro, 2)):
            return False
    return True


def contar_bos_em_rede_certa(grupos: list[dict], gabarito: dict) -> dict:
    """BOs numa rede certa: num grupo limpo, junto de outro item da mesma rede do gabarito.

    `descontados` são os BOs que a regra antiga contava (vizinho da mesma rede, mas
    em grupo misturado) e que agora ficam de fora.
    """
    rede = rede_de(gabarito)
    todos_bos = {i for i in list(rede) + gabarito.get("soltos", []) if i.startswith("BO-")}
    certos, com_vizinho = set(), set()
    for g in grupos:
        limpo = grupo_limpo(g["itens"], gabarito)
        for item in g["itens"]:
            if item.startswith("BO-") and item in rede and any(
                    outro != item and rede.get(outro) == rede[item] for outro in g["itens"]):
                com_vizinho.add(item)
                if limpo:
                    certos.add(item)
    return {"certos": len(certos), "descontados": len(com_vizinho - certos), "todos": len(todos_bos)}


def fracao_bos_em_rede_certa(grupos: list[dict], gabarito: dict) -> float:
    """Fração dos BOs do gabarito que o sistema pôs numa rede certa, só em grupos limpos."""
    n = contar_bos_em_rede_certa(grupos, gabarito)
    return round(n["certos"] / n["todos"], 2) if n["todos"] else 0.0


def contas_do_rif(rif: dict) -> set[str]:
    """Contas que o RIF traz: as dos envolvidos e as contrapartes principais."""
    contas = {c for e in rif.get("envolvidos", []) for c in e.get("contas", [])}
    contas |= {c["conta_id"] for c in rif.get("contrapartes_principais", []) if c.get("conta_id")}
    return contas


def _chave_minima(valor: str) -> str:
    # PROVISÓRIO: trocar por rastro.comum.normalizar
    limpo = re.sub(r"\s+", "", valor).lower()
    hexa = limpo.replace("-", "")
    if re.fullmatch(r"[0-9a-f]{32}", hexa):  # chave aleatória: minúsculas, sempre com os hifens
        return f"{hexa[:8]}-{hexa[8:12]}-{hexa[12:16]}-{hexa[16:20]}-{hexa[20:]}"
    if "@" in limpo or re.search(r"[a-z]", limpo):
        return limpo  # e-mail: só minúsculas
    digitos = re.sub(r"\D", "", limpo)  # telefone e CPF: só dígitos, telefone sem +55
    if (limpo.startswith("+55") or len(digitos) in (12, 13)) and digitos.startswith("55"):
        digitos = digitos[2:]
    return digitos


def padronizar_chave(valor: str) -> str:
    """A chave como o COAF compara: igual, sem busca aproximada."""
    if _chave_pix_comum is not None:
        padrao = _chave_pix_comum(valor)
        if padrao:
            return padrao
    return _chave_minima(valor)


def separar_alvos(alvos) -> tuple[set[str], set[str]]:
    """`conta:...` e `chave:...` de um pedido viram (contas, chaves padronizadas)."""
    contas, chaves = set(), set()
    for alvo in alvos:
        tipo, _, valor = str(alvo).partition(":")
        if tipo == "conta" and valor.strip():
            contas.add(valor.strip().upper())
        elif tipo == "chave" and valor.strip():
            chaves.add(padronizar_chave(valor))
    return contas, chaves


def alvos_da_rede(grupo: dict, policia_ids: dict | None) -> list[str]:
    """Os identificadores da rede (`saidas/policia_ids.json`) mais as contas do grupo."""
    alvos = list((policia_ids or {}).get(grupo["grupo_id"], []))
    return alvos + [f"conta:{c}" for c in grupo.get("contas", [])]


def bate(com: dict, contas: set[str], chaves: set[str]) -> bool:
    """A comunicação bate com o pedido pela conta ou por uma das chaves Pix da conta."""
    return com["conta_id"] in contas or any(padronizar_chave(k) in chaves for k in com.get("chaves_pix", []))


def ler_policia_ids(saidas: Path) -> dict | None:
    """`saidas/policia_ids.json` do P2: `{"G-1": ["chave:...", "conta:..."]}`."""
    lido = ler_json(saidas / "policia_ids.json")
    return lido if isinstance(lido, dict) else None


def ler_pedidos(saidas: Path) -> list[dict] | None:
    """`saidas/coaf_pedidos.json`, se o consumidor do RIF já gravou (lista ou {"pedidos": [...]})."""
    lido = ler_json(saidas / "coaf_pedidos.json")
    if lido is None:
        return None
    return lido.get("pedidos", []) if isinstance(lido, dict) else lido


def ligar_rifs_aos_pedidos(rifs: list[dict], pedidos: list[dict], policia: list[dict],
                           policia_ids: dict | None) -> list[dict]:
    """Marca em cada RIF lido a rede da polícia que o pediu (`pedido_por`), pelos alvos do pedido.

    O pedido aponta a rede pelo `grupo_id` (ou `rede_id`), se trouxer; senão, é a rede
    cujos identificadores mais coincidem com os alvos dele.
    """
    ids = {g["grupo_id"] for g in policia}
    rede_do_pedido = {}
    for pedido in pedidos:
        rede = pedido.get("grupo_id") or pedido.get("rede_id") or pedido.get("pedido_por")
        if rede not in ids:
            contas, chaves = separar_alvos(pedido.get("alvos", []))
            melhor, maior = None, 0
            for g in policia:
                c_rede, k_rede = separar_alvos(alvos_da_rede(g, policia_ids))
                comuns = len(contas & c_rede) + len(chaves & k_rede)
                if comuns > maior:
                    melhor, maior = g["grupo_id"], comuns
            rede = melhor
        if rede and pedido.get("id"):
            rede_do_pedido[pedido["id"]] = rede
    return [dict(rif, pedido_por=rede_do_pedido[rif["pedido_id"]])
            if not rif.get("pedido_por") and rif.get("pedido_id") in rede_do_pedido else rif
            for rif in rifs]


def ler_rifs(saidas: Path) -> list[dict] | None:
    """`saidas/rifs.json`, se o consumidor do RIF já gravou (lista ou {"rifs": [...]})."""
    lido = ler_json(saidas / "rifs.json")
    if lido is None:
        return None
    return lido.get("rifs", []) if isinstance(lido, dict) else lido


def rifs_simulados(policia: list[dict], comunicacoes: list[dict],
                   policia_ids: dict | None = None) -> list[dict]:
    """Sem `saidas/rifs.json` nem `dados/rifs.jsonl`, faz o que o COAF simulado faria (ESCOPO, Bloco 5).

    Cada rede da polícia vira um pedido com os identificadores dela como alvos
    (`saidas/policia_ids.json`, chave incluída, mais as contas do grupo). Uma
    comunicação bate pela conta ou por uma das chaves Pix da conta, sempre por
    igualdade. Se nenhuma bate, é "nada encontrado". Se bate, o RIF traz as contas
    comunicadas e as contrapartes delas, e as comunicações dessas contrapartes.
    """
    por_conta: dict[str, list[dict]] = {}
    for com in comunicacoes:
        por_conta.setdefault(com["conta_id"], []).append(com)
    rifs = []
    for g in policia:
        contas, chaves = separar_alvos(alvos_da_rede(g, policia_ids))
        achadas = [com for com in comunicacoes if bate(com, contas, chaves)]
        if not achadas:
            continue
        ligadas = {cp["conta_id"] for com in achadas for cp in com.get("contrapartes", [])}
        envolvidas = {com["conta_id"] for com in achadas}
        envolvidas |= {c for c in ligadas if c in por_conta}
        rifs.append({"id": f"RIF-SIM-{len(rifs) + 1:04d}", "pedido_por": g["grupo_id"],
                     "envolvidos": [{"contas": sorted(envolvidas)}],
                     "contrapartes_principais": [{"conta_id": c} for c in sorted(ligadas)]})
    return rifs


def bate_rif(rif: dict, contas: set[str], chaves: set[str]) -> bool:
    """O RIF pronto volta para o pedido pela conta alvo ou por uma chave Pix do titular."""
    if rif.get("conta_alvo") in contas:
        return True
    titular = [e for e in rif.get("envolvidos", []) if e.get("papel") == "titular"]
    return any(padronizar_chave(k) in chaves for e in titular for k in e.get("chaves_pix", []))


def buscar_rifs(policia: list[dict], prontos: list[dict], policia_ids: dict | None = None) -> list[dict]:
    """A busca do `pedir_rif` na demo: cada rede da polícia pede com os identificadores dela.

    Volta todo RIF pronto cuja `conta_alvo` está nos alvos `conta:` ou cuja chave do
    titular está nos alvos `chave:` (igualdade depois de padronizar). Cada RIF que volta
    é uma cópia marcada com a rede que pediu (`pedido_por`).
    """
    rifs = []
    for g in policia:
        contas, chaves = separar_alvos(alvos_da_rede(g, policia_ids))
        rifs += [dict(rif, pedido_por=g["grupo_id"]) for rif in prontos if bate_rif(rif, contas, chaves)]
    return rifs


def rifs_do_banco(contas_banco: set[str], chaves: dict[str, list[str]]) -> list[dict]:
    """As contas que o Rastro Banco comunicou: RIF mínimo, só com a conta e as chaves dela."""
    return [{"id": f"RIF-BANCO-{n:04d}", "conta_alvo": c,
             "envolvidos": [{"contas": [c], "chaves_pix": list(chaves.get(c, [])), "papel": "titular"}],
             "contrapartes_principais": []}
            for n, c in enumerate(sorted(contas_banco), 1)]


def montar_cruzado(policia: list[dict], banco: list[dict], rifs: list[dict]) -> list[dict]:
    """Polícia + RIF: une os grupos que os RIFs ligam.

    Um RIF liga as redes da polícia que têm conta nele e a rede que o pediu
    (`pedido_por`), mesmo que ela não tenha conta própria (chegou pela chave Pix).
    As contas do RIF passam a valer como contas da rede, e RIFs que trazem a mesma
    conta (ex.: a conta central que recebe de duas laranjas) ligam as redes que
    os pediram. Também traz os grupos do banco cujas contas ele mostra, porque foi
    pela comunicação do banco que o dado chegou ao COAF. RIF que não toca nenhuma
    rede da polícia é ignorado: só existe RIF pedido.
    """
    uniao = Uniao()
    contas_do_grupo: dict[str, set[str]] = {}
    for g in policia + banco:
        for item in g["itens"]:
            uniao.unir(item, g["itens"][0])
        contas_do_grupo.setdefault(g["itens"][0], set()).update(g.get("contas", []))
    for rif in rifs:
        contas_rif = contas_do_rif(rif)
        da_policia = [g for g in policia
                      if set(g.get("contas", [])) & contas_rif or g["grupo_id"] == rif.get("pedido_por")]
        if not da_policia:
            continue
        ancora = da_policia[0]["itens"][0]
        for c in contas_rif:
            uniao.unir("#" + c, ancora)  # nó da conta: liga RIFs que trazem a mesma conta
        for g in da_policia + [g for g in banco if set(g.get("contas", [])) & contas_rif]:
            uniao.unir(g["itens"][0], ancora)
    grupos = []
    for nos in sorted(uniao.grupos()):
        itens = [n for n in nos if not n.startswith("#")]
        if len(itens) < 2:
            continue
        contas = {n[1:] for n in nos if n.startswith("#")}
        for primeiro, cs in contas_do_grupo.items():
            if primeiro in itens:
                contas |= cs
        grupos.append({"grupo_id": f"G-{len(grupos) + 1}", "itens": sorted(itens),
                       "contas": sorted(contas), "ligacoes": []})
    return grupos


def policia_do_grafo() -> dict | None:
    """As redes da polícia gravadas no Neo4j pela esteira (`ler_montagem`), ou None sem `NEO4J_URI`."""
    from dotenv import load_dotenv

    load_dotenv(RAIZ / ".env")
    if not os.environ.get("NEO4J_URI", "").strip():
        return None
    from rastro.policia import grafo

    with grafo.conectar() as driver:
        return grafo.ler_montagem(driver)


def calcular(gabarito: dict, saidas: Path, dados: Path, policia: dict | None = None) -> dict:
    """`policia` é a montagem lida do grafo; sem ela, a polícia vem de `grupos_policia.json`."""
    grupos = {}
    for nome in SISTEMAS:
        if nome == "cruzado":
            continue
        lido = ler_json(saidas / f"grupos_{nome}.json")
        if lido is not None:
            grupos[nome] = lido["grupos"]
    if policia is not None:
        grupos["policia"] = policia["grupos"]["grupos"]

    suspeitas = ler_json(saidas / "banco_suspeitas.json")
    contas_banco = ({c["conta_id"] for c in suspeitas["contas"] if c.get("suspeita")} if suspeitas
                    else {c for g in grupos.get("banco", []) for c in g.get("contas", [])})

    apontadas: dict[str, set[str] | None] = {}
    if "banco" in grupos:
        apontadas["banco"] = contas_banco
    rif = None
    if "policia" in grupos:
        policia_ids = policia["ids"] if policia is not None else ler_policia_ids(saidas)
        rifs = ler_rifs(saidas)
        fonte = "rifs.json"
        if rifs is None:
            # A base do COAF: o histórico (P1) mais o que o Rastro Banco comunicou,
            # com as chaves Pix que o banco sabe de cada conta.
            chaves = {c["conta_id"]: c.get("chaves_pix", []) for c in ler_jsonl(dados / "contas.jsonl")}
            if (dados / "rifs.jsonl").exists():
                prontos = ler_jsonl(dados / "rifs.jsonl") + rifs_do_banco(contas_banco, chaves)
                rifs, fonte = buscar_rifs(grupos["policia"], prontos, policia_ids), "dados/rifs.jsonl"
            else:
                base = ler_jsonl(dados / "coaf_comunicacoes.jsonl")
                base += [{"conta_id": c, "chaves_pix": list(chaves.get(c, [])), "contrapartes": []}
                         for c in sorted(contas_banco)]
                rifs, fonte = rifs_simulados(grupos["policia"], base, policia_ids), "simulado"
        else:
            pedidos = ler_pedidos(saidas)
            if pedidos:
                rifs = ligar_rifs_aos_pedidos(rifs, pedidos, grupos["policia"], policia_ids)
        grupos["cruzado"] = montar_cruzado(grupos["policia"], grupos.get("banco", []), rifs)
        apontadas["cruzado"] = contas_banco | {c for g in grupos["cruzado"] for c in g["contas"]}
        rif = {"fonte": fonte, "rifs": len(rifs)}

    sistemas = [avaliar(n, grupos[n], gabarito, apontadas.get(n)) for n in SISTEMAS if n in grupos]
    melhor = next((n for n in ["cruzado", "policia", "banco", "prompt_unico", "busca_exata"] if n in grupos), None)
    fracao = fracao_bos_em_rede_certa(grupos[melhor], gabarito) if melhor else 0.0
    contagem = (contar_bos_em_rede_certa(grupos[melhor], gabarito) if melhor
                else {"certos": 0, "descontados": 0})
    fusoes_base = next((s["fusoes_erradas"] for s in sistemas if s["sistema"] == melhor), 0)
    aviso = (f"o sistema-base tem {fusoes_base} fusões erradas; os BOs dos grupos misturados "
             "não entram na projeção") if fusoes_base else None
    placar = {
        "sistemas": sistemas,
        "projecao": {"bos_ano": BOS_ANO, "fracao_em_redes": fracao,
                     "bos_em_redes": round(BOS_ANO * fracao), "sistema_base": melhor,
                     "bos_certos": contagem["certos"], "bos_descontados": contagem["descontados"],
                     "fusoes_erradas_base": fusoes_base, "aviso": aviso},
    }
    if rif:
        placar["rif"] = rif
    return placar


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
                  f"= {p['bos_em_redes']:,} BOs/ano viram redes investigáveis".replace(",", ".")
                  + f" ({p['sistema_base']}; {p.get('bos_descontados', 0)} BOs descontados "
                    "por estarem em grupos misturados)")
    return "\n".join(linhas)


def main() -> dict:
    dados, saidas = pasta_dados(), pasta_saidas()
    gabarito = ler_json(dados / "gabarito.json")
    if gabarito is None:
        raise SystemExit(f"Sem gabarito em {dados / 'gabarito.json'}: o placar não tem com o que comparar.")
    placar = calcular(gabarito, saidas, dados, policia_do_grafo())
    gravar_json(saidas / "placar.json", placar)
    print(tabela(placar))
    return placar


if __name__ == "__main__":
    main()
