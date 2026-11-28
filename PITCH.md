# Pitch do Rastro: 3 minutos na plataforma

A plataforma está no ar em https://rastro-hackia.streamlit.app (o link também está no topo do README). Abrir antes de começar, já na página Investigação. A plataforma é só da polícia: não se troca de perfil, e o guia no topo faz cada passo. Os tempos são acumulados, em segundos.

Os números abaixo são os do **modo exemplo** (7 vítimas, R$ 5.400). Se a demo rodar com as saídas reais, trocar pelos números da tela e do placar. Se aparecer "modo exemplo", dizer que são dados ilustrativos.

| Tempo (s) | O que falar | O que clicar |
|---|---|---|
| 0–15 | "Ana perdeu R$ 800 num anúncio falso de moto. Para cada 100 BOs de golpe, menos de 3 viram ação penal. Sozinho, o BO dela seria arquivado." | Página **Investigação** já aberta, com o guia no topo. |
| 15–35 | "Chegaram os BOs de hoje na delegacia. O Rastro lê o lote: a IA tira os dados do texto bagunçado, e o código confere cada trecho." | Guia: **Rodar o Rastro no lote de hoje**. |
| 35–55 | "A Ana não está sozinha: 7 vítimas, de 6 delegacias, pagaram para os mesmos destinos. Cada ligação mostra o motivo e o trecho de cada BO. Homônimo é barrado; ligação incerta fica como provável." | Guia: **Seguir com a rede da Ana**, depois de apontar no grafo a rede e a trava do homônimo. |
| 55–85 | "O banco já avisou o COAF sobre essas contas, e lá a informação fica parada: menos de 1 em 400 comunicações vira relatório. Com a rede montada, o pedido de RIF sai pronto. O RIF aponta uma conta que nenhum BO cita: a conta central." | Guia: **Pedir o RIF ao COAF**. No grafo, a conta central aparece fora da rede, marcada "veio do RIF". |
| 85–110 | "Agora o pedido ao juiz: conta por conta, com o trecho de cada BO e o que veio no RIF. Só entra conta da rede ou do RIF." | Rolar até a etapa aberta e mostrar a minuta. Guia: **Enviar o pedido ao juiz**. |
| 110–125 | "O extrato continua trancado. Na demo, a decisão do juiz é simulada, mas a assinatura é digital de verdade: se o pedido mudar depois, o cofre recusa." | Guia: **Assinatura do juiz (simulada)**. |
| 125–150 | "Só agora o cofre abre, e só as contas autorizadas. O extrato confirma o caminho do dinheiro até a conta central. Titular da conta não é quem comanda a rede: é o ponto de partida da investigação." | Guia: **Abrir o cofre**. No grafo, as setas do dinheiro saem das contas da rede para a conta central. |
| 150–170 | "Cada passo ficou registrado numa cadeia por hash. E medimos: busca exata, só a polícia e polícia mais RIF, contra um gabarito com armadilhas. Redes investigáveis, não BOs soltos." | **Como medimos**: apontar o placar, lendo só os valores medidos. |
| 170–180 | "Dados sintéticos, COAF e juiz simulados. O Rastro organiza os indícios e faz o pedido certo. O humano decide. O link está no README: escrevam um BO de vocês, e a IA lê na hora." | Ficar em **Como medimos**. |

## Perguntas (2 min)

| Pergunta | Resposta curta |
|---|---|
| É só um prompt? | Não. O placar compara com busca exata e com a polícia sem o RIF. A conferência dos trechos, as ligações e as travas são código; o ganho aparece na medição. |
| Quem usa? | O investigador de estelionato. O banco e o COAF não usam a plataforma: o banco comunica ao COAF como já faz hoje, e o COAF responde ao pedido da polícia. |
| Isso não é o Tentáculos? | O Tentáculos parte do que o banco comunica. A outra metade está no BO, em texto livre, e o Rastro lê. Não afirmamos conhecer a análise interna dele. |
| Por que o RIF, e não acesso direto ao banco? | É o canal que a lei já prevê: o banco comunica, o COAF consolida, a polícia pede com procedimento aberto. A rede montada é a medida anterior que fundamenta o pedido. |
| E o sigilo? | O RIF é sigiloso: na tela não há exportação, e cada acesso vai para a auditoria. O extrato só sai com a assinatura do juiz, e só das contas autorizadas. Produção exige validação jurídica e acesso por caso. |
| Vocês inventaram os dados? | Dados reais são sigilosos. Criamos um corpus sintético difícil, com gabarito separado do motor, e medimos contra ele. |
| Achou a conta central, achou quem comanda? | Não. A rede é o que o dinheiro mostra. Titular não é controlador, e o RIF é inteligência, não prova. |
| O que funciona de verdade? | Leitura da IA, conferência dos trechos, ligações e travas, o pedido de RIF montado da rede, assinatura Ed25519 e log encadeado. COAF, SEI-C, juiz, Sisbajud e MED 2.0 são simulados. |
| Como se compara à Pax e ao antifraude bancário? | A Pax vê a rua; nós vemos o dinheiro. O banco conhece a própria base; o Rastro junta a história que está nos BOs e faz o pedido que tira a comunicação da gaveta. |

## Plano B

Se a internet cair ou o link não abrir: rodar `python rodar.py` no notebook e usar http://localhost:8501. "Seguimos em replay, com as respostas já gravadas e as saídas locais; a plataforma continua funcionando." Usar o lote e o BO da Ana já preparados e declarar "modo exemplo" se o aviso estiver na tela.
