"""RIFs prontos (P1): a resposta do COAF simulado calculada antes, só do histórico de comunicações.

Lê **só** `coaf_comunicacoes.jsonl` e grava `rifs.jsonl` na mesma pasta: um RIF por conta
comunicada, com as comunicações dela e as das contrapartes diretas que também foram
comunicadas. Não lê gabarito, contas, extratos, BOs nem o mundo: o RIF só sabe o que os
bancos sabiam, para o cruzamento não ficar circular.

Na demo, o `pedir_rif` (P5) busca neste arquivo os RIFs cuja conta alvo ou chave do
titular bate com os alvos do pedido e preenche `pedido_id` e `destinatario`.

Uso: python -m gerador.rifs [--dados <pasta>]   (padrão: dados/)
"""

import argparse
import json
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
AVISO = ("Relatório de inteligência. Não é prova. Uso restrito ao procedimento informado. "
         "COAF simulado: resposta pré-calculada a partir do histórico de comunicações.")


def _reais(valor: float) -> str:
    return "R$ " + f"{valor:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def _data(iso: str) -> str:
    ano, mes, dia = iso[:10].split("-")
    return f"{dia}/{mes}/{ano}"


def _plural(n: int, um: str, varios: str) -> str:
    return f"{n} {um if n == 1 else varios}"


def _envolvido(conta_id: str, coms: list[dict], papel: str) -> dict:
    chaves = []
    for com in coms:
        chaves += [k for k in com.get("chaves_pix", []) if k not in chaves]
    return {"nome": coms[0].get("titular_nome"), "cpf_mascarado": coms[0].get("titular_cpf_mascarado"),
            "contas": [conta_id], "chaves_pix": chaves, "papel": papel}


def _movimentacao(coms: list[dict]) -> dict:
    movs = [com["movimentacao"] for com in coms]
    return {"periodo": [min(m["periodo"][0] for m in movs), max(m["periodo"][1] for m in movs)],
            "creditos": round(sum(m["creditos"] for m in movs), 2),
            "debitos": round(sum(m["debitos"] for m in movs), 2),
            "pagadores_distintos": sum(m["pagadores_distintos"] for m in movs)}


def _contrapartes(coms: list[dict]) -> list[dict]:
    recebido: dict[str, float] = {}
    de: dict[str, set[str]] = {}
    for com in coms:
        for cp in com.get("contrapartes", []):
            recebido[cp["conta_id"]] = recebido.get(cp["conta_id"], 0.0) + cp.get("enviado", 0.0)
            de.setdefault(cp["conta_id"], set()).add(com["conta_id"])
    return [{"conta_id": c, "recebido": round(v, 2), "de": sorted(de[c])}
            for c, v in sorted(recebido.items(), key=lambda x: (-x[1], x[0]))]


def _narrativa(conta_id: str, coms: list[dict], envolvidos: list[dict], mov: dict, contrapartes: list[dict]) -> str:
    titular = envolvidos[0]
    descricoes = []
    for com in coms:
        if com.get("descricao") and com["descricao"] not in descricoes:
            descricoes.append(com["descricao"])
    periodos = "; ".join(f"{com['id']}, de {_data(com['movimentacao']['periodo'][0])} a "
                         f"{_data(com['movimentacao']['periodo'][1])}" for com in coms)
    partes = [
        f"A base do COAF tem {_plural(len(coms), 'comunicação', 'comunicações')} sobre a conta {conta_id}, "
        f"de {titular['nome'] or 'titular não informado'} (CPF {titular['cpf_mascarado'] or 'não informado'}): {periodos}.",
        "O que os bancos relataram: " + " ".join(descricoes) if descricoes else "",
        f"Entre {_data(mov['periodo'][0])} e {_data(mov['periodo'][1])}, a conta teve {_reais(mov['creditos'])} "
        f"em créditos e {_reais(mov['debitos'])} em débitos, de "
        f"{_plural(mov['pagadores_distintos'], 'pagador', 'pagadores')}.",
    ]
    if contrapartes:
        principal = contrapartes[0]
        partes.append(f"A principal contraparte é a conta {principal['conta_id']}, que recebeu "
                      f"{_reais(principal['recebido'])} no período.")
    else:
        partes.append("As comunicações não apontam contraparte.")
    outras = [e["contas"][0] for e in envolvidos[1:]]
    if outras:
        partes.append(f"Também foi comunicada ao COAF a contraparte {outras[0]}." if len(outras) == 1 else
                      f"Também foram comunicadas ao COAF as contrapartes {', '.join(outras)}.")
    return " ".join(p for p in partes if p)


def montar_rifs(comunicacoes: list[dict]) -> list[dict]:
    """Um RIF por conta comunicada, em ordem de `conta_id`. Função pura: não abre arquivo."""
    por_conta: dict[str, list[dict]] = {}
    for com in sorted(comunicacoes, key=lambda c: (c.get("comunicada_em", ""), c["id"])):
        por_conta.setdefault(com["conta_id"], []).append(com)
    produzido_em = max((c.get("comunicada_em", "") for c in comunicacoes), default="") or None
    rifs = []
    for n, conta_id in enumerate(sorted(por_conta), 1):
        coms = por_conta[conta_id]
        contrapartes = _contrapartes(coms)
        comunicadas = sorted({cp["conta_id"] for cp in contrapartes if cp["conta_id"] in por_conta} - {conta_id})
        envolvidos = [_envolvido(conta_id, coms, "titular")]
        envolvidos += [_envolvido(c, por_conta[c], "contraparte_comunicada") for c in comunicadas]
        mov = _movimentacao(coms)
        rifs.append({
            "id": f"RIF-{n:04d}", "modalidade": "intercambio", "pre_calculado": True,
            "pedido_id": None, "destinatario": None, "produzido_em": produzido_em,
            "conta_alvo": conta_id,
            "envolvidos": envolvidos,
            "comunicacoes": [com["id"] for com in coms] + [com["id"] for c in comunicadas for com in por_conta[c]],
            "movimentacao": mov,
            "contrapartes_principais": contrapartes,
            "narrativa": _narrativa(conta_id, coms, envolvidos, mov, contrapartes),
            "aviso": AVISO,
        })
    return rifs


def serializar(rifs: list[dict]) -> str:
    return "".join(json.dumps(rif, ensure_ascii=False) + "\n" for rif in rifs)


def ler_comunicacoes(pasta: Path) -> list[dict]:
    texto = (pasta / "coaf_comunicacoes.jsonl").read_text(encoding="utf-8")
    return [json.loads(linha) for linha in texto.splitlines() if linha.strip()]


def gerar(pasta: Path) -> list[dict]:
    rifs = montar_rifs(ler_comunicacoes(pasta))
    with open(pasta / "rifs.jsonl", "w", encoding="utf-8", newline="\n") as f:
        f.write(serializar(rifs))
    return rifs


def main(argv: list[str] | None = None) -> None:
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    args.add_argument("--dados", type=Path, default=RAIZ / "dados", help="pasta com coaf_comunicacoes.jsonl")
    pasta = args.parse_args(argv).dados
    rifs = gerar(pasta)
    print(f"{len(rifs)} RIFs prontos em {pasta / 'rifs.jsonl'}")


if __name__ == "__main__":
    main()
