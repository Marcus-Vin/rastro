"""Compatibilidade: o COAF / SEI-C simulado agora vive em `simulado/coaf.py`."""

from simulado import coaf as simulado
from simulado.coaf import pedir_rif, receber_comunicacao

__all__ = ["pedir_rif", "receber_comunicacao", "simulado"]
