"""Rastro Polícia: lê os BOs, confere, liga e monta as redes.

A plataforma procura `rastro.policia.ler_bo` e `rastro.policia.montar_redes`.
Enquanto `leitura.py` ou `redes.py` não existe, o nome correspondente não é
exportado e a tela usa o exemplo dela.
"""

__all__ = []


def _falta(erro: ModuleNotFoundError, modulo: str) -> bool:
    # Só a peça ausente é tolerada; erro de import dentro dela aparece.
    return erro.name == modulo


try:
    from rastro.policia.leitura import ler_bo

    __all__.append("ler_bo")
except ModuleNotFoundError as erro:
    if not _falta(erro, "rastro.policia.leitura"):
        raise

try:
    from rastro.policia.redes import montar_redes

    __all__.append("montar_redes")
except ModuleNotFoundError as erro:
    if not _falta(erro, "rastro.policia.redes"):
        raise
