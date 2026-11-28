import json
import re
from datetime import date
from pathlib import Path
from uuid import uuid4

try:
    from rastro.comum import normalizar
except ImportError:
    from . import normalizacao as normalizar

try:
    from rastro.hub.log import registrar
except ModuleNotFoundError as erro:
    if erro.name != "rastro.hub.log":
        raise
    from .log import registrar


RAIZ = Path(__file__).resolve().parents[2]
HISTORICO = RAIZ / "dados" / "coaf_comunicacoes.jsonl"
RECEBIDAS = RAIZ / "segredos" / "coaf_comunicacoes_recebidas.jsonl"
LIMITE_ALVOS = 20
AVISO = "Relatório de inteligência. Não é prova. Uso restrito ao procedimento informado."


def ler_comunicacoes(caminho: Path) -> list[dict]:
    if not caminho.exists():
        return []
    with caminho.open(encoding="utf-8") as arquivo:
        return [json.loads(linha) for linha in arquivo if linha.strip()]


def receber_comunicacao(com: dict) -> dict:
    """Guarda uma comunicação do banco e devolve seu recibo, sem conteúdo."""
    protocolo = com["id"]
    linha = json.dumps(com, ensure_ascii=False)
    RECEBIDAS.parent.mkdir(parents=True, exist_ok=True)
    with RECEBIDAS.open("a", encoding="utf-8") as arquivo:
        arquivo.write(linha + "\n")
    return {"status": "recebida", "id": protocolo}


def _texto_preenchido(valor) -> bool:
    return isinstance(valor, str) and bool(valor.strip())


def _validar(pedido: dict) -> str | None:
    procedimento = pedido.get("procedimento")
    if (not isinstance(procedimento, dict)
            or not all(_texto_preenchido(procedimento.get(campo)) for campo in ("tipo", "numero"))
            or not _texto_preenchido(pedido.get("motivo"))):
        return "Informe o tipo e número do procedimento e o motivo do pedido."
    if not pedido.get("medidas_anteriores"):
        return "Informe as medidas anteriores: o RIF não pode ser a primeira medida."
    if len(pedido.get("alvos") or []) > LIMITE_ALVOS:
        return f"O pedido deve ter no máximo {LIMITE_ALVOS} alvos."
    return None


def _chave(valor: str) -> str | None:
    padronizada = normalizar.chave_pix(valor)
    if padronizada:
        return padronizada
    # Um CPF armazenado pelo banco pode ter só os dígitos, sem a marca de CPF.
    valor = valor.strip()
    return valor if re.fullmatch(r"\d{11}", valor) else None


def _selecionar(alvos: list[str], base: list[dict]) -> tuple[list[dict], set[str]]:
    contas, chaves = set(), set()
    for alvo in alvos:
        tipo, _, valor = alvo.partition(":")
        if tipo == "conta" and (conta := normalizar.conta(valor)):
            contas.add(conta)
        elif tipo == "chave" and (chave := _chave(valor)):
            chaves.add(chave)
    achadas = [
        com for com in base
        if com["conta_id"] in contas or chaves.intersection(map(_chave, com.get("chaves_pix", [])))
    ]
    diretas = {cp["conta_id"] for com in achadas for cp in com.get("contrapartes", [])}
    contas.update(com["conta_id"] for com in achadas)
    permitidas = contas | diretas
    return [com for com in base if com["conta_id"] in permitidas], diretas


def _envolvidos(comunicacoes: list[dict]) -> list[dict]:
    pessoas = {}
    for com in comunicacoes:
        conta = com["conta_id"]
        nome = normalizar.nome(com.get("titular_nome") or "")
        cpf = com.get("titular_cpf_mascarado") or ""
        pessoa = (nome, cpf) if nome and cpf else (nome, cpf, conta)
        envolvido = pessoas.setdefault(pessoa, {
            "nome": nome, "cpf_mascarado": cpf or None, "contas": set(), "papel": "titular", "chaves_pix": set(),
        })
        envolvido["contas"].add(conta)
        envolvido["chaves_pix"].update(chave for k in com.get("chaves_pix", []) if (chave := _chave(k)))
    return [dict(e, contas=sorted(e["contas"]), chaves_pix=sorted(e["chaves_pix"])) for e in pessoas.values()]


def _movimentacao(comunicacoes: list[dict]) -> dict:
    resumos = [com.get("movimentacao", {}) for com in comunicacoes]
    periodos = [r["periodo"] for r in resumos if r.get("periodo")]
    return {
        "periodo": [min(p[0] for p in periodos), max(p[1] for p in periodos)] if periodos else [],
        "creditos": round(sum(r.get("creditos", 0) for r in resumos), 2),
        "debitos": round(sum(r.get("debitos", 0) for r in resumos), 2),
        "pagadores_distintos": sum(r.get("pagadores_distintos", 0) for r in resumos),
    }


def _contrapartes(comunicacoes: list[dict], diretas: set[str]) -> list[dict]:
    destinos = {}
    for com in comunicacoes:
        for cp in com.get("contrapartes", []):
            if cp["conta_id"] in diretas:
                recebido, origens = destinos.setdefault(cp["conta_id"], ([], set()))
                recebido.append(cp["enviado"])
                origens.add(com["conta_id"])
    return sorted(
        ({"conta_id": conta, "recebido": round(sum(valores), 2), "de": sorted(origens)}
         for conta, (valores, origens) in destinos.items()),
        key=lambda cp: (-cp["recebido"], cp["conta_id"]),
    )


def _montar_rif(pedido: dict, comunicacoes: list[dict], diretas: set[str]) -> dict:
    return {
        "id": f"RIF-{uuid4().hex}",
        "modalidade": "intercambio",
        "pedido_id": pedido.get("id"),
        "produzido_em": date.today().isoformat(),
        "destinatario": pedido.get("delegacia"),
        "envolvidos": _envolvidos(comunicacoes),
        "comunicacoes": [com["id"] for com in comunicacoes],
        "movimentacao": _movimentacao(comunicacoes),
        "contrapartes_principais": _contrapartes(comunicacoes, diretas),
        "narrativa": (
            f"Foram consolidadas {len(comunicacoes)} comunicações dos alvos e das contrapartes diretas. "
            "Os valores agregam o que foi informado em cada comunicação."
        ),
        "aviso": AVISO,
    }


def pedir_rif(pedido: dict) -> dict:
    """Processa um pedido pelo SEI-C simulado, sem devolver a base de comunicações."""
    registrar("Polícia", "pedido_rif", "")
    if motivo := _validar(pedido):
        registrar("COAF simulado", "rif_recusado", "")
        return {"status": "recusado", "rif": None, "motivo": motivo}
    base = ler_comunicacoes(HISTORICO) + ler_comunicacoes(RECEBIDAS)
    comunicacoes, diretas = _selecionar(pedido.get("alvos") or [], base)
    if not comunicacoes:
        registrar("COAF simulado", "rif_nada_encontrado", "")
        return {"status": "nada_encontrado", "rif": None, "motivo": "Nenhuma comunicação encontrada para os alvos."}
    rif = _montar_rif(pedido, comunicacoes, diretas)
    registrar("COAF simulado", "rif_entregue", "")
    return {"status": "rif", "rif": rif, "motivo": ""}
