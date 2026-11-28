> **Cópia do documento da ideia, trazida para o repo do código em 28/11/2026 para o time ficar alinhado.** O que vale para a demo é o `ESCOPO.md`. Atenção: a seção 6 abaixo diz "duas instalações, nenhum cruzamento", mas o `ESCOPO.md` adota o hub com cruzamento cego. Esse conflito está aberto no item 1 de "A alinhar" do `ESCOPO.md`.

# Rastro: estado atual da ideia (Hack IA Brasil 2026)

> Documento vivo para o time discutir e melhorar a ideia. Não é o repositório do código, que será criado no dia, a partir das 9h20.
> Última atualização: 28/11/2026, manhã. O desenho legal (duas instalações, sem cruzamento) está na seção 6 e na memória do time (`decisions/duas-instalacoes-sem-cruzamento`, `notes/revisao-juridica-verificada`).

---

## 1. O hackathon

- **Hack IA Brasil:** sábado, 28/11/2026, das 8h às 18h, na Medway (João Pessoa). Nossa track é **Segurança**.
- **Horários:** código só das 9h20 às 16h (cerca de 7h). O repo é criado no dia, e eles podem pedir o histórico de commits. Submissão às 16h e pitch às 16h30, com **3 min de apresentação e 2 min de perguntas**.
- **Os jurados rodam o repositório.**
- **Prêmio:** 1º lugar com fast track para a **IA Brasil Fellowship** (Pedro Franceschi/Brex e Victor Lazarte/Diffusion). O site diz: "o foco é achar pessoas, não só projetos", jovens "com talento técnico excepcional".
- **O guia diz:** "Preferimos um projeto ambicioso com uma demo real a um projeto simples e seguro."

**Rubrica (nível excelente):**
| Critério | O que pedem |
|---|---|
| Impacto | Problema grande, de muita gente, e dá para ver a diferença |
| Inovação | Não seria possível sem IA, ou ninguém fez desse jeito |
| Aplicação real | Caminho concreto para chegar a quem precisa e crescer |
| Execução técnica | Funciona de ponta a ponta, a IA faz trabalho de verdade e aguenta o teste dos jurados |

**Jurados:**
- **Fernando Bilfinger** (Praso): negócio e distribuição. Vai perguntar "quem paga? como chega?".
- **Carolina Bartunek** (Diffusion, ex-Brex e Goldman): mercado, "por que agora", defensabilidade e narrativa. Conhece bem o mercado de fraude.
- **3º jurado: desconhecido.** Precisamos de defesa técnica contra "isso é só um prompt?".

**Exemplos proibidos pelo guia** ("não sigam"), e dois deles ficam perto da nossa ideia:
- "mapa de violência que cruza denúncias e BOs para a prefeitura prevenir crimes";
- "golpe de falso parente no Pix contra idoso".

➡️ Nunca usar "mapa de crime" nem "proteger o idoso". O golpe do falso parente não pode ser o nosso caso principal.

---

## 2. O problema

| Dado | Número | Fonte |
|---|---|---|
| BOs de estelionato em 2025 | **2,26 milhões** (258 por hora) | Anuário FBSP 2026 ([Folha](https://www1.folha.uol.com.br/cotidiano/2026/07/brasileiros-sofreram-258-golpes-por-hora-em-2025-crime-quintuplicou-desde-2018.shtml), [A Tarde](https://atarde.com.br/brasil/mais-de-2-milhoes-de-golpes-como-o-estelionato-virou-epidemia-no-brasil-1396267)) |
| Ações penais por estelionato | **63,7 mil** (menos de 3 para cada 100 BOs no mesmo ano) | Anuário FBSP 2026 |
| Presos | **4,8 mil** | Anuário FBSP 2026 |
| Vítimas de golpe | **1 em cada 3 brasileiros** perdeu dinheiro em um ano (cerca de R$ 112 bi) | FBSP/Datafolha ([InfoMoney](https://www.infomoney.com.br/brasil/datafolha-golpes-virtuais-atingem-1-3-dos-brasileiros-e-envolvem-r-112-bi-em-1-ano/)) |
| Efetivo da Polícia Civil | **55%** do previsto | FBSP, Raio-X das Forças |
| Golpes por Pix reconhecidos pelos bancos (jan a set/2026) | **R$ 5,74 bi**, e o MED devolveu só **13,4%** | Dados abertos do BC ([Mundo das Fintechs](https://mundodasfintechs.com/med-pix-golpes-devolucao-766-milhoes-2026-13-por-cento-banco-central.html)) |

⚠️ **Cuidado com a frase "97% nunca são investigados".** Dividir as ações penais pelos BOs do mesmo ano não prova isso, porque não é a mesma coorte de casos. No pitch, dizer: **"para cada 100 BOs de golpe, menos de 3 ações penais"**.

---

## 3. As causas que escolhemos atacar

1. **Falta gente, e por isso "não vale investigar".** O recurso escasso é a hora de investigador. Um golpe de R$ 800, sozinho, não paga essa hora e morre na pilha. Um depoimento da pesquisa Conseg (2009) diz: "os que têm indício de autoria são os atendidos".
2. **Casos que parecem separados são um problema só.** A mesma rede faz centenas de vítimas, registradas em BOs isolados (às vezes em estados diferentes) e escritos de jeitos diferentes. Ninguém tem a visão da rede.
3. **O golpista não tem rosto.** Tudo o que ele mostra é descartável: conta laranja, chip de outra pessoa, perfil falso. Seguir o fio leva a um laranja, não ao chefe.

**Causas secundárias:**
- o dinheiro é mais rápido que a polícia;
- o crime atravessa estados;
- o golpe compensa (risco baixo, conta laranja e dados vazados baratos);
- o acesso ao dado é burocrático;
- pistas se perdem antes da análise (anúncio apagado, comprovante incompleto).

### A frase-chave
> **O golpe virou industrial; a investigação continuou artesanal.**

O problema é de **escala**, e escala é o que o humano não tem e a IA tem. **A IA olha tudo, e o humano decide.**

| A IA... | O humano... |
|---|---|
| lembra de tudo e compara cada caso com todos os outros, em todos os estados (1.000 BOs ≈ 500 mil pares) | lembra do que leu na semana, na delegacia dele |
| lê a bagunça em escala: chave escrita de 10 jeitos, erro de digitação, print | lê bem, mas 30 BOs, não 3 mil |
| vê o que o olho não compara: a mesma mesa em duas fotos, as mesmas frases em conversas diferentes, o mesmo ritmo de horário | só percebe se viu os dois casos por acaso |
| faz conta em extrato: soma, horário e valor fracionado em dezenas de contas | leva dias por conta |
| não cansa e não escolhe: o caso de R$ 800 recebe a mesma atenção | precisa escolher, e o pequeno sempre perde |

O humano continua melhor em: decidir, assinar e responder pela decisão; ir a campo; julgar o contexto (ex.: aquela "laranja" é uma vítima que foi enganada).

---

## 4. A solução: o Rastro

**Um agente investigador do crime financeiro** (golpe, conta laranja, fintech de fachada, lavagem).

**Em uma frase:** o Rastro transforma centenas de golpes pequenos que ninguém investiga numa rede só e segue o dinheiro até quem está por trás.

### Como cada causa é atacada
- **Contra a falta de gente:** o agente faz o trabalho que hoje consome a hora do investigador. Lê os BOs e os comprovantes, consulta as fontes livres e escreve os pedidos ao banco, à operadora e ao juiz, prontos para assinar.
- **Contra os casos separados:** junta os casos da mesma rede mesmo quando cada vítima escreveu os dados de um jeito. 147 golpes de R$ 800 viram uma rede de R$ 312 mil (exemplo ilustrativo), e agora vale investigar.
- **Contra o golpista sem rosto:** procura o que ele **não consegue trocar**:
  - **o caminho do dinheiro**, camada por camada, até onde ele para (a conta-funil ou o saque);
  - **quem opera as contas**: o laranja empresta a conta, mas quem mexe nela é o golpista. O mesmo celular operando contas diferentes, o mesmo recrutador e o mesmo procurador apontam para essa pessoa;
  - **o jeito**: as mesmas fotos do produto, tiradas no mesmo lugar, e o mesmo roteiro com os mesmos erros. Isso é pista para buscar o resto, não prova de identidade.

**Regra que vale para tudo:** o agente separa **fato** (veio de uma fonte) de **hipótese** (ele está supondo). Se um dado novo contradiz a hipótese, ele a abandona e muda o caminho. É isso que evita acusar o laranja achando que ele é o chefe. Cada afirmação fica ligada à fonte (página do BO, linha da resposta do banco). O agente levanta **indícios** e prepara os pedidos; não produz prova. A prova vem do que o juiz autoriza.

### Técnicas que o agente usa
Legenda: 🟢 consulta livre · 🟡 pedido sem juiz (só nome, filiação e endereço) · 🔴 precisa de juiz. **A classificação legal precisa ser conferida com alguém do Direito.**

**Dinheiro (dados dos bancos):**
- 🔴 cruzar a hora do golpe com a hora da transferência e do repasse (o laranja que repassa sempre em 2 min é operado por outra pessoa ou por um robô);
- 🔴 seguir os valores fracionados (entra R$ 800, saem 3× R$ 266), para ligar camadas mesmo sem extrato completo;
- 🔴 achar a conta de passagem (saldo sempre perto de zero, giro alto) e a convergência (várias contas alimentando a mesma);
- 🔴 achar o ponto de saída: saque em caixa (tem hora, lugar e câmera, que é onde a Pax entra), cripto, aposta, maquininha;
- 🟡/🔴 dados de abertura da conta: contas abertas dias antes do golpe, mesmo e-mail ou telefone de cadastro;
- 🔴 **logs de acesso (IP e aparelho): o mesmo celular operando várias contas de laranjas diferentes**;
- 🔴 CCS do Banco Central: em quais bancos a pessoa tem conta (*a confirmar*);
- o ID único da transação no comprovante, que o banco rastreia;
- o horário de atividade: golpe tem "expediente".

**Telefone:** 🟡 titular do chip · 🔴 **IMEI (troca o chip, mas não troca o celular)** · 🔴 antena (ERB) na hora da conversa · 🔴 dados da conta de WhatsApp.

**Internet:** 🟢 busca reversa de fotos e comparação do fundo da foto · 🟢 dono do domínio, hospedagem e modelo do site falso · 🟢 o mesmo código de rastreamento em sites "diferentes" · 🟢 o texto e o roteiro da conversa.

**Pessoas e empresas:** 🟢 CNPJ e sócios da fintech ou loja de fachada · 🟡 ligação entre laranjas (mesmo endereço, família, recrutador) · base policial: antecedentes e a mesma conta ou telefone em outros estados.

**Vítima e BO:** linha do tempo (hora do golpe, do Pix e do BO); preservar o comprovante, o print e o link do anúncio antes que sumam.

**Como o agente pensa:**
- mantém hipóteses concorrentes ("o chefe é A" contra "A é só mais um laranja");
- escolhe a próxima diligência que mais separa essas hipóteses, levando em conta custo, demora e risco de a pista sumir;
- abandona a hipótese errada;
- prioriza as redes pelo prejuízo, pelo número de vítimas e por haver dinheiro ainda parado.

---

## 5. Acesso aos dados: a escada da burocracia

O Rastro da polícia roda na infra da polícia, que repassa os BOs por lote, nunca a base inteira (LGPD, art. 4º, §§2º e 4º). **A parceria dá acesso ao que a polícia tem, não ao que o banco tem.** Nem a polícia vê extrato sem juiz.

| Degrau | O quê | Burocracia |
|---|---|---|
| 1. Dado aberto | CNPJ, domínios, anúncios, perfis públicos | Nenhuma, é na hora |
| 2. O que a polícia repassa | O lote de BOs de golpe, antecedentes do caso e o RIF, quando o COAF manda | No contrato (CPSI da LC 182 ou acordo de cooperação), com informe à ANPD |
| 3. Pedido sem juiz | Só nome, filiação e endereço do dono da conta, do chip ou do IP (Lei 12.850, art. 15; Lei 9.613, art. 17-B; Marco Civil, art. 10, §3º), e a preservação dos logs, com 60 dias para pedir o acesso ao juiz (Marco Civil, art. 13) | Média, a cada pedido (dias ou semanas; não achamos número nacional) |
| 4. Pedido com juiz | Extrato, logs, IMEI, antena, conteúdo | Alta, a cada caso e a cada camada: delegado → MP → juiz → ofício → resposta (bancário pelo SIMBA) |

**Conclusão:** o agente não pula a lei.
- Ele **junta os casos só com os degraus 1 e 2**, sem burocracia.
- Ele **encurta cada volta** dos degraus 3 e 4: pede a coisa certa na primeira vez, já pronta, e lê a resposta na hora.
- **Menos pedidos, não um por caso:** o CPP, art. 70, §4º, junta por prevenção o estelionato por transferência com várias vítimas, o que ajuda a concentrar os casos num juízo. Mas a polícia é estadual: com vítimas em vários estados, **não prometer "um pedido para a rede inteira"**. E a quebra tem que ser fundamentada **conta por conta** (o STJ anula quebra genérica): cada conta vai com o BO e o comprovante que a ligam ao golpe, e o que liga só pelo jeito fica de fora.

### O "uau" na vida real (sem esperar juiz; números ilustrativos)
> "Ontem entraram 300 BOs de golpe. 212 deles são de 9 redes. A maior tem 147 vítimas e R$ 312 mil de prejuízo, em 4 estados. Estes 38 casos não têm nenhuma conta em comum, mas são do mesmo grupo: mesmas fotos, mesmo roteiro, mesmo horário. Os pedidos ao juiz já estão prontos, com as contas confirmadas da rede, cada uma com o BO e o comprovante que a ligam ao golpe."

---

## 6. A posição: as duas pontas do canal entre banco e polícia

**O banco tem o dinheiro, mas não tem a história. A polícia tem a história nos BOs, mas não tem o dinheiro. A rede cai no meio.**

### Por que o banco sozinho não resolve
Dados de jan a set/2026 do Banco Central ([Mundo das Fintechs](https://mundodasfintechs.com/med-pix-golpes-devolucao-766-milhoes-2026-13-por-cento-banco-central.html), [Pardi e Morais](https://pardimorais.com.br/med-pix-devolveu-13-por-cento/)):
- **27,6 mi** de contestações, e só **2,5 mi aceitas** (9 em cada 10 negadas);
- **R$ 5,74 bi** em golpes reconhecidos, e só **R$ 766,8 mi devolvidos (13,4%)**;
- **R$ 2,77 bi (48%) não voltaram por "saldo insuficiente"**: o laranja já tinha repassado;
- o **bloqueio cautelar** (segurar o Pix por até 72h) devolveu **R$ 1,31 bi**, mais do que o MED. **O tempo é tudo**;
- mas os bancos também **bloquearam e depois liberaram R$ 39,3 bi**. O banco bloqueia às cegas e não consegue separar golpe de transferência normal;
- o **MED 2.0** (desde fevereiro de 2026) rastreia por mais camadas, mas os números ainda não mostram virada.

**Por que a rede sobrevive:**
1. O banco corre atrás do dinheiro, não da pessoa. Bloqueia o laranja, o golpista abre outra conta e ninguém é preso.
2. O dinheiro sai em minutos, e o MED chega depois.
3. A informação não atravessa: a vítima conta a mesma história para dois sistemas que não conversam.
4. Cada banco vê só o seu pedaço (a Resolução Conjunta nº 6/2023 obriga a compartilhar "indícios" de fraude, não a visão da rede).
5. **A rede não é trabalho de ninguém:** o banco cuida do próprio prejuízo, a delegacia do BO dela e o BC do sistema.

### Duas instalações, nenhum cruzamento
Decidido em 28/11/2026, depois de uma revisão jurídica com as leis conferidas no Planalto (detalhes na memória do time: `decisions/duas-instalacoes-sem-cruzamento` e `notes/revisao-juridica-verificada`). O mesmo software roda duas vezes, e **nenhum dado passa de uma instalação para a outra pelo Rastro**.

| | Rastro da polícia | Rastro do banco |
|---|---|---|
| Onde roda | Na infra da polícia | Na infra do banco, ou numa nuvem contratada por ele (Res. CMN 4.893) |
| Dono do dado | A polícia; o Rastro só processa, sob tutela do órgão público e com informe à ANPD (LGPD, art. 4º, §2º) | O banco; o Rastro só processa. Base provável: obrigação legal de PLD (LGPD, art. 7º, II; Lei 9.613 e RC nº 6), com legítimo interesse (art. 7º, IX) como reforço |
| O que lê | O lote de BOs, os prints, o comprovante e o protocolo da contestação que a vítima entrega (o dado é dela), o RIF, os dados cadastrais sem juiz (Lei 9.613, art. 17-B) e as respostas que chegam pelo juiz | A base do próprio banco: contestações, comportamento das contas, cadastro, logs do app. Como é o banco analisando a própria base, não há quebra de sigilo |
| O que faz | Junta os golpes em redes e prepara os pedidos (indícios, não prova) | Investiga o que o banco pedir e escreve o rascunho da COS |
| Quem decide | O delegado | O banco |
| Onde roda a IA | Dentro da infra da polícia, sem API externa | Dentro da infra do banco, sem API externa |

Na demo, com dados sintéticos, a IA pode usar API externa.

**A ponte é o canal que a lei já prevê:**
- banco → COS ao COAF → RIF → polícia (Lei 9.613, art. 11; a comunicação de boa-fé não gera responsabilidade, §2º);
- banco → notícia-crime à polícia (LC 105, art. 1º, §3º, IV), que é o modelo do Projeto Tentáculos da PF;
- polícia → juiz → SIMBA → resposta do banco → polícia.

**O que o Rastro faz em cada ponta:**
- **Escreve dos dois lados do canal oficial:** o RIF leva a narrativa da atipicidade escrita pelo banco. Uma COS melhor vira um RIF melhor, que o Rastro da polícia lê na hora.
- **Bloquear menos gente honesta:** com mais precisão, o banco libera mais rápido o cliente legítimo. Bloquear ou não continua sendo decisão do banco.
- **Chegar na pessoa:** o caso vai pronto para a polícia, com o dinheiro e as vítimas juntos.

**O que se perde (limite honesto):** a polícia não sabe na hora que uma conta tem mais 40 contestações no banco. Isso só chega quando o banco comunica (COS ou notícia-crime).

**O que ficou de fora, e por quê:**
- **Encontro cego** (comparar identificadores entre polícia e banco): ainda é cruzar dado. A lei protege a informação, não o documento, e hash de CPF é reversível; dado pseudonimizado continua pessoal (LGPD, arts. 12 e 13, §4º).
- **Alerta do Rastro ao banco para segurar o Pix:** levaria dado de investigação a uma empresa privada (CPP, art. 20; LGPD, art. 4º, §2º). Segurar o dinheiro é decisão do banco e da polícia.
- **Prever o próximo salto:** exige ver os Pix de todos os bancos em tempo real, o que só o Banco Central vê (MED 2.0).
- **Rodar a parte do banco na infra da polícia:** seria entregar dado sigiloso à polícia sem juiz (LC 105, art. 10: crime).

**Cuidados que vêm junto:**
1. **Equipes separadas:** quem acessa o Rastro da polícia não acessa o do banco.
2. **Sem aprendizado entre clientes:** melhoria genérica do software vai para todos; exemplos e pares rotulados de um cliente, não.
3. **Uma instalação por banco.** Entre bancos, só o que a RC nº 6 permite.
4. **O Rastro do banco herda o sigilo bancário:** nada que vem de extrato ou movimentação vai para a polícia, nem como "lista de alvos".
5. **Sigilo da COS:** o lado do banco não avisa ninguém da comunicação (Lei 9.613, art. 11, II).
6. **Pedidos ao juiz fundamentados conta por conta.**

---

## 7. Concorrentes e por que somos diferentes

| Quem | O que faz | Por que não resolve isso |
|---|---|---|
| **Pax** (seed de US$ 40 mi) | Câmeras, placas e bases da polícia para crime de rua (homicídio, roubo, veículo) | Não fala em golpe, Pix ou dinheiro. **"A Pax vê a rua. Nós vemos o dinheiro."** Somos complementares |
| **Cellebrite / Genesis / IPED** | Análise do celular apreendido | Só começa quando já existe um suspeito com celular apreendido |
| **MERCURE** | Análise de ERB (a PCSP pagou R$ 58 mil por uma licença) | É antena, não dinheiro |
| **Locus.IA / Söze** | Leem inquéritos já abertos | Não abrem caso novo nem fazem diligência |
| **BioCatch** | Detecção de conta laranja para bancos, no Brasil | Cada banco vê só o seu lado; não tem a história da vítima nem a visão da rede |
| **MED 2.0 (BC)** | Rastreia o Pix por várias camadas | Age depois, caso a caso, e devolve 13,4% |
| **Grupo SSP-SP + Febraban** (jul/2026) | Bancos passam dados de golpe à polícia | É o reconhecimento de que a ponte falta; as matérias não mencionam IA |
| **Projeto Tentáculos** (PF + Febraban, desde ~2007) | Bancos mandam notícias-crime de fraude a uma base na infra da PF, que cruza tudo e acha a rede. Desde 2024 inclui golpes e polícias civis (GO e DF primeiro) | Prova que o caminho banco → polícia é legal, e **é a pergunta provável dos jurados**. Não se sabe o que a análise dele faz por dentro: não afirmar que ele não lê texto livre. Caminho possível: somar, como a camada de IA das polícias que já aderiram |

---

## 8. Por que agora
- **Lei 15.397/2026** (altera o art. 171 do CP; vigência em 30/04 ou 04/05, as fontes divergem): ceder a conta para golpe foi equiparado a estelionato. Cada laranja achado agora pode ser indiciado.
- **STJ, HC 1.059.475/SP** (5ª Turma, 07/04/2026): afastou como prova um relatório de IA generativa (Gemini e Perplexity) que contrariava a perícia oficial. Comentaristas leem que a IA como apoio e triagem, com supervisão humana, continua possível (conferir no acórdão antes de citar). O Rastro não produz prova: decide o que pedir e onde olhar.
- **Operação Cofre Ativo (Gaeco/MPSP + PCSP, 26/11/2026):** prendeu 7 pessoas ligadas a fintechs associadas a 2.939 BOs de golpe e bloqueou mais de R$ 900 mi. Começou por 55 sites de aposta ilegal, e ligar os BOs exigiu uma operação especial. O Rastro faz essa ligação para qualquer delegacia.
- **MED 2.0** e **Resolução Conjunta nº 6**: o sistema já está se movendo para rastrear e compartilhar, mas falta a inteligência no nível da rede.

## 9. Quem paga
- **Bancos e instituições de pagamento:** arcam com o prejuízo, o MED e a reputação. Pagador mais rápido e com incentivo direto. Contratam o Rastro como fornecedor, instalado na infra deles.
- **Polícias Civis** (delegacias de estelionato e crimes cibernéticos, que existem em todo estado): ticket na faixa do que a PCSP pagou pelo MERCURE. Contratação pela LC 182 (CPSI: até R$ 1,6 mi por contrato, 12 + 12 meses), ou por acordo de cooperação técnica no piloto.
- **Defensabilidade:** não é uma base acumulada entre clientes, porque o dado de um cliente não pode servir a outro. É o método: ler o texto livre, ligar pelo jeito sem fundir o inocente e escrever pedidos que o juiz aceita, medido contra um gabarito.

---

## 10. Riscos e críticas que já levantamos
- **"É só um grafo com LLM em volta" / "é só um prompt?"** Defesa: comparar com a busca exata (ablação) e com um prompt único, num corpus com gabarito e ruído difícil; o jurado testa com um caso inventado na hora.
- **"O que o agente descobriu que já não estava no gerador de dados de vocês?"** A demo usa dados sintéticos (BOs e respostas bancárias são sigilosos). O corpus tem que ser difícil de verdade: nomes parciais, chaves em formatos variados, erros de digitação, homônimos que não são da rede, um suspeito plausível errado e uma resposta que contradiz a hipótese.
- **Titular não é controlador.** Conta central não é chefe. O "jeito" pode ser copiado. O sistema precisa representar essas alternativas.
- **"Rede", não "quadrilha":** a mesma conta laranja ou o mesmo aliciador é alugado por vários grupos, então o que o Rastro acha é a rede do dinheiro, não quem a controla. Em peça jurídica, o termo é "associação criminosa" (CP, art. 288). Resposta pronta: "a rede é o que o dinheiro mostra; quem a usa é a investigação que vem depois, e o titular não é o controlador."
- **RIF a pedido:** o envio espontâneo do COAF à polícia, sem juiz, é válido (STF, Tema 990). O RIF a pedido está em disputa (a 3ª Seção do STJ exigiu juiz em 14/05/2025; o STF decide no Tema 1404). Não dizer no pitch que a polícia pede RIF sem juiz.
- **Marco da IA (PL 2338/2023):** o texto do Senado põe como alto risco o uso policial para "estudo analítico de crimes". Não é lei (sem parecer na comissão especial da Câmara), mas é risco regulatório.
- **O art. 15 só libera nome, filiação e endereço**, não um pacote de dados. O SIMBA trata de dados bancários, não de telefonia.
- **"Máximo de dados" é a crítica que pesa sobre o Córtex** (o MJSP bloqueou cerca de 60 mil usuários, apura uso indevido e vai trocar o sistema). Defesa: só dentro de um caso aberto, cada consulta registrada, nada de varredura de cidadão.
- **Antifraude bancário é um mercado lotado,** e o Tentáculos já faz banco → polícia. O que é nosso é como os casos são ligados (texto livre, jeito, pedidos prontos), não a ponte.
- **Conflito de interesse:** a defesa pode dizer que o relatório da polícia foi feito por empresa paga por banco. Defesa: instalações, contratos e equipes separados; o delegado confere e assina; método auditável.
- **Polícia compra devagar.**
- **Proximidade com os exemplos proibidos:** a unidade é o caso e o dinheiro, nunca o território.

---

## 11. O que ainda NÃO está decidido
- [ ] Qual pedaço do produto mostrar funcionando de verdade em 7h (o recorte da demo).
- [ ] O roteiro da demo de 3 min e o momento "uau".
- [ ] Arquitetura e stack: o que é real e o que é simulado, com transparência.
- [ ] Como gerar o corpus sintético difícil, com gabarito e métricas.
- [ ] Divisão das tarefas no dia, por pessoa.
- [ ] Pitch e respostas aos jurados.
- [ ] Tamanho do lote de BOs que a polícia repassa. Com um caso só, o Rastro organiza mas não descobre ligações novas; quanto maior o lote, mais perto da "totalidade" que a LGPD proíbe (art. 4º, §4º). Ex.: todos os golpes do mês de uma delegacia.
- [ ] Quem paga (fintech recebedora, consórcio de bancos ou o Estado), revisto como dois contratos separados, um por instalação.
- [ ] Confirmar com alguém do Direito: a base legal do Rastro do banco (LGPD, art. 7º, II ou IX), o informe à ANPD e os limites do art. 4º, §2º, no Rastro da polícia, a contratação pela LC 182 ou por acordo de cooperação técnica, as obrigações da Res. CMN 4.893, o acesso à CCS e se intermediar indícios entre bancos exige registro no BC (IN BCB 590/25, não conferida).

---

## 12. Frases para o pitch
- "A Pax vê a rua. Nós vemos o dinheiro."
- "O golpe virou industrial; a investigação continuou artesanal."
- "A vítima de R$ 800 não é de R$ 800. Ela é a vítima nº 147 de uma rede de R$ 312 mil."
- "O MED devolve 13 centavos de cada real, porque chega depois."
- "A IA olha tudo; o humano decide."
- "Duas instalações, nenhum cruzamento. O dado só anda pelos canais que a lei já prevê."
