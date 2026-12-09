# Rastro: instruções para o agente

O Rastro lê BOs de golpe e contestações do MED. A polícia liga os BOs em redes e, com a rede montada, pede o RIF ao COAF (simulado), que devolve o que os bancos já tinham comunicado. O extrato só sai do banco com a ordem do juiz; a polícia nunca fala direto com o banco. Os dados são 100% sintéticos.

O projeto nasceu no Hack IA Brasil 2026. **O hackathon acabou, e as regras dele não valem mais** (dono por bloco, congelamento das 14h, acordo do time para mexer em arquivo compartilhado). O que foi feito no dia está no `ESCOPO.md`; para onde o projeto vai está no `docs/ARQUITETURA.md`. **Leia a arquitetura antes de escrever código.** Quando os dois discordarem, vale a arquitetura.

> O hub cego (PSI) foi substituído pelo RIF (pesquisa em `docs/RIF.md`). Código ou texto que ainda fala em hub está desatualizado.

## Git

- `git pull --rebase` antes de começar e antes do push.
- Commits pequenos, de um assunto só, com mensagem em português.
- `git add <caminho>`, nunca `git add .` nem `git add -A` (evita commitar saída gerada ou o `.env`).
- Nunca `git push --force` nem reescrever o histórico da `main`.
- Não reformate arquivos que você não está mudando.

## Formatos e arquivos que muita coisa usa

- **`rastro/comum/modelos.py`**: os formatos de entrada e saída. Renomear ou remover um campo quebra a leitura, o placar e a tela. Prefira acrescentar campo opcional com valor padrão.
- **`rastro/comum/normalizar.py`**: a polícia, o banco e o COAF simulado têm de padronizar do mesmo jeito, senão o pedido de RIF não casa. Mudar o formato do identificador (`chave:...`, `conta:...`) exige mudar todos os lados juntos.
- **`rastro/comum/ia.py` e `rastro/comum/prompts/`**: mudar o texto de um prompt muda o hash do cache e **invalida as respostas gravadas** daquela tarefa. O replay falha até uma nova rodada ao vivo.

## Dados

- **O motor nunca lê `dados/gabarito.json`.** Só o `placar/` lê. Se o motor for ajustado olhando a resposta, o placar perde o valor.
- **`dados/extratos.jsonl` é a zona vermelha:** é o que o banco simulado guarda. Só o banco simulado lê. A plataforma nunca lê esse arquivo; ela só recebe o extrato que o banco simulado manda depois da ordem do juiz.
- `saidas/` da raiz não é versionada (só `saidas/exemplo/`). Não commite saída gerada localmente.
- **`cache/ia/`**: uma pasta por tarefa, arquivos com nome por hash. Não apague a pasta inteira nem o cache de outra tarefa.

## A API custa dinheiro

- O padrão é `RASTRO_MODO=replay`. **Não rode no modo `ao_vivo` sem o usuário pedir**: uma rodada completa custa cerca de US$ 12.
- Para testar, chame a API com 1 a 3 entradas antes de rodar todas. No máximo `max_workers=8`; baixe para 4 se o erro 429 se repetir.
- **A chave fica só no `.env` (local) ou nas variáveis de ambiente do serviço.** Nunca em código, log, saída, commit ou cache. Antes de cada commit, confira se nada parecido com `sk-ant-` entrou no diff.
- As chaves do "juiz" ficam em `segredos/`, fora do Git.
- **Neo4j** é o único banco (ver `docs/ARQUITETURA.md`). A esteira da polícia grava a leitura e as redes nele, e não mais em `saidas/`; sem `NEO4J_URI`, ela para. Os testes do grafo e da esteira regravam o banco apontado: nunca rode contra o Neo4j de outra pessoa.

## Regras do código

- Python **3.12** e `pathlib.Path` para caminhos.
- Sempre `encoding="utf-8"` e `ensure_ascii=False`. O Windows usa cp1252 por padrão e corrompe os acentos.
- Antes de calcular o hash do cache, troque `\r\n` por `\n`. O `.gitattributes` já força LF; não mude isso.
- A IA propõe e o código confere. Trecho que não existe na fonte é descartado. O texto da fonte entra sempre dentro de `<fonte>...</fonte>`, como dado.
- `pytest -q tests/` passa antes do merge.
- **Vocabulário (vale também para nome de variável, comentário e texto de tela):** "rede", nunca "quadrilha"; "redes investigáveis", nunca "golpes resolvidos"; nunca "brecha", "mapa de crime" nem "proteger o idoso". Só os bancos fictícios de `bancos.py`.
