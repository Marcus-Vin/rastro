"""Testes de rastro/policia/embeddings.py: sem rede, sem modelo e sem Neo4j."""

import hashlib
import sys

import numpy as np
import pytest

from rastro.comum import ia
from rastro.policia import embeddings


def _falso(textos):
    """Vetor determinístico pelo conjunto de palavras: textos parecidos ficam próximos."""
    saida = []
    for texto in textos:
        v = np.zeros(embeddings.DIMENSOES)
        for palavra in texto.lower().split():
            v[int(hashlib.sha256(palavra.encode("utf-8")).hexdigest(), 16) % embeddings.DIMENSOES] += 1.0
        saida.append(v)
    return saida


@pytest.fixture
def ambiente(tmp_path, monkeypatch):
    monkeypatch.setattr(embeddings, "PASTA_CACHE", tmp_path / "embeddings")
    monkeypatch.setattr(embeddings, "_calcular", _falso)
    monkeypatch.setenv("RASTRO_MODO", "replay")
    return tmp_path


def test_o_mesmo_texto_da_o_mesmo_vetor_e_o_mesmo_arquivo(ambiente):
    a = embeddings.vetor("Comprei uma moto no FeiraJá.\r\nPaguei o sinal.", calcular=True)
    arquivo = embeddings.caminho("Comprei uma moto no FeiraJá.\nPaguei o sinal.")
    conteudo = arquivo.read_bytes()
    b = embeddings.vetor("Comprei uma moto no FeiraJa\u0301.\nPaguei o sinal.", calcular=True)
    assert np.array_equal(a, b)
    assert arquivo.read_bytes() == conteudo
    assert [p.name for p in arquivo.parent.iterdir()] == [arquivo.name]
    assert a.dtype == np.int16 and a.shape == (embeddings.DIMENSOES,)


def test_replay_sem_vetor_gravado_da_cache_ausente(ambiente):
    with pytest.raises(ia.CacheAusente, match="--preparar"):
        embeddings.vetor("texto que ninguém gravou")
    assert not embeddings.pasta_do_modelo().exists()


def test_replay_le_o_vetor_gravado_sem_calcular(ambiente, monkeypatch):
    gravado = embeddings.vetor("o golpista pediu o sinal da moto", calcular=True)

    def proibido(textos):
        raise AssertionError("o replay não pode calcular vetor")

    monkeypatch.setattr(embeddings, "_calcular", proibido)
    assert np.array_equal(embeddings.vetor("o golpista pediu o sinal da moto"), gravado)


def test_o_replay_nao_importa_o_fastembed(ambiente):
    embeddings.vetor("um relato", calcular=True)
    embeddings.vetor("um relato")
    assert "fastembed" not in sys.modules


def test_mais_parecidos_devolve_primeiro_o_bo_quase_identico(ambiente):
    textos = {
        "BO-0001": "vi o anúncio de uma moto no FeiraJá e paguei o sinal por Pix ao vendedor",
        "BO-0002": "vi o anúncio de uma moto no FeiraJá e paguei o sinal por Pix para o vendedor",
        "BO-0003": "ligaram dizendo ser da central do banco e pediram para eu transferir o saldo",
    }
    corpus = dict(zip(textos, embeddings.vetores(list(textos.values()), calcular=True)))
    achados = embeddings.mais_parecidos(corpus["BO-0001"], corpus, k=2, fora={"BO-0001"})
    assert [bo for bo, _ in achados] == ["BO-0002", "BO-0003"]
    assert achados[0][1] > 0.8 > achados[1][1]


def test_score_e_de_inteiros_e_o_empate_sai_pelo_menor_id(ambiente):
    v = embeddings.vetor("mesmo relato", calcular=True)
    assert embeddings.score(v, v) == pytest.approx(1.0, abs=1e-3)
    assert embeddings.score(v, v) == round(int(np.dot(v.astype(np.int64), v.astype(np.int64))) / 32767**2, 4)
    achados = embeddings.mais_parecidos(v, {"BO-0009": v, "BO-0002": v, "BO-0005": v}, k=2)
    assert [bo for bo, _ in achados] == ["BO-0002", "BO-0005"]
