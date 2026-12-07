"""Cofre e log do P3: assinatura do juiz, contas permitidas e cadeia de hash."""

import json

import pytest

from rastro.hub import cofre, log

LARANJA, CENTRAL, ALHEIA = "AUR-0001-0000001-1", "SER-0015-0000002-2", "LIT-0002-0000003-3"


@pytest.fixture(autouse=True)
def pastas(tmp_path, monkeypatch):
    extratos = [
        {"conta_id": LARANJA, "lancamentos": [
            {"em": "2026-11-07T19:23", "tipo": "entrada", "valor": 980.0, "contraparte": "pagador", "e2e": "E1"},
            {"em": "2026-11-07T19:31", "tipo": "saida", "valor": 980.0, "contraparte": CENTRAL, "e2e": None}]},
        {"conta_id": CENTRAL, "lancamentos": [
            {"em": "2026-11-07T19:31", "tipo": "entrada", "valor": 980.0, "contraparte": LARANJA, "e2e": None}]},
        {"conta_id": ALHEIA, "lancamentos": []},
    ]
    arquivo = tmp_path / "dados" / "extratos.jsonl"
    arquivo.parent.mkdir()
    arquivo.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in extratos), encoding="utf-8")
    monkeypatch.setattr(cofre, "EXTRATOS", arquivo)
    monkeypatch.setattr(cofre, "CHAVE_JUIZ", tmp_path / "segredos" / "juiz_ed25519.pem")
    monkeypatch.setattr(log, "ARQUIVO", tmp_path / "saidas" / "log.jsonl")
    return tmp_path


def _assinado(contas=(LARANJA, CENTRAL)):
    return cofre.assinar(cofre.criar_pedido("IP G-1/2026", list(contas), "rede G-1: contas da rede e do RIF"))


def _acoes():
    return [(e["ator"], e["acao"]) for e in log.ler()]


# ---------------- Cofre ----------------

def test_pedido_assinado_abre_so_as_contas_pedidas():
    extratos = cofre.abrir(_assinado(), [LARANJA, CENTRAL, ALHEIA])
    assert [e["conta_id"] for e in extratos] == [LARANJA, CENTRAL]
    assert extratos[0]["lancamentos"][1]["contraparte"] == CENTRAL
    assert _acoes() == [("juiz", "pedido_assinado"), ("cofre", "cofre_aberto")]


def test_pedido_sem_assinatura_nao_abre():
    pedido = cofre.criar_pedido("IP G-1/2026", [LARANJA], "rede G-1")
    with pytest.raises(cofre.CofreRecusado, match="assinatura"):
        cofre.abrir(pedido, [LARANJA])


@pytest.mark.parametrize("assinatura", ["", "00" * 64, "não é hex", None, 7])
def test_assinatura_invalida_nao_abre(assinatura):
    pedido = _assinado()
    pedido["assinatura"] = assinatura
    with pytest.raises(cofre.CofreRecusado, match="assinatura"):
        cofre.abrir(pedido, [LARANJA, CENTRAL])
    assert _acoes()[-1] == ("cofre", "recusa")


def test_assinatura_de_outra_chave_nao_abre(pastas, monkeypatch):
    """Quem assina com chave própria e a manda dentro do pedido não passa: vale a chave de segredos/."""
    forjado = _assinado()
    monkeypatch.setattr(cofre, "CHAVE_JUIZ", pastas / "segredos" / "juiz_verdadeiro.pem")
    cofre.assinar(cofre.criar_pedido("IP G-9/2026", [ALHEIA], "outro pedido"))
    with pytest.raises(cofre.CofreRecusado, match="assinatura"):
        cofre.abrir(forjado, [LARANJA, CENTRAL])


def test_sem_chave_do_juiz_o_cofre_nao_abre_nem_cria_chave():
    pedido = cofre.criar_pedido("IP G-1/2026", [LARANJA], "rede G-1")
    pedido["assinatura"] = "00" * 64
    with pytest.raises(cofre.CofreRecusado):
        cofre.abrir(pedido, [LARANJA])
    assert not cofre.CHAVE_JUIZ.exists()


@pytest.mark.parametrize("campo, valor", [
    ("contas", [LARANJA, CENTRAL, ALHEIA]), ("contas", [ALHEIA]), ("inquerito", "IP G-2/2026"),
    ("motivo", "outro motivo"), ("criado_em", "2020-01-01T00:00:00"), ("extra", "campo novo")])
def test_pedido_alterado_depois_de_assinado_nao_abre(campo, valor):
    pedido = _assinado()
    pedido[campo] = valor
    with pytest.raises(cofre.CofreRecusado, match="alterado"):
        cofre.abrir(pedido, [LARANJA, CENTRAL, ALHEIA])


def test_conta_fora_das_permitidas_nao_sai():
    pedido = _assinado([LARANJA, ALHEIA])
    with pytest.raises(cofre.CofreRecusado, match=ALHEIA) as recusa:
        cofre.abrir(pedido, [LARANJA, CENTRAL])
    assert LARANJA not in str(recusa.value)
    assert _acoes()[-1] == ("cofre", "recusa")


@pytest.mark.parametrize("permitidas", [[], None])
def test_sem_contas_permitidas_nada_sai(permitidas):
    with pytest.raises(cofre.CofreRecusado, match="fora da rede"):
        cofre.abrir(_assinado(), permitidas)


def test_conta_permitida_mas_nao_pedida_nao_sai():
    extratos = cofre.abrir(_assinado([LARANJA]), [LARANJA, CENTRAL, ALHEIA])
    assert [e["conta_id"] for e in extratos] == [LARANJA]


@pytest.mark.parametrize("inquerito, contas, motivo", [
    ("", [LARANJA], "rede G-1"), ("IP G-1/2026", [], "rede G-1"), ("IP G-1/2026", [LARANJA], " "),
    ("IP G-1/2026", LARANJA, "rede G-1"), ("IP G-1/2026", [LARANJA, ""], "rede G-1")])
def test_pedido_generico_e_recusado_ja_na_criacao(inquerito, contas, motivo):
    with pytest.raises(cofre.CofreRecusado):
        cofre.criar_pedido(inquerito, contas, motivo)


def test_chave_do_juiz_e_criada_uma_vez_em_segredos():
    primeiro = _assinado()
    pem = cofre.CHAVE_JUIZ.read_bytes()
    segundo = _assinado()
    assert cofre.CHAVE_JUIZ.read_bytes() == pem
    assert primeiro["chave_publica"] == segundo["chave_publica"]
    assert cofre.CHAVE_JUIZ.parent.name == "segredos"


def test_assinar_nao_muda_o_pedido_original():
    pedido = cofre.criar_pedido("IP G-1/2026", [LARANJA], "rede G-1")
    copia = json.loads(json.dumps(pedido))
    cofre.assinar(pedido)
    assert pedido == copia


def test_segredos_fica_fora_do_git():
    assert "segredos/" in (cofre.RAIZ / ".gitignore").read_text(encoding="utf-8").split()



# ---------------- Log ----------------

def _tres_eventos():
    log.registrar("policia", "pedido_criado", "PED-001: 2 contas")
    log.registrar("juiz", "pedido_assinado", "PED-001: 2 contas")
    return log.registrar("cofre", "cofre_aberto", "PED-001: ação com acento")


def test_log_encadeia_os_eventos_no_formato_combinado():
    ultimo = _tres_eventos()
    eventos = log.ler()
    assert [e["seq"] for e in eventos] == [1, 2, 3] and eventos[-1] == ultimo
    assert set(ultimo) == {"seq", "em", "ator", "acao", "detalhe", "hash_anterior", "hash"}
    assert eventos[0]["hash_anterior"] == "0" * 64
    assert [e["hash_anterior"] for e in eventos[1:]] == [e["hash"] for e in eventos[:-1]]
    assert "ação com acento" in log.ARQUIVO.read_text(encoding="utf-8")
    assert log.verificar() == {"ok": True, "primeiro_adulterado": None}


def test_hash_e_o_do_escopo():
    import hashlib
    evento = log.registrar("policia", "pedido_criado", "ação")
    sem_hash = {k: v for k, v in evento.items() if k != "hash"}
    canonico = json.dumps(sem_hash, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    assert evento["hash"] == hashlib.sha256(canonico.encode("utf-8")).hexdigest()


@pytest.mark.parametrize("separador", ["\u2028", "\u2029", "\x85", "\x0b", "\x0c", "\x1c", "\r", "\n", "\r\n"])
def test_separador_de_linha_colado_no_detalhe_nao_parte_o_evento(separador):
    log.registrar("policia", "pedido_criado", f"IP G-1{separador}2026: 2 contas")
    log.registrar("juiz", "pedido_assinado", "segundo evento")
    eventos = log.ler()
    assert [e["seq"] for e in eventos] == [1, 2]
    assert eventos[0]["detalhe"] == f"IP G-1{separador}2026: 2 contas"
    assert log.verificar()["ok"]


def test_log_vazio_esta_integro():
    assert log.ler() == [] and log.verificar()["ok"]


def _regravar(eventos):
    log.ARQUIVO.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in eventos), encoding="utf-8")


@pytest.mark.parametrize("campo, valor", [("detalhe", "PED-001: 9 contas"), ("ator", "ninguem"),
                                           ("em", "2020-01-01T00:00:00"), ("hash", "f" * 64)])
def test_evento_adulterado_e_apontado(campo, valor):
    _tres_eventos()
    eventos = log.ler()
    eventos[1][campo] = valor
    _regravar(eventos)
    assert log.verificar() == {"ok": False, "primeiro_adulterado": 2}


def test_adulteracao_com_hash_recalculado_quebra_o_elo_seguinte():
    _tres_eventos()
    eventos = log.ler()
    eventos[1]["detalhe"] = "PED-001: 9 contas"
    eventos[1]["hash"] = log.hash_evento(eventos[1])
    _regravar(eventos)
    assert log.verificar() == {"ok": False, "primeiro_adulterado": 3}


def test_evento_removido_do_meio_ou_do_comeco_e_apontado():
    _tres_eventos()
    eventos = log.ler()
    _regravar([eventos[0], eventos[2]])
    assert log.verificar() == {"ok": False, "primeiro_adulterado": 2}
    _regravar(eventos[1:])
    assert log.verificar() == {"ok": False, "primeiro_adulterado": 1}


def test_linha_corrompida_e_apontada():
    _tres_eventos()
    linhas = log.ARQUIVO.read_text(encoding="utf-8").splitlines()
    linhas[1] = linhas[1][:40]
    log.ARQUIVO.write_text("\n".join(linhas) + "\n", encoding="utf-8")
    assert log.verificar() == {"ok": False, "primeiro_adulterado": 2}


def test_log_do_exemplo_da_tela_confere_com_o_verificador_real():
    exemplo = cofre.RAIZ / "saidas" / "exemplo" / "log.jsonl"
    eventos = [json.loads(x) for x in exemplo.read_text(encoding="utf-8").splitlines() if x.strip()]
    assert log.verificar_eventos(eventos)["ok"]


# ---------------- Tela ligada ao cofre e ao log reais ----------------

def test_tela_no_modo_real_usa_o_cofre_e_o_log_do_bloco(monkeypatch):
    from tela import motor
    monkeypatch.setenv("RASTRO_TELA", "real")
    assert motor.origem("rastro.hub.cofre", "abrir") == motor.origem("rastro.hub.log", "registrar") == "bloco do time"

    pedido = motor.criar_pedido("IP G-1/2026", [LARANJA, CENTRAL], "rede G-1: 2 contas da rede e do RIF")
    motor.registrar("policia", "pedido_criado", "PED-001: 2 contas da rede G-1")
    assinado = motor.assinar(pedido)
    assert motor.registrar("juiz", "pedido_assinado", "PED-001: 2 contas") is None
    extratos = motor.abrir(assinado, [LARANJA, CENTRAL])
    assert motor.registrar("cofre", "cofre_aberto", "PED-001: 2 contas") is None
    assert [e["conta_id"] for e in extratos] == [LARANJA, CENTRAL]

    alterado = {**assinado, "contas": assinado["contas"] + [ALHEIA]}
    with pytest.raises(motor.CofreRecusado, match="alterado"):
        motor.abrir(alterado, [LARANJA, CENTRAL])
    with pytest.raises(motor.CofreRecusado, match="fora da rede"):
        motor.abrir(assinado, [LARANJA])

    eventos = motor.ler_log()
    assert [(e["ator"], e["acao"]) for e in eventos] == [
        ("policia", "pedido_criado"), ("juiz", "pedido_assinado"), ("cofre", "cofre_aberto"),
        ("cofre", "recusa"), ("cofre", "recusa")]
    assert motor.verificar_cadeia(eventos)["ok"]
    eventos[1]["detalhe"] += " (alterado)"
    assert motor.verificar_cadeia(eventos) == {"ok": False, "primeiro_adulterado": 2}


def test_tela_no_modo_exemplo_nao_toca_no_cofre_nem_no_log_reais(monkeypatch):
    from tela import motor
    monkeypatch.setenv("RASTRO_TELA", "exemplo")
    monkeypatch.setattr(motor.st, "session_state", {})
    assert motor.origem("rastro.hub.cofre", "abrir") == motor.origem("rastro.hub.log", "registrar") == "exemplo da tela"
    assinado = motor.assinar(motor.criar_pedido("IP G-1/2026", [LARANJA], "rede G-1"))
    assert motor.registrar("juiz", "pedido_assinado", "PED-001: 1 conta")["seq"] >= 1
    with pytest.raises(motor.CofreRecusado):
        motor.abrir({**assinado, "contas": [LARANJA, ALHEIA]}, [LARANJA])
    assert not cofre.CHAVE_JUIZ.exists() and not log.ARQUIVO.exists()


def test_inquerito_so_com_espacos_vira_o_padrao_e_nao_derruba_o_envio(monkeypatch):
    from tela import motor, policia

    class Sessao(dict):
        __getattr__ = dict.get

    monkeypatch.setenv("RASTRO_TELA", "real")
    ss = Sessao(pedidos=[], rifs={}, lidos={}, **{"inq_G-1": "   "})
    monkeypatch.setattr(policia.st, "session_state", ss)
    monkeypatch.setattr(policia.estado, "avisar", lambda texto: None)
    monkeypatch.setattr(policia.estado, "resumo", lambda g: {"vitimas": 2, "prejuizo": 100.0})
    policia.enviar_ao_juiz({"grupo_id": "G-1", "itens": [], "contas": [LARANJA]})
    assert ss.pedidos[0]["pedido"]["inquerito"] == "IP G-1/2026"
    assert motor.ler_log()[-1]["acao"] == "pedido_criado"
