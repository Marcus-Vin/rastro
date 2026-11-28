"""Consumidor do SEI-C simulado; seu grafo e suas saídas são da polícia."""

import json
from collections.abc import Callable, Sequence
from pathlib import Path
from uuid import uuid4

import networkx as nx

from rastro.policia.redes import _CAMPOS_CONTATO, _citacoes, _genericos, _ler_itens, nome_compativel
from rastro.policia.teste import normalizar  # PROVISÓRIO: trocar por rastro.comum.normalizar

try:
    from rastro.coaf import pedir_rif
except ImportError:
    from rastro.policia.teste.coaf import pedir_rif  # PROVISÓRIO: trocar por rastro.coaf.pedir_rif

SAIDAS = Path(__file__).resolve().parents[2] / "saidas"
LIMITE_ALVOS = 20


def _valor_bo(item: dict) -> float | None:
    for dado in item.get("dados") or []:
        if dado.get("campo") != "valor" or not dado.get("aceito"):
            continue
        valor = dado.get("padronizado")
        if isinstance(valor, (int, float)) and not isinstance(valor, bool):
            return float(valor)
        if isinstance(valor, str) and (numero := normalizar.valor(valor)) is not None:
            return numero
    return None


def montar_pedido(grupo: dict, ids: dict[str, list[str]], itens: list[dict], *,
                  delegacia: str, procedimento: dict, bos_registrados: Sequence[dict] = (),
                  pedido_id: str | None = None) -> dict:
    """Usa um grupo e o mapa de alvos devolvidos por `montar_redes`."""
    bos = sorted({bo for bo in grupo["itens"] if bo})
    if len(bos) < 2:
        raise ValueError("O pedido de RIF exige uma rede com pelo menos 2 BOs.")
    alvos = sorted(set(ids[grupo["grupo_id"]]))
    if len(alvos) > LIMITE_ALVOS:
        raise ValueError(f"O pedido de RIF não pode ter mais de {LIMITE_ALVOS} alvos.")

    lidos = {item["id"]: item for item in itens}
    valores = [valor for bo in bos if (valor := _valor_bo(lidos.get(bo, {}))) is not None]
    total = f"R$ {sum(valores):.2f}".replace(".", ",") if valores else "não informado"
    registros = {bo["id"]: bo.get("registrado_em") for bo in bos_registrados}
    datas = sorted({data for bo in bos if (data := registros.get(bo) or lidos.get(bo, {}).get("registrado_em"))})
    periodo = f"{datas[0]} a {datas[-1]}" if datas else "não informado"
    return {
        "id": pedido_id or f"SEIC-{uuid4().hex}",
        "delegacia": delegacia,
        "procedimento": procedimento,
        "motivo": f"Rede {grupo['grupo_id']}: {len(bos)} BOs; valor total identificado: {total}; "
                  f"período dos registros: {periodo}.",
        "alvos": alvos,
        "medidas_anteriores": bos,
    }


def _id_rif(campo: str, valor: str) -> str | None:
    return normalizar.identificador(campo, normalizar.normalizar(campo, valor))


def _pessoa(nome: str, cpf: str) -> str:
    return f"pessoa:{nome}|{cpf}"


def ligar_rif(rif: dict, grupo: dict, itens: list[dict]) -> tuple[dict, nx.MultiDiGraph]:
    """Calcula o resumo contratual e o grafo sigiloso, sem alterar a rede dos BOs."""
    rif_id = rif["id"]
    bos_da_rede = sorted(set(grupo["itens"]))
    todos_bos = _ler_itens(itens)
    bos = {bo: todos_bos[bo] for bo in bos_da_rede if bo in todos_bos}
    genericos = _genericos(todos_bos)
    grafo = nx.MultiDiGraph()
    grafo.add_node(rif_id, tipo="rif")
    for bo in bos_da_rede:
        grafo.add_node(bo, tipo="bo")
        grafo.add_edge(rif_id, bo, key="sobre", tipo="sobre")
    citados: dict[str, set[str]] = {}
    for citacao in _citacoes(bos):
        campo, valor, bo = citacao["campo"], citacao["valor"], citacao["bo"]
        id_no = normalizar.identificador(campo, valor) or citacao["id"]
        grafo.add_node(id_no, tipo=id_no.split(":", 1)[0])
        grafo.add_edge(bo, id_no, key="cita", tipo="cita", trecho=citacao["trecho"])
        if (campo, valor) not in genericos:
            id_match = normalizar.identificador("chave_pix", valor) if campo in _CAMPOS_CONTATO else id_no
            citados.setdefault(id_match, set()).add(bo)
    for bo in bos.values():
        for nome_bo in bo.de("nome"):
            for cpf_bo in bo.de("cpf_mascarado"):
                pessoa_bo = _pessoa(nome_bo, cpf_bo)
                grafo.add_node(pessoa_bo, tipo="pessoa")
                grafo.add_edge(bo.id, pessoa_bo, key="cita", tipo="cita", trecho=bo.trecho("nome", nome_bo),
                               trecho_cpf=bo.trecho("cpf_mascarado", cpf_bo))

    nos, travas = {}, {}
    titulares, contas = set(), set()
    fluxos = []

    def registrar(id_no: str, papel: str, bos_citando: set[str]) -> None:
        tipo = id_no.split(":", 1)[0]
        achado = "reforco" if bos_citando else "pista_nova"
        origem = "rede" if bos_citando else "veio do RIF"
        no = {"id": id_no, "tipo": tipo, "papel": papel, "achado": achado, "origem": origem,
              "rif_id": rif_id, "bos": sorted(bos_citando)}
        nos[id_no, papel] = no
        grafo.add_node(id_no, tipo=tipo)
        grafo.add_edge(rif_id, id_no, key=papel, **no)
        for bo in bos_citando:
            if not grafo.has_edge(bo, id_no, key="cita"):
                grafo.add_edge(bo, id_no, key="reforco", tipo="reforco", rif_id=rif_id)

    for envolvido in rif["envolvidos"]:
        nome = normalizar.normalizar("nome", envolvido.get("nome"))
        cpf = normalizar.normalizar("cpf_mascarado", envolvido.get("cpf_mascarado"))
        pessoa = _pessoa(nome, cpf) if nome and cpf else None
        if pessoa:
            reforcos = set()
            for bo in bos.values():
                if not any(nome_compativel(nome, nome_bo) for nome_bo in bo.de("nome")):
                    continue
                cpfs_bo = bo.de("cpf_mascarado")
                if cpf in cpfs_bo:
                    reforcos.add(bo.id)
                elif cpfs_bo:
                    motivo = "Nome compatível, mas o CPF do meio é diferente."
                    trava = {"tipo": "homonimo", "pessoa": pessoa, "bo": bo.id, "motivo": motivo}
                    travas[pessoa, bo.id] = trava
                    grafo.add_edge(rif_id, bo.id, key=("homonimo", pessoa), **trava)
            registrar(pessoa, "titular", reforcos)
        for conta_rif in envolvido["contas"]:
            if conta := _id_rif("conta", conta_rif):
                contas.add(conta)
                registrar(conta, "titular", citados.get(conta, set()))
                if pessoa:
                    titulares.add((pessoa, conta))
                    grafo.add_edge(pessoa, conta, key="titular", tipo="titular", rif_id=rif_id)
        for chave_rif in envolvido.get("chaves_pix") or []:
            if chave := _id_rif("chave_pix", chave_rif):
                registrar(chave, "titular", citados.get(chave, set()))

    for contraparte in rif["contrapartes_principais"]:
        conta = _id_rif("conta", contraparte["conta_id"])
        if not conta:
            continue
        registrar(conta, "contraparte", citados.get(conta, set()))
        grafo[rif_id][conta]["contraparte"]["recebido"] = contraparte["recebido"]
        hipotese = "de" not in contraparte
        origens = contas if hipotese else contas.intersection(_id_rif("conta", origem) for origem in contraparte["de"])
        valor = contraparte["recebido"] if not hipotese and len(origens) == 1 else None
        for origem in sorted(origens):
            fluxo = {"de": origem, "para": conta, "valor": valor, "hipotese": hipotese}
            fluxos.append(fluxo)
            grafo.add_edge(origem, conta, key="enviou_para", tipo="enviou_para", rif_id=rif_id, **fluxo)

    resumo = {
        "rif_id": rif_id,
        "pedido_id": rif["pedido_id"],
        "rede": grupo["grupo_id"],
        "bos": bos_da_rede,
        "aviso": rif["aviso"],
        "nos": [nos[chave] for chave in sorted(nos)],
        "titulares": [{"pessoa": pessoa, "conta": conta} for pessoa, conta in sorted(titulares)],
        "fluxos": fluxos,
        "travas": [travas[chave] for chave in sorted(travas)],
    }
    return resumo, grafo


def _ler_lista(caminho: Path) -> list[dict]:
    return json.loads(caminho.read_text(encoding="utf-8")) if caminho.exists() else []


def solicitar_rif(grupo: dict, ids: dict[str, list[str]], itens: list[dict], *,
                  delegacia: str, procedimento: dict, bos_registrados: Sequence[dict] = (),
                  pasta_saida: Path = SAIDAS, consultar: Callable[[dict], dict] | None = None) -> dict:
    """Envia um pedido da tela, registra a resposta e devolve o grafo em memória, se houver RIF."""
    pedido = montar_pedido(grupo, ids, itens, delegacia=delegacia, procedimento=procedimento,
                           bos_registrados=bos_registrados)
    retorno = (consultar or pedir_rif)(pedido)
    status = retorno["status"]
    resposta = {"status": status, "motivo": retorno["motivo"]}
    rif_salvo = resumo = grafo = None
    if status == "rif":
        bruto = {**retorno["rif"], "pedido_id": pedido["id"]}
        resumo, grafo = ligar_rif(bruto, grupo, itens)
        rif_salvo = {**bruto, **resumo, "pedido_por": resumo["rede"]}
        resposta["rif_id"] = resumo["rif_id"]
    elif status not in {"nada_encontrado", "recusado"}:
        raise ValueError("Status inesperado na resposta do COAF.")

    pasta_saida.mkdir(parents=True, exist_ok=True)
    arquivo_rifs = pasta_saida / "rifs.json"
    arquivo_pedidos = pasta_saida / "coaf_pedidos.json"
    rifs = _ler_lista(arquivo_rifs)
    pedidos = _ler_lista(arquivo_pedidos)
    if rif_salvo is not None:
        rifs.append(rif_salvo)
    registro = {"pedido": pedido, "resposta": resposta}
    pedidos.append({**pedido, "resposta": resposta})
    arquivo_rifs.write_text(json.dumps(rifs, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    arquivo_pedidos.write_text(json.dumps(pedidos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {**registro, "rif": resumo, "grafo": grafo}
