"""Testes do placar (P1): métricas, armadilhas, cruzado e busca exata."""

import json

from placar import busca_exata
from placar.placar import avaliar, calcular, contas_que_bateram, montar_cruzado

GABARITO = {
    "redes": [
        {"rede_id": "R-1", "itens": ["BO-0001", "BO-0002", "MED-0001", "MED-0002"],
         "contas": ["AUR-0001-0045123-9", "LIT-0002-0099881-1"], "conta_central": "SER-0003-0000001-1"},
        {"rede_id": "R-2", "itens": ["BO-0003", "BO-0004"], "contas": ["SER-0003-0012345-6"]},
    ],
    "soltos": ["BO-0005", "MED-0003"],
    "armadilhas": [
        {"tipo": "homonimo", "itens": ["BO-0001", "BO-0005"], "nao_pode_juntar": True},
        {"tipo": "texto_escrivao", "itens": ["BO-0001", "BO-0002", "BO-0003"], "nao_pode_juntar": True},
        {"tipo": "comerciante_honesto", "itens": ["LIT-0002-0031415-9"], "nao_pode_juntar": True},
        {"tipo": "chave_digitada_errada", "itens": ["BO-0001", "BO-0002"], "nao_pode_juntar": False},
    ],
}


def grupos(*listas):
    return [{"grupo_id": f"G-{i}", "itens": itens, "contas": []} for i, itens in enumerate(listas, 1)]


def test_o_proprio_gabarito_da_100_por_cento():
    r = avaliar("teste", grupos(*[x["itens"] for x in GABARITO["redes"]]), GABARITO)
    assert r["acerto"] == 1.0 and r["alcance"] == 1.0
    assert r["fusoes_erradas"] == 0
    assert (r["r1_achadas"], r["r1_total"]) == (4, 4)


def test_r1_conta_vitimas_quando_o_gabarito_traz_o_mapa():
    gabarito = dict(GABARITO, vitimas={"V-1": ["BO-0001", "MED-0001"], "V-2": ["BO-0002"],
                                       "V-3": ["MED-0002"], "V-4": ["BO-0003"], "V-5": ["BO-0004"]})
    r = avaliar("teste", grupos(["BO-0001", "BO-0002"], ["MED-0001", "MED-0002"]), gabarito)
    # 4 itens achados, mas BO-0001 e MED-0001 são a mesma vítima
    assert (r["r1_achadas"], r["r1_total"]) == (3, 3)


def test_juntar_homonimo_e_texto_de_escrivao_conta_como_fusao_errada():
    r = avaliar("teste", grupos(["BO-0001", "BO-0002", "BO-0003", "BO-0005"]), GABARITO)
    # homônimo (0001-0005) + escrivão entre redes (0001-0003, 0002-0003) = 3
    assert r["fusoes_erradas"] == 3
    assert r["acerto"] < 1.0


def test_juntar_dentro_da_mesma_rede_nao_e_fusao_errada():
    r = avaliar("teste", grupos(["BO-0001", "BO-0002"]), GABARITO)
    assert r["fusoes_erradas"] == 0
    assert r["acerto"] == 1.0
    assert r["alcance"] == round(1 / 7, 2)


def test_comerciante_apontado_como_suspeito_conta_como_erro():
    apontadas = {"AUR-0001-0045123-9", "LIT-0002-0031415-9"}
    r = avaliar("banco", grupos(["MED-0001", "MED-0002"]), GABARITO, apontadas)
    assert r["fusoes_erradas"] == 1
    assert r["precisao_contas"] == 0.5


def test_cruzado_une_policia_e_banco_pela_conta_que_bateu():
    policia = [{"grupo_id": "G-1", "itens": ["BO-0001", "BO-0002"], "contas": ["AUR-0001-0045123-9"]}]
    banco = [{"grupo_id": "G-1", "itens": ["MED-0001", "MED-0002"], "contas": ["AUR-0001-0045123-9"]},
             {"grupo_id": "G-2", "itens": ["MED-0003", "MED-0004"], "contas": ["LIT-0002-0031415-9"]}]
    cruzado = montar_cruzado(policia, banco, {"AUR-0001-0045123-9"})
    assert ["BO-0001", "BO-0002", "MED-0001", "MED-0002"] in [g["itens"] for g in cruzado]
    assert ["MED-0003", "MED-0004"] in [g["itens"] for g in cruzado]
    # sem a conta no hub, nada se une
    sem_hub = montar_cruzado(policia, banco, set())
    assert all(len(g["itens"]) == 2 for g in sem_hub)


def test_chave_que_bateu_no_hub_vira_conta():
    hub = {"policia_ve": [{"identificador": "chave:83991234567", "contestacoes": 3}]}
    contas = [{"conta_id": "AUR-0001-0045123-9", "chaves_pix": ["83991234567"]}]
    assert contas_que_bateram(hub, contas, set()) == {"AUR-0001-0045123-9"}


def test_calcular_le_as_saidas_e_projeta(tmp_path):
    (tmp_path / "grupos_policia.json").write_text(json.dumps(
        {"sistema": "policia", "grupos": [{"grupo_id": "G-1", "itens": ["BO-0001", "BO-0002"],
                                           "contas": ["AUR-0001-0045123-9"]}]}), encoding="utf-8")
    (tmp_path / "grupos_banco.json").write_text(json.dumps(
        {"sistema": "banco", "grupos": [{"grupo_id": "G-1", "itens": ["MED-0001", "MED-0002"],
                                         "contas": ["AUR-0001-0045123-9"]}]}), encoding="utf-8")
    placar = calcular(GABARITO, tmp_path, tmp_path)
    por_nome = {s["sistema"]: s for s in placar["sistemas"]}
    assert set(por_nome) == {"policia", "banco", "cruzado"}
    assert por_nome["cruzado"]["alcance"] > por_nome["policia"]["alcance"]
    assert por_nome["cruzado"]["r1_achadas"] == 4
    # 2 dos 5 BOs caíram numa rede certa
    assert placar["projecao"]["fracao_em_redes"] == 0.4
    assert placar["projecao"]["bos_em_redes"] == round(2_260_000 * 0.4)


def test_busca_exata_junta_so_texto_identico():
    bos = [
        {"id": "BO-0001", "texto": "fiz o pix pra chave (83) 99123-4567 do marcos", "anexos": []},
        {"id": "BO-0002", "texto": "mandei 750 no pix (83) 99123-4567", "anexos": []},
        {"id": "BO-0003", "texto": "chave 83 9 9123 4567, banco aurora", "anexos": []},
        {"id": "BO-0004", "texto": "o email era motos.jp@exemplo.com", "anexos": []},
        {"id": "BO-0005", "texto": "", "anexos": [{"tipo": "conversa", "texto": "manda pra motos.jp@exemplo.com"}]},
    ]
    saida = busca_exata.agrupar(bos)
    itens = [g["itens"] for g in saida["grupos"]]
    assert ["BO-0001", "BO-0002"] in itens
    assert ["BO-0004", "BO-0005"] in itens
    # a mesma chave escrita de outro jeito não bate: é o que a busca exata perde
    assert all("BO-0003" not in g for g in itens)


def test_busca_exata_acha_chave_aleatoria_e_conta():
    achados = busca_exata.achados(
        "chave 4f9c2a7e-1b3d-4c8a-9e6f-2d7b8a1c5e30 e banco aurora ag 1 cc 45123-9")
    assert "4f9c2a7e-1b3d-4c8a-9e6f-2d7b8a1c5e30" in achados
    assert any(a.lower().startswith("ag 1 cc 45123-9") for a in achados)
