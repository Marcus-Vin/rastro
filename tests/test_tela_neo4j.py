"""A tela consultando o Neo4j: de onde vêm os BOs e as redes, e o que acontece sem o banco. Não usa o Neo4j."""

import pytest

from tela import banco_grafo, dados

BOS = [{"id": "BO-0001", "delegacia": "DP", "registrado_em": "2026-11-27", "texto": "relato", "anexos": []}]
ITENS = [{"id": "BO-0001", "dados": []}, {"id": "BO-0002", "dados": []}]
GRUPOS = [{"grupo_id": "G-1", "itens": ["BO-0002", "BO-0001"], "contas": [], "ligacoes": []}]
TRAVAS = [{"a": "BO-0001", "b": "BO-0002", "tipo": "vizinho", "motivo": "m", "trechos": ["x", "y"], "mesma_rede": True}]


@pytest.fixture
def banco(monkeypatch):
    """Um banco de mentira: `respostas[funcao]` é o que a consulta devolve; uma exceção simula o banco fora do ar."""
    respostas, chamadas = {}, []

    def consultar(funcao, *argumentos):
        chamadas.append((funcao, argumentos))
        resposta = respostas.get(funcao)
        if isinstance(resposta, Exception):
            banco_grafo.FONTE["aviso"] = "Neo4j indisponível (ServiceUnavailable); a tela usou os arquivos"
            return None
        banco_grafo.FONTE["aviso"] = ""
        return resposta

    monkeypatch.setenv("RASTRO_TELA", "real")
    monkeypatch.setenv("NEO4J_URI", "bolt://banco-de-teste:7687")
    monkeypatch.setattr(banco_grafo, "_consultar", consultar)
    monkeypatch.setattr(banco_grafo, "FONTE", {"bos": "arquivos", "leitura": "arquivos", "redes": "memória", "aviso": ""})
    respostas["chamadas"] = chamadas
    return respostas


def test_sem_neo4j_uri_ou_no_modo_exemplo_a_tela_nao_usa_o_banco(monkeypatch):
    monkeypatch.setenv("RASTRO_TELA", "real")
    monkeypatch.setenv("NEO4J_URI", "")
    assert not banco_grafo.ligado()
    assert banco_grafo.bos() is None and banco_grafo.leituras() is None
    monkeypatch.setenv("NEO4J_URI", "bolt://banco-de-teste:7687")
    assert banco_grafo.ligado()
    monkeypatch.setenv("RASTRO_TELA", "exemplo")
    assert not banco_grafo.ligado()


def test_bos_e_leitura_vem_do_banco_quando_ele_os_tem(banco):
    banco.update(ler_bos=BOS, ler_leituras=ITENS)
    assert dados.bos() == BOS
    assert dados.extracao_policia() == {"BO-0001": ITENS[0], "BO-0002": ITENS[1]}
    assert banco_grafo.FONTE["bos"] == banco_grafo.FONTE["leitura"] == "Neo4j"


def test_banco_vazio_ou_fora_do_ar_cai_nos_arquivos(banco):
    banco.update(ler_bos=[], ler_leituras=RuntimeError("fora do ar"))
    assert len(dados.bos()) == 200
    assert banco_grafo.FONTE["bos"] == "arquivos"
    dados.extracao_policia()
    assert banco_grafo.FONTE["leitura"] == "arquivos" and "indisponível" in banco_grafo.FONTE["aviso"]


def test_redes_vem_do_banco_e_o_conteudo_e_gravado(banco):
    do_banco = {"grupos": [{**GRUPOS[0], "itens": ["BO-0001", "BO-0002"]}], "travas": TRAVAS}
    banco.update(gravar_conteudo=True, ler_montagem=do_banco)
    assert banco_grafo.montagem(BOS, ITENS, GRUPOS, TRAVAS) == (do_banco["grupos"], TRAVAS)
    assert banco_grafo.FONTE["redes"] == "Neo4j"
    assert banco["chamadas"] == [("gravar_conteudo", (BOS, ITENS)), ("ler_montagem", (["BO-0001", "BO-0002"],))]


def test_banco_com_outro_grafo_vale_a_memoria_e_a_tela_avisa(banco):
    banco.update(gravar_conteudo=True, ler_montagem={"grupos": [], "travas": []})
    assert banco_grafo.montagem(BOS, ITENS, GRUPOS, TRAVAS) == (GRUPOS, TRAVAS)
    assert banco_grafo.FONTE["redes"] == "memória" and "outro grafo" in banco_grafo.FONTE["aviso"]


def test_banco_fora_do_ar_na_montagem_vale_a_memoria(banco):
    banco.update(gravar_conteudo=RuntimeError("fora do ar"))
    assert banco_grafo.montagem(BOS, ITENS, GRUPOS, TRAVAS) == (GRUPOS, TRAVAS)
    assert banco_grafo.FONTE["redes"] == "memória"


def test_a_abertura_regrava_no_banco_o_que_os_arquivos_tem(banco):
    banco_grafo.sincronizar()
    (funcao, (bos, itens)), = banco["chamadas"]
    assert funcao == "gravar_conteudo" and len(bos) == 200
    assert itens == list(dados.leituras_dos_arquivos().values())


def test_bo_escrito_na_tela_nao_toma_id_que_o_banco_ja_tem_e_e_guardado_na_hora(banco, monkeypatch):
    from types import SimpleNamespace

    from tela import estado

    sessao = SimpleNamespace(bos={"BO-0001": BOS[0]}, lote=[])
    monkeypatch.setattr(estado.st, "session_state", sessao)
    banco.update(ler_bos=[{**BOS[0], "id": "BO-N001"}, {**BOS[0], "id": "BO-N003"}])
    assert estado.novo_bo("relato novo", "") == "BO-N004"
    assert banco["chamadas"][-1] == ("gravar_conteudo", ([sessao.bos["BO-N004"]], []))


def test_bo_escrito_na_tela_sem_leitura_volta_para_a_fila_ao_reabrir(banco, monkeypatch):
    from tela import estado, motor

    class Sessao(dict):
        __getattr__ = dict.get
        __setattr__ = dict.__setitem__

    sessao = Sessao()
    monkeypatch.setattr(estado.st, "session_state", sessao)
    monkeypatch.setattr(motor, "montar_redes", lambda itens, bos=None: ([], []))
    banco.update(ler_bos=BOS + [{**BOS[0], "id": "BO-N001"}, {**BOS[0], "id": "BO-N002"}],
                 ler_leituras=[ITENS[0], {"id": "BO-N002", "dados": []}])
    estado.iniciar()
    assert sessao.lote == ["BO-0001", "BO-N001"] and set(sessao.lidos) == {"BO-N002"}  # o BO-0001 é do lote do dia
