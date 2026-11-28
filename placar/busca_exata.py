"""O concorrente sem IA: regex no texto cru, sem padronizar nada.

Pega chave (telefone, e-mail, chave aleatória) e conta exatamente como
aparecem no BO e junta os BOs que têm o mesmo texto. É o que já dá para
fazer hoje sem IA. Erra de propósito onde o Rastro acerta: grafias
diferentes da mesma chave não batem, e dado genérico junta casos à toa.

Uso: python -m placar.busca_exata
"""

import re

from placar.comum import Uniao, gravar_json, ler_jsonl, pasta_dados, pasta_saidas

UUID = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
CONTA_ID = re.compile(r"\b[A-Z]{3}-\d{4}-\d{7}-\d\b")
CONTA = re.compile(
    r"\b(?:ag[eê]ncia|ag)\.?\s*\d{1,4}\s*(?:c/c|cc|conta)\.?\s*\d[\d.]*-?\d?",
    re.IGNORECASE,
)
TELEFONE = re.compile(r"\(?\b\d{2}\)?[\s.-]?9?[\s.]?\d{4}[\s.-]?\d{4}\b")


def achados(texto: str) -> list[str]:
    """Os identificadores como aparecem no texto, sem padronizar."""
    encontrados = []
    for padrao in (UUID, EMAIL, CONTA_ID, CONTA):
        for m in padrao.finditer(texto):
            encontrados.append(m.group().strip())
        texto = padrao.sub(" ", texto)
    encontrados += [m.group().strip() for m in TELEFONE.finditer(texto)]
    return encontrados


def texto_cru(bo: dict) -> str:
    return "\n".join([bo.get("texto", "")] + [a.get("texto", "") for a in bo.get("anexos", [])])


def agrupar(bos: list[dict]) -> dict:
    uniao = Uniao()
    dono: dict[str, str] = {}  # identificador exato -> primeiro BO que o citou
    ligacoes = []
    for bo in bos:
        for ident in dict.fromkeys(achados(texto_cru(bo))):
            if ident in dono and dono[ident] != bo["id"]:
                if uniao.achar(dono[ident]) != uniao.achar(bo["id"]):
                    ligacoes.append({"a": dono[ident], "b": bo["id"], "tipo": "certa",
                                     "motivo": f"mesmo texto exato: {ident}", "trechos": [ident, ident]})
                uniao.unir(dono[ident], bo["id"])
            dono.setdefault(ident, bo["id"])
    grupos = []
    for itens in sorted(uniao.grupos()):
        if len(itens) < 2:
            continue
        conj = set(itens)
        grupos.append({"grupo_id": f"G-{len(grupos) + 1}", "itens": itens, "contas": [],
                       "ligacoes": [l for l in ligacoes if l["a"] in conj]})
    return {"sistema": "busca_exata", "grupos": grupos}


def main() -> dict:
    bos = ler_jsonl(pasta_dados() / "bos.jsonl")
    saida = agrupar(bos)
    gravar_json(pasta_saidas() / "grupos_busca_exata.json", saida)
    print(f"busca_exata: {len(bos)} BOs, {len(saida['grupos'])} grupos")
    return saida


if __name__ == "__main__":
    main()
