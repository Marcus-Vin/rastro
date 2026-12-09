"""A API do Rastro (docs/ARQUITETURA.md): valida, chama o motor (`rastro/`) e devolve.

Subir:  uvicorn api.app:app --reload
Carga:  python -m api.carga
Precisa de NEO4J_URI, NEO4J_USER e NEO4J_PASSWORD (no `.env` ou no ambiente).
"""
