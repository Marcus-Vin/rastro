"""A tela com o agente do grafo, o conteúdo dos BOs e o consumidor do RIF. Tudo em replay, sem API."""

import json
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from rastro.policia import agente
from tela import analise, motor


RAIZ = Path(__file__).resolve().parents[1]
APP = RAIZ / "app.py"


@pytest.fixture(autouse=True)
def replay(monkeypatch):
    monkeypatch.setenv("RASTRO_MODO", "replay")
    monkeypatch.delenv("NEO4J_URI", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)


@pytest.fixture(scope="module")
def grafo():
    """O grafo dos 200 BOs como a tela o guarda na sessão, pelo cache do `ler_bo` (sem `saidas/`)."""
    memoria = agente.GrafoMemoria.do_cache()
    itens = {item["id"]: item for item in memoria.itens}
    por_rede = {}
    for lig in memoria._ligacoes:
        por_rede.setdefault(memoria._rede_de[lig["a"]], []).append(lig)
    redes = [{"grupo_id": rede, "itens": bos, "ligacoes": por_rede.get(rede, [])}
             for rede, bos in memoria.redes.items() if len(bos) > 1]
    return itens, redes, memoria.travas_completas, agente.ler_textos()


def _sem_excecao(app):
    assert not app.exception, [erro.message for erro in app.exception]


def _abrir(monkeypatch, pagina):
    monkeypatch.setenv("RASTRO_TELA", "exemplo")
    app = AppTest.from_file(str(APP), default_timeout=60).run()
    _sem_excecao(app)
    app.session_state["_ir"] = pagina
    app.run()
    _sem_excecao(app)
    return app


@pytest.mark.parametrize("entrada, tipos", [
    ({"tipo": "chave", "valor": "83991234567"}, {"mesma_rede", "trava"}),
    ({"tipo": "cpf", "valor": "123.456"}, {"citado_em"}),
])
def test_o_motor_da_tela_repete_as_consultas_gravadas(grafo, entrada, tipos):
    saida = motor.analisar_no_grafo(entrada, *grafo)
    aceitos = {a["tipo"] for a in saida["achados"] if a["aceito"]}
    assert tipos <= aceitos
    assert all(a["motivo"] for a in saida["achados"] if not a["aceito"])


def test_bo_novo_cai_na_rede_pela_chave_e_nao_entra_no_grafo(grafo):
    bo = json.loads(analise.BO_NOVO.read_text(encoding="utf-8"))
    itens, redes, travas, textos = grafo
    antes = json.dumps([redes, travas], sort_keys=True, ensure_ascii=False)
    saida = motor.analisar_no_grafo({"tipo": "bo", "valor": bo}, itens, redes, travas, textos)
    assert any(a["tipo"] == "mesma_rede" and a["aceito"] for a in saida["achados"])
    assert bo["id"] not in itens
    assert json.dumps([redes, travas], sort_keys=True, ensure_ascii=False) == antes


def test_chave_ao_vivo_desligada_so_le_gravacao_mesmo_com_o_ambiente_ao_vivo(grafo, monkeypatch):
    from rastro.comum import ia_conversa

    monkeypatch.setenv("RASTRO_MODO", "ao_vivo")
    monkeypatch.setattr(ia_conversa, "_conversar_api", lambda *a, **k: pytest.fail("chamou a API"))
    saida = motor.analisar_no_grafo({"tipo": "chave", "valor": "83991234567"}, *grafo)
    assert any(a["aceito"] for a in saida["achados"])
    with pytest.raises(motor.SemGravacao):
        motor.analisar_no_grafo({"tipo": "chave", "valor": "83900000000"}, *grafo)
    assert ia_conversa.ia.modo() == "ao_vivo"


def test_consulta_sem_gravacao_vira_aviso_e_nao_excecao(grafo):
    with pytest.raises(motor.SemGravacao):
        motor.analisar_no_grafo({"tipo": "chave", "valor": "83900000000"}, *grafo)


def test_achado_recusado_sai_marcado_com_o_motivo():
    recusado = {"tipo": "mesma_rede", "aceito": False, "afirmacao": "<b>mesma rede</b>", "motivo": "CPF não liga",
                "evidencias": ["BO-0001"]}
    marcado = analise._achado(recusado)
    assert 'class="rs-achado recusado"' in marcado
    assert "CPF não liga" in marcado
    assert "<b>mesma rede</b>" not in marcado  # o texto da IA entra como texto, nunca como HTML
    assert "não confirmado" in marcado and "line-through" not in analise.ESTILO
    assert "recusado" not in analise._achado({**recusado, "aceito": True, "motivo": ""})


def test_motivo_da_conferencia_aparece_em_frase_clara():
    from rastro.policia import agente_conferencia as conf

    motivos = {v for k, v in vars(conf).items() if k.startswith("MOTIVO_")}
    assert motivos == set(analise.MOTIVO_CLARO)  # motivo novo no P2 pede a frase dele aqui
    marcado = analise._achado({"tipo": "mesma_rede", "aceito": False, "afirmacao": "x", "evidencias": [],
                               "motivo": conf.MOTIVO_SEM_IDENTIFICADOR})
    assert "Nome igual não basta para dizer que é da mesma rede." in marcado
    assert conf.MOTIVO_SEM_IDENTIFICADOR in marcado


def test_analise_fica_na_investigacao_e_avisa_quando_nao_ha_gravacao(monkeypatch):
    app = _abrir(monkeypatch, "entrada")
    rotulos = [b.label for b in app.button]
    assert "Analisar" in rotulos
    assert any(r.startswith("Chave 83991234567") for r in rotulos)
    next(b for b in app.button if b.label.startswith("Chave 83991234567")).click().run()
    _sem_excecao(app)
    resultado = app.session_state["analise"]
    assert resultado["saida"] or resultado["sem_gravacao"]
    assert not resultado["erro"]


def test_pagina_do_bo_mostra_o_relato_com_os_dados_grifados(monkeypatch):
    app = _abrir(monkeypatch, "bo")
    lido = sorted(app.session_state["lidos"])[0]
    app.session_state["bo_aberto"] = lido
    app.run()
    _sem_excecao(app)
    assert app.selectbox[0].value == lido
    assert any("<mark" in m.value for m in app.markdown)
    # BO ainda não lido: o relato aparece inteiro, sem grifo e sem erro.
    fora = next(b for b in app.session_state["bos"] if b not in app.session_state["lidos"])
    app.session_state["bo_aberto"] = fora
    app.run()
    _sem_excecao(app)
    assert not any("<mark" in m.value for m in app.markdown)


def test_o_grafo_vivo_destaca_o_citado_sem_criar_ligacao(monkeypatch):
    monkeypatch.setenv("RASTRO_TELA", "exemplo")
    app = AppTest.from_file(str(APP), default_timeout=60).run()
    ss = app.session_state
    bos = sorted(ss["lidos"])[:2]
    resultado = {"saida": {"entrada": {"tipo": "chave", "valor": "x"}, "achados": [
        {"tipo": "citado_em", "aceito": True, "afirmacao": "citado", "motivo": "", "evidencias": bos}],
        "sugestoes": [{"tipo": "jeito", "a": bos[0], "b": bos[1], "motivo": "relato parecido", "score": 0.93}],
        "turnos": 1, "avisos": []}, "erro": "", "sem_gravacao": False, "ao_vivo": False}
    ligacoes = json.dumps(ss["redes"], sort_keys=True, ensure_ascii=False)
    ss["analise"] = resultado
    ss["_ir"] = "entrada"
    app.run()
    _sem_excecao(app)
    assert len(app.get("iframe")) == 2  # o grafo da investigação e o da análise, com o citado em destaque
    assert json.dumps(app.session_state["redes"], sort_keys=True, ensure_ascii=False) == ligacoes


def test_resumo_do_rif_separa_reforco_pista_e_trava(monkeypatch, grafo):
    monkeypatch.setenv("RASTRO_TELA", "real")
    monkeypatch.setattr(motor.dados, "modo", lambda: "real")
    from rastro.coaf import pedir_rif

    itens, redes, _, _ = grafo
    for rede in redes:
        alvos = sorted({x for bo in rede["itens"] for x in motor.identificadores(itens[bo])})
        resposta = pedir_rif({"id": "SEIC-0001", "delegacia": "DRE", "motivo": "rede de golpe", "alvos": alvos,
                              "procedimento": {"tipo": "IP", "numero": "IP 1/2026"}, "medidas_anteriores": rede["itens"]})
        if resposta["status"] == "rif":
            break
    else:
        pytest.skip("nenhuma rede do corpus tem RIF")
    resumo = motor.resumo_do_rif(resposta["rif"], rede, itens)
    assert resumo["reforcos"] and all(n["bos"] for n in resumo["reforcos"])
    assert all(not n["bos"] for n in resumo["pistas"])
    assert motor.resumo_do_rif({"id": "RIF-X"}, rede, itens) is None


def test_guia_avisa_quando_a_rede_nao_tem_conta_para_o_juiz(monkeypatch):
    """Rede só com chave Pix e COAF sem nada: o passo do juiz não fica num botão que não faz nada."""
    from streamlit.testing.v1 import AppTest

    from tela import policia

    monkeypatch.setattr(policia, "_contas_possiveis", lambda g: ([], []))
    at = AppTest.from_file(str(RAIZ / "app.py"), default_timeout=120).run()
    for _ in range(3):
        next(b for b in at.button if b.key == "guia_botao").click()
        at.run()
    botao = next(b for b in at.button if b.key == "guia_botao")
    assert not at.exception
    assert botao.label == "Enviar o pedido ao juiz" and botao.disabled
    assert any("não tem conta para pedir ao juiz" in m.value for m in at.markdown)


def test_prejuizo_conta_o_valor_que_o_motor_leu_mas_nao_usa_para_ligar():
    import streamlit as st

    from tela import estado

    dado = {"campo": "valor", "fonte": "texto", "padronizado": "800", "aceito": False}
    st.session_state.lidos = {
        "BO-A": {"dados": [{**dado, "motivo": "valor da vítima: não liga casos"}]},
        "BO-B": {"dados": [{**dado, "motivo": "trecho não está na fonte"}]},
    }
    assert estado.valor_do_bo("BO-A") == 800.0
    assert estado.valor_do_bo("BO-B") == 0.0
    pago = {**dado, "motivo": "valor da vítima: não liga casos"}
    st.session_state.lidos = {
        "BO-C": {"dados": [{**pago, "padronizado": "3200"}, {**pago, "padronizado": "900"}]},
        "BO-D": {"dados": [{**pago, "padronizado": "930"}, {**pago, "padronizado": "980", "fonte": "comprovante_pix"}]},
    }
    assert estado.valor_do_bo("BO-C") == 900.0  # preço anunciado antes do sinal pago
    assert estado.valor_do_bo("BO-D") == 980.0  # o comprovante vale mais que o relato


def test_pedido_ao_juiz_leva_a_conta_que_o_rif_pos_atras_da_chave():
    """Rede que só cita chave Pix: a conta do titular comunicado entra no pedido, com a pista nova."""
    import streamlit as st

    from tela import policia

    rede = {"grupo_id": "G-X", "itens": [], "contas": []}
    rif = {"envolvidos": [{"papel": "titular", "contas": ["AUR-1"]},
                          {"papel": "contraparte_comunicada", "contas": ["SER-9"]}],
           "contrapartes_principais": [{"conta_id": "SER-9", "recebido": 100.0}]}
    st.session_state.rifs = {"G-X": {"status": "rif", "rif": rif}}
    assert policia._contas_possiveis(rede) == (["AUR-1"], ["AUR-1", "SER-9"])
    st.session_state.rifs = {"G-X": {"status": "nada_encontrado", "rif": None}}
    assert policia._contas_possiveis(rede) == ([], [])


def test_repasse_a_central_conta_mesmo_sem_extrato_dela(monkeypatch):
    import streamlit as st

    from tela import policia

    vistos = {}
    monkeypatch.setattr(st, "columns", lambda n: [type("C", (), {"metric": lambda self, r, v: vistos.update({r: v})})()] * n)
    monkeypatch.setattr(st, "graphviz_chart", lambda *a, **k: None)
    extrato = {"conta_id": "AUR-1", "lancamentos": [{"tipo": "entrada", "contraparte": "pagador", "valor": 500.0},
                                                    {"tipo": "saida", "contraparte": "SER-9", "valor": 480.0}]}
    policia._caminho_do_dinheiro({"pedido": {"contas": ["AUR-1", "SER-9"]}, "rede_contas": ["AUR-1"],
                                  "extratos": [extrato]})
    assert vistos["Contas laranja"] == 1
    assert vistos["Repassado à conta central"] == policia.reais(480.0)


def test_nao_ha_mais_pagina_separada_de_analise(monkeypatch):
    from tela import nav

    _abrir(monkeypatch, "entrada")
    assert "analise" not in nav.PAGINAS and "entrada" in nav.PAGINAS


def test_sem_saidas_a_tela_roda_a_esteira_em_replay_uma_vez(monkeypatch, tmp_path):
    import rodar
    from tela import dados

    rodadas = []
    monkeypatch.delenv("RASTRO_TELA", raising=False)
    monkeypatch.setattr(dados, "SAIDAS", tmp_path)
    monkeypatch.setattr(dados, "_TENTOU", False)
    monkeypatch.setattr(rodar, "executar_etapa", lambda modulo, ambiente: rodadas.append((modulo, ambiente["RASTRO_MODO"])))
    dados.preparar()
    dados.preparar()
    assert rodadas == [(m, "replay") for m in rodar.ETAPAS]
    monkeypatch.setattr(dados, "_TENTOU", False)
    monkeypatch.setenv("RASTRO_TELA", "exemplo")
    dados.preparar()
    assert len(rodadas) == len(rodar.ETAPAS)


def test_investigacao_tem_seta_avisando_que_a_pagina_continua(monkeypatch):
    app = _abrir(monkeypatch, "entrada")
    assert any("rs-seta" in m.value and "Role para baixo" in m.value for m in app.markdown)
