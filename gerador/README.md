# Gerador do corpus (P1)

Primeiro o mundo, depois o texto (issue #1).

1. `python -m gerador.mundo`: monta o mundo com semente fixa (`20261128`). Gera `gerador/saida/mundo.json`, as fichas em `gerador/fichas/` e, em `dados/`, `contas.jsonl`, `extratos.jsonl`, `gabarito.json`, `lote_novo.json` e `coaf_comunicacoes.jsonl` (o histórico do COAF simulado, com a movimentação agregada dos extratos). Rodar duas vezes dá o mesmo resultado.
2. Os textos são escritos à mão a partir das fichas, em `gerador/textos/<id>.txt` (e `<id>.conversa.txt` quando a ficha pede conversa). O comprovante Pix já vem pronto na ficha, porque é a transcrição de um print.
3. `python -m gerador.montar`: junta textos e campos estruturados em `dados/bos.jsonl` e `dados/contestacoes.jsonl`. Recusa o texto que não traz literalmente as `formas_obrigatorias` da ficha, ou que cita identificador fora de `permitidos`.
4. `python -m gerador.rifs` (e `python -m gerador.rifs --dados dados/exemplo`): grava `rifs.jsonl`, os RIFs prontos do COAF simulado. Um RIF por conta comunicada (`RIF-0001`… em ordem de `conta_id`), com as comunicações da conta e as das contrapartes diretas que também foram comunicadas. Lê **só** `coaf_comunicacoes.jsonl`: não lê gabarito, contas, extratos, BOs nem o mundo, para o RIF não entregar a rede. A `narrativa` sai de um modelo de texto fixo, sem IA. `pedido_id` e `destinatario` ficam `null`; quem responde o pedido na demo (`pedir_rif`, P5) preenche. Rode de novo sempre que `coaf_comunicacoes.jsonl` mudar.

Conferência: `pytest tests/test_corpus.py tests/test_rifs.py`.
