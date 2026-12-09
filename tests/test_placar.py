"""Testes do placar (P1): métricas, armadilhas, polícia + RIF e busca exata."""

import json
from pathlib import Path

from gerador.rifs import montar_rifs, serializar
from placar import busca_exata
from placar.placar import (_chave_minima, avaliar, buscar_rifs, calcular, contar_bos_em_rede_certa,
                           contas_do_rif, fracao_bos_em_rede_certa, montar_cruzado, rifs_simulados)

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


def test_bo_e_contestacao_da_mesma_vitima_solta_nao_contam_no_acerto():
    gabarito = dict(GABARITO, soltos=["BO-0005", "MED-0003", "BO-0006"],
                    vitimas={"V-9": ["BO-0005", "MED-0003"], "V-10": ["BO-0006"]})
    so_a_mesma_pessoa = avaliar("teste", grupos(["BO-0005", "MED-0003"]), gabarito)
    assert so_a_mesma_pessoa["acerto"] is None and so_a_mesma_pessoa["fusoes_erradas"] == 0
    com_a_rede = avaliar("teste", grupos(["BO-0001", "BO-0002"], ["BO-0005", "MED-0003"]), gabarito)
    assert com_a_rede["acerto"] == 1.0
    # duas vítimas soltas diferentes continuam sendo erro
    assert avaliar("teste", grupos(["BO-0005", "BO-0006"]), gabarito)["acerto"] == 0.0


def test_comerciante_apontado_como_suspeito_conta_como_erro():
    apontadas = {"AUR-0001-0045123-9", "LIT-0002-0031415-9"}
    r = avaliar("banco", grupos(["MED-0001", "MED-0002"]), GABARITO, apontadas)
    assert r["fusoes_erradas"] == 1
    assert r["precisao_contas"] == 0.5


CENTRAL = "SER-0003-0000001-1"
COMUNICACOES = [
    {"conta_id": "AUR-0001-0045123-9", "contrapartes": [{"conta_id": CENTRAL, "enviado": 900.0}]},
    {"conta_id": "LIT-0002-0099881-1", "contrapartes": [{"conta_id": CENTRAL, "enviado": 700.0}]},
]


def test_rif_liga_duas_partes_da_rede_pela_conta_central():
    # a polícia achou a R-1 em dois pedaços, cada um com uma laranja
    policia = [{"grupo_id": "G-1", "itens": ["BO-0001"], "contas": ["AUR-0001-0045123-9"]},
               {"grupo_id": "G-2", "itens": ["BO-0002"], "contas": ["LIT-0002-0099881-1"]}]
    rifs = rifs_simulados(policia, COMUNICACOES)
    assert all(CENTRAL in contas_do_rif(r) for r in rifs)
    cruzado = montar_cruzado(policia, [], rifs)
    assert [g["itens"] for g in cruzado] == [["BO-0001", "BO-0002"]]
    assert CENTRAL in cruzado[0]["contas"]


def test_sem_comunicacao_o_coaf_nao_acha_nada():
    policia = [{"grupo_id": "G-1", "itens": ["BO-0003", "BO-0004"], "contas": ["SER-0003-0012345-6"]}]
    assert rifs_simulados(policia, COMUNICACOES) == []


def test_rif_traz_o_grupo_do_banco_e_rif_sem_pedido_e_ignorado():
    policia = [{"grupo_id": "G-1", "itens": ["BO-0001", "BO-0002"], "contas": ["AUR-0001-0045123-9"]}]
    banco = [{"grupo_id": "G-1", "itens": ["MED-0001", "MED-0002"], "contas": ["AUR-0001-0045123-9"]},
             {"grupo_id": "G-2", "itens": ["MED-0003", "MED-0004"], "contas": ["LIT-0002-0031415-9"]}]
    rif_pedido = {"envolvidos": [{"contas": ["AUR-0001-0045123-9"]}], "contrapartes_principais": []}
    rif_solto = {"envolvidos": [{"contas": ["LIT-0002-0031415-9"]}], "contrapartes_principais": []}
    cruzado = montar_cruzado(policia, banco, [rif_pedido, rif_solto])
    itens = [g["itens"] for g in cruzado]
    assert ["BO-0001", "BO-0002", "MED-0001", "MED-0002"] in itens
    assert ["MED-0003", "MED-0004"] in itens
    # sem RIF, a polícia e o banco ficam separados
    assert all(len(g["itens"]) == 2 for g in montar_cruzado(policia, banco, []))


def test_calcular_simula_o_rif_com_o_historico_e_projeta(tmp_path):
    (tmp_path / "grupos_policia.json").write_text(json.dumps(
        {"sistema": "policia", "grupos": [{"grupo_id": "G-1", "itens": ["BO-0001", "BO-0002"],
                                           "contas": ["AUR-0001-0045123-9"]}]}), encoding="utf-8")
    (tmp_path / "grupos_banco.json").write_text(json.dumps(
        {"sistema": "banco", "grupos": [{"grupo_id": "G-1", "itens": ["MED-0001", "MED-0002"],
                                         "contas": ["AUR-0001-0045123-9"]}]}), encoding="utf-8")
    (tmp_path / "coaf_comunicacoes.jsonl").write_text(
        "\n".join(json.dumps(c) for c in COMUNICACOES), encoding="utf-8")
    placar = calcular(GABARITO, tmp_path, tmp_path)
    por_nome = {s["sistema"]: s for s in placar["sistemas"]}
    assert set(por_nome) == {"policia", "banco", "cruzado"}
    assert placar["rif"]["fonte"] == "simulado"
    assert por_nome["cruzado"]["alcance"] > por_nome["policia"]["alcance"]
    assert por_nome["cruzado"]["r1_achadas"] == 4
    assert por_nome["cruzado"]["fusoes_erradas"] == 0
    # 2 dos 5 BOs caíram numa rede certa
    assert placar["projecao"]["fracao_em_redes"] == 0.4
    assert placar["projecao"]["bos_em_redes"] == round(2_260_000 * 0.4)


def test_calcular_usa_os_rifs_gravados_e_le_o_prompt_unico(tmp_path):
    (tmp_path / "grupos_policia.json").write_text(json.dumps(
        {"sistema": "policia", "grupos": [{"grupo_id": "G-1", "itens": ["BO-0001"], "contas": ["AUR-0001-0045123-9"]},
                                          {"grupo_id": "G-2", "itens": ["BO-0002"], "contas": ["LIT-0002-0099881-1"]}]}),
        encoding="utf-8")
    (tmp_path / "grupos_prompt_unico.json").write_text(json.dumps(
        {"sistema": "prompt_unico", "grupos": [{"grupo_id": "G-1", "itens": ["BO-0001", "BO-0005"]}]}),
        encoding="utf-8")
    (tmp_path / "rifs.json").write_text(json.dumps({"rifs": [
        {"envolvidos": [{"contas": ["AUR-0001-0045123-9", "LIT-0002-0099881-1"]}],
         "contrapartes_principais": [{"conta_id": CENTRAL, "recebido": 1600.0}]}]}), encoding="utf-8")
    placar = calcular(GABARITO, tmp_path, tmp_path)
    por_nome = {s["sistema"]: s for s in placar["sistemas"]}
    assert placar["rif"] == {"fonte": "rifs.json", "rifs": 1}
    assert por_nome["cruzado"]["acerto"] == 1.0 and por_nome["cruzado"]["precisao_contas"] == 1.0
    # o prompt único caiu no homônimo
    assert por_nome["prompt_unico"]["fusoes_erradas"] == 1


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


LARANJA_A, LARANJA_B = "AUR-0001-0045123-9", "LIT-0002-0099881-1"
COM_CHAVES = [
    {"conta_id": LARANJA_A, "chaves_pix": ["83991234567"], "contrapartes": [{"conta_id": CENTRAL, "enviado": 900.0}]},
    {"conta_id": LARANJA_B, "chaves_pix": ["jp.ofertas@mail.example"],
     "contrapartes": [{"conta_id": CENTRAL, "enviado": 700.0}]},
]


def test_rede_sem_conta_recebe_rif_pela_chave():
    policia = [{"grupo_id": "G-1", "itens": ["BO-0001", "BO-0002"], "contas": []}]
    rifs = rifs_simulados(policia, COM_CHAVES, {"G-1": ["chave:(83) 99123-4567"]})
    assert len(rifs) == 1 and rifs[0]["pedido_por"] == "G-1"
    assert {LARANJA_A, CENTRAL} <= contas_do_rif(rifs[0])
    cruzado = montar_cruzado(policia, [], rifs)
    assert [g["itens"] for g in cruzado] == [["BO-0001", "BO-0002"]]
    assert {LARANJA_A, CENTRAL} <= set(cruzado[0]["contas"])


def test_duas_redes_pela_chave_de_laranjas_diferentes_viram_uma_pela_central():
    policia = [{"grupo_id": "G-1", "itens": ["BO-0001"], "contas": []},
               {"grupo_id": "G-2", "itens": ["BO-0002"], "contas": []}]
    ids = {"G-1": ["chave:83991234567"], "G-2": ["chave:JP.Ofertas@mail.example"]}
    rifs = rifs_simulados(policia, COM_CHAVES, ids)
    assert [r["pedido_por"] for r in rifs] == ["G-1", "G-2"]
    cruzado = montar_cruzado(policia, [], rifs)
    assert [g["itens"] for g in cruzado] == [["BO-0001", "BO-0002"]]
    assert CENTRAL in cruzado[0]["contas"]


def test_chave_que_nao_esta_em_comunicacao_nao_acha_nada():
    policia = [{"grupo_id": "G-1", "itens": ["BO-0003", "BO-0004"], "contas": []}]
    assert rifs_simulados(policia, COM_CHAVES, {"G-1": ["chave:84999990000"]}) == []
    assert montar_cruzado(policia, [], []) == [{"grupo_id": "G-1", "itens": ["BO-0003", "BO-0004"],
                                               "contas": [], "ligacoes": []}]


def test_chave_a_um_digito_nao_bate():
    policia = [{"grupo_id": "G-1", "itens": ["BO-0001", "BO-0002"], "contas": []}]
    assert rifs_simulados(policia, COM_CHAVES, {"G-1": ["chave:83991234568"]}) == []


def test_sem_policia_ids_casa_so_pela_conta():
    sem_conta = [{"grupo_id": "G-1", "itens": ["BO-0001", "BO-0002"], "contas": []}]
    assert rifs_simulados(sem_conta, COM_CHAVES) == []
    com_conta = [{"grupo_id": "G-1", "itens": ["BO-0001"], "contas": [LARANJA_A]}]
    assert rifs_simulados(com_conta, COM_CHAVES) == rifs_simulados(com_conta, COMUNICACOES)


def escrever(pasta, nome, dados):
    (pasta / nome).write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")


def test_calcular_pede_pela_chave_de_policia_ids(tmp_path):
    escrever(tmp_path, "grupos_policia.json", {"sistema": "policia", "grupos": [
        {"grupo_id": "G-1", "itens": ["BO-0001"], "contas": []},
        {"grupo_id": "G-2", "itens": ["BO-0002"], "contas": []}]})
    (tmp_path / "coaf_comunicacoes.jsonl").write_text(
        "\n".join(json.dumps(c) for c in COM_CHAVES), encoding="utf-8")
    sem_ids = {s["sistema"]: s for s in calcular(GABARITO, tmp_path, tmp_path)["sistemas"]}
    assert sem_ids["cruzado"]["alcance"] == sem_ids["policia"]["alcance"]
    escrever(tmp_path, "policia_ids.json", {"G-1": ["chave:83991234567"], "G-2": ["chave:jp.ofertas@mail.example"]})
    placar = calcular(GABARITO, tmp_path, tmp_path)
    por_nome = {s["sistema"]: s for s in placar["sistemas"]}
    assert placar["rif"] == {"fonte": "simulado", "rifs": 2}
    assert por_nome["cruzado"]["alcance"] > por_nome["policia"]["alcance"]
    assert por_nome["cruzado"]["fusoes_erradas"] == 0


def test_policia_do_grafo_vale_mais_que_os_arquivos(tmp_path):
    (tmp_path / "coaf_comunicacoes.jsonl").write_text(
        "\n".join(json.dumps(c) for c in COM_CHAVES), encoding="utf-8")
    grupos = {"sistema": "policia", "grupos": [
        {"grupo_id": "G-1", "itens": ["BO-0001"], "contas": []},
        {"grupo_id": "G-2", "itens": ["BO-0002"], "contas": []}]}
    ids = {"G-1": ["chave:83991234567"], "G-2": ["chave:jp.ofertas@mail.example"]}
    escrever(tmp_path, "grupos_policia.json", grupos)
    escrever(tmp_path, "policia_ids.json", ids)
    dos_arquivos = calcular(GABARITO, tmp_path, tmp_path)
    (tmp_path / "grupos_policia.json").unlink()
    (tmp_path / "policia_ids.json").unlink()
    assert calcular(GABARITO, tmp_path, tmp_path, {"grupos": grupos, "travas": [], "ids": ids}) == dos_arquivos


def test_rifs_gravados_casam_a_rede_pelo_pedido(tmp_path):
    escrever(tmp_path, "grupos_policia.json", {"sistema": "policia", "grupos": [
        {"grupo_id": "G-1", "itens": ["BO-0001"], "contas": []},
        {"grupo_id": "G-2", "itens": ["BO-0002"], "contas": []}]})
    escrever(tmp_path, "policia_ids.json", {"G-1": ["chave:83991234567"], "G-2": ["chave:jp.ofertas@mail.example"]})
    escrever(tmp_path, "rifs.json", {"rifs": [
        {"id": "RIF-0001", "pedido_id": "SEIC-0001", "envolvidos": [{"contas": [LARANJA_A]}],
         "contrapartes_principais": [{"conta_id": CENTRAL}]},
        {"id": "RIF-0002", "pedido_id": "SEIC-0002", "envolvidos": [{"contas": [LARANJA_B]}],
         "contrapartes_principais": [{"conta_id": CENTRAL}]}]})
    sem_pedidos = {s["sistema"]: s for s in calcular(GABARITO, tmp_path, tmp_path)["sistemas"]}
    assert sem_pedidos["cruzado"]["alcance"] == sem_pedidos["policia"]["alcance"]
    escrever(tmp_path, "coaf_pedidos.json", {"pedidos": [
        {"id": "SEIC-0001", "alvos": ["chave:(83) 99123-4567"]},
        {"id": "SEIC-0002", "alvos": ["chave:jp.ofertas@mail.example"]}]})
    placar = calcular(GABARITO, tmp_path, tmp_path)
    cruzado = next(s for s in placar["sistemas"] if s["sistema"] == "cruzado")
    assert placar["rif"]["fonte"] == "rifs.json"
    assert cruzado["r1_achadas"] == 2 and cruzado["acerto"] == 1.0


def test_cruzado_com_o_proprio_gabarito_da_100_por_cento(tmp_path):
    escrever(tmp_path, "grupos_policia.json", {"sistema": "policia", "grupos": [
        {"grupo_id": f"G-{i}", "itens": r["itens"], "contas": r["contas"]}
        for i, r in enumerate(GABARITO["redes"], 1)]})
    (tmp_path / "coaf_comunicacoes.jsonl").write_text(
        "\n".join(json.dumps(c) for c in COM_CHAVES), encoding="utf-8")
    escrever(tmp_path, "policia_ids.json", {"G-1": ["chave:83991234567"]})
    cruzado = next(s for s in calcular(GABARITO, tmp_path, tmp_path)["sistemas"] if s["sistema"] == "cruzado")
    assert (cruzado["acerto"], cruzado["alcance"], cruzado["fusoes_erradas"]) == (1.0, 1.0, 0)


def test_chave_minima_iguala_as_formas_da_mesma_chave():
    assert {_chave_minima(k) for k in ["83991234567", "(83) 99123-4567", "+55 83 99123-4567",
                                       "+5583991234567", "5583991234567"]} == {"83991234567"}
    uuid = "5c02756b-b2b6-2dd5-e8c3-32be9cd62d8f"
    assert {_chave_minima(k) for k in [uuid, uuid.replace("-", ""), uuid.upper()]} == {uuid}
    assert _chave_minima("JP.Ofertas @ mail.example") == "jp.ofertas@mail.example"
    assert _chave_minima("83991234568") != _chave_minima("83991234567")


def com_completa(id_, conta, chaves, enviado):
    return {"id": id_, "banco": conta[:3], "comunicada_em": "2026-10-20", "tipo": "suspeita", "conta_id": conta,
            "titular_nome": "FULANO", "titular_cpf_mascarado": "***.111.222-**", "chaves_pix": chaves,
            "movimentacao": {"periodo": ["2026-10-01", "2026-10-10"], "creditos": enviado, "debitos": enviado,
                             "pagadores_distintos": 3},
            "contrapartes": [{"conta_id": CENTRAL, "enviado": enviado}], "descricao": "Repassa tudo."}


PRONTOS = montar_rifs([com_completa("COM-AUR-0001", LARANJA_A, ["83991234567"], 900.0),
                       com_completa("COM-LIT-0001", LARANJA_B, ["jp.ofertas@mail.example"], 700.0)])


def test_rede_com_a_chave_da_laranja_recebe_o_rif_pronto_dela():
    policia = [{"grupo_id": "G-1", "itens": ["BO-0001", "BO-0002"], "contas": []}]
    rifs = buscar_rifs(policia, PRONTOS, {"G-1": ["chave:(83) 99123-4567"]})
    assert [(r["conta_alvo"], r["pedido_por"]) for r in rifs] == [(LARANJA_A, "G-1")]
    assert CENTRAL in contas_do_rif(rifs[0])
    assert all("pedido_por" not in r for r in PRONTOS)


def test_rif_pronto_nao_volta_pela_chave_a_um_digito():
    policia = [{"grupo_id": "G-1", "itens": ["BO-0001", "BO-0002"], "contas": []}]
    assert buscar_rifs(policia, PRONTOS, {"G-1": ["chave:83991234568"]}) == []


def test_duas_redes_pelos_rifs_prontos_viram_uma_pela_central():
    policia = [{"grupo_id": "G-1", "itens": ["BO-0001"], "contas": []},
               {"grupo_id": "G-2", "itens": ["BO-0002"], "contas": [LARANJA_B]}]
    rifs = buscar_rifs(policia, PRONTOS, {"G-1": ["chave:83991234567"]})
    assert [r["pedido_por"] for r in rifs] == ["G-1", "G-2"]
    cruzado = montar_cruzado(policia, [], rifs)
    assert [g["itens"] for g in cruzado] == [["BO-0001", "BO-0002"]]
    assert CENTRAL in cruzado[0]["contas"]


def test_calcular_usa_os_rifs_prontos_de_dados(tmp_path):
    saidas, dados = tmp_path / "saidas", tmp_path / "dados"
    saidas.mkdir(), dados.mkdir()
    escrever(saidas, "grupos_policia.json", {"sistema": "policia", "grupos": [
        {"grupo_id": "G-1", "itens": ["BO-0001"], "contas": []},
        {"grupo_id": "G-2", "itens": ["BO-0002"], "contas": []}]})
    escrever(saidas, "policia_ids.json", {"G-1": ["chave:83991234567"], "G-2": ["chave:jp.ofertas@mail.example"]})
    (dados / "rifs.jsonl").write_text(serializar(PRONTOS), encoding="utf-8")
    placar = calcular(GABARITO, saidas, dados)
    cruzado = next(s for s in placar["sistemas"] if s["sistema"] == "cruzado")
    assert placar["rif"] == {"fonte": "dados/rifs.jsonl", "rifs": 2}
    assert cruzado["r1_achadas"] == 2 and cruzado["acerto"] == 1.0
    # saidas/rifs.json continua tendo prioridade
    escrever(saidas, "rifs.json", {"rifs": []})
    assert calcular(GABARITO, saidas, dados)["rif"] == {"fonte": "rifs.json", "rifs": 0}


def test_calcular_com_rifs_prontos_traz_as_contas_que_o_banco_comunicou(tmp_path):
    saidas, dados = tmp_path / "saidas", tmp_path / "dados"
    saidas.mkdir(), dados.mkdir()
    escrever(saidas, "grupos_policia.json", {"sistema": "policia", "grupos": [
        {"grupo_id": "G-1", "itens": ["BO-0003"], "contas": []}]})
    escrever(saidas, "grupos_banco.json", {"sistema": "banco", "grupos": [
        {"grupo_id": "G-1", "itens": ["BO-0004"], "contas": ["SER-0003-0012345-6"]}]})
    escrever(saidas, "policia_ids.json", {"G-1": ["chave:serra.vendas@mail.example"]})
    escrever(saidas, "banco_suspeitas.json", {"contas": [{"conta_id": "SER-0003-0012345-6", "suspeita": True}]})
    (dados / "contas.jsonl").write_text(json.dumps(
        {"conta_id": "SER-0003-0012345-6", "chaves_pix": ["serra.vendas@mail.example"]}), encoding="utf-8")
    (dados / "rifs.jsonl").write_text(serializar(PRONTOS), encoding="utf-8")
    placar = calcular(GABARITO, saidas, dados)
    cruzado = next(s for s in placar["sistemas"] if s["sistema"] == "cruzado")
    assert placar["rif"] == {"fonte": "dados/rifs.jsonl", "rifs": 1}
    assert cruzado["alcance"] == round(1 / 7, 2) and cruzado["acerto"] == 1.0


def test_cruzado_com_rifs_prontos_e_o_proprio_gabarito_da_100_por_cento(tmp_path):
    escrever(tmp_path, "grupos_policia.json", {"sistema": "policia", "grupos": [
        {"grupo_id": f"G-{i}", "itens": r["itens"], "contas": r["contas"]}
        for i, r in enumerate(GABARITO["redes"], 1)]})
    escrever(tmp_path, "policia_ids.json", {"G-1": ["chave:83991234567"]})
    (tmp_path / "rifs.jsonl").write_text(serializar(PRONTOS), encoding="utf-8")
    placar = calcular(GABARITO, tmp_path, tmp_path)
    cruzado = next(s for s in placar["sistemas"] if s["sistema"] == "cruzado")
    assert placar["rif"]["fonte"] == "dados/rifs.jsonl"
    assert (cruzado["acerto"], cruzado["alcance"], cruzado["fusoes_erradas"]) == (1.0, 1.0, 0)


def test_projecao_conta_os_bos_de_grupo_limpo():
    n = contar_bos_em_rede_certa(grupos(["BO-0003", "BO-0004"]), GABARITO)
    assert (n["certos"], n["descontados"], n["todos"]) == (2, 0, 5)
    assert fracao_bos_em_rede_certa(grupos(["BO-0003", "BO-0004"]), GABARITO) == 0.4


def test_projecao_nao_conta_grupo_com_item_de_outra_rede():
    gabarito = dict(GABARITO, armadilhas=[])
    n = contar_bos_em_rede_certa(grupos(["BO-0001", "BO-0002", "BO-0003"]), gabarito)
    assert (n["certos"], n["descontados"]) == (0, 2)


def test_projecao_nao_conta_grupo_com_item_solto():
    gabarito = dict(GABARITO, armadilhas=[])
    n = contar_bos_em_rede_certa(grupos(["BO-0001", "BO-0002", "BO-0005"]), gabarito)
    assert (n["certos"], n["descontados"]) == (0, 2)
    n = contar_bos_em_rede_certa(grupos(["BO-0003", "BO-0004", "MED-0003"]), gabarito)
    assert (n["certos"], n["descontados"]) == (0, 2)


def test_projecao_nao_conta_grupo_com_par_de_armadilha():
    # R-1 com dois itens que, neste gabarito, não podem ficar juntos
    gabarito = dict(GABARITO, redes=[{"rede_id": "R-1", "itens": ["BO-0001", "BO-0002", "BO-0006"]},
                                     {"rede_id": "R-1b", "itens": ["BO-0007"]}],
                    armadilhas=[{"tipo": "homonimo", "itens": ["BO-0006", "BO-0007"], "nao_pode_juntar": True}])
    n = contar_bos_em_rede_certa(grupos(["BO-0001", "BO-0002", "BO-0006", "BO-0007"]), gabarito)
    assert (n["certos"], n["descontados"]) == (0, 3)
    n = contar_bos_em_rede_certa(grupos(["BO-0001", "BO-0002", "BO-0006"]), gabarito)
    assert (n["certos"], n["descontados"]) == (3, 0)


def test_bos_descontados_e_a_diferenca_entre_a_regra_antiga_e_a_nova():
    gs = grupos(["BO-0001", "BO-0002", "BO-0005"], ["BO-0003", "BO-0004"])
    rede = {i: r["rede_id"] for r in GABARITO["redes"] for i in r["itens"]}
    antiga = {i for g in gs for i in g["itens"] if i.startswith("BO-") and i in rede
              and any(o != i and rede.get(o) == rede[i] for o in g["itens"])}
    n = contar_bos_em_rede_certa(gs, GABARITO)
    assert n["descontados"] == len(antiga) - n["certos"] == 2


def _grava_grupos(pasta, nome, listas):
    (pasta / f"grupos_{nome}.json").write_text(json.dumps(
        {"sistema": nome, "grupos": grupos(*listas)}), encoding="utf-8")


def test_projecao_com_o_proprio_gabarito_nao_desconta_nada(tmp_path):
    _grava_grupos(tmp_path, "busca_exata", [r["itens"] for r in GABARITO["redes"]])
    p = calcular(GABARITO, tmp_path, tmp_path)["projecao"]
    assert p["fracao_em_redes"] == round(4 / 5, 2)
    assert (p["bos_certos"], p["bos_descontados"], p["fusoes_erradas_base"]) == (4, 0, 0)
    assert p["aviso"] is None


def test_projecao_com_fusao_errada_traz_o_aviso(tmp_path):
    _grava_grupos(tmp_path, "busca_exata", [["BO-0001", "BO-0002", "BO-0005"], ["BO-0003", "BO-0004"]])
    p = calcular(GABARITO, tmp_path, tmp_path)["projecao"]
    assert (p["bos_certos"], p["bos_descontados"], p["fusoes_erradas_base"]) == (2, 2, 1)
    assert p["fracao_em_redes"] == 0.4 and p["bos_em_redes"] == round(2_260_000 * 0.4)
    assert p["sistema_base"] == "busca_exata"
    assert "1 fusões erradas" in p["aviso"]


def test_projecao_da_busca_exata_no_corpus_fica_abaixo_dos_41_por_cento():
    raiz = Path(__file__).resolve().parent.parent / "dados"
    gabarito = json.loads((raiz / "gabarito.json").read_text(encoding="utf-8"))
    bos = [json.loads(linha) for linha in (raiz / "bos.jsonl").read_text(encoding="utf-8").splitlines() if linha]
    gs = busca_exata.agrupar(bos)["grupos"]
    n = contar_bos_em_rede_certa(gs, gabarito)
    assert fracao_bos_em_rede_certa(gs, gabarito) < 0.41
    assert n["descontados"] > 0
