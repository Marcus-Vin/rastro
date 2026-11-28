"""O que a plataforma chama nos blocos de P2 e P3.

Cada função tenta primeiro o código do dono (rastro.policia, rastro.hub...).
Enquanto ele não existe, usa uma versão de exemplo, que a tela marca como tal.
"""

import hashlib
import importlib
import json
import os
import secrets
from datetime import datetime

import networkx as nx
import streamlit as st
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey

from tela import dados


class Indisponivel(Exception):
    """A peça de outro bloco ainda não existe ou não tem o que precisa."""


class CofreRecusado(Exception):
    pass


def _funcao(modulo: str, nome: str):
    try:
        return getattr(importlib.import_module(modulo), nome)
    except (ImportError, AttributeError):
        return None


def origem(modulo: str, nome: str) -> str:
    return "bloco do time" if _funcao(modulo, nome) else "exemplo da tela"


def tem_chave() -> bool:
    try:
        from dotenv import load_dotenv
        load_dotenv(dados.RAIZ / ".env")
    except ImportError:
        pass
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


# ---------------- Polícia (P2) ----------------

def _sem_espaco(t: str) -> str:
    return " ".join(t.split())


def ler_bo(bo: dict, ao_vivo: bool = False) -> dict:
    f = _funcao("rastro.policia", "ler_bo")
    if f:
        return f(bo, forcar_ao_vivo=ao_vivo)
    gravado = dados.extracao_policia().get(bo["id"])
    if gravado:
        return gravado
    ex = dados.ao_vivo_exemplo()
    if ex and _sem_espaco(bo["texto"]) == _sem_espaco(ex["texto"]):
        return {"id": bo["id"], "dados": ex["resultado"]["dados"]}
    raise Indisponivel("a leitura de um BO novo precisa do leitor do P2 (rastro.policia.ler_bo) e da chave da API")


def identificadores(item: dict) -> set[str]:
    ids = set()
    for d in item.get("dados", []):
        if d.get("aceito") and d["papel"] == "golpista" and d["campo"] in ("chave_pix", "conta"):
            prefixo = "chave" if d["campo"] == "chave_pix" else "conta"
            ids.add(f"{prefixo}:{d['padronizado']}")
    return ids


def montar_redes(itens: dict[str, dict]) -> tuple[list[dict], list[dict]]:
    """Devolve (grupos, travas) para os itens já lidos."""
    f = _funcao("rastro.policia", "montar_redes")
    if f:
        r = f(list(itens.values()))
        grupos = r["grupos"]["grupos"] if isinstance(r["grupos"], dict) else r["grupos"]
        return grupos, r["travas"]

    # Exemplo: as ligações gravadas entre itens presentes + "mesmo identificador" para itens novos.
    grafo = nx.Graph()
    grafo.add_nodes_from(itens)
    ligacoes = []
    for g in dados.grupos_policia():
        for lig in g["ligacoes"]:
            if lig["a"] in itens and lig["b"] in itens:
                ligacoes.append(lig)
    ja = {frozenset((l["a"], l["b"])) for l in ligacoes}
    por_id: dict[str, list[str]] = {}
    for iid, item in itens.items():
        for x in identificadores(item):
            por_id.setdefault(x, []).append(iid)
    for x, quem in por_id.items():
        for outro in quem[1:]:
            par = frozenset((quem[0], outro))
            if par not in ja:
                ja.add(par)
                ligacoes.append({"a": quem[0], "b": outro, "tipo": "certa", "motivo": f"mesmo identificador {x}",
                                 "trechos": [_trecho_de(itens[quem[0]], x), _trecho_de(itens[outro], x)]})
    for lig in ligacoes:
        grafo.add_edge(lig["a"], lig["b"])

    nomes_antigos = {frozenset(g["itens"]): g["grupo_id"] for g in dados.grupos_policia()}
    grupos, novos = [], 0
    for comp in sorted(nx.connected_components(grafo), key=len, reverse=True):
        if len(comp) < 2:
            continue
        melhor = max(nomes_antigos.items(), key=lambda kv: len(kv[0] & comp), default=(frozenset(), None))
        if melhor[1] and melhor[0] & comp:
            gid = melhor[1]
        else:
            novos += 1
            gid = f"G-N{novos}"
        contas = sorted({x.split(":", 1)[1] for i in comp for x in identificadores(itens[i]) if x.startswith("conta:")})
        grupos.append({"grupo_id": gid, "itens": sorted(comp), "contas": contas,
                       "ligacoes": [l for l in ligacoes if l["a"] in comp]})
    travas = [t for t in dados.travas_policia() if t["a"] in itens and t["b"] in itens]
    return grupos, travas


def _trecho_de(item: dict, ident: str) -> str:
    valor = ident.split(":", 1)[1]
    for d in item["dados"]:
        if d.get("padronizado") == valor:
            return d["trecho"]
    return ""


# ---------------- Hub cego (P3) ----------------

def _mul(k: bytes, u: bytes) -> bytes:
    return X25519PrivateKey.from_private_bytes(k).exchange(X25519PublicKey.from_public_bytes(u))


def _h(x: str) -> bytes:
    return hashlib.sha256(b"rastro-psi|" + x.encode()).digest()


def cruzar(ids_policia: list[str], ids_banco: dict[str, int]) -> dict:
    f = _funcao("rastro.hub.psi", "cruzar")
    if f:
        return f(ids_policia, ids_banco)
    a, b = secrets.token_bytes(32), secrets.token_bytes(32)
    pol = [(x, _mul(b, _mul(a, _h(x))).hex()) for x in ids_policia]
    ban = [(y, _mul(a, _mul(b, _h(y))).hex()) for y in ids_banco]
    conjunto = {c for _, c in ban}
    batidas = [c for _, c in pol if c in conjunto]
    return {
        "policia": [c for _, c in pol], "banco": [c for _, c in ban], "batidas": batidas,
        "policia_ve": [{"cifrado": c, "identificador": x, "contestacoes": ids_banco[x]} for x, c in pol if c in conjunto],
        "banco_ve": {"quantos_bateram": len(batidas)},
    }


# ---------------- Cofre (P3) ----------------

def _bytes_pedido(pedido: dict) -> bytes:
    limpo = {k: v for k, v in pedido.items() if k not in ("assinatura", "chave_publica")}
    return json.dumps(limpo, sort_keys=True, ensure_ascii=False).encode()


def _chave_juiz() -> Ed25519PrivateKey:
    if "_juiz" not in st.session_state:
        st.session_state["_juiz"] = Ed25519PrivateKey.generate()
    return st.session_state["_juiz"]


def criar_pedido(inquerito: str, contas: list[str], motivo: str) -> dict:
    f = _funcao("rastro.hub.cofre", "criar_pedido")
    if f:
        return f(inquerito, contas, motivo)
    return {"inquerito": inquerito, "contas": contas, "motivo": motivo, "criado_em": agora()}


def assinar(pedido: dict) -> dict:
    f = _funcao("rastro.hub.cofre", "assinar")
    if f:
        return f(pedido)
    chave = _chave_juiz()
    assinado = dict(pedido)
    assinado["assinatura"] = chave.sign(_bytes_pedido(pedido)).hex()
    return assinado


def abrir(pedido_assinado: dict, contas_que_bateram: list[str]) -> list[dict]:
    f = _funcao("rastro.hub.cofre", "abrir")
    if f:
        try:
            return f(pedido_assinado, contas_que_bateram)
        except Exception as e:  # o CofreRecusado do P3
            if type(e).__name__ == "CofreRecusado":
                raise CofreRecusado(str(e)) from e
            raise
    if dados.modo() == "real":
        raise Indisponivel("no modo real, o extrato só sai do cofre do P3 (rastro.hub.cofre.abrir)")
    fora = [c for c in pedido_assinado["contas"] if c not in contas_que_bateram]
    if fora:
        raise CofreRecusado(f"conta fora do cruzamento: {', '.join(fora)}. Quebra genérica é anulada.")
    try:
        _chave_juiz().public_key().verify(bytes.fromhex(pedido_assinado.get("assinatura", "")),
                                          _bytes_pedido(pedido_assinado))
    except (InvalidSignature, ValueError) as e:
        raise CofreRecusado("assinatura do juiz inválida ou pedido alterado depois de assinado") from e
    pedidas = set(pedido_assinado["contas"])
    todos = dados.extratos_exemplo()
    destinos = {l["contraparte"] for e in todos if e["conta_id"] in pedidas for l in e["lancamentos"] if l["tipo"] == "saida"}
    return [e for e in todos if e["conta_id"] in pedidas or e["conta_id"] in destinos]


# ---------------- Log (P3) ----------------

def agora() -> str:
    return datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def hash_evento(ev: dict) -> str:
    sem = {k: v for k, v in ev.items() if k != "hash"}
    return hashlib.sha256(json.dumps(sem, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def verificar_cadeia(eventos: list[dict]) -> dict:
    anterior = None
    for ev in eventos:
        if anterior is not None and ev["hash_anterior"] != anterior:
            return {"ok": False, "primeiro_adulterado": ev["seq"]}
        if hash_evento(ev) != ev["hash"]:
            return {"ok": False, "primeiro_adulterado": ev["seq"]}
        anterior = ev["hash"]
    return {"ok": True, "primeiro_adulterado": None}


def _log_local() -> list[dict]:
    if "_log" not in st.session_state:
        st.session_state["_log"] = list(dados.log_arquivo())
    return st.session_state["_log"]


def registrar(ator: str, acao: str, detalhe: str) -> dict:
    f = _funcao("rastro.hub.log", "registrar")
    if f:
        return f(ator, acao, detalhe)
    eventos = _log_local()
    ev = {"seq": len(eventos) + 1, "em": agora(), "ator": ator, "acao": acao, "detalhe": detalhe,
          "hash_anterior": eventos[-1]["hash"] if eventos else "0" * 64}
    ev["hash"] = hash_evento(ev)
    eventos.append(ev)
    return ev


def ler_log() -> list[dict]:
    f = _funcao("rastro.hub.log", "ler")
    return f() if f else _log_local()
