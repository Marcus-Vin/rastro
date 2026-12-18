"""COAF / SEI-C simulado como serviço externo à plataforma da polícia."""

import json
import re
from datetime import date
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, HTTPException, status

from rastro.comum import normalizar
from rastro.hub.log import registrar


RAIZ = Path(__file__).resolve().parents[1]
HISTORICO = RAIZ / "dados" / "coaf_comunicacoes.jsonl"
RIFS_PRONTOS = RAIZ / "dados" / "rifs.jsonl"
RECEBIDAS = RAIZ / "segredos" / "coaf_comunicacoes_recebidas.jsonl"
LIMITE_ALVOS = 20
AVISO = "Relatório de inteligência. Não é prova. Uso restrito ao procedimento informado."


def _ler_jsonl(caminho: Path) -> list[dict]:
    if not caminho.exists():
        return []
    with caminho.open(encoding="utf-8") as arquivo:
        return [json.loads(linha) for linha in arquivo if linha.strip()]


def _sem_comunicacoes_repetidas(comunicacoes: list[dict], ids_existentes: set[str] | None = None) -> list[dict]:
    vistos = set(ids_existentes or ())
    unicas = []
    for com in comunicacoes:
        if com["id"] not in vistos:
            vistos.add(com["id"])
            unicas.append(com)
    return unicas


def receber_comunicacao(com: dict) -> dict:
    """Guarda uma comunicação do banco e devolve seu recibo, sem conteúdo."""
    protocolo = com.get("id")
    if not _texto_preenchido(protocolo):
        return {"status": "recusado", "motivo": "Informe o id da comunicação."}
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
    alvos = pedido.get("alvos", [])
    if not isinstance(alvos, list) or any(not isinstance(alvo, str) for alvo in alvos):
        return "Informe os alvos como uma lista de identificadores de texto."
    if len(set(alvos)) > LIMITE_ALVOS:
        return f"O pedido deve ter no máximo {LIMITE_ALVOS} alvos."
    return None


def _chave(valor: str) -> str | None:
    padronizada = normalizar.chave_pix(valor)
    if padronizada:
        return padronizada
    valor = valor.strip()
    return valor if re.fullmatch(r"\d{11}", valor) else None


def _separar_alvos(alvos: list[str]) -> tuple[set[str], set[str]]:
    contas, chaves = set(), set()
    for alvo in alvos:
        tipo, _, valor = alvo.partition(":")
        if tipo == "conta" and (conta := normalizar.conta(valor)):
            contas.add(conta)
        elif tipo == "chave" and (chave := _chave(valor)):
            chaves.add(chave)
    return contas, chaves


def _selecionar(alvos: list[str], base: list[dict]) -> tuple[list[dict], set[str]]:
    contas, chaves = _separar_alvos(alvos)
    contas.update(
        com["conta_id"] for com in base
        if chaves.intersection(map(_chave, com.get("chaves_pix", [])))
    )
    diretas = {
        cp["conta_id"] for com in base
        if com["conta_id"] in contas
        for cp in com.get("contrapartes", [])
    }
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


def _movimentacao(registros: list[dict]) -> dict:
    resumos = [registro.get("movimentacao", {}) for registro in registros]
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


def _cabecalho(pedido: dict) -> dict:
    return {
        "id": f"RIF-{uuid4().hex}",
        "modalidade": "intercambio",
        "pedido_id": pedido.get("id"),
        "produzido_em": date.today().isoformat(),
        "destinatario": pedido.get("delegacia"),
    }


def _montar_rif(pedido: dict, comunicacoes: list[dict], diretas: set[str]) -> dict:
    return {
        **_cabecalho(pedido),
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


def _selecionar_prontos(alvos: list[str], rifs: list[dict]) -> list[dict]:
    contas, chaves = _separar_alvos(alvos)
    return [
        rif for rif in rifs
        if rif["conta_alvo"] in contas or any(
            e["papel"] == "titular" and chaves.intersection(map(_chave, e.get("chaves_pix", [])))
            for e in rif["envolvidos"]
        )
    ]


def _unir_envolvidos(rifs: list[dict]) -> list[dict]:
    envolvidos = {}
    for rif in rifs:
        for pessoa in rif["envolvidos"]:
            contas = tuple(sorted(set(pessoa["contas"])))
            identidade = (pessoa.get("nome"), pessoa.get("cpf_mascarado"), contas)
            envolvido = envolvidos.setdefault(identidade, dict(pessoa, contas=list(contas), chaves_pix=set()))
            envolvido["chaves_pix"].update(chave for k in pessoa.get("chaves_pix", []) if (chave := _chave(k)))
            if pessoa["papel"] == "titular":
                envolvido["papel"] = "titular"
    return [dict(e, chaves_pix=sorted(e["chaves_pix"])) for e in envolvidos.values()]


def _unir_contrapartes(rifs: list[dict]) -> list[dict]:
    contrapartes = {}
    for rif in rifs:
        for cp in rif["contrapartes_principais"]:
            conta = cp["conta_id"]
            resumo = contrapartes.setdefault(conta, {"conta_id": conta, "recebido": 0.0})
            resumo["recebido"] += cp["recebido"]
            if "de" in cp:
                resumo.setdefault("de", set()).update(cp["de"])
    for resumo in contrapartes.values():
        resumo["recebido"] = round(resumo["recebido"], 2)
        if "de" in resumo:
            resumo["de"] = sorted(resumo["de"])
    return sorted(contrapartes.values(), key=lambda cp: (-cp["recebido"], cp["conta_id"]))


def _juntar_rifs(pedido: dict, prontos: list[dict], recebido: dict | None) -> dict:
    rifs = [*prontos, recebido] if recebido is not None else prontos
    comunicacoes = list(dict.fromkeys(com for rif in rifs for com in rif["comunicacoes"]))
    fontes = f"{len(prontos)} RIFs pré-calculados"
    if recebido is not None:
        fontes += " e comunicações recebidas"
    return {
        **_cabecalho(pedido),
        "pre_calculado": True,
        "rifs_prontos": [rif["id"] for rif in prontos],
        "envolvidos": _unir_envolvidos(rifs),
        "comunicacoes": comunicacoes,
        "movimentacao": _movimentacao(rifs),
        "contrapartes_principais": _unir_contrapartes(rifs),
        "narrativa": f"Foram consolidados {fontes}, com {len(comunicacoes)} comunicações.",
        "aviso": prontos[0]["aviso"],
    }


def pedir_rif(pedido: dict) -> dict:
    """Processa um pedido pelo SEI-C simulado, sem devolver a base de comunicações."""
    registrar("Polícia", "pedido_rif", "")
    if motivo := _validar(pedido):
        registrar("COAF simulado", "rif_recusado", "")
        return {"status": "recusado", "rif": None, "motivo": motivo}
    alvos = pedido.get("alvos") or []
    recebidas = _ler_jsonl(RECEBIDAS)
    if RIFS_PRONTOS.exists():
        base_pronta = _ler_jsonl(RIFS_PRONTOS)
        prontos = _selecionar_prontos(alvos, base_pronta)
        ids_prontos = {id_com for rif in base_pronta for id_com in rif["comunicacoes"]}
        comunicacoes, diretas = _selecionar(alvos, _sem_comunicacoes_repetidas(recebidas, ids_prontos))
        recebido = _montar_rif(pedido, comunicacoes, diretas) if comunicacoes else None
        rif = _juntar_rifs(pedido, prontos, recebido) if prontos else recebido
    else:
        base = _sem_comunicacoes_repetidas(_ler_jsonl(HISTORICO) + recebidas)
        comunicacoes, diretas = _selecionar(alvos, base)
        rif = _montar_rif(pedido, comunicacoes, diretas) if comunicacoes else None
    if rif is None:
        registrar("COAF simulado", "rif_nada_encontrado", "")
        return {"status": "nada_encontrado", "rif": None, "motivo": "Nenhuma comunicação encontrada para os alvos."}
    registrar("COAF simulado", "rif_entregue", "")
    return {"status": "rif", "rif": rif, "motivo": ""}


app = FastAPI(title="COAF / SEI-C Simulado")


@app.post("/seic/pedidos")
def api_pedir_rif(pedido: dict) -> dict:
    return pedir_rif(pedido)


@app.post("/seic/comunicacoes")
def api_receber_comunicacao(comunicacao: dict) -> dict:
    retorno = receber_comunicacao(comunicacao)
    if retorno["status"] == "recusado":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, retorno["motivo"])
    return retorno
