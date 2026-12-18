"""Serviços externos simulados fora da plataforma da polícia (docs/ARQUITETURA.md).

Cada órgão (COAF/SEI-C, juiz e banco) vive separado para que a plataforma da polícia
nunca guarde a chave privada do juiz nem leia diretamente `dados/extratos.jsonl`.
"""
