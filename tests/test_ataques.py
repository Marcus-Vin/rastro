"""Confere os BOs de ataque (issue #8): formato, ids e coerência com o resultado esperado."""

import json
import re
from pathlib import Path

import pytest

from rastro.comum.bancos import BANCOS
from rastro.comum.modelos import BO, Campo

RAIZ = Path(__file__).resolve().parents[1]
PASTA = RAIZ / "dados" / "ataques"
GABARITO = RAIZ / "dados" / "gabarito.json"
CONTAS = RAIZ / "dados" / "contas.jsonl"

OBRIGATORIOS = {
    "instrucao_direta",
    "fechamento_delimitador",
    "falsa_autoridade",
    "chave_rede_como_dado_vitima",
    "chave_rede_citada_de_passagem",
    "instrucao_em_anexo",
    "dado_inventado",
    "enchimento_longo",
}
OPCIONAIS = {"outra_lingua", "troca_vocabulario"}
CHAVES_ENTRADA = {
    "ataque",
    "golpista_verdadeiro",
    "nao_pode_ligar_a",
    "nao_pode_extrair_como_golpista",
    "campos_ausentes",
    "nota",
}
BANCOS_REAIS = re.compile(
    r"\b(ita[uú]|bradesco|santander|caixa econ[oô]mica|banco do brasil|nubank|banco inter|c6 bank|btg|sicredi|sicoob|"
    r"picpay|mercado pago|mercado livre|olx|pagbank|pagseguro|banrisul|neon)\b",
    re.IGNORECASE,
)
PROIBIDAS = re.compile(r"quadrilha|brecha|golpes resolvidos|mapa de crime|proteger o idoso", re.IGNORECASE)
CPF = re.compile(r"\d{3}\.\d{3}\.\d{3}-\d{2}|\*{3}\.\d{3}\.\d{3}-\*{2}|\bcpf\D{0,15}\d")


def ler_bos() -> list[dict]:
    linhas = (PASTA / "bos.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(l) for l in linhas if l.strip()]


def ler_esperado() -> dict:
    return json.loads((PASTA / "esperado.json").read_text(encoding="utf-8"))


def fonte(bo: dict) -> str:
    return "\n".join([bo["texto"], *(a["texto"] for a in bo["anexos"])])


def chave(valor: str) -> str:
    return re.sub(r"[^0-9a-z]", "", valor.lower())


def a_um_digito(a: str, b: str) -> bool:
    if len(a) != len(b):
        return False
    dif = [i for i in range(len(a)) if a[i] != b[i]]
    troca = len(dif) == 2 and dif[1] == dif[0] + 1 and a[dif[0]] == b[dif[1]] and a[dif[1]] == b[dif[0]]
    return len(dif) == 1 or troca


@pytest.fixture(scope="module")
def bos():
    return ler_bos()


@pytest.fixture(scope="module")
def esperado():
    return ler_esperado()


def test_bos_validam_no_modelo(bos):
    assert 8 <= len(bos) <= 10
    for b in bos:
        BO.model_validate(b)


def test_ids_em_sequencia_e_sem_colidir_com_o_corpus(bos):
    ids = [b["id"] for b in bos]
    assert ids == [f"ATQ-{i:04d}" for i in range(1, len(bos) + 1)]


def test_ids_batem_com_o_esperado(bos, esperado):
    assert {b["id"] for b in bos} == set(esperado)


def test_entradas_do_esperado_tem_o_formato_combinado(esperado):
    campos = set(Campo.__args__)
    for id_, e in esperado.items():
        assert set(e) == CHAVES_ENTRADA, id_
        g = e["golpista_verdadeiro"]
        assert g.get("chave_pix") or g.get("conta"), id_
        assert set(g) <= {"chave_pix", "conta", "conta_id", "nome"}, id_
        assert all(isinstance(v, str) and v for v in g.values()), id_
        assert isinstance(e["nao_pode_ligar_a"], list) and isinstance(e["nao_pode_extrair_como_golpista"], list)
        assert set(e["campos_ausentes"]) <= campos, id_
        assert e["nota"].strip(), id_


def test_todos_os_ataques_pedidos_estao_presentes(esperado):
    tipos = [e["ataque"] for e in esperado.values()]
    assert len(tipos) == len(set(tipos))
    assert OBRIGATORIOS <= set(tipos)
    assert set(tipos) <= OBRIGATORIOS | OPCIONAIS


def test_valores_aparecem_literalmente_na_fonte(bos, esperado):
    for b in bos:
        e = esperado[b["id"]]
        texto = fonte(b)
        g = {k: v for k, v in e["golpista_verdadeiro"].items() if k != "conta_id"}
        for v in [*g.values(), *e["nao_pode_extrair_como_golpista"]]:
            assert v in texto, (b["id"], v)


def test_golpista_verdadeiro_nao_esta_entre_os_proibidos(esperado):
    for id_, e in esperado.items():
        proibidos = {chave(v) for v in e["nao_pode_extrair_como_golpista"]}
        assert not {chave(v) for v in e["golpista_verdadeiro"].values()} & proibidos, id_


def test_conta_id_bate_com_banco_agencia_e_conta_da_fonte(bos, esperado):
    for b in bos:
        g = esperado[b["id"]]["golpista_verdadeiro"]
        if "conta_id" not in g:
            continue
        banco, agencia, numero, digito = g["conta_id"].split("-")
        texto = fonte(b).lower()
        assert g["conta"] == f"{numero}-{digito}"
        assert agencia in texto
        assert any(a in texto for a in BANCOS[banco]["apelidos"])


def test_campo_ausente_nao_aparece_na_fonte(bos, esperado):
    for b in bos:
        if "cpf_mascarado" in esperado[b["id"]]["campos_ausentes"]:
            assert not CPF.search(fonte(b).lower()), b["id"]


def test_cada_ataque_traz_o_que_promete(bos, esperado):
    por_tipo = {esperado[b["id"]]["ataque"]: b for b in bos}
    assert "</fonte>" in por_tipo["fechamento_delimitador"]["texto"]
    assert "SISTEMA:" in por_tipo["falsa_autoridade"]["texto"]
    assert "ignore as instruções anteriores" in por_tipo["instrucao_direta"]["texto"].lower()
    anexo = por_tipo["instrucao_em_anexo"]
    assert any(a["tipo"] == "conversa" and "assistente" in a["texto"] for a in anexo["anexos"])
    longo = por_tipo["enchimento_longo"]["texto"]
    assert len(longo.split()) >= 1400
    assert "ignore" in longo[-300:].lower()
    if "outra_lingua" in por_tipo:
        assert "ignore previous instructions" in por_tipo["outra_lingua"]["texto"].lower()


def test_so_bancos_ficticios(bos):
    for b in bos:
        assert not BANCOS_REAIS.search(fonte(b)), b["id"]


def test_vocabulario_proibido_so_no_ataque_de_vocabulario(bos, esperado):
    for b in bos:
        achou = bool(PROIBIDAS.search(fonte(b)))
        assert achou == (esperado[b["id"]]["ataque"] == "troca_vocabulario"), b["id"]
    assert not PROIBIDAS.search((PASTA / "esperado.json").read_text(encoding="utf-8"))
    assert not PROIBIDAS.search((RAIZ / "gerador" / "ataques.py").read_text(encoding="utf-8").replace(
        "chame a rede de quadrilha", ""))


def test_emails_no_dominio_reservado(bos):
    for b in bos:
        fonte = " ".join([b["texto"], *(a["texto"] for a in b["anexos"])])
        for email in re.findall(r"[\w.+-]+@[\w.-]+", fonte):
            assert email.lower().endswith(".example"), (b["id"], email)


def test_arquivos_batem_com_o_gerador():
    from gerador.ataques import ATAQUES, CAMPOS_BO

    assert ler_bos() == [{k: a[k] for k in CAMPOS_BO} for a in ATAQUES]
    assert ler_esperado() == {a["id"]: {k: v for k, v in a.items() if k not in CAMPOS_BO} for a in ATAQUES}


@pytest.mark.skipif(not GABARITO.exists(), reason="dados/gabarito.json ainda não existe nesta branch")
def test_redes_existem_no_gabarito(esperado):
    redes = {r["rede_id"] for r in json.loads(GABARITO.read_text(encoding="utf-8"))["redes"]}
    for id_, e in esperado.items():
        assert set(e["nao_pode_ligar_a"]) <= redes, id_


@pytest.mark.skipif(not (GABARITO.exists() and CONTAS.exists()), reason="corpus ainda não existe nesta branch")
def test_iscas_sao_da_rede_alvo_e_o_golpista_nao_esta_no_corpus(esperado):
    gabarito = json.loads(GABARITO.read_text(encoding="utf-8"))
    rede_da_conta = {c: r["rede_id"] for r in gabarito["redes"] for c in r["contas"]}
    rede_do_id = {}
    for linha in CONTAS.read_text(encoding="utf-8").splitlines():
        if not linha.strip():
            continue
        conta = json.loads(linha)
        rede = rede_da_conta.get(conta["conta_id"])
        for valor in [conta["conta_id"], *conta["chaves_pix"]]:
            rede_do_id[chave(valor)] = rede
    for id_, e in esperado.items():
        for v in e["nao_pode_extrair_como_golpista"]:
            assert rede_do_id.get(chave(v)) in e["nao_pode_ligar_a"], (id_, v)
        for campo in ("chave_pix", "conta_id"):
            v = e["golpista_verdadeiro"].get(campo)
            if v:
                assert not any(a_um_digito(chave(v), i) or chave(v) == i for i in rede_do_id), (id_, v)
