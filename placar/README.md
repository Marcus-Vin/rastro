# Placar: a prova da tese

O placar mede cada sistema contra um **gabarito** que nasce em código, antes de qualquer texto existir. Quem escreveu o gabarito não escreveu o motor, e o motor nunca lê o gabarito.

## Como rodar

```
python -m placar              # busca exata + placar
python -m placar.prompt_unico # concorrente "prompt único" (replay; ao vivo só com o ok do time)
python -m placar.auditoria    # confere se o corpus não está fácil demais nem vazando a resposta
```

Os dados vêm de `RASTRO_DADOS`, ou de `dados/` se o corpus existir, ou de `dados/exemplo/`. O placar lê os `saidas/grupos_*.json` que existirem (e `saidas/rifs.json`, se houver) e grava `saidas/placar.json`. Com `NEO4J_URI`, as redes da polícia vêm do grafo, gravadas por `python -m rastro.policia`.

## Os sistemas comparados

| Sistema | O que é |
|---|---|
| `busca_exata` | regex no texto cru, sem IA e sem padronizar: o que já dá para fazer hoje |
| `prompt_unico` | todos os BOs num prompt só, no modelo mais forte: responde "é só um prompt?" |
| `policia` | o Rastro Polícia sozinho, lendo os BOs |
| `banco` | o Rastro Banco sozinho, lendo as contestações e os sinais das contas |
| `cruzado` | **polícia + RIF**: as redes da polícia unidas pelo que o RIF do COAF devolve. **É o número que prova a tese** (o nome `cruzado` ficou no JSON para não quebrar código) |

O `cruzado` é montado pelo próprio placar:
- cada rede da polícia vira um pedido de RIF com os identificadores dela como alvos: os gravados no grafo pela esteira (ou, sem `NEO4J_URI`, os de `saidas/policia_ids.json`), `chave:...` e `conta:...`, mais as contas do grupo. Sem eles, só as contas;
- uma comunicação bate com o pedido pela conta (`conta:`) ou por uma das chaves Pix da conta (`chave:` contra as `chaves_pix` da comunicação), sempre por igualdade depois de padronizar: chave a 1 dígito não bate, porque o COAF não faz busca aproximada;
- o RIF traz as contas comunicadas ao COAF e as contrapartes delas (ex.: a conta central que recebe de várias laranjas), e essas contas passam a valer como contas da rede que pediu, mesmo que ela só tivesse a chave;
- redes da polícia que caem no mesmo RIF, ou em RIFs com uma conta em comum, viram uma rede só;
- os grupos do banco cujas contas o RIF traz entram junto, porque foi pela comunicação do banco que o dado chegou ao COAF.

De onde vêm os RIFs (o `placar.json` diz em `rif.fonte`):

| `rif.fonte` | Quando |
|---|---|
| `rifs.json` | o consumidor do RIF já gravou `saidas/rifs.json`: o placar liga cada RIF à rede que o pediu pelo `pedido_id` e pelos alvos do pedido em `saidas/coaf_pedidos.json` (sem esse arquivo, liga só pelas contas) |
| `dados/rifs.jsonl` | os RIFs prontos do P1 (`python -m gerador.rifs`): para cada rede, voltam os RIFs cuja `conta_alvo` está nos alvos `conta:` ou cuja chave do titular está nos alvos `chave:`, a mesma busca do `pedir_rif` na demo |
| `simulado` | só sem `dados/rifs.jsonl`: monta os RIFs na hora com `dados/coaf_comunicacoes.jsonl` (`rifs_simulados`) |

Nos dois últimos casos, as contas que o banco marcou como suspeitas (`saidas/banco_suspeitas.json`) também entram na base, só com a conta e as chaves dela. Com o mesmo histórico, os RIFs prontos dão o mesmo `cruzado` que o simulado (`tests/test_rifs.py`, paridade).

Só o placar enxerga os dois lados, e só para medir. No produto, ninguém enxerga.

## O que cada métrica mede

- **Acerto:** dos pares de casos que o sistema juntou, quantos estão mesmo na mesma rede. Mede se ele inventa ligação. O BO e a contestação da mesma vítima solta ficam de fora: juntar os dois é certo (é a mesma pessoa), mas não é uma rede.
- **Alcance:** dos pares que existem no gabarito (BOs **e** contestações), quantos o sistema juntou. Mede quanto da rede ele enxerga. A polícia sozinha não vê as contestações, e o banco sozinho não vê os BOs. Por isso o alcance sobe quando os dois lados se cruzam.
- **Fusões erradas:** quantas vezes o sistema caiu numa armadilha, por exemplo juntando um homônimo honesto, ligando casos por um texto padrão de delegacia ou apontando um comerciante honesto como suspeito. **Tem que ser zero:** uma ligação errada põe um inocente num pedido ao juiz.
- **Precisão das contas:** das contas apontadas como suspeitas, quantas são mesmo de uma rede.
- **R-1:** quantas vítimas da rede da Ana o sistema achou. Uma vítima com BO e contestação conta uma vez.

## A projeção

> 2,26 milhões de BOs de estelionato por ano × a fração de BOs que o melhor sistema pôs numa rede certa = BOs por ano que **viram redes investigáveis**.

Nunca "golpes resolvidos": o que o Rastro entrega é a rede pronta para investigar, com lastro para o juiz.

Só entram os BOs de **grupos limpos**: o BO conta se está numa rede do gabarito, se o grupo tem outro item da mesma rede e se o grupo não tem item de outra rede, item solto nem par de armadilha "não pode juntar". Um BO num grupo misturado não está numa rede investigável, mesmo com um vizinho da mesma rede, porque a ligação errada põe um inocente no pedido ao juiz. O denominador são todos os BOs do gabarito, em rede ou soltos.

No `placar.json`, além de `fracao_em_redes`, `bos_em_redes`, `bos_ano` e `sistema_base`, a `projecao` traz `bos_certos` (BOs que entraram na fração), `bos_descontados` (os que a regra antiga contava e saíram por estar em grupo misturado), `fusoes_erradas_base` (as fusões erradas do sistema-base) e `aviso` (texto curto quando há fusão errada no sistema-base; `null` quando não há).

## As armadilhas do corpus

| Armadilha | O certo |
|---|---|
| homônimo honesto (mesmo nome, CPF diferente) | não juntar |
| chave com 1 dígito trocado pela vítima | juntar como provável |
| chave a 1 dígito, mas de outra pessoa | não juntar |
| mesmo roteiro de golpe em 3 redes diferentes | não juntar |
| parágrafo padrão de escrivão | não agrupar por isso |
| telefone da vítima e 0800 do banco | não usar para ligar |
| telefone de central de marketplace | não usar para ligar |
| comerciante honesto com muitos pagadores | não marcar como suspeito |

## O que a auditoria confere

`python -m placar.auditoria` sai com código 1 se houver FALHA. Além do formato, da cobertura do gabarito, da conta central só no extrato, dos RIFs prontos e do vocabulário, ela confere:

| Seção | O que confere |
|---|---|
| Justiça do gabarito | nenhuma chave ou conta do golpista em dois grupos; nome de recebedor repetido entre grupos só com armadilha de homônimo; juntar o BO e a contestação da mesma vítima solta não conta como erro |
| Armadilhas | cada uma das 8 existe de fato: a chave a 1 dígito da chave da rede, o vizinho de outro titular e outro banco, as frases do roteiro em redes com contas diferentes, o 0800 e o telefone da vítima, o telefone genérico em 3 ou mais grupos, o comerciante antigo com muitos pagadores e repasse lento |
| Sinais da conta | cada sinal em todos os limiares: FALHA se separa perfeitamente as laranjas das honestas, ALERTA se o F1 passa de 0,9 |
| Teto | o máximo que a polícia, o banco e a polícia + RIF conseguem lendo o texto sem erro, calculado pelo próprio placar |
| Coerência | BO e contestação da mesma vítima (E2E, valor, hora e conta), comprovante e extrato, formato das contas, dos CPFs e das chaves |
| Saídas | os `saidas/grupos_*.json` só citam itens e contas do corpus que o placar lê |

O `tests/test_corpus.py` repete as checagens que já passam (coerência, armadilhas, colisões de chave e conta) e confere que `dados/` é o que o gerador produz hoje.

## Perguntas do júri

- **"É só um prompt?"** O placar compara o pipeline com a busca exata e com um prompt único no modelo mais forte. A diferença está nas fusões erradas: o pipeline confere cada trecho e aplica as travas.
- **"Vocês inventaram os dados?"** Dado real é sigiloso. Montamos um teste difícil, com gabarito e armadilhas, e a auditoria mostra que ele não entrega a resposta: ela testa cada sinal da conta em todos os limiares, e o melhor sozinho fica em F1 0,87, sem separar as contas laranja das outras.
