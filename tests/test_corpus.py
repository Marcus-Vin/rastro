"""Confere o corpus do P1 (dados/exemplo/ e, quando existir, dados/) contra o gabarito e as regras da issue #1."""

import json
import re
from datetime import date, datetime, timedelta
from statistics import median
from pathlib import Path

import pytest

from rastro.comum.bancos import BANCOS
from rastro.comum.modelos import BO, Conta, Contestacao, Extrato, Gabarito

RAIZ = Path(__file__).resolve().parents[1]
DATA_REFERENCIA = date(2026, 11, 28)
PASTAS = [p for p in (RAIZ / "dados" / "exemplo", RAIZ / "dados") if (p / "gabarito.json").exists()]

BANCOS_REAIS = re.compile(
    r"\b(ita[uú]|bradesco|santander|caixa econ[oô]mica|banco do brasil|nubank|banco inter|c6 bank|btg|sicredi|sicoob|"
    r"picpay|mercado pago|mercado livre|olx|pagbank|pagseguro|banrisul|neon)\b",
    re.IGNORECASE,
)
PROIBIDAS = re.compile(r"quadrilha|brecha|golpes resolvidos|mapa de crime|proteger o idoso", re.IGNORECASE)
E2E = re.compile(r"^E(\d{8})(\d{12})[A-Z0-9]{11}$")
E2E_NO_TEXTO = re.compile(r"\bE\d{20}[A-Z0-9]{11}\b")
EMAIL = re.compile(r"[\w.+-]+@[\w.-]+")


def ler_jsonl(caminho: Path) -> list[dict]:
    if not caminho.exists():
        return []
    return [json.loads(l) for l in caminho.read_text(encoding="utf-8").splitlines() if l.strip()]


def sem_texto(pasta: Path) -> list[dict]:
    """Antes do montar.py, as contestações de dados/ vêm só com os campos estruturados."""
    if pasta != RAIZ / "dados":
        return []
    return [dict(m, texto="") for m in ler_jsonl(RAIZ / "gerador" / "saida" / "contestacoes_sem_texto.jsonl")]


@pytest.fixture(params=PASTAS, ids=lambda p: p.relative_to(RAIZ).as_posix())
def corpus(request):
    pasta = request.param
    return {
        "pasta": pasta,
        "bos": ler_jsonl(pasta / "bos.jsonl"),
        "meds": ler_jsonl(pasta / "contestacoes.jsonl") or sem_texto(pasta),
        "contas": ler_jsonl(pasta / "contas.jsonl"),
        "extratos": ler_jsonl(pasta / "extratos.jsonl"),
        "gabarito": json.loads((pasta / "gabarito.json").read_text(encoding="utf-8")),
        "lote": json.loads((pasta / "lote_novo.json").read_text(encoding="utf-8")),
        "coaf": ler_jsonl(pasta / "coaf_comunicacoes.jsonl"),
    }


def textos(c) -> list[str]:
    saida = []
    for b in c["bos"]:
        saida.append(b["texto"])
        saida.extend(a["texto"] for a in b["anexos"])
    saida.extend(m["texto"] for m in c["meds"])
    return saida


def saldo_liquido(lancamentos) -> float:
    return round(sum(l["valor"] if l["tipo"] == "entrada" else -l["valor"] for l in lancamentos), 2)


def repasse_mediano(lancamentos) -> float | None:
    saidas = [datetime.fromisoformat(l["em"]) for l in lancamentos if l["tipo"] == "saida"]
    esperas = []
    for l in lancamentos:
        if l["tipo"] != "entrada":
            continue
        t = datetime.fromisoformat(l["em"])
        depois = [s for s in saidas if s > t]
        if depois:
            esperas.append((min(depois) - t).total_seconds() / 60)
    return median(esperas) if esperas else None


def test_registros_validam_nos_modelos(corpus):
    for b in corpus["bos"]:
        BO.model_validate(b)
    for m in corpus["meds"]:
        Contestacao.model_validate(m)
    for c in corpus["contas"]:
        Conta.model_validate(c)
    for e in corpus["extratos"]:
        Extrato.model_validate(e)
    Gabarito.model_validate(corpus["gabarito"])


def test_ids_unicos(corpus):
    for chave, campo in (("bos", "id"), ("meds", "id"), ("contas", "conta_id"), ("extratos", "conta_id")):
        ids = [r[campo] for r in corpus[chave]]
        assert len(ids) == len(set(ids)), chave
    rec = [m["recuperacao_id"] for m in corpus["meds"]]
    assert len(rec) == len(set(rec))


def test_gabarito_cobre_o_corpus(corpus):
    g = corpus["gabarito"]
    itens = [i for r in g["redes"] for i in r["itens"]] + g["soltos"]
    assert len(itens) == len(set(itens)), "item em mais de uma rede ou em rede e soltos"
    corpus_ids = {b["id"] for b in corpus["bos"]} | {m["id"] for m in corpus["meds"]}
    assert corpus_ids <= set(itens), "item do corpus fora do gabarito"
    if len(corpus_ids) < len(itens):
        pytest.skip(f"corpus incompleto: {len(corpus_ids)} de {len(itens)} textos montados")
    if corpus["bos"]:
        assert set(itens) == corpus_ids
    else:  # textos ainda não montados: só as contestações estão em dados/
        assert {m["id"] for m in corpus["meds"]} == {i for i in itens if i.startswith("MED-")}


def test_mapa_de_vitimas(corpus):
    g = corpus["gabarito"]
    itens_vitimas = [i for itens in g["vitimas"].values() for i in itens]
    assert len(itens_vitimas) == len(set(itens_vitimas)), "item em mais de uma vítima"
    todos = {i for r in g["redes"] for i in r["itens"]} | set(g["soltos"])
    assert set(itens_vitimas) == todos
    rede_de = {i: r["rede_id"] for r in g["redes"] for i in r["itens"]}
    for vid, itens in g["vitimas"].items():
        assert 1 <= len(itens) <= 2, vid
        assert sum(i.startswith("BO-") for i in itens) <= 1 and sum(i.startswith("MED-") for i in itens) <= 1, vid
        assert len({rede_de.get(i, "soltos") for i in itens}) == 1, vid


def test_armadilhas_apontam_coisas_reais(corpus):
    g = corpus["gabarito"]
    conhecidos = {i for r in g["redes"] for i in r["itens"]} | set(g["soltos"]) | {c["conta_id"] for c in corpus["contas"]}
    tipos = {a["tipo"] for a in g["armadilhas"]}
    assert len(tipos) == 8
    for a in g["armadilhas"]:
        assert a["itens"] and set(a["itens"]) <= conhecidos, a
    rede_de = {i: r["rede_id"] for r in g["redes"] for i in r["itens"]}
    for a in g["armadilhas"]:
        if a["nao_pode_juntar"]:
            redes = [rede_de[i] for i in a["itens"] if i in rede_de]
            assert len(redes) == len(set(redes)), f"armadilha {a['tipo']} com dois itens da mesma rede"


def test_contas_e_extratos(corpus):
    g = corpus["gabarito"]
    contas = {c["conta_id"] for c in corpus["contas"]}
    assert contas == {e["conta_id"] for e in corpus["extratos"]}
    das_redes = {c for r in g["redes"] for c in r["contas"]}
    assert das_redes <= contas
    assert set(g["contas_honestas"]) == contas - das_redes
    for m in corpus["meds"]:
        assert m["conta_recebedora"] in contas


def test_conta_central_so_nos_extratos(corpus):
    centrais = {r["conta_central"] for r in corpus["gabarito"]["redes"]}
    contas = {c["conta_id"] for c in corpus["contas"]}
    assert not centrais & contas
    assert not centrais & {m["conta_recebedora"] for m in corpus["meds"]}
    for t in textos(corpus):
        for central in centrais:
            _, ag, cc, dv = central.split("-")
            assert central not in t and f"{cc}-{dv}" not in t and f"{cc.lstrip('0')}-{dv}" not in t
    por_conta = {e["conta_id"]: e["lancamentos"] for e in corpus["extratos"]}
    for r in corpus["gabarito"]["redes"]:
        for c in r["contas"]:
            assert any(l["tipo"] == "saida" and l["contraparte"] == r["conta_central"] for l in por_conta[c])


def test_e2e_bate_com_extrato(corpus):
    ispbs = {b["ispb"] for b in BANCOS.values()}
    entradas = {
        (e["conta_id"], l["e2e"]) for e in corpus["extratos"] for l in e["lancamentos"] if l["tipo"] == "entrada"
    }
    for m in corpus["meds"]:
        achou = E2E.match(m["e2e"])
        assert achou and achou.group(1) in ispbs, m["e2e"]
        assert achou.group(2) == re.sub(r"\D", "", m["pago_em"])
        assert (m["conta_recebedora"], m["e2e"]) in entradas


def test_laranjas_repassam_rapido(corpus):
    por_conta = {e["conta_id"]: e["lancamentos"] for e in corpus["extratos"]}
    for r in corpus["gabarito"]["redes"]:
        for c in r["contas"]:
            ls = por_conta[c]
            assert all(l["contraparte"] == r["conta_central"] for l in ls if l["tipo"] == "saida"), c
            for l in ls:
                if l["tipo"] != "entrada":
                    continue
                t = datetime.fromisoformat(l["em"])
                saidas = [datetime.fromisoformat(s["em"]) for s in ls if s["tipo"] == "saida"]
                assert any(0 < (s - t).total_seconds() / 60 <= 10 for s in saidas), (c, l)


def test_contas_batem_com_os_extratos(corpus):
    por_conta = {e["conta_id"]: e["lancamentos"] for e in corpus["extratos"]}
    inicio_30d = datetime.combine(DATA_REFERENCIA - timedelta(days=30), datetime.min.time())
    for c in corpus["contas"]:
        ls = por_conta[c["conta_id"]]
        entradas_30d = [l for l in ls if l["tipo"] == "entrada" and datetime.fromisoformat(l["em"]) >= inicio_30d]
        assert c["pagadores_distintos_30d"] == len(entradas_30d), c["conta_id"]
        assert c["repasse_mediano_min"] == pytest.approx(repasse_mediano(ls), abs=0.5), c["conta_id"]
        assert all(l["em"][:10] >= c["aberta_em"] for l in ls), c["conta_id"]
        if date.fromisoformat(c["aberta_em"]) > DATA_REFERENCIA - timedelta(days=730):
            # conta com menos de 2 anos: o extrato cobre a vida toda dela
            assert c["saldo_atual"] == pytest.approx(saldo_liquido(ls)), c["conta_id"]


def test_e2e_dos_comprovantes_no_extrato(corpus):
    entradas = {l["e2e"] for e in corpus["extratos"] for l in e["lancamentos"] if l["tipo"] == "entrada"}
    for b in corpus["bos"]:
        for a in b["anexos"]:
            for e2e in E2E_NO_TEXTO.findall(a["texto"]):
                assert e2e in entradas, (b["id"], e2e)


def test_bo_registrado_ate_10_dias_do_pagamento(corpus):
    pago_med = {m["id"]: datetime.fromisoformat(m["pago_em"]).date() for m in corpus["meds"]}
    vitima_de = {i: itens for itens in corpus["gabarito"]["vitimas"].values() for i in itens}
    for b in corpus["bos"]:
        datas = [datetime.strptime(e[9:17], "%Y%m%d").date() for a in b["anexos"] for e in E2E_NO_TEXTO.findall(a["texto"])]
        datas += [pago_med[i] for i in vitima_de[b["id"]] if i in pago_med]
        for pago in datas:
            assert 0 <= (date.fromisoformat(b["registrado_em"]) - pago).days <= 10, b["id"]


def test_comunicacoes_ao_coaf(corpus):
    coms = corpus["coaf"]
    if not coms:
        pytest.skip("sem coaf_comunicacoes.jsonl nesta pasta")
    assert len({c["id"] for c in coms}) == len(coms)
    assert "e2e" not in json.dumps(coms), "a comunicação traz a movimentação agregada, sem E2E"
    por_conta = {e["conta_id"]: e["lancamentos"] for e in corpus["extratos"]}
    for c in coms:
        assert re.fullmatch(rf"COM-{c['banco']}-\d{{4}}", c["id"]) and c["conta_id"].startswith(c["banco"] + "-"), c["id"]
        ini, fim = c["movimentacao"]["periodo"]
        assert ini <= fim <= c["comunicada_em"] <= DATA_REFERENCIA.isoformat(), c["id"]
        if c["conta_id"] not in por_conta:
            continue
        ls = [l for l in por_conta[c["conta_id"]] if ini <= l["em"][:10] <= fim]
        mov = c["movimentacao"]
        assert mov["creditos"] == pytest.approx(sum(l["valor"] for l in ls if l["tipo"] == "entrada")), c["id"]
        assert mov["debitos"] == pytest.approx(sum(l["valor"] for l in ls if l["tipo"] == "saida")), c["id"]
        assert mov["pagadores_distintos"] == sum(l["tipo"] == "entrada" for l in ls), c["id"]
        for cp in c["contrapartes"]:
            enviado = sum(l["valor"] for l in ls if l["tipo"] == "saida" and l["contraparte"] == cp["conta_id"])
            assert cp["enviado"] == pytest.approx(enviado), (c["id"], cp["conta_id"])
    r1 = next(r for r in corpus["gabarito"]["redes"] if r["rede_id"] == "R-1")
    apontam_central = [
        c for c in coms if c["conta_id"] in r1["contas"] and r1["conta_central"] in {cp["conta_id"] for cp in c["contrapartes"]}
    ]
    assert apontam_central, "o RIF da rede da Ana tem que poder chegar à conta central"


def test_comunicacoes_trazem_as_chaves_da_conta(corpus):
    coms = corpus["coaf"]
    if not coms:
        pytest.skip("sem coaf_comunicacoes.jsonl nesta pasta")
    chaves = {c["conta_id"]: set(c["chaves_pix"]) for c in corpus["contas"]}
    for c in coms:
        assert isinstance(c.get("chaves_pix"), list), c["id"]
        assert set(c["chaves_pix"]) <= chaves.get(c["conta_id"], set()), c["id"]


def test_marcacoes_sozinhas_nao_acham_a_r1(corpus):
    marcas = {c["conta_id"]: c.get("marcacoes_fraude", 0) for c in corpus["contas"]}
    r1 = next(r for r in corpus["gabarito"]["redes"] if r["rede_id"] == "R-1")
    assert not all(marcas[c] > 0 for c in r1["contas"])


def test_prazo_e_status_das_contestacoes(corpus):
    for m in corpus["meds"]:
        aberta = datetime.fromisoformat(m["aberta_em"])
        pago = datetime.fromisoformat(m["pago_em"])
        assert pago <= aberta and (aberta - pago).days <= 80, m["id"]
        recente = datetime.combine(DATA_REFERENCIA, datetime.min.time()) - aberta < timedelta(days=7)
        assert (m["status"] == "em_analise") == recente, m["id"]
        assert m["status"] in {"em_analise", "aprovada", "rejeitada"}
        assert len(m["texto"]) <= 2000


def test_lote_novo(corpus):
    bos = {b["id"]: b for b in corpus["bos"]}
    assert "BO-0001" in corpus["lote"]
    if bos:
        for i in (i for i in corpus["lote"] if i in bos):
            assert bos[i]["registrado_em"] in {"2026-11-27", "2026-11-28"}, i


def test_sem_banco_real_nem_palavra_proibida(corpus):
    tudo = list(textos(corpus))
    tudo += [json.dumps(c, ensure_ascii=False) for c in corpus["contas"]]
    tudo += [json.dumps(c, ensure_ascii=False) for c in corpus["coaf"]]
    tudo.append(json.dumps(corpus["gabarito"], ensure_ascii=False))
    for t in tudo:
        assert not BANCOS_REAIS.search(t), t
        assert not PROIBIDAS.search(t), t
        for email in EMAIL.findall(t):
            assert email.lower().endswith(".example"), f"e-mail fora do domínio reservado: {email}"
    nomes = {b["nome"] for b in BANCOS.values()}
    assert {c["banco"] for c in corpus["contas"]} <= nomes


def falhas_da_auditoria(secao, pasta: Path) -> list[str]:
    from placar.auditoria import Relatorio, carregar

    r = Relatorio()
    secao(r, carregar(pasta))
    return [msg for nivel, msg in r.linhas if nivel == "FALHA"]


def test_coerencia_entre_arquivos(corpus):
    """BO e contestação da mesma vítima, comprovante e extrato, e o formato das contas e das chaves."""
    from placar.auditoria import auditar_coerencia

    assert falhas_da_auditoria(auditar_coerencia, corpus["pasta"]) == []


def test_armadilhas_existem_no_texto_e_nos_sinais(corpus):
    from placar.auditoria import auditar_armadilhas

    assert falhas_da_auditoria(auditar_armadilhas, corpus["pasta"]) == []


def test_nenhuma_chave_ou_conta_do_golpista_em_dois_grupos(corpus):
    from placar.auditoria import carregar, colisoes, ids_do_golpista

    c = carregar(corpus["pasta"])
    assert colisoes(c, {i: ids_do_golpista(c, i) for i in c.por_id}) == []


def test_dados_batem_com_o_gerador(tmp_path, monkeypatch):
    """dados/, as fichas e as contestações sem texto são o que o gerador produz hoje: nada editado à mão."""
    from gerador import montar, mundo

    if not (RAIZ / "dados" / "bos.jsonl").exists():
        pytest.skip("corpus ainda não montado")
    m = mundo.Mundo().montar()
    for f in mundo.fichas(m):
        assert json.loads((mundo.FICHAS / f"{f['id']}.json").read_text(encoding="utf-8")) == f, f["id"]
    mundo.escrever_jsonl(tmp_path / "contestacoes_sem_texto.jsonl", mundo.contestacoes_sem_texto(m))
    assert (tmp_path / "contestacoes_sem_texto.jsonl").read_text(encoding="utf-8") == \
        montar.SEM_TEXTO.read_text(encoding="utf-8")
    mundo.escrever_jsonl(tmp_path / "contas.jsonl", mundo.contas_publicas(m))
    mundo.escrever_jsonl(tmp_path / "extratos.jsonl", mundo.extratos(m))
    mundo.escrever_json(tmp_path / "gabarito.json", mundo.gabarito(m))
    mundo.escrever_json(tmp_path / "lote_novo.json", m.lote)
    mundo.escrever_jsonl(tmp_path / "coaf_comunicacoes.jsonl", mundo.comunicacoes_coaf(m))
    monkeypatch.setattr(montar, "DADOS", tmp_path)
    assert montar.montar(), "o montar recusou algum texto"
    for nome in ("contas.jsonl", "extratos.jsonl", "gabarito.json", "lote_novo.json", "coaf_comunicacoes.jsonl",
                 "bos.jsonl", "contestacoes.jsonl"):
        assert (tmp_path / nome).read_text(encoding="utf-8") == (RAIZ / "dados" / nome).read_text(encoding="utf-8"), nome


def test_textos_trazem_as_formas_da_ficha():
    from gerador.montar import FICHAS, problemas

    bos = {b["id"]: b for b in ler_jsonl(RAIZ / "dados" / "bos.jsonl")}
    meds = {m["id"]: m for m in ler_jsonl(RAIZ / "dados" / "contestacoes.jsonl")}
    if not bos and not meds:
        pytest.skip("textos ainda não montados")
    for i, reg in {**bos, **meds}.items():
        ficha = json.loads((FICHAS / f"{i}.json").read_text(encoding="utf-8"))
        texto = reg["texto"]
        if ficha.get("paragrafo_escrivao"):
            texto = texto.removesuffix(" " + ficha["paragrafo_escrivao"])
        assert problemas(texto, list(ficha["formas_obrigatorias"].values()), ficha["permitidos"]) == [], i


def test_montar_recusa_identificador_fora_da_ficha():
    from gerador.montar import problemas

    permitidos = {"chave": ["83991234567"], "conta": ["AUR-0001-0045123-9"], "cpf": ["***.123.456-**"]}
    assert problemas("pix (83) 99123-4567 banco aurora", ["(83) 99123-4567"], permitidos) == []
    assert problemas("pix 83 99999-0000", ["(83) 99123-4567"], permitidos)
    assert problemas("pix (83) 99123-4567 e golpista@mail.com", [], permitidos)
    assert problemas("ag 1 cc 45123-9", [], permitidos) == []
    assert problemas("ag 1 cc 45124-9", [], permitidos)
    assert problemas("paguei R$ 8000", ["R$ 800"], permitidos)
    assert problemas("paguei R$ 800,50", ["R$ 800"], permitidos)
    assert problemas("paguei R$ 800.", ["R$ 800"], permitidos) == []
    assert problemas("chave(83) 99123-4567", ["(83) 99123-4567"], permitidos) == []
    assert problemas("central +55 (11) 3090-4412", [], dict(permitidos, central_feiraja=["(11) 3090-4412"])) == []


def test_montar_confere_banco_e_agencia_da_conta():
    from gerador.montar import problemas

    permitidos = {"conta": ["AUR-0001-0045123-9"]}
    for certo in ["banco aurora ag 1 cc 45123-9", "agência 0001 conta 0045123-9", "Agência: 0001 Conta: 0045123-9",
                  "AUR-0001-0045123-9", "conta 45123-9"]:
        assert problemas(certo, [], permitidos) == [], certo
    for errado in ["Banco Aurora ag 99 cc 45123-9", "bco litoral ag 1 cc 45123-9", "AUR-0002-0045123-9", "conta 45123-8"]:
        assert problemas(errado, [], permitidos), errado
