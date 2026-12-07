"""O que a plataforma chama nos blocos de P2 e P3.

Cada função tenta primeiro o código do dono (rastro.policia, rastro.coaf, rastro.hub...).
Enquanto ele não existe, usa uma versão de exemplo, que a tela marca como tal.
"""

import hashlib
import importlib
import json
import os
import threading
from datetime import datetime

import networkx as nx
import streamlit as st
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from tela import dados


class Indisponivel(Exception):
    """A peça de outro bloco ainda não existe ou não tem o que precisa."""


class CofreRecusado(Exception):
    pass


def _funcao(modulo: str, nome: str):
    # No modo exemplo, a demonstração usa só os dados de exemplo: nunca chama o motor real,
    # que leria BOs fora do cache (e falharia sem chave) ou procuraria contas que o exemplo não tem.
    if dados.modo() == "exemplo":
        return None
    return _importar(modulo, nome)


def _importar(modulo: str, nome: str):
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
    # BO escrito na hora: não tem leitura gravada, então quem lê é a IA de verdade, mesmo no modo exemplo.
    leitor = _importar("rastro.policia", "ler_bo")
    if not tem_chave():
        raise Indisponivel("para ler um BO escrito na hora, coloque a ANTHROPIC_API_KEY no .env")
    if not leitor:
        raise Indisponivel("o leitor de BOs (rastro.policia.ler_bo) não está instalado")
    return leitor(bo, forcar_ao_vivo=True)


def identificadores(item: dict) -> set[str]:
    ids = set()
    for d in item.get("dados", []):
        if d.get("aceito") and d["papel"] == "golpista" and d["campo"] in ("chave_pix", "conta"):
            prefixo = "chave" if d["campo"] == "chave_pix" else "conta"
            ids.add(f"{prefixo}:{d['padronizado']}")
    return ids


def montar_redes(itens: dict[str, dict]) -> tuple[list[dict], list[dict]]:
    """Devolve (grupos, travas) para os itens já lidos."""
    # As redes saem sempre do motor do P2 quando ele está instalado, também no modo exemplo:
    # o grafo da tela tem de mostrar o que o motor liga, inclusive para um BO escrito na hora.
    f = _importar("rastro.policia", "montar_redes")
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


# ---------------- Agente do grafo (P2) ----------------

_SO_GRAVACAO = threading.Lock()


class SemGravacao(Exception):
    """Replay: esta consulta ainda não foi gravada para o grafo que está na tela."""


def tem_agente() -> bool:
    return _importar("rastro.policia.agente", "analisar") is not None


def analisar_no_grafo(entrada: dict, itens: dict[str, dict], redes: list[dict], travas: list[dict],
                      textos: dict[str, str], ao_vivo: bool = False) -> dict:
    """O que o grafo da tela já sabe sobre uma chave, conta, CPF ou BO, com cada achado conferido.

    O agente consulta o mesmo grafo que a tela desenha (as redes e travas da sessão), e não
    `saidas/`: os ids de rede que ele cita são os que estão na tela. Ele só lê: não liga BO.
    """
    analisar = _importar("rastro.policia.agente", "analisar")
    memoria = _importar("rastro.policia.agente", "GrafoMemoria")
    if not analisar or not memoria:
        raise Indisponivel("o agente do grafo (rastro.policia.agente) não está instalado")
    from rastro.comum import ia

    grafo = memoria(list(itens.values()), {g["grupo_id"]: g["itens"] for g in redes},
                    [lig for g in redes for lig in g.get("ligacoes", [])], travas)
    try:
        if ao_vivo:
            return analisar(entrada, forcar_ao_vivo=True, memoria=grafo, textos=textos)
        # Com a chave "IA ao vivo" desligada a tela só lê gravação, mesmo com RASTRO_MODO=ao_vivo
        # no ambiente: nesse modo a conversa do agente chamaria a API a cada turno.
        with _SO_GRAVACAO:
            antes = os.environ.get("RASTRO_MODO")
            os.environ["RASTRO_MODO"] = "replay"
            try:
                return analisar(entrada, memoria=grafo, textos=textos)
            finally:
                if antes is None:
                    os.environ.pop("RASTRO_MODO", None)
                else:
                    os.environ["RASTRO_MODO"] = antes
    except ia.CacheAusente as erro:
        raise SemGravacao(str(erro)) from erro


def resumo_do_rif(rif: dict, grupo: dict, itens: dict[str, dict]) -> dict | None:
    """O que o RIF reforça, o que traz de novo e o que trava, pelo consumidor do P2 (`ligar_rif`).

    Só calcula: não grava em `saidas/` nem no Neo4j. Sem o consumidor, ou com um RIF de exemplo
    fora do formato dele, devolve None e a tela mostra só as pistas novas, como antes.
    """
    ligar = _funcao("rastro.policia.rif", "ligar_rif")
    if not ligar:
        return None
    try:
        resumo, _ = ligar(rif, grupo, [itens[i] for i in grupo["itens"] if i in itens])
    except (KeyError, TypeError, ValueError):
        return None
    nos = [n for n in resumo["nos"] if n["tipo"] in ("conta", "chave")]
    pessoas = [n for n in resumo["nos"] if n["tipo"] == "pessoa"]
    return {"reforcos": [n for n in nos if n["achado"] == "reforco"],
            "pistas": [n for n in nos if n["achado"] == "pista_nova"],
            "pessoas_reforco": [n for n in pessoas if n["achado"] == "reforco"],
            "travas": resumo["travas"], "fluxos": resumo["fluxos"]}


# ---------------- COAF simulado (P5) ----------------

LIMITE_ALVOS = 20
AVISO_RIF = "Relatório de inteligência. Não é prova. Uso restrito ao procedimento informado."


def pedir_rif(pedido: dict) -> dict:
    """Pedido pelo SEI-C simulado. Devolve {"status": "rif" | "nada_encontrado" | "recusado", "rif", "motivo"}."""
    f = _funcao("rastro.coaf", "pedir_rif")
    if f:
        return f(pedido)
    proc = pedido.get("procedimento") or {}
    if not (proc.get("tipo") and proc.get("numero")) or not pedido.get("motivo"):
        return {"status": "recusado", "rif": None, "motivo": "falta o procedimento (tipo e número) ou o motivo"}
    if not pedido.get("medidas_anteriores"):
        return {"status": "recusado", "rif": None, "motivo": "o RIF não pode ser a primeira medida da investigação"}
    if len(pedido.get("alvos", [])) > LIMITE_ALVOS:
        return {"status": "recusado", "rif": None,
                "motivo": f"mais de {LIMITE_ALVOS} alvos: pedido genérico é pesca"}
    base = dados.coaf_comunicacoes()
    alvos = {a.split(":", 1)[1] for a in pedido["alvos"] if a.startswith("conta:")}
    dos_alvos = [c for c in base if c["conta_id"] in alvos]
    if not dos_alvos:
        return {"status": "nada_encontrado", "rif": None, "motivo": "nenhuma comunicação sobre os alvos na base"}
    ligadas = {cp["conta_id"] for c in dos_alvos for cp in c["contrapartes"]}
    das_contrapartes = [c for c in base if c["conta_id"] in ligadas and c["conta_id"] not in alvos]
    recebido: dict[str, float] = {}
    for c in dos_alvos:
        for cp in c["contrapartes"]:
            recebido[cp["conta_id"]] = recebido.get(cp["conta_id"], 0.0) + cp["enviado"]
    envolvidos = [{"nome": c["titular_nome"], "cpf_mascarado": c["titular_cpf_mascarado"], "contas": [c["conta_id"]],
                   "papel": "titular" if c["conta_id"] in alvos else "contraparte"} for c in dos_alvos + das_contrapartes]
    periodos = [x for c in dos_alvos for x in c["movimentacao"]["periodo"]]
    principais = sorted(({"conta_id": k, "recebido": v} for k, v in recebido.items() if k not in alvos),
                        key=lambda x: -x["recebido"])
    topo = principais[0] if principais else None
    narrativa = (f"{len(dos_alvos)} contas dos alvos foram comunicadas por {len({c['banco'] for c in dos_alvos})} "
                 f"instituições, com {sum(c['movimentacao']['pagadores_distintos'] for c in dos_alvos)} pagadores distintos "
                 "e repasse rápido.")
    if topo:
        narrativa += (f" A principal contraparte é a conta {topo['conta_id']}, que recebeu R$ {topo['recebido']:,.2f}"
                      .replace(",", "X").replace(".", ",").replace("X", ".") + " das contas dos alvos.")
    rif = {"id": "RIF-" + pedido.get("id", "SEIC-0000").split("-")[-1], "modalidade": "intercambio",
           "pedido_id": pedido.get("id"), "produzido_em": agora()[:10], "destinatario": pedido.get("delegacia"),
           "envolvidos": envolvidos, "comunicacoes": [c["id"] for c in dos_alvos + das_contrapartes],
           "movimentacao": {"periodo": [min(periodos), max(periodos)],
                            "creditos": sum(c["movimentacao"]["creditos"] for c in dos_alvos),
                            "debitos": sum(c["movimentacao"]["debitos"] for c in dos_alvos),
                            "pagadores_distintos": sum(c["movimentacao"]["pagadores_distintos"] for c in dos_alvos)},
           "contrapartes_principais": principais, "narrativa": narrativa, "aviso": AVISO_RIF}
    return {"status": "rif", "rif": rif, "motivo": ""}


def comunicacoes_do_banco() -> list[dict]:
    """O que o Rastro Banco comunicou ao COAF. O banco não fica sabendo se virou RIF."""
    return [c for c in dados.coaf_comunicacoes() if c.get("origem") == "rastro_banco"]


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


def abrir(pedido_assinado: dict, contas_permitidas: list[str]) -> list[dict]:
    """Só abre contas da rede da polícia ou do RIF, com a assinatura do juiz."""
    f = _funcao("rastro.hub.cofre", "abrir")
    if f:
        try:
            return f(pedido_assinado, contas_permitidas)
        except Exception as e:  # o CofreRecusado do P3
            if type(e).__name__ == "CofreRecusado":
                raise CofreRecusado(str(e)) from e
            raise
    if dados.modo() == "real":
        raise Indisponivel("no modo real, o extrato só sai do cofre do P3 (rastro.hub.cofre.abrir)")
    fora = [c for c in pedido_assinado["contas"] if c not in contas_permitidas]
    if fora:
        raise CofreRecusado(f"conta fora da rede e do RIF: {', '.join(fora)}. Quebra genérica é anulada.")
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
    f = _funcao("rastro.hub.log", "verificar_eventos")
    if f:
        return f(eventos)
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


# O cofre do P3 registra sozinho a assinatura, a abertura e a recusa; a tela não repete.
DO_COFRE = {("juiz", "pedido_assinado"), ("cofre", "cofre_aberto"), ("cofre", "recusa")}


def registrar(ator: str, acao: str, detalhe: str) -> dict | None:
    f = _funcao("rastro.hub.log", "registrar")
    if f:
        if (ator, acao) in DO_COFRE and _funcao("rastro.hub.cofre", "abrir"):
            return None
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
