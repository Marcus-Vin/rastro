"""A pré-checagem deve recusar uma demo incompleta sem ler arquivos restritos."""

import json

import pytest

import verificar_entrega as entrega


@pytest.fixture
def projeto(tmp_path, monkeypatch):
    monkeypatch.setattr(entrega.importlib.util, "find_spec", lambda nome: object())
    monkeypatch.setattr(entrega.sys, "version_info", (3, 12, 0))
    for nome in ("app.py", "rodar.py"):
        (tmp_path / nome).write_text("", encoding="utf-8")
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text('<style>body {background:url("rua.jpg")}</style>', encoding="utf-8")
    (web / "rua.jpg").write_bytes(b"imagem")
    pasta = tmp_path / "saidas" / "exemplo"
    pasta.mkdir(parents=True)
    arquivos = {
        "bos.jsonl": [{"id": "BO-1", "texto": "relato", "anexos": []}],
        "contestacoes.jsonl": [],
        "coaf_comunicacoes.jsonl": [{"id": "COM-1"}],
        "lote_novo.json": ["BO-1"],
        "policia_extracao.json": {"itens": [{"id": "BO-1", "dados": []}]},
        "grupos_policia.json": {"grupos": [{"grupo_id": "G-1", "itens": ["BO-1"], "ligacoes": []}]},
        "policia_travas.json": [],
        "banco_extracao.json": {"itens": []},
        "banco_suspeitas.json": {"contas": []},
        "banco_ids.json": {},
        "log.jsonl": [],
        "placar.json": {},
        "extratos.jsonl": [],
        "ao_vivo_exemplo.json": {},
    }
    for nome, valor in arquivos.items():
        texto = ("".join(json.dumps(linha, ensure_ascii=False) + "\n" for linha in valor)
                 if nome.endswith(".jsonl") else json.dumps(valor, ensure_ascii=False))
        (pasta / nome).write_text(texto, encoding="utf-8")
    return tmp_path


def test_exemplo_com_arquivos_completos_dispensa_motor_e_cache(projeto):
    falhas, avisos = entrega.verificar(projeto)
    assert falhas == []
    assert any("ilustrativos" in aviso for aviso in avisos)


@pytest.mark.parametrize("arquivo", ["coaf_comunicacoes.jsonl", "policia_extracao.json"])
def test_recusa_quando_falta_arquivo_essencial(projeto, arquivo):
    (projeto / "saidas" / "exemplo" / arquivo).unlink()
    falhas, _ = entrega.verificar(projeto)
    assert any(arquivo in falha for falha in falhas)


def test_recusa_rede_com_referencia_a_bo_inexistente(projeto):
    caminho = projeto / "saidas" / "exemplo" / "grupos_policia.json"
    caminho.write_text(json.dumps({"grupos": [{"grupo_id": "G-1", "itens": ["BO-999"], "ligacoes": []}]}), encoding="utf-8")
    falhas, _ = entrega.verificar(projeto)
    assert any("rede referencia BO inexistente" in falha for falha in falhas)


def test_recurso_local_da_abertura_e_obrigatorio(projeto):
    (projeto / "web" / "rua.jpg").unlink()
    falhas, _ = entrega.verificar(projeto)
    assert any("rua.jpg" in falha for falha in falhas)


def test_exemplo_completo_nao_torna_modo_real_pronto(projeto):
    falhas, avisos = entrega.verificar(projeto, real=True)
    assert any("dados/bos.jsonl" in falha for falha in falhas)
    assert any("bloco necessário" in falha for falha in falhas)
    assert any("NÃO foram conferidos" in aviso for aviso in avisos)


def test_cache_de_mesmo_id_com_entrada_antiga_nao_basta(projeto):
    pasta = projeto / "cache" / "ia" / "ler_bo"
    pasta.mkdir(parents=True)
    registro = {"tarefa": "ler_bo", "entrada": {"id": "BO-1", "texto": "relato antigo", "anexos": []},
                "saida": {"dados": []}}
    (pasta / "antigo.json").write_text(json.dumps(registro), encoding="utf-8")
    falhas, avisos = [], []
    entrega.conferir_cache(projeto, [{"id": "BO-1", "texto": "relato atual", "anexos": []}], falhas, avisos)
    assert any("1 BO(s)" in falha for falha in falhas)


def test_nunca_le_gabarito_extratos_do_corpus_ou_env(projeto, monkeypatch):
    original = entrega.Path.read_text

    def conferir(self, *args, **kwargs):
        assert self != projeto / ".env"
        assert self != projeto / "dados" / "gabarito.json"
        assert self != projeto / "dados" / "extratos.jsonl"
        return original(self, *args, **kwargs)

    monkeypatch.setattr(entrega.Path, "read_text", conferir)
    assert entrega.verificar(projeto)[0] == []
    assert entrega.verificar(projeto, real=True)[0]
