"""RIFs prontos (P1): gerados só do histórico do COAF e iguais ao que o placar simula."""

import ast
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from gerador.rifs import AVISO, montar_rifs, serializar
from placar.placar import buscar_rifs, montar_cruzado, rifs_do_banco, rifs_simulados

RAIZ = Path(__file__).resolve().parents[1]
PASTAS = [p for p in (RAIZ / "dados", RAIZ / "dados" / "exemplo") if (p / "coaf_comunicacoes.jsonl").exists()]
PROIBIDAS = ["quadrilha", "brecha", "golpes resolvidos", "mapa de crime", "proteger o idoso"]


def com(id_, conta, contrapartes=(), chaves=(), periodo=("2026-10-01", "2026-10-10"), creditos=1000.0,
        debitos=990.0, pagadores=5, em="2026-10-12", nome="FULANO DE TAL", cpf="***.111.222-**"):
    return {"id": id_, "banco": conta[:3], "comunicada_em": em, "tipo": "suspeita", "conta_id": conta,
            "titular_nome": nome, "titular_cpf_mascarado": cpf, "chaves_pix": list(chaves),
            "movimentacao": {"periodo": list(periodo), "creditos": creditos, "debitos": debitos,
                             "pagadores_distintos": pagadores},
            "contrapartes": [{"conta_id": c, "enviado": v} for c, v in contrapartes],
            "descricao": f"Descrição da {id_}."}


CENTRAL = "SER-0003-0000001-1"
A, B, C, SOLTA = "AUR-0001-0045123-9", "LIT-0002-0099881-1", "AUR-0004-0000004-4", "LIT-0009-0000009-9"
BASE = [
    com("COM-LIT-0001", B, [(CENTRAL, 700.0)], ["jp.ofertas@mail.example"], em="2026-10-15"),
    com("COM-AUR-0001", A, [(CENTRAL, 900.0), (C, 50.0)], ["83991234567"], periodo=("2026-10-08", "2026-10-19")),
    com("COM-AUR-0002", A, [(CENTRAL, 300.0)], ["83991234567"], periodo=("2026-09-01", "2026-09-05"),
        creditos=500.0, debitos=300.0, pagadores=2, em="2026-09-07"),
    com("COM-SER-0001", CENTRAL, [], periodo=("2026-10-01", "2026-10-30"), em="2026-11-02"),
    com("COM-LIT-0002", SOLTA, [("AUR-0009-0000000-0", 100.0)], em="2026-11-27"),
]


def ler_jsonl(caminho: Path) -> list[dict]:
    return [json.loads(l) for l in caminho.read_text(encoding="utf-8").splitlines() if l.strip()]


def test_um_rif_por_conta_com_ids_e_ordem_estaveis():
    rifs = montar_rifs(BASE)
    assert [r["conta_alvo"] for r in rifs] == sorted({c["conta_id"] for c in BASE})
    assert [r["id"] for r in rifs] == [f"RIF-{n:04d}" for n in range(1, 5)]
    assert montar_rifs(list(reversed(BASE))) == rifs
    assert all(r["pedido_id"] is None and r["destinatario"] is None and r["pre_calculado"] for r in rifs)
    assert {r["produzido_em"] for r in rifs} == {"2026-11-27"}


def test_rif_agrega_as_comunicacoes_e_as_contrapartes_com_de():
    rif = next(r for r in montar_rifs(BASE) if r["conta_alvo"] == A)
    assert rif["comunicacoes"] == ["COM-AUR-0002", "COM-AUR-0001", "COM-SER-0001"]
    assert rif["movimentacao"] == {"periodo": ["2026-09-01", "2026-10-19"], "creditos": 1500.0,
                                   "debitos": 1290.0, "pagadores_distintos": 7}
    assert rif["contrapartes_principais"] == [{"conta_id": CENTRAL, "recebido": 1200.0, "de": [A]},
                                              {"conta_id": C, "recebido": 50.0, "de": [A]}]
    assert [(e["contas"], e["papel"]) for e in rif["envolvidos"]] == [
        ([A], "titular"), ([CENTRAL], "contraparte_comunicada")]
    assert rif["envolvidos"][0]["chaves_pix"] == ["83991234567"]
    assert CENTRAL in rif["narrativa"] and "R$ 1.200,00" in rif["narrativa"]


def test_rif_so_traz_a_conta_alvo_e_as_contrapartes_diretas():
    for rif in montar_rifs(BASE):
        diretas = {cp["conta_id"] for c in BASE if c["conta_id"] == rif["conta_alvo"] for cp in c["contrapartes"]}
        contas = {c for e in rif["envolvidos"] for c in e["contas"]}
        contas |= {cp["conta_id"] for cp in rif["contrapartes_principais"]}
        assert contas <= {rif["conta_alvo"]} | diretas
        donos = {c["id"]: c["conta_id"] for c in BASE}
        assert {donos[i] for i in rif["comunicacoes"]} <= {rif["conta_alvo"]} | diretas
    # a laranja B não aparece no RIF da laranja A, mesmo mandando para a mesma central
    rif_a = next(r for r in montar_rifs(BASE) if r["conta_alvo"] == A)
    assert "COM-LIT-0001" not in rif_a["comunicacoes"]


@pytest.mark.parametrize("pasta", PASTAS, ids=lambda p: p.relative_to(RAIZ).as_posix())
def test_rifs_do_repositorio_batem_com_o_gerador(pasta):
    coms = ler_jsonl(pasta / "coaf_comunicacoes.jsonl")
    esperado = serializar(montar_rifs(coms))
    assert (pasta / "rifs.jsonl").read_text(encoding="utf-8") == esperado
    assert serializar(montar_rifs(coms)) == esperado
    rifs = ler_jsonl(pasta / "rifs.jsonl")
    assert len(rifs) == len({c["conta_id"] for c in coms})


@pytest.mark.parametrize("pasta", PASTAS, ids=lambda p: p.relative_to(RAIZ).as_posix())
def test_todo_rif_tem_aviso_e_nenhuma_palavra_proibida(pasta):
    texto = (pasta / "rifs.jsonl").read_text(encoding="utf-8")
    assert all(r["aviso"] == AVISO for r in ler_jsonl(pasta / "rifs.jsonl"))
    assert not [p for p in PROIBIDAS if p in texto.lower()]


def test_anticircular_gera_so_com_o_historico_do_coaf(tmp_path):
    shutil.copy(RAIZ / "dados" / "coaf_comunicacoes.jsonl", tmp_path / "coaf_comunicacoes.jsonl")
    for _ in range(2):
        subprocess.run([sys.executable, "-m", "gerador.rifs", "--dados", str(tmp_path)], cwd=RAIZ, check=True,
                       capture_output=True)
        assert (tmp_path / "rifs.jsonl").read_bytes() == (RAIZ / "dados" / "rifs.jsonl").read_bytes()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["coaf_comunicacoes.jsonl", "rifs.jsonl"]


def test_gerador_nao_le_o_gabarito_nem_o_mundo():
    arvore = ast.parse((RAIZ / "gerador" / "rifs.py").read_text(encoding="utf-8"))
    importados = {a.name for n in ast.walk(arvore) if isinstance(n, ast.Import) for a in n.names}
    importados |= {n.module for n in ast.walk(arvore) if isinstance(n, ast.ImportFrom)}
    assert importados <= {"argparse", "json", "pathlib"}
    textos = {n.value for n in ast.walk(arvore) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
    arquivos = {t for t in textos if " " not in t and t.endswith((".json", ".jsonl"))}
    assert arquivos == {"coaf_comunicacoes.jsonl", "rifs.jsonl"}


def redes_de_teste(coms: list[dict]) -> tuple[list[dict], dict]:
    """Redes da polícia montadas só com as chaves e contas das comunicações (sem gabarito)."""
    policia, ids = [], {}
    for n, c in enumerate(coms, 1):
        g = f"G-{n}"
        if c.get("chaves_pix") and n % 2:
            policia.append({"grupo_id": g, "itens": [f"BO-{n:04d}"], "contas": []})
            ids[g] = [f"chave:{c['chaves_pix'][0]}"]
        else:
            policia.append({"grupo_id": g, "itens": [f"BO-{n:04d}"], "contas": [c["conta_id"]]})
    for cp in {cp["conta_id"] for c in coms for cp in c["contrapartes"]}:
        n = len(policia) + 1
        policia.append({"grupo_id": f"G-{n}", "itens": [f"BO-{n:04d}"], "contas": [cp]})
    n = len(policia) + 1
    policia.append({"grupo_id": f"G-{n}", "itens": [f"BO-{n:04d}", f"BO-{n + 1:04d}"], "contas": []})
    ids[f"G-{n}"] = ["chave:84999990000", "conta:AUR-0099-0000000-0"]
    return policia, ids


@pytest.mark.parametrize("pasta", PASTAS + ["teste"], ids=lambda p: p if p == "teste" else p.relative_to(RAIZ).as_posix())
def test_paridade_rifs_prontos_e_simulados(pasta):
    coms = BASE if pasta == "teste" else ler_jsonl(pasta / "coaf_comunicacoes.jsonl")
    prontos = montar_rifs(coms) if pasta == "teste" else ler_jsonl(pasta / "rifs.jsonl")
    policia, ids = redes_de_teste(coms)
    simulado = montar_cruzado(policia, [], rifs_simulados(policia, coms, ids))
    assert montar_cruzado(policia, [], buscar_rifs(policia, prontos, ids)) == simulado
    assert any(len(g["itens"]) > 1 for g in simulado)
    # com as contas que o banco comunicou entrando na base
    banco_contas = {coms[0]["conta_id"], "AUR-0077-0000007-7"}
    chaves = {"AUR-0077-0000007-7": ["banco.chave@mail.example"]}
    banco = [{"grupo_id": "G-1", "itens": ["MED-0001", "MED-0002"], "contas": sorted(banco_contas)}]
    policia.append({"grupo_id": "G-X", "itens": ["BO-9998", "BO-9999"], "contas": []})
    ids["G-X"] = ["chave:Banco.Chave@mail.example"]
    base = coms + [{"conta_id": c, "chaves_pix": chaves.get(c, []), "contrapartes": []} for c in sorted(banco_contas)]
    simulado = montar_cruzado(policia, banco, rifs_simulados(policia, base, ids))
    pronto = montar_cruzado(policia, banco, buscar_rifs(policia, prontos + rifs_do_banco(banco_contas, chaves), ids))
    assert pronto == simulado


@pytest.mark.parametrize("pasta", PASTAS, ids=lambda p: p.relative_to(RAIZ).as_posix())
def test_a_chave_do_bo_da_ana_tem_rif_que_aponta_a_conta_central(pasta):
    # O BO da Ana só cita a chave Pix do golpista: o pedido de RIF da rede dela sai só com chaves.
    chave = "83991234567"
    bo_da_ana = next(b for b in ler_jsonl(pasta / "bos.jsonl") if b["id"] == "BO-0001")
    assert chave in "".join(ch for ch in json.dumps(bo_da_ana) if ch.isdigit())
    gabarito = json.loads((pasta / "gabarito.json").read_text(encoding="utf-8"))
    central = next(r["conta_central"] for r in gabarito["redes"] if r["rede_id"] == "R-1")
    do_titular = [r for r in ler_jsonl(pasta / "rifs.jsonl") if chave in r["envolvidos"][0]["chaves_pix"]]
    assert do_titular, "nenhuma comunicação do histórico do COAF traz a chave que o BO da Ana cita"
    assert all(central in {cp["conta_id"] for cp in r["contrapartes_principais"]} for r in do_titular)
