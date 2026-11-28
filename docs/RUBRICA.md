# Rastro: o que falta para o "excelente" na rubrica

> Registrado em 28/11/2026, manhã. Cruza a rubrica do Hack IA Brasil com a proposta de demo (só o Rastro da polícia, 4 telas, modo replay). O plano já chega ao "bom" nos quatro critérios; abaixo está o que falta para o "excelente". **Nada aqui está decidido:** o grupo revisa junto.

---

## Impacto
**Excelente:** ataca um problema grande, de muita gente, e dá para ver a diferença que faz.

- **Mostrar a diferença na tela.** O plano mostra o resultado, mas não o antes e o depois.
  - Abrir com "antes: BO de R$ 800, arquivado".
  - Virar para "depois: vítima nº 30 de uma rede de R$ 24 mil, que vale investigar" (números ilustrativos, do mundo sintético).
- **Fechar com a projeção para o Brasil:** ~2 milhões de BOs por ano × a taxa medida = N mil BOs por ano que **viram redes investigáveis**. Nunca dizer "golpes resolvidos".

## Inovação
**Excelente:** faz algo que não seria possível sem IA, ou de um jeito que ninguém fez.

- **O placar é a prova, e precisa ser justo:**
  - a busca exata roda sobre o **texto cru**, com regex, e não sobre o que a IA já extraiu (senão o ganho da IA some);
  - o prompt único usa o mesmo modelo, com um prompt decente.
- **Contra o Tentáculos, dizer só o que sabemos:** "eles cruzam o que o banco manda; nós lemos o que a vítima escreve".

## Aplicação real
**Excelente:** tem um caminho concreto para chegar em quem precisa e crescer.

- **"Quem paga?" ainda não tem resposta**, e é a pergunta do Bilfinger. Decidir **hoje, antes do pitch**.
  - Sugestão para o grupo avaliar: o **Estado paga a instalação da polícia** (LC 182), que é a que aparece na demo; o banco fica como o segundo produto.
- **Dizer o caminho concreto:**
  - piloto com uma delegacia de estelionato, pela LC 182 (CPSI) ou por acordo de cooperação técnica, rodando na infra da polícia;
  - depois, cada Polícia Civil é um contrato;
  - o Rastro do banco é o segundo produto.

## Execução técnica
**Excelente:** funciona de ponta a ponta, com a IA fazendo trabalho de verdade, e aguenta o teste dos jurados.

1. **Prometer só o que roda.** O pitch não cita como se estivessem na demo o lado do banco, os prints em imagem nem a minuta ao juiz.
2. **Deixar claro que a IA é real.** O replay guarda saídas reais da IA, e um comando refaz tudo ao vivo (ex.: `--ao-vivo`, com a chave do time, nunca commitada).
3. **Aguentar o jurado.** Um BO de falso parente ou sem sentido cai em "caso novo, sem ligação", com o motivo, sem quebrar a tela.

---

## Ajustes propostos no plano da demo

| # | Ajuste | Critério | Dono |
|---|---|---|---|
| 1 | **Tela 0, antes e depois** (texto e dois números) | Impacto | P4 |
| 2 | **Decidir "quem paga"** de manhã | Aplicação real | Grupo |
| 3 | **Busca exata sobre o texto cru** no placar | Inovação | P1 (dona do gabarito) |
| 4 | **Checklist do pitch:** cada frase tem uma tela que a comprova | Execução técnica | P4, no ensaio das 15h |

Os ajustes 1 e 4 cabem no horário sem mexer no congelamento das 14h.
