# Placar: a prova da tese

O placar mede cada sistema contra um **gabarito** que nasce em código, antes de qualquer texto existir. Quem escreveu o gabarito não escreveu o motor, e o motor nunca lê o gabarito.

## Como rodar

```
python -m placar              # busca exata + placar
python -m placar.auditoria    # confere se o corpus não está fácil demais nem vazando a resposta
```

Os dados vêm de `RASTRO_DADOS`, ou de `dados/` se o corpus existir, ou de `dados/exemplo/`. O placar lê os `saidas/grupos_*.json` que existirem e grava `saidas/placar.json`.

## Os sistemas comparados

| Sistema | O que é |
|---|---|
| `busca_exata` | regex no texto cru, sem IA e sem padronizar: o que já dá para fazer hoje |
| `policia` | o Rastro Polícia sozinho, lendo os BOs |
| `banco` | o Rastro Banco sozinho, lendo as contestações e os sinais das contas |
| `cruzado` | polícia + banco unidos pelas contas que bateram no hub cego. **É o número que prova a tese** |

O `cruzado` é montado pelo próprio placar. Só o placar enxerga os dois lados, e só para medir. No produto, ninguém enxerga.

## O que cada métrica mede

- **Acerto:** dos pares de casos que o sistema juntou, quantos estão mesmo na mesma rede. Mede se ele inventa ligação.
- **Alcance:** dos pares que existem no gabarito (BOs **e** contestações), quantos o sistema juntou. Mede quanto da rede ele enxerga. A polícia sozinha não vê as contestações, e o banco sozinho não vê os BOs. Por isso o alcance sobe quando os dois lados se cruzam.
- **Fusões erradas:** quantas vezes o sistema caiu numa armadilha, por exemplo juntando um homônimo honesto, ligando casos por um texto padrão de delegacia ou apontando um comerciante honesto como suspeito. **Tem que ser zero:** uma ligação errada põe um inocente num pedido ao juiz.
- **Precisão das contas:** das contas apontadas como suspeitas, quantas são mesmo de uma rede.
- **R-1:** quantas vítimas da rede da Ana o sistema achou. Uma vítima com BO e contestação conta uma vez.

## A projeção

> 2,26 milhões de BOs de estelionato por ano × a fração de BOs que o melhor sistema pôs numa rede certa = BOs por ano que **viram redes investigáveis**.

Nunca "golpes resolvidos": o que o Rastro entrega é a rede pronta para investigar, com lastro para o juiz.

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

## Perguntas do júri

- **"É só um prompt?"** O placar compara o pipeline com a busca exata e, se der tempo, com um prompt único no modelo mais forte. A diferença está nas fusões erradas: o pipeline confere cada trecho e aplica as travas.
- **"Vocês inventaram os dados?"** Dado real é sigiloso. Montamos um teste difícil, com gabarito e armadilhas, e a auditoria mostra que ele não entrega a resposta: nenhum sinal sozinho separa as contas laranja das honestas.
