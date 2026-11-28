# Pitch do Rastro — 3 minutos na plataforma

Ensaio com a plataforma aberta, perfil Polícia e caixa de entrada selecionados. Os tempos são acumulados, em segundos; a fala termina aos 180 s. Confirmar antes o placar calculado sobre o corpus completo. Se aparecer “modo exemplo”, declarar que são dados ilustrativos e não apresentar seus indicadores como medição real.

| Tempo acumulado (s) | O que falar | O que clicar |
|---|---|---|
| 0–15 | “Ana perdeu R$ 800 num anúncio falso de moto. Aqui está o BO-0001, na caixa de entrada. Sozinho, parece mais um caso pequeno.” | Em **Polícia → Caixa de entrada**, abrir o **BO-0001**. |
| 15–30 | “Para cada 100 BOs de golpe, menos de 3 ações penais. Não é a mesma coorte de casos. O Rastro começa lendo o lote que chegou à delegacia.” | Voltar ao lote e clicar em **Rodar o Rastro no lote**. |
| 30–50 | “A IA lê o texto bagunçado; o código confere cada trecho e padroniza os identificadores. O BO da Ana entrou numa rede: 30 vítimas, R$ 24 mil (conferir com o placar real).” | Acompanhar os cartões e abrir a rede que contém **BO-0001** em **Redes**. |
| 50–70 | “Cada ligação explica o motivo e mostra os trechos de origem. As travas barram homônimos; roteiro parecido fica como sugestão. A IA propõe, o investigador confere.” | Abrir o **Dossiê da rede**, mostrar uma ligação, seus trechos e uma trava. |
| 70–90 | “O banco tem as contestações; a polícia tem os BOs. Consultamos o que coincide sem abrir as bases. A polícia vê quais identificadores bateram e quantas contestações têm.” | Clicar em **Consultar o banco pelo hub** e mostrar o resultado da Polícia. |
| 90–105 | “Agora sou o banco: no resultado do hub, vejo apenas quantos bateram. Não vejo quais identificadores a polícia está investigando.” | No seletor **Você é**, trocar para **Banco** e abrir **Hub**. |
| 105–125 | “De volta à polícia, preparamos o pedido com os fatos de cada conta que bateu. Extratos continuam trancados. Cada conta leva sua fundamentação para análise do juiz.” | Trocar para **Polícia**, voltar ao dossiê e clicar em **Preparar pedido ao juiz**. |
| 125–140 | “O juiz lê o pedido e decide. A assinatura digital é real: se o pedido mudar depois, a verificação recusa.” | Trocar para **Juiz**, abrir o pedido, mostrar as contas e clicar em **Assinar**. |
| 140–155 | “Só agora a polícia abre o cofre das contas autorizadas. O extrato sintético revela o caminho até a conta central. Titular da conta não significa controlador da rede.” | Trocar para **Polícia**, abrir **Pedidos**, clicar em **Abrir cofre** e mostrar o caminho do dinheiro. |
| 155–170 | “Aqui comparamos busca exata, polícia, banco e correlação: acerto, alcance e fusões erradas nas armadilhas. A projeção aplica a taxa medida a 2,26 milhões de BOs anuais: redes investigáveis.” | Abrir **Como medimos**; apontar o placar real, as fusões erradas e a fórmula da projeção, lendo apenas os valores efetivamente medidos. |
| 170–180 | “Dados sintéticos, integrações oficiais simuladas. PSI: demonstração do protocolo; em produção, biblioteca auditada e enclave. O Rastro organiza os indícios. O humano decide.” | Permanecer em **Como medimos**, com o placar visível. |

## Perguntas (2 min)

Respostas para escolher conforme a pergunta, sem precisar ler a lista inteira.

| Pergunta | Resposta curta |
|---|---|
| É só um prompt? | O placar compara com busca exata e cada lado isolado. Citações verificadas, ligações e travas são código; o ganho precisa aparecer na medição. |
| Isso não é o Tentáculos? | O Tentáculos recebe o que o banco comunica; a outra metade está no BO, em texto livre, e o Rastro lê. Não afirmamos conhecer sua análise interna. |
| Vocês inventaram os dados? | Dados reais são sigilosos. Criamos um teste sintético difícil, com gabarito separado do motor. Você pode escrever um BO para testar, com a conexão disponível. |
| Quem paga e como começa? | Bancos e instituições de pagamento têm incentivo direto. O caminho proposto é um piloto, com instalações e contratos separados; polícias também são potenciais clientes. |
| O que diferencia e sustenta o produto? | Leitura do texto livre com lastro, ligações verificáveis e travas medidas contra o gabarito. O método pode melhorar sem compartilhar dados entre clientes. |
| Achou a conta central, achou quem comanda? | Não. A rede é o que o dinheiro mostra; quem a usa depende da investigação. Titular não é controlador, e hipótese não é prova. |
| E o sigilo e o uso indevido? | O hub é o recorte técnico desta demo sintética; a viabilidade jurídica está em aberto nos documentos. Produção exige validação jurídica, acesso por caso e auditoria. |
| O que funciona de verdade? | Leitura da IA, ligações, travas, PSI com X25519, assinatura Ed25519 e log encadeado. Sisbajud, SIMBA, DICT e MED 2.0 são simulados; os dados são sintéticos. |
| Como se compara à Pax e ao antifraude bancário? | A Pax vê a rua; nós vemos o dinheiro. O banco conhece sua base; o Rastro organiza também a história nos BOs e a rede investigável. |

## Plano B

Se a internet cair: “Seguimos em replay, com as respostas já gravadas no cache e as saídas locais; a plataforma continua funcionando.”  
Usar o lote e o BO da Ana já preparados; adiar entradas novas sem cache e declarar “modo exemplo” se esse aviso estiver na tela.
