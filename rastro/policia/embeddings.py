"""Um vetor por relato de BO, para achar BOs de roteiro parecido (issue #54).

O vetor sai de um modelo local pequeno (`fastembed`, sem API) e fica gravado em
`cache/embeddings/<modelo>/<sha256 do texto>.npy`. No replay nada aqui importa o
`fastembed` nem baixa o modelo: texto sem vetor gravado levanta `CacheAusente`.

O vetor é gravado em inteiros (`int16`) e a semelhança é um produto de inteiros.
Assim o `score` sai idêntico em qualquer máquina, e a conversa gravada do agente,
que leva o `score` na chave do cache, roda de novo sem diferença na última casa.

Semelhança nunca liga BO nem junta rede: é só uma pista para o investigador.
"""

import hashlib
import os
import threading
import unicodedata
from pathlib import Path

import numpy as np

from rastro.comum import ia

MODELO = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
DIMENSOES = 384
ESCALA = 32767
CASAS_DO_SCORE = 4
PASTA_CACHE = ia.RAIZ / "cache" / "embeddings"


def normalizar_texto(texto: str) -> str:
    return unicodedata.normalize("NFC", (texto or "").replace("\r\n", "\n"))


def hash_texto(texto: str) -> str:
    return hashlib.sha256(normalizar_texto(texto).encode("utf-8")).hexdigest()


def pasta_do_modelo() -> Path:
    return PASTA_CACHE / MODELO.replace("/", "__")


def caminho(texto: str) -> Path:
    return pasta_do_modelo() / f"{hash_texto(texto)}.npy"


def _calcular(textos: list[str]) -> list[np.ndarray]:
    """Único ponto que carrega o modelo (e o baixa, no primeiro uso)."""
    try:
        from fastembed import TextEmbedding
    except ModuleNotFoundError as erro:
        raise RuntimeError(
            "Para calcular vetor novo, instale o fastembed (pip install fastembed). "
            "O replay não precisa dele: usa os vetores gravados em cache/embeddings/."
        ) from erro
    return [np.asarray(v, dtype=np.float64) for v in TextEmbedding(MODELO).embed(textos)]


def quantizar(vetor: np.ndarray) -> np.ndarray:
    vetor = np.asarray(vetor, dtype=np.float64)
    norma = float(np.linalg.norm(vetor))
    if vetor.shape != (DIMENSOES,) or not norma:
        raise ValueError("Vetor de embedding fora do formato esperado.")
    return np.rint(vetor / norma * ESCALA).astype(np.int16)


def _gravar(arquivo: Path, vetor: np.ndarray) -> None:
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    provisorio = arquivo.with_name(f"{arquivo.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        with provisorio.open("wb") as saida:
            np.save(saida, vetor, allow_pickle=False)
        provisorio.replace(arquivo)
    finally:
        provisorio.unlink(missing_ok=True)


def _ler(arquivo: Path) -> np.ndarray:
    vetor = np.load(arquivo, allow_pickle=False)
    if vetor.dtype != np.int16 or vetor.shape != (DIMENSOES,):
        raise ValueError(f"Vetor gravado fora do formato: {arquivo.name}")
    return vetor


def vetores(textos: list[str], calcular: bool = False) -> list[np.ndarray]:
    """Os vetores gravados dos textos. Só calcula o que falta ao vivo ou com `calcular=True`."""
    arquivos = [caminho(texto) for texto in textos]
    faltam = [i for i, arquivo in enumerate(arquivos) if not arquivo.exists()]
    if faltam:
        if not (calcular or ia.modo() == "ao_vivo"):
            raise ia.CacheAusente(
                f"Replay sem vetor gravado para {len(faltam)} texto(s) (o primeiro é {arquivos[faltam[0]].name}). "
                "Rode `python -m rastro.policia.agente --preparar` para calcular os vetores do corpus."
            )
        novos = _calcular([normalizar_texto(textos[i]) for i in faltam])
        for i, vetor in zip(faltam, novos, strict=True):
            _gravar(arquivos[i], quantizar(vetor))
    return [_ler(arquivo) for arquivo in arquivos]


def vetor(texto: str, calcular: bool = False) -> np.ndarray:
    return vetores([texto], calcular=calcular)[0]


def score(a: np.ndarray, b: np.ndarray) -> float:
    """Cosseno aproximado, de produto inteiro: o mesmo número em qualquer máquina."""
    produto = int(np.dot(a.astype(np.int64), b.astype(np.int64)))
    return round(produto / (ESCALA * ESCALA), CASAS_DO_SCORE)


def mais_parecidos(consulta: np.ndarray, corpus: dict[str, np.ndarray], k: int,
                   fora: frozenset[str] | set[str] = frozenset()) -> list[tuple[str, float]]:
    """Os `k` BOs de maior `score`; no empate, o menor id. `fora` tira o próprio BO."""
    notas = [(bo_id, score(consulta, vetor_bo)) for bo_id, vetor_bo in corpus.items() if bo_id not in fora]
    notas.sort(key=lambda par: (-par[1], par[0]))
    return notas[:k]
