"""A porta 8000 (issue #71): a API local do agente e os arquivos de `web/`.

Sem rede, sem chave e sem Neo4j: o servidor sobe numa thread, numa porta livre, com um
agente falso, e o teste fala com ele por `urllib`.
"""

import http.client
import json
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from rastro.comum import ia
from tela import servidor_web

RAIZ = Path(__file__).resolve().parent.parent
SAIDA = {"entrada": {"tipo": "chave", "valor": "83991234567", "identificador": "chave:83991234567"},
         "achados": [{"tipo": "mesma_rede", "afirmacao": "<b>ação</b>", "evidencias": ["G-1"], "aceito": True,
                      "motivo": ""}],
         "sugestoes": [], "turnos": 2, "aviso": ""}
CHAVE = {"tipo": "chave", "valor": "83991234567"}
TEXTO = "Vi um anúncio de celular e paguei o sinal por Pix; o vendedor sumiu."


class AgenteFalso:
    def __init__(self, saida=None, erro=None):
        self.saida, self.erro, self.chamadas = saida or SAIDA, erro, []
        self.entrou, self.soltar = threading.Event(), None

    def __call__(self, *args, **kwargs):
        self.chamadas.append((args, kwargs))
        self.entrou.set()
        if self.soltar is not None:
            assert self.soltar.wait(10)
        if self.erro is not None:
            raise self.erro
        return self.saida


@pytest.fixture
def subir(monkeypatch):
    monkeypatch.setenv("RASTRO_MODO", "replay")
    servidores = []

    def _subir(analisar=None, **opcoes):
        servidor = servidor_web.criar_servidor(0, analisar=analisar, **opcoes)
        threading.Thread(target=servidor.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        servidores.append(servidor)
        return f"http://127.0.0.1:{servidor.server_address[1]}"

    yield _subir
    for servidor in servidores:
        servidor.shutdown()
        servidor.server_close()


def pedir(base, caminho, corpo=None, cabecalhos=None, bruto=None):
    """(status, cabeçalhos, corpo em bytes). `corpo` vai como JSON; `bruto`, como está."""
    dados = bruto if bruto is not None else (json.dumps(corpo).encode("utf-8") if corpo is not None else None)
    cabecalhos = {**({"Content-Type": "application/json"} if dados is not None else {}), **(cabecalhos or {})}
    pedido = urllib.request.Request(base + caminho, data=dados, headers=cabecalhos)
    try:
        with urllib.request.urlopen(pedido, timeout=15) as resposta:
            return resposta.status, resposta.headers, resposta.read()
    except urllib.error.HTTPError as erro:
        return erro.code, erro.headers, erro.read()


def em_json(resposta):
    status, cabecalhos, corpo = resposta
    assert cabecalhos["Content-Type"].startswith("application/json")
    assert cabecalhos["Cache-Control"] == "no-store"
    assert cabecalhos["X-Content-Type-Options"] == "nosniff"
    assert cabecalhos["Access-Control-Allow-Origin"] is None
    return status, json.loads(corpo)


# ---------------- o caminho feliz ----------------

def test_chave_devolve_a_saida_do_agente_intacta_e_o_modo(subir):
    agente = AgenteFalso()
    status, corpo = em_json(pedir(subir(agente), "/api/analisar", {"tipo": "chave", "valor": "  83991234567 "}))
    assert status == 200
    assert corpo == {"ok": True, "modo": "replay", "resultado": SAIDA}
    # O agente recebe exatamente `montar_entrada(pedido)`, e nunca `forcar_ao_vivo`.
    assert agente.chamadas == [((servidor_web.montar_entrada(servidor_web.validar(CHAVE)),), {})]
    assert agente.chamadas[0][0][0] == {"tipo": "chave", "valor": "83991234567"}


def test_bo_chega_ao_agente_como_valor_com_o_bo_inteiro(subir):
    agente = AgenteFalso()
    anexos = [{"tipo": "conversa", "texto": "oi"}]
    status, _ = em_json(pedir(subir(agente), "/api/analisar", {"tipo": "bo", "texto": TEXTO, "anexos": anexos}))
    assert status == 200
    entrada = agente.chamadas[0][0][0]
    assert entrada["tipo"] == "bo" and set(entrada) == {"tipo", "valor"}
    assert entrada["valor"] == {"id": entrada["valor"]["id"], "delegacia": "página de análise", "registrado_em": "",
                                "texto": TEXTO, "anexos": anexos}
    assert entrada["valor"]["id"].startswith("BO-WEB-") and len(entrada["valor"]["id"]) == 15


# ---------------- a entrada ----------------

@pytest.mark.parametrize("corpo", [
    {"tipo": "telefone", "valor": "83991234567"},
    {"tipo": "chave", "valor": "83991234567", "forcar_ao_vivo": True},
    {"tipo": "chave", "valor": "   "},
    {"tipo": "chave", "valor": "9" * 121},
    {"tipo": "chave", "valor": 83991234567},
    {"tipo": "chave"},
    {"tipo": "bo", "texto": "x" * 8001},
    {"tipo": "bo", "texto": "curto"},
    {"tipo": "bo", "texto": " " * 30},
    {"tipo": "bo", "texto": "curto" + "\n" * 30},
    {"tipo": "bo", "texto": TEXTO, "valor": "83991234567"},
    {"tipo": "bo", "texto": TEXTO, "anexos": [{"tipo": "conversa", "texto": "a"}] * 3},
    {"tipo": "bo", "texto": TEXTO, "anexos": [{"tipo": "foto", "texto": "a"}]},
    {"tipo": "bo", "texto": TEXTO, "anexos": [{"tipo": "conversa", "texto": "a" * 4001}]},
    ["chave", "83991234567"],
    "chave",
])
def test_pedido_fora_do_formato_da_400_sem_chamar_o_agente(subir, corpo):
    agente = AgenteFalso()
    status, resposta = em_json(pedir(subir(agente), "/api/analisar", corpo))
    assert (status, resposta["ok"], resposta["erro"]) == (400, False, "entrada_invalida")
    assert agente.chamadas == []


def test_json_quebrado_da_400(subir):
    agente = AgenteFalso()
    status, resposta = em_json(pedir(subir(agente), "/api/analisar", bruto=b'{"tipo": "chave", '))
    assert (status, resposta["erro"]) == (400, "entrada_invalida") and agente.chamadas == []


def test_corpo_de_65_kb_da_413_antes_de_ler(subir):
    agente = AgenteFalso()
    status, resposta = em_json(pedir(subir(agente), "/api/analisar", {"tipo": "bo", "texto": "a" * 65 * 1024}))
    assert (status, resposta["erro"]) == (413, "grande_demais") and agente.chamadas == []


def test_text_plain_da_415(subir):
    agente = AgenteFalso()
    resposta = pedir(subir(agente), "/api/analisar", bruto=json.dumps(CHAVE).encode(), cabecalhos={"Content-Type": "text/plain"})
    status, corpo = em_json(resposta)
    assert (status, corpo["erro"]) == (415, "tipo_invalido") and agente.chamadas == []


def test_post_sem_content_length_da_411(subir):
    agente = AgenteFalso()
    base = subir(agente)
    conexao = http.client.HTTPConnection("127.0.0.1", int(base.rsplit(":", 1)[1]), timeout=15)
    conexao.putrequest("POST", "/api/analisar")
    conexao.putheader("Content-Type", "application/json")
    conexao.endheaders()
    resposta = conexao.getresponse()
    assert resposta.status == 411 and json.loads(resposta.read())["erro"] == "sem_tamanho"
    conexao.close()
    assert agente.chamadas == []


# ---------------- a origem ----------------

@pytest.mark.parametrize("cabecalhos", [{"Host": "evil.example"}, {"Origin": "http://evil.example"},
                                        {"Host": "localhost:1"}, {"Origin": "null"}])
def test_host_ou_origin_de_fora_da_403_sem_chamar_o_agente(subir, cabecalhos):
    agente = AgenteFalso()
    base = subir(agente)
    status, resposta = em_json(pedir(base, "/api/analisar", CHAVE, cabecalhos))
    assert (status, resposta["erro"]) == (403, "origem_recusada") and agente.chamadas == []
    assert em_json(pedir(base, "/api/estado", cabecalhos=cabecalhos))[0] == 403


def test_origem_da_propria_pagina_passa(subir):
    agente = AgenteFalso()
    base = subir(agente)
    porta = base.rsplit(":", 1)[1]
    for host in ("localhost", "127.0.0.1"):
        cabecalhos = {"Host": f"{host}:{porta}", "Origin": f"http://{host}:{porta}"}
        assert em_json(pedir(base, "/api/analisar", CHAVE, cabecalhos))[0] == 200


# ---------------- os erros ----------------

def test_cache_ausente_vira_409_nao_gravada(subir):
    status, resposta = em_json(pedir(subir(AgenteFalso(erro=ia.CacheAusente("falta o turno 1"))), "/api/analisar", CHAVE))
    assert (status, resposta["erro"]) == (409, "nao_gravada")


def test_erro_interno_nao_vaza_a_excecao(subir, capfd):
    agente = AgenteFalso(erro=RuntimeError("sk-ant-segredo C:/caminho"))
    status, cabecalhos, corpo = pedir(subir(agente), "/api/analisar", CHAVE)
    assert status == 500
    assert json.loads(corpo) == {"ok": False, "erro": "erro_interno", "mensagem": servidor_web.MENSAGEM_500}
    assert b"sk-ant" not in corpo and b"caminho" not in corpo
    assert "sk-ant-segredo" in capfd.readouterr().err  # a exceção vai para o terminal do servidor


def test_agente_que_nao_importa_da_503(subir, monkeypatch):
    monkeypatch.setitem(sys.modules, "rastro.policia.agente", None)
    base = subir()
    status, resposta = em_json(pedir(base, "/api/analisar", CHAVE))
    assert (status, resposta["erro"]) == (503, "agente_indisponivel")
    assert em_json(pedir(base, "/api/rede/G-1"))[0] == 404


def test_valor_que_o_agente_nao_reconhece_da_400(subir, monkeypatch):
    monkeypatch.setenv("NEO4J_URI", "")
    status, resposta = em_json(pedir(subir(), "/api/analisar", {"tipo": "cpf", "valor": "12"}))
    assert (status, resposta["erro"]) == (400, "entrada_invalida")


def test_uma_analise_por_vez(subir):
    agente = AgenteFalso()
    agente.soltar = threading.Event()
    base = subir(agente)
    respostas = []
    primeira = threading.Thread(target=lambda: respostas.append(em_json(pedir(base, "/api/analisar", CHAVE))))
    primeira.start()
    assert agente.entrou.wait(10)
    status, resposta = em_json(pedir(base, "/api/analisar", CHAVE))
    assert (status, resposta["erro"]) == (429, "ocupado")
    agente.soltar.set()
    primeira.join(10)
    assert respostas[0][0] == 200
    assert em_json(pedir(base, "/api/analisar", CHAVE))[0] == 200
    assert len(agente.chamadas) == 2


# ---------------- o id do BO ----------------

def _entrada_do_bo(texto, anexos=None):
    return servidor_web.montar_entrada(servidor_web.validar({"tipo": "bo", "texto": texto, "anexos": anexos or []}))


def test_id_do_bo_e_deterministico():
    com_lf = _entrada_do_bo("Paguei o sinal por Pix.\nO vendedor sumiu depois.")["valor"]
    com_crlf = _entrada_do_bo("Paguei o sinal por Pix.\r\nO vendedor sumiu depois.")["valor"]
    decomposto = _entrada_do_bo("Paguei o sinal por Pix.\nO vendedor sumiu depois.".replace("ó", "o\u0301"))["valor"]
    assert com_lf == com_crlf and com_lf["id"].startswith("BO-WEB-") and "\r" not in com_crlf["texto"]
    assert _entrada_do_bo("Paguei o sinal por Pix.\nA vendedora sumiu depois.")["valor"]["id"] != com_lf["id"]
    assert _entrada_do_bo("Paguei o sinal por Pix.\nO vendedor sumiu depois.",
                          [{"tipo": "conversa", "texto": "oi"}])["valor"]["id"] != com_lf["id"]
    assert decomposto["id"] == _entrada_do_bo("Paguei o sinal por Pix.\nO vendedor sumiu depois.")["valor"]["id"]


def test_bo_conhecido_vai_com_o_proprio_id(monkeypatch):
    conhecido = {"id": "BO-0123", "delegacia": "DP Centro", "registrado_em": "2026-11-01",
                 "texto": "Comprei um celular num anúncio.\nPaguei e o vendedor me bloqueou.",
                 "anexos": [{"tipo": "comprovante_pix", "texto": "Pix de R$ 300,00"}]}
    monkeypatch.setattr(servidor_web, "bos_conhecidos", lambda: [conhecido])
    igual = _entrada_do_bo(conhecido["texto"].replace("\n", "\r\n") + "\n", conhecido["anexos"])
    assert igual == {"tipo": "bo", "valor": conhecido}
    assert _entrada_do_bo(conhecido["texto"].replace("celular", "celulas"), conhecido["anexos"])["valor"]["id"] \
        .startswith("BO-WEB-")
    assert _entrada_do_bo(conhecido["texto"])["valor"]["id"].startswith("BO-WEB-")  # sem o anexo é outro BO


# ---------------- as rotas de leitura ----------------

def test_estado(subir):
    status, estado = em_json(pedir(subir(AgenteFalso()), "/api/estado"))
    assert status == 200 and set(estado) == {"modo", "agente", "agente_falso", "consultas"}
    assert estado["modo"] == "replay" and estado["agente"] is True and estado["agente_falso"] is False
    assert estado["consultas"] == json.loads((RAIZ / "web" / "consultas_gravadas.json").read_text(encoding="utf-8"))
    for consulta in estado["consultas"]:
        assert set(consulta) == {"rotulo", "pedido"}
        servidor_web.validar(consulta["pedido"])


def test_bo_por_id(subir, monkeypatch):
    bo = {"id": "BO-0007", "delegacia": "DP Sul", "registrado_em": "2026-11-02", "texto": "relato", "anexos": [],
          "outro_campo": "não sai"}
    monkeypatch.setattr(servidor_web, "bos_conhecidos", lambda: [bo])
    base = subir(AgenteFalso())
    status, corpo = em_json(pedir(base, "/api/bo/BO-0007"))
    assert status == 200 and corpo == {c: bo[c] for c in ("id", "delegacia", "registrado_em", "texto", "anexos")}
    for caminho in ("/api/bo/BO-0008", "/api/bo/BO-WEB-0a1b2c3d", "/api/bo/BO-7", "/api/bo/BO-0007/x", "/api/bo/",
                    "/api/nada"):
        status, corpo = em_json(pedir(base, caminho))
        assert (status, corpo["erro"]) == (404, "nao_encontrado"), caminho


def test_rede_vem_so_da_ferramenta_do_agente(subir):
    pedidos = []

    def resumo(rede_id):
        pedidos.append(rede_id)
        if rede_id != "G-2":
            raise ValueError("rede desconhecida")
        return {"rede": "G-2", "bos": ["BO-0001"]}

    base = subir(AgenteFalso(), resumo_rede=resumo)
    assert em_json(pedir(base, "/api/rede/G-2")) == (200, {"rede": "G-2", "bos": ["BO-0001"]})
    assert em_json(pedir(base, "/api/rede/G-9"))[0] == 404
    for caminho in ("/api/rede/G-x", "/api/rede/BO-0001", "/api/rede/G-2%27%20OR%201"):
        assert em_json(pedir(base, caminho))[0] == 404
    assert pedidos == ["G-2", "G-9"]  # id fora do formato não consulta nada


def test_rede_do_agente_real_no_replay(subir, monkeypatch, tmp_path):
    agente = pytest.importorskip("rastro.policia.agente")
    monkeypatch.setattr(agente, "PASTA_SAIDAS", tmp_path)  # o grafo do repositório, e não o de uma rodada local
    status, rede = em_json(pedir(subir(), "/api/rede/G-1"))
    assert status == 200 and rede["rede"] == "G-1" and rede["bos"]


# ---------------- os arquivos ----------------

def test_arquivos_de_web(subir):
    base = subir(AgenteFalso())
    status, cabecalhos, corpo = pedir(base, "/")
    assert status == 200 and corpo == (RAIZ / "web" / "index.html").read_bytes()
    assert cabecalhos["Content-Type"] == "text/html; charset=utf-8"
    assert cabecalhos["Content-Security-Policy"] is None  # a abertura tem script inline
    assert corpo.count(b'href="analise.html"') == 2

    status, cabecalhos, _ = pedir(base, "/analise.html")
    assert status == 200 and cabecalhos["Content-Security-Policy"] == servidor_web.CSP
    assert "'unsafe-inline'" not in servidor_web.CSP and cabecalhos["X-Content-Type-Options"] == "nosniff"
    for caminho, tipo in (("/analise.css", "text/css; charset=utf-8"), ("/analise.js", "text/javascript; charset=utf-8"),
                          ("/logo.svg", "image/svg+xml"), ("/consultas_gravadas.json", "application/json; charset=utf-8")):
        status, cabecalhos, _ = pedir(base, caminho)
        assert (status, cabecalhos["Content-Type"]) == (200, tipo), caminho


@pytest.mark.parametrize("caminho", ["/../ESCOPO.md", "/%2e%2e/ESCOPO.md", "/tela/servidor_web.py", "/..%2ftela/dados.py",
                                     "/%2e%2e/web/index.html/../../.env", "/nada.html", "/analise", "/.", "//etc/passwd",
                                     "/..%5cESCOPO.md", "/%2e%2e/dados/bos.jsonl", "/%2e%2e/saidas/exemplo/placar.json"])
def test_nada_fora_de_web_e_servido(subir, caminho):
    base = subir(AgenteFalso())
    conexao = http.client.HTTPConnection("127.0.0.1", int(base.rsplit(":", 1)[1]), timeout=15)
    conexao.request("GET", caminho)  # sem a normalização de caminho do urllib
    resposta = conexao.getresponse()
    assert resposta.status == 404 and json.loads(resposta.read())["erro"] == "nao_encontrado"
    conexao.close()


def test_servidor_so_escuta_em_127_0_0_1(subir):
    servidor = servidor_web.criar_servidor(0, analisar=AgenteFalso())
    try:
        assert servidor.server_address[0] == "127.0.0.1" and servidor.daemon_threads is True
    finally:
        servidor.server_close()


def test_porta_ocupada_sai_com_codigo_1(capsys):
    ocupado = servidor_web.criar_servidor(0, analisar=AgenteFalso())
    try:
        assert servidor_web.main(["--porta", str(ocupado.server_address[1])]) == 1
        assert "ocupada" in capsys.readouterr().err
    finally:
        ocupado.server_close()


# ---------------- a página ----------------

def test_js_nunca_monta_html_com_dado():
    js = (RAIZ / "web" / "analise.js").read_text(encoding="utf-8")
    for proibido in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", ".href"):
        assert proibido not in js, proibido


def test_pagina_sem_script_nem_estilo_inline_e_com_o_vocabulario_combinado():
    pagina = (RAIZ / "web" / "analise.html").read_text(encoding="utf-8")
    assert "<style" not in pagina and " style=" not in pagina and " onclick=" not in pagina
    assert pagina.count("<script") == 1 and '<script src="analise.js"></script>' in pagina
    textos = pagina + (RAIZ / "web" / "analise.js").read_text(encoding="utf-8")
    for proibido in ("quadrilha", "golpes resolvidos", "brecha", "mapa de crime", "proteger o idoso"):
        assert proibido not in textos.lower()


def test_agente_falso_tem_um_achado_de_cada_tipo_e_html_de_ataque(subir):
    base = subir(agente_falso=True)
    assert em_json(pedir(base, "/api/estado"))[1]["agente_falso"] is True
    status, corpo = em_json(pedir(base, "/api/analisar", CHAVE))
    resultado = corpo["resultado"]
    assert status == 200 and set(resultado) == {"entrada", "achados", "sugestoes", "turnos", "aviso"}
    aceitos = [a for a in resultado["achados"] if a["aceito"]]
    assert {a["tipo"] for a in aceitos} == {"mesma_rede", "citado_em", "parecido", "trava", "generico", "sem_contexto"}
    recusado, = [a for a in resultado["achados"] if not a["aceito"]]
    ataque = "<img src=x onerror=alert(1)>"
    assert ataque in aceitos[0]["afirmacao"] and ataque in aceitos[0]["evidencias"] and ataque in recusado["motivo"]
    assert len(resultado["sugestoes"]) == 1
    assert em_json(pedir(base, "/api/rede/G-1"))[0] == 200


# ---------------- a gravação e o replay de verdade ----------------

def test_gravar_roda_cada_consulta_ao_vivo(capsys):
    agente = AgenteFalso()
    consultas = [{"rotulo": "Chave", "pedido": CHAVE}, {"rotulo": "BO", "pedido": {"tipo": "bo", "texto": TEXTO}}]
    assert servidor_web.gravar(consultas, analisar=agente) == 2
    assert [kwargs for _, kwargs in agente.chamadas] == [{"forcar_ao_vivo": True}] * 2
    assert agente.chamadas[0][0] == ({"tipo": "chave", "valor": "83991234567"},)
    assert "gravada: Chave" in capsys.readouterr().out


def test_replay_de_verdade_das_consultas_gravadas(subir, monkeypatch, tmp_path):
    agente = pytest.importorskip("rastro.policia.agente", reason="o agente do grafo (#54) não está instalado")
    consultas = servidor_web.consultas_gravadas()
    if not consultas:
        pytest.skip("web/consultas_gravadas.json está vazio: falta gravar as consultas da demonstração")

    def falha():
        raise AssertionError("o replay não pode chamar a API")

    monkeypatch.setattr(ia, "criar_cliente", falha)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("NEO4J_URI", raising=False)
    monkeypatch.setitem(sys.modules, "fastembed", None)
    monkeypatch.setattr(agente, "PASTA_SAIDAS", tmp_path)  # o grafo do repositório, e não o de uma rodada local
    base = subir()
    assert len(consultas) == 3
    for consulta in consultas:
        status, corpo = em_json(pedir(base, "/api/analisar", consulta["pedido"]))
        assert status == 200, f"{consulta['rotulo']}: {corpo}"
        assert corpo["modo"] == "replay" and corpo["resultado"]["achados"], consulta["rotulo"]
    assert corpo["resultado"]["entrada"]["bo_id"] == "BO-9001"  # o BO de exemplo vai com o id gravado
