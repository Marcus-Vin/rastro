# Arquitetura do Rastro como produto

> O `ESCOPO.md` descreve o que foi feito no Hack IA Brasil 2026 (28/11/2026). Este arquivo diz para onde o projeto vai depois dele. Quando os dois discordarem, vale este.

## O objetivo

1. **Entrada em qualquer formato:** o investigador sobe CSV, JSON, JSONL, planilha, PDF/TXT ou cola um relato, e o Rastro transforma no formato do `rastro/comum/modelos.py`.
2. **O grafo como banco, no lugar de `dados/` e `saidas/`:** tudo o que o app lê e produz fica no Neo4j, porque o que o Rastro quer é relacionar os dados. No começo, os dados continuam sintéticos (carregados do corpus atual).
3. **Uma investigação de verdade:** o caso é o centro da tela, com estado, linha do tempo, notas e responsáveis.
4. **Um agente que ajuda dentro do caso**, sem decidir por ninguém.
5. **Uma aplicação web** no lugar do Streamlit.

## A pilha escolhida

| Camada | Escolha | Observação |
|---|---|---|
| Tela | **Next.js**, na **Vercel** | Deploy pelo GitHub: um link de prévia por PR e produção a cada merge na `main`. |
| API | **FastAPI**, num web service do **Render** | Fina: valida, chama `rastro/` e devolve. O motor continua em Python. |
| Trabalhos longos | Fila como nós `:Trabalho` no Neo4j, processada pela própria API (thread) no começo | Ler um lote leva minutos. No plano grátis do Render não há background worker; quando houver plano pago, o mesmo código roda num worker separado. Um deploy ou o Render dormindo mata a thread no meio do lote, e o trabalho fica `em_andamento` para sempre: ao subir, a API retoma os trabalhos `em_andamento` a partir de `feitos` (cada BO lido é gravado antes do próximo, e o `ler_bo` usa o cache, então refazer o BO interrompido custa no máximo uma chamada). |
| Banco | **Neo4j**, o único banco: no **AuraDB Free** (nuvem da Neo4j) por enquanto | O Render não tem Neo4j gerenciado. O AuraDB Free tem 200 mil nós, 400 mil relações e 1 GB, uma instância por conta, pausa depois de 72 horas sem consulta e é apagado depois de 30 dias pausado; tratar como banco de teste. Para ter ideia: os 200 BOs do corpus viram 339 nós e 314 relações (só a parte da polícia, sem RIF, caso e extrato). Depois: AuraDB pago ou Neo4j em Docker num private service do Render com disco (pago). Restrições e índices criados por um script versionado (`api/esquema.cypher`). |
| Arquivos | Cloudflare R2 (ou S3) | O arquivo original enviado (inclusive o extrato que o banco mandou), para refazer a leitura. R2 guarda arquivo, não é banco. |
| Login | Auth.js (`@auth/neo4j-adapter`), na tela; a API confere o token | Acesso por caso. As restrições compostas que o adaptador sugere são só do Enterprise: aqui, restrições simples de unicidade em `api/esquema.cypher`. |
| Segredos | Variáveis de ambiente da Vercel e do Render | A chave da Anthropic fica só na API. A chave do juiz fica só no simulado do juiz, nunca na plataforma. |

**Limites do plano grátis do Render a lembrar:** o web service dorme depois de 15 minutos sem acesso (o primeiro acesso demora), tem 750 horas por mês e perde os arquivos locais a cada deploy. Por isso nada pode ficar em disco na API.

## O repositório

```
rastro/        o motor (leitura, normalização, redes, leitura do RIF, agente): continua igual
api/           FastAPI: rotas, acesso ao Neo4j, fila de trabalhos, esquema (restrições e índices)
app/           Next.js: as telas
dados/         corpus sintético: vira a carga inicial do grafo
placar/        a medição contra o gabarito (continua fora do app)
simulado/      o mundo de fora: COAF (SEI-C), juiz e banco, cada um como serviço à parte
```

**A polícia não fala com o banco.** Quem usa a plataforma é a polícia, e ela só chega ao dado do banco por dois caminhos que a lei já dá: o RIF, pedido ao COAF pelo SEI-C (o COAF devolve o que os bancos já comunicaram), e a quebra de sigilo, ordenada pelo juiz (o banco manda o extrato). Por isso o COAF, o juiz e o banco ficam fora da plataforma, em `simulado/`, e a plataforma fala com eles como falaria com os sistemas reais. O que hoje está em `rastro/coaf/simulado.py` e em `rastro/hub/cofre.py` (o cofre e a assinatura Ed25519) vai para lá: o cofre é o banco simulado, não uma parte do produto.

O `web/` (página de abertura) entra no `app/`. O Streamlit (`app.py`, `tela/`) fica até a tela nova cobrir o fluxo inteiro e depois sai.

## O caminho do dado

```
arquivo ou texto
  → entrada: detecta o formato, propõe o mapa de colunas (a IA sugere, o investigador confirma)
  → valida no formato de modelos.py (BO, Contestacao, Conta) e mostra o que foi recusado e por quê
  → grava no grafo como (:Envio) e (:BO) (sem duplicar: o mesmo conteúdo enviado duas vezes vira o mesmo nó)
  → fila: ler_bo de cada BO novo (IA + conferência dos trechos)
  → identificadores e ligações contra o que já está no grafo
  → redes recalculadas (montar_redes), com as travas
  → aviso no caso, se o BO novo entrou numa rede que já tem caso
```

No começo, as redes são recalculadas inteiras a cada lote (o `montar_redes` é rápido para alguns milhares de BOs). Ligação incremental só se ficar lento.

## O grafo (primeira versão)

**Por que só o Neo4j:** o que o Rastro quer é relacionar os dados (BO com chave, chave com conta, conta com RIF, conta com conta pelo extrato), e é isso que o grafo faz. O dado bruto não precisa de outro banco: ele entra como um nó `:Envio`, com o registro original em texto (o Neo4j não guarda JSON aninhado como propriedade, e o bruto só serve para refazer a leitura), e o arquivo original fica no R2.

**Quem decide as ligações continua sendo o código** (`ler_bo`, `normalizar` e `redes.py`). O grafo guarda o resultado; ele não liga nada sozinho. O que já existe em `rastro/policia/grafo.py` e `grafo_rif.py` (ingestão por `MERGE`) é a base.

| Nó | O que guarda |
|---|---|
| `:Envio` | cada arquivo ou texto enviado: quem, quando, formato, mapa de colunas, resultado da validação e o registro bruto |
| `:BO`, `:Contestacao` | os dados de entrada, no formato de `modelos.py` |
| `:Identificador` (e `:Conta`) | `chave:...`, `conta:...`, telefone e E2E padronizados |
| `:Rede` | a rede que o `montar_redes` montou, com a versão do cálculo |
| `:Pessoa`, `:RIF`, `:ComunicacaoCOAF` | o que veio do COAF simulado (rótulo `:Sigiloso`, como hoje) |
| `:Caso`, `:Evento` | a investigação e a linha do tempo dela |
| `:PedidoRIF`, `:PedidoJudicial` | os pedidos e a fundamentação; no judicial, a decisão do juiz (contas e período deferidos, assinatura) |
| `:Registro` | o log encadeado por hash (cada registro aponta o anterior) |
| `:Trabalho`, `:Conversa` | a fila de trabalhos e as conversas do agente por caso |
| `:Usuario` | quem pode ver qual caso |

| Relação | Entre |
|---|---|
| `VEIO_DE` | `(:BO)` → `(:Envio)` |
| `CITA {trecho, fonte, comprovado}` | `(:BO)` → `(:Identificador)` |
| `LIGADO {tipo, motivo, trechos}`, `TRAVA {tipo, motivo}` | `(:BO)` → `(:BO)` |
| `EM` | `(:BO)` → `(:Rede)` |
| `INVESTIGA` | `(:Caso)` → `(:Rede)` |
| `TEM` | `(:Caso)` → `(:Evento)`, `(:PedidoRIF)`, `(:PedidoJudicial)` |
| `SOBRE`, `ENVOLVE`, `CONTRAPARTE`... | o RIF e o que ele aponta (como em `grafo_rif.py`) |
| `PAGOU {valor, em, e2e, sigiloso, origem}` | `(:Conta)` → `(:Conta)`, só com o extrato que o banco mandou (abaixo) |
| `ACESSA` | `(:Usuario)` → `(:Caso)` |

**O extrato entra no grafo como qualquer outra entrada.** A plataforma não guarda nem lacra extrato: ela só tem o que o banco mandou depois da ordem do juiz. O caminho é: o agente redige o pedido ao juiz (com os trechos dos BOs e o RIF), o investigador revisa e envia, o juiz simulado decide (pode tirar contas ou encurtar o período) e assina, e o banco simulado manda o extrato. O investigador envia esse arquivo como um `:Envio` ligado ao `:PedidoJudicial`, e os lançamentos entram como `(:Conta)-[:PAGOU]->(:Conta)`, com `sigiloso: true` e `origem: <id do pedido judicial>`. Antes de gravar, o código confere que a decisão existe e a assinatura vale, e que o extrato só traz as contas e o período deferidos; o que vier a mais é marcado e mostrado, não entra. A partir daí, o caminho do dinheiro até a conta central é uma consulta Cypher como qualquer outra.

**Proteção dentro do grafo:** nem o Neo4j Community nem o AuraDB Free têm permissão por nó ou relação (o controle fino é só do Enterprise, do AuraDB Business Critical e do VDC). Ninguém fala com o Neo4j direto: só a API, que filtra o que é `:Sigiloso` ou `sigiloso: true` pelo acesso do usuário ao caso. O agente passa pelo mesmo filtro: as consultas dele recebem o caso e só devolvem o sigiloso desse caso, e nunca o de outro.

## A investigação

O caso nasce de uma rede, de um BO ou de uma chave Pix. Os estados:

```
triagem → rede confirmada → RIF pedido → RIF recebido → pedido ao juiz → ordem deferida → extrato recebido → relatório final
                                                                                         (arquivado, em qualquer ponto)
```

- **Fila de triagem:** redes sem caso, ordenadas por número de vítimas, valor e data do último BO.
- **Linha do tempo:** cada BO que entra, cada pedido e cada resposta, com quem fez.
- **Provas:** cada ligação mostra o motivo e os trechos dos BOs. Ligação "provável" e "jeito" ficam separadas da "certa".
- **Aviso:** um BO novo que cai numa rede com caso aberto avisa o responsável.

## O agente

Hoje: só lê, seis ferramentas fixas sobre o grafo, uma consulta e um relatório (`rastro/policia/agente.py`). As consultas dele (`rastro/policia/consultas.py`) tiram todo `:Sigiloso` e toda aresta do RIF, então ele nunca vê o RIF, nem de quem tem acesso ao caso. Depois:

| Capacidade | O que faz | O que o código confere |
|---|---|---|
| Perguntas no caso | "por que esses dois BOs ligaram?", "quem mais usou essa chave?", "qual o caminho do dinheiro?" | cada resposta cita os registros; o que não tem fonte é descartado |
| Triagem | sugere a ordem da fila e explica | a ordem final é do investigador |
| Rascunhos | motivo do pedido de RIF, pedido ao juiz e relatório final, conta por conta | só entra conta da rede ou do RIF; trecho que não existe na fonte cai |
| Próximo passo | "falta o RIF", "dois BOs novos desde o pedido" | lê o estado do caso, não muda |
| Jeito do golpe | relatos parecidos (já existe com `fastembed`) | só sugestão: nunca liga BOs |

O que não muda: **a IA propõe e o código confere**. A IA nunca junta redes, nunca muda o estado do caso e nunca assina. O texto de BO entra sempre como dado (`<fonte>...</fonte>`), e tentativa de dar ordem à IA pelo BO é barrada e mostrada.

## As telas

1. **Entrada:** enviar arquivo ou colar texto, conferir o mapa de colunas, ver o que foi aceito e recusado, acompanhar a leitura.
2. **Triagem:** redes sem caso e casos abertos.
3. **Caso:** grafo, linha do tempo e provas no centro; o agente num painel ao lado; os pedidos (RIF ao COAF, quebra de sigilo ao juiz) e as respostas como etapas do caso.
4. **Consulta:** buscar por chave, CPF, conta, telefone ou BO.
5. **Auditoria** e **Como medimos** (o placar).

## As etapas (um PR por linha, em ordem)

| # | O que entra | Pronto quando |
|---|---|---|
| 1 | `api/` com FastAPI, conexão com o Neo4j e o esquema (restrições e índices); carga do corpus sintético | `pytest` passa com um Neo4j local (Docker) e a carga põe os 200 BOs no grafo |
| 2 | o motor lê e grava no grafo (leituras, identificadores, ligações, redes), no lugar de `saidas/`; o Neo4j deixa de ser opcional | as redes do grafo são as mesmas da esteira atual, e o placar continua igual |
| 3 | rotas de leitura (BOs, redes, busca) e a fila de trabalhos | um lote enviado pela API é lido em segundo plano, com progresso, e um lote interrompido no meio (processo morto) termina quando a API sobe de novo |
| 4 | `app/` com Next.js: Triagem, Rede e Consulta, lendo a API; deploy na Vercel e no Render | link de prévia por PR funcionando |
| 5 | Entrada em formato genérico (CSV, JSON, planilha, texto), com o mapa de colunas | um CSV com colunas de nomes diferentes entra sem mudar código |
| 6 | Caso: estados, linha do tempo, notas, avisos | o fluxo do caso vai da triagem ao relatório |
| 7 | `simulado/` (COAF, juiz e banco como serviços à parte); RIF e pedido ao juiz como etapas do caso; o extrato recebido entra no grafo, conferido contra a decisão; o log no grafo | a jornada inteira da demo roda na tela nova |
| 8 | agente no caso (perguntas, rascunhos, próximo passo) | cada resposta tem fonte, e o que não tem é descartado; o agente vê o RIF e o extrato do caso aberto e nada sigiloso de outro caso |
| 9 | login e acesso por caso; tirar o Streamlit | quem não tem acesso ao caso não vê o caso nem o RIF |

## A decidir

- Nome dos serviços e região (a API no Render e o AuraDB na mesma região, se possível).
- Quando sair do AuraDB Free (antes de pôr qualquer dado que não possa ser perdido).
- R2 ou S3 para os arquivos.
- Se o log encadeado fica no grafo ou num arquivo só de acréscimo no R2.
