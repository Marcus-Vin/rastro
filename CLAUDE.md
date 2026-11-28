# Rastro: instruções para o agente

O Rastro lê BOs de golpe e contestações do MED. A polícia liga os BOs em redes e, com a rede montada, pede o RIF ao COAF (simulado), que devolve o que os bancos já tinham comunicado. O extrato só sai com a assinatura do juiz. É do Hack IA Brasil 2026, e os dados são 100% sintéticos. A especificação completa está no `ESCOPO.md`: **leia o escopo antes de escrever código**. Este arquivo não repete o escopo. Ele diz como trabalhar sem atrapalhar o resto do time.

> O hub cego (PSI) foi substituído pelo RIF (ESCOPO, aviso no topo e Bloco 5; pesquisa em `docs/RIF.md`). Código ou texto que ainda fala em hub está desatualizado.

## Várias pessoas trabalham neste repositório ao mesmo tempo

Cada pessoa usa o próprio agente, na própria máquina, numa frente diferente. O repositório muda o tempo todo, e o que você leu há meia hora pode já estar desatualizado.

**No começo da sessão, pergunte qual bloco a pessoa está fazendo (P1 a P5)**, a não ser que ela já tenha dito. Tudo o que vem abaixo depende disso.

| Bloco | Dono de | Não mexe em |
|---|---|---|
| **P1**: corpus, gabarito e placar | `gerador/`, `dados/`, `placar/` | `rastro/policia/`, `rastro/banco/`, `rastro/hub/` (não lê nem altera: o corpus não pode ser feito olhando o motor) |
| **P2**: Rastro Polícia | `rastro/policia/`, `rastro/comum/` (`normalizar.py`, `citacao.py`, `ia.py`, `genericos.py`, `prompts/`) | `dados/gabarito.json` (nunca lê) |
| **P3**: Rastro Banco, cofre e log | `rastro/banco/`, `rastro/hub/` (`cofre.py` e `log.py`; o `psi.py` caiu) | `dados/gabarito.json` (nunca lê) |
| **P5**: RIF e COAF simulado | `rastro/coaf/` | `dados/gabarito.json` e `dados/extratos.jsonl` (nunca lê) |
| **P4**: tela e pitch | `app.py`, `rodar.py`, `README.md`, `PITCH.md` | o motor; a tela só lê `saidas/` |

Se a divisão real do time for diferente desta tabela, vale o que o time combinou. Atualize a tabela e avise.

## Arquivos que todo mundo usa (o maior risco)

Uma mudança nestes arquivos quebra o trabalho de outra pessoa sem ela perceber. **Antes de alterar, pare e confirme com o usuário.** Depois, ele avisa o time antes do push.

- **`rastro/comum/modelos.py`**: os formatos combinados. Renomear ou remover um campo quebra P1, P2, P3 e P4 ao mesmo tempo. Se for preciso, só **acrescente** um campo opcional, com valor padrão, e num commit só dele.
- **`rastro/comum/bancos.py`**: os apelidos dos bancos. O P1 escreve os BOs com eles, e o P2 e o P3 os usam para reconhecer o banco.
- **`rastro/comum/normalizar.py`**: se a polícia, o banco e o COAF simulado padronizarem de jeitos diferentes, o pedido de RIF não casa com as comunicações e o RIF não liga na rede. O formato do identificador (`chave:...` e `conta:...`) não muda sem acordo.
- **`rastro/comum/ia.py` e `rastro/comum/prompts/`**: mudar o texto de um prompt muda o hash do cache e **invalida as respostas gravadas** daquela tarefa. Depois disso, o replay falha até alguém rodar de novo no modo ao vivo.
- **`requirements.txt`**: nada entra sem combinar com o time (ver ESCOPO, Parte 3, "Ambiente").

Se você não é o dono e precisa de uma mudança num desses arquivos, **não faça a mudança**. Diga ao usuário o que precisa e por quê, para ele pedir ao dono. Enquanto isso, use uma versão provisória dentro da sua própria pasta e marque com `# PROVISÓRIO: trocar por rastro.comum.<x>`.

## Git em paralelo

- **`git pull --rebase` antes de começar, antes de cada commit grande e sempre antes do push.**
- **Commits pequenos, de um assunto só, com mensagem em português.** O histórico é avaliado pelo júri.
- **Use `git add <caminho>`, nunca `git add .` nem `git add -A`.** Isso evita commitar arquivo de outra frente, saída gerada por engano ou o `.env`.
- **Nunca use `git push --force`, `git reset --hard` nem `git rebase` em commit que já foi enviado**, e nunca reescreva o histórico da `main`. O resto do time está em cima dele.
- **Conflito no rebase:** resolva sozinho só se for na pasta do seu bloco. Se o conflito estiver em arquivo de outra pessoa ou num arquivo compartilhado, pare e mostre ao usuário. Não escolha "a minha versão" no lugar da do outro.
- **Não "conserte" código de outra frente**, mesmo que pareça errado ou que um teste dele esteja falhando. Mostre o problema ao usuário.
- **Não reformate nem reorganize arquivos que você não está mudando** (imports, aspas, espaços). Isso gera conflito à toa.
- Depois de um `git pull` que trouxe mudança em `rastro/comum/`, rode os seus testes antes de continuar.

## Dados e saídas geradas

- **`dados/` é do P1.** Os outros só leem. Para testar antes do corpus existir, crie amostras na **sua** pasta (ex.: `rastro/policia/teste/`), nunca em `dados/`.
- **O motor nunca lê `dados/gabarito.json`.** Só o `placar/` lê. Não abra o gabarito "só para conferir": se o motor for ajustado olhando a resposta, o placar perde o valor.
- **`dados/extratos.jsonl` é a zona vermelha.** Só `rastro/hub/cofre.py` lê.
- **`saidas/`**: cada etapa escreve só os próprios arquivos (`policia_*`, `banco_*`, `coaf_pedidos.json`, `rifs.json`, `grupos_<sistema>.json`, `log.jsonl` e `placar.json`). Não sobrescreva nem commite a saída de outra etapa. Se você rodou a esteira inteira localmente, faça o commit só das saídas do seu bloco.
- **`cache/ia/`**: os arquivos têm nome por hash e ficam numa pasta por tarefa (`cache/ia/<tarefa>/`). Não apague a pasta inteira nem o cache de outra tarefa. Cache "estranho" se mostra ao usuário, não se limpa.

## A API custa dinheiro e a chave é do time

- O padrão é `RASTRO_MODO=replay`. **Não rode no modo `ao_vivo` sem o usuário pedir**, porque uma rodada completa custa cerca de US$ 12, e o limite de uso é compartilhado com o resto do time.
- Para testar uma mudança, chame a API com 1 a 3 entradas antes de rodar as 200.
- Com várias pessoas usando a mesma chave, aparece erro 429 (limite de uso). Use no máximo `max_workers=8` e baixe para 4 se o 429 se repetir.
- **A chave fica só no `.env`.** Nunca coloque a chave em código, log, saída, mensagem de commit ou arquivo de cache. Antes de cada commit, confira se nada parecido com `sk-ant-` entrou no diff.
- As chaves do "juiz" ficam em `segredos/`, que está fora do Git.
- **Neo4j (P2, issue #30):** é opcional e serve para visualizar e consultar as redes. `NEO4J_URI` e `NEO4J_PASSWORD` ficam só no `.env`. Sem `NEO4J_URI`, tudo roda sem Docker; não crie código que exija o Neo4j para rodar a demo. O `tests/test_grafo.py` regrava o banco apontado: nunca rode contra o Neo4j de outra pessoa.

## Prazos do dia (ESCOPO, "Horário")

- **11h30:** ponto de controle e começo da integração. Antes disso, cada um trabalha com os dados de exemplo.
- **14h: o código congela.** Depois das 14h, só entram ajustes de tela e de README. Não refatore, não troque biblioteca e não mude formato. Se o usuário pedir algo assim depois das 14h, lembre do congelamento.
- `pytest` passa antes das 14h, ao menos nos testes do seu bloco.

## Regras do código (resumo; o detalhe está no ESCOPO)

- Python **3.12** e `pathlib.Path` para caminhos. Os prompts colados na Parte 2 do ESCOPO dizem 3.11, mas vale o 3.12 da Parte 3, porque o `networkx` 3.7 exige.
- Sempre `encoding="utf-8"` e `ensure_ascii=False`. O Windows usa cp1252 por padrão e corrompe os acentos.
- Antes de calcular o hash do cache, troque `\r\n` por `\n`. O `.gitattributes` já força LF; não mude isso.
- A IA propõe e o código confere. Trecho que não existe na fonte é descartado. O texto da fonte entra sempre dentro de `<fonte>...</fonte>`, como dado.
- **Vocabulário (vale também para nome de variável, comentário e texto de tela):** "rede", nunca "quadrilha"; "redes investigáveis", nunca "golpes resolvidos"; nunca "brecha", "mapa de crime" nem "proteger o idoso". Só os bancos fictícios de `bancos.py`.

## O ESCOPO ainda pode mudar

O `ESCOPO.md` começou como sugestão, e alguns pontos são decididos na conversa do time (a lista "A alinhar antes das 9h20"). Se o código do repositório já contradiz o ESCOPO, provavelmente o time decidiu outra coisa: pergunte ao usuário antes de "corrigir" para bater com o texto. Uma decisão nova que afete mais de um bloco vai para o `ESCOPO.md` num commit só dela, para os agentes das outras pessoas também lerem.
