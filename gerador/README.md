# Gerador do corpus (P1)

Primeiro o mundo, depois o texto (issue #1).

1. `python -m gerador.mundo`: monta o mundo com semente fixa (`20261128`). Gera `gerador/saida/mundo.json`, as fichas em `gerador/fichas/` e, em `dados/`, `contas.jsonl`, `extratos.jsonl`, `gabarito.json`, `lote_novo.json` e `coaf_comunicacoes.jsonl` (o histórico do COAF simulado, com a movimentação agregada dos extratos). Rodar duas vezes dá o mesmo resultado.
2. Os textos são escritos à mão a partir das fichas, em `gerador/textos/<id>.txt` (e `<id>.conversa.txt` quando a ficha pede conversa). O comprovante Pix já vem pronto na ficha, porque é a transcrição de um print.
3. `python -m gerador.montar`: junta textos e campos estruturados em `dados/bos.jsonl` e `dados/contestacoes.jsonl`. Recusa o texto que não traz literalmente as `formas_obrigatorias` da ficha, ou que cita identificador fora de `permitidos`.

Conferência: `pytest tests/test_corpus.py`.
