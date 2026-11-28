# RIF: pesquisa jurídica e como funciona de verdade

> Pesquisado em 28/11/2026 para o Bloco 5 do `ESCOPO.md` (RIF e COAF simulado). **Não é parecer jurídico.** Várias fontes são reportagens e artigos, não o texto das decisões; o que está marcado como "conferir" precisa ser lido na fonte primária antes de ir para o pitch. O ok jurídico é do Carlos Eduardo.

## A decisão

**O RIF substitui o hub cego** (decidido em 28/11/2026). A ponte entre o banco e a polícia passa a ser o canal que a lei já prevê: banco → comunicação ao COAF → pedido da polícia pelo SEI-C → RIF. Na demo, o COAF e o SEI-C são simulados.

**Por quê:**
- o hub (PSI) ainda é cruzar dado pessoal, e a revisão jurídica do `docs/IDEIA.md` (§6) já tinha descartado isso;
- do lado da polícia, o Rastro só guarda o que veio de BO e de RIF, que a polícia já pode tratar.

**O que não muda:** o RIF continua sigiloso dentro da polícia. O Tema 990 exige que o destinatário preserve o sigilo, e o vazamento é crime (LC 105, art. 10). Por isso o log registra cada abertura de RIF, e não existe botão de exportar.

## Como o RIF nasce

1. **O banco comunica ao COAF pelo Siscoaf.** A comunicação pode ser de operação suspeita (depois da análise) ou automática (por valor). O banco não produz RIF.
2. **Prazos do banco** (Circular BCB 3.978/2020; conferir os artigos no texto consolidado):
   - monitoramento e seleção em até 45 dias, contados da operação;
   - análise em até 45 dias, contados da seleção (art. 43);
   - comunicação até o dia útil seguinte à decisão de comunicar (art. 48, §2º).
3. **O COAF guarda a comunicação na base.** A maioria fica lá parada:

| Ano | Comunicações | RIFs |
|---|---|---|
| 2023 | ~5,5 mi | 16.411 (90,2% vindos de pedidos pelo SEI-C) |
| 2024 | ~7,5 mi | 18.762 (menos de 0,25% das comunicações) |
| 2025 | base acumulada com mais de 65 mi | 20.548 (recorde) |

   - **Bancos:** as comunicações deles subiram de 248.878 em 2020 para 1.199.644 em 2025.
   - **Pedidos:** em 2025, o COAF recebeu 24.378 pedidos de intercâmbio, 12.937 deles da Polícia Civil.
4. **O RIF sai de dois jeitos:**
   - **de ofício:** o COAF manda por iniciativa própria (Lei 9.613, art. 15);
   - **por intercâmbio:** a polícia ou o MP registra no SEI-C os alvos, o número do procedimento e o motivo. O COAF procura na base. Se não acha nada, avisa e não produz RIF. **É o caminho da grande maioria.**
5. **O RIF é inteligência, não prova.** Ele indica onde investigar.

**Por que demora:** o prazo de análise do banco, mais a triagem do COAF, que é a etapa maior e menos previsível. Mesmo chegando tarde, o RIF traz o que o BO não tem: o titular, outras contas, pessoas ligadas, o volume movimentado e as contrapartes.

## O pedido de RIF sem juiz: situação em 28/11/2026

| Quem | O que decidiu |
|---|---|
| STF, Tema 990 (2019) | o compartilhamento de ofício pelo COAF, sem juiz, é constitucional |
| STF, 1ª Turma (Rcl 61.944, 2024; Zanin) | o Tema 990 também cobre o envio a pedido da polícia |
| STJ, 5ª Turma (2024) | não precisa de inquérito instaurado; basta um procedimento formal (ex.: VPI), com sigilo e controle judicial posterior |
| STJ, 3ª Seção (RHC 196.150/GO, maio de 2025, 6 a 3) | o pedido direto do MP ou da polícia sem juiz não vale |
| Moraes, liminar no Tema 1404 (RE 1.537.165/SP, 27/03/2026) | o pedido vale se cumprir 6 requisitos cumulativos; segundo as matérias, um deles é que o RIF não pode ser a primeira nem a única medida investigativa, e o descumprimento torna a prova ilícita (**conferir no texto da decisão**) |
| Gilmar Mendes | até o Plenário julgar o Tema 1404, o pedido direto exige autorização judicial |
| STF, 2ª Turma (nov/2026; voto-vista de Toffoli) | validou o pedido de RIF feito por delegado da PF antes da instauração formal da investigação |
| Plenário do STF (Tema 1404) | ainda não julgou; o julgamento chegou a ser marcado para 14/05/2026, e uma matéria de novembro diz que segue sem data |

**Para a demo:** seguir o caminho mais exigente: procedimento formal aberto, motivo escrito e a rede de BOs como medida anterior ao RIF. **No pitch:** "pelo canal oficial do COAF, com procedimento aberto e a rede já montada". Não dizer que a polícia pede RIF sem juiz como se fosse pacífico.

## Empresa privada tratando dado de investigação (ACT)

- **O que a LGPD diz:** o art. 4º, §2º, proíbe a empresa privada de tratar dados de segurança pública e investigação penal (inciso III). A exceção é o procedimento "sob tutela de pessoa jurídica de direito público", com duas condições:
  - um **informe específico à ANPD**;
  - o limite do **§4º**: a empresa privada não pode tratar a totalidade do banco de dados, salvo empresa de capital integralmente público.
- **Leitura:** o ACT (ou o contrato) é o instrumento que põe o Rastro sob a tutela da polícia. Se houver pagamento, o caminho é contrato (ex.: CPSI da LC 182), não ACT.
- **O que não achamos:** orientação da ANPD sobre esse informe, caso prático de ACT desse tipo e regra sobre fornecedor processando o conteúdo do RIF.

## A confirmar com o Carlos Eduardo

1. Qual entendimento vale hoje para o pedido de RIF sem juiz, e qual frase usar no pitch.
2. Os 6 requisitos da liminar do Moraes, lidos no texto, e se o pedido da demo cumpre todos.
3. Se o conteúdo do RIF pode ser processado por software de fornecedor privado na infra da polícia, sob ACT.

## Fontes

**STF:**
- [Polícia pode pedir compartilhamento de dados ao Coaf sem autorização judicial prévia](https://portal.stf.jus.br/noticias/verNoticiaDetalhe.asp?idConteudo=520437&ori=1)
- [STF reitera que polícia pode pedir compartilhamento de dados ao Coaf](https://portal.stf.jus.br/noticias/verNoticiaDetalhe.asp?idConteudo=531311&ori=1)

**Conjur:**
- [STF valida requisição de RIF por delegado antes do inquérito (nov/2026)](https://conjur.com.br/2026-nov-04/stf-valida-requisicao-de-rif-do-coaf-por-delegado-antes-do-inquerito/)
- [RIF por encomenda após o Tema 1.404 (jul/2026)](https://conjur.com.br/2026-jul-17/rif-por-encomenda-apos-o-tema-1-404-desconformidades/)
- [STF julga uso de relatórios do Coaf por encomenda em 14 de maio](https://conjur.com.br/2026-mar-31/stf-vai-julgar-uso-de-relatorios-do-coaf-por-encomenda-em-14-de-maio-2/)
- [Provas do Coaf sem autorização judicial (out/2025)](https://conjur.com.br/2025-out-06/provas-em-dados-do-coaf-sem-autorizacao-judicial-em-que-ponto-estamos/)
- [Autoridade policial pode acionar Coaf antes de instaurar inquérito (STJ, 2024)](https://conjur.com.br/2024-mai-21/autoridade-policial-pode-acionar-coaf-antes-de-instaurar-inquerito-decide-stj/)
- [Coaf aumenta produção de RIFs em 2024](https://www.conjur.com.br/?p=840463)

**Migalhas:**
- [Para Gilmar, requisição ao Coaf exige autorização judicial](https://www.migalhas.com.br/quentes/438536/para-gilmar-requisicao-de-dados-ao-coaf-exige-autorizacao-judicial)
- [Tema 1.404: quem pode pedir o RIF?](https://www.migalhas.com.br/depeso/464540/tema-1-404-quem-pode-pedir-o-rif)
- [1ª Turma do STF: Coaf pode enviar dados à polícia sem decisão judicial](https://www.migalhas.com.br/quentes/404712/1-turma-do-stf-coaf-pode-enviar-dados-a-policia-sem-decisao-judicial)

**Outras análises do Tema 1404:**
- [Estratégia: Tema 1404, STF fixa regras para uso de relatórios do Coaf](https://cj.estrategia.com/portal/tema-1404-stf-fixa-regras-para-uso-de-relatorios-do-coaf/)

**COAF:**
- [O que faz o Coaf (PDF)](https://www.gov.br/coaf/pt-br/centrais-de-conteudo/publicacoes/publicacoes-do-coaf-1/OquefazoCoaf.pdf)
- [Recorde de 20.548 RIFs (RGI 2025)](https://www.gov.br/coaf/pt-br/assuntos/noticias/ultimas-noticias/produtividade-do-coaf-cresce-e-bate-novo-recorde-com-20-548-rifs-aponta-novo-relatorio-de-gestao-integrado-2025)

**Números na imprensa:**
- [Correio da Manhã: de 7,5 milhões de alertas, 0,25% viraram relatório](https://www.correiodamanha.com.br/economia/2025/09/218241-de-75-milhoes-de-alertas-ao-coaf-somente-025-viraram-relatorio.html)
- [Metrópoles: comunicações de bancos ao Coaf saltam](https://www.metropoles.com/brasil/bancos-comunicacoes-coaf-saltam)

**Leis e normas:**
- [LGPD (Lei 13.709/2018), no Planalto](https://planalto.gov.br/ccivil_03/_ato2015-2018/2018/Lei/L13709.htm)
- [Circular BCB 3.978/2020 (PDF)](https://normativos.bcb.gov.br/Lists/Normativos/Attachments/50905/Circ_3978_v6_P.pdf)
