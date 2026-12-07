# Arquitetura do Rastro como produto

> O `ESCOPO.md` descreve o que foi feito no Hack IA Brasil 2026 (28/11/2026). Este arquivo diz para onde o projeto vai depois dele. Quando os dois discordarem, vale este.

## O objetivo

1. **Entrada em qualquer formato:** o investigador sobe CSV, JSON, JSONL, planilha, PDF/TXT ou cola um relato, e o Rastro transforma no formato do `rastro/comum/modelos.py`.
2. **Banco de dados no lugar de `dados/` e `saidas/`:** tudo o que o app lê e produz fica no Postgres. No começo, os dados continuam sintéticos (carregados do corpus atual).
3. **Uma investigação de verdade:** o caso é o centro da tela, com estado, linha do tempo, notas e responsáveis.
4. **Um agente que ajuda dentro do caso**, sem decidir por ninguém.
5. **Uma aplicação web** no lugar do Streamlit.

## A pilha escolhida

| Camada | Escolha | Observação |
|---|---|---|
| Tela | **Next.js**, na **Vercel** | Deploy pelo GitHub: um link de prévia por PR e produção a cada merge na `main`. |
| API | **FastAPI**, num web service do **Render** | Fina: valida, chama `rastro/` e devolve. O motor continua em Python. |
| Trabalhos longos | Fila numa tabela do Postgres, processada pela própria API (thread) no começo | Ler um lote leva minutos. No plano grátis do Render não há background worker; quando houver plano pago, o mesmo código roda num worker separado. |
| Banco | **Render Postgres**, plano grátis por enquanto | **O banco grátis expira em 30 dias** (14 dias de carência) e tem 1 GB. Tratar como banco de teste até subir de plano. Migrações com **Alembic**; só Postgres padrão, para poder trocar de lugar com `pg_dump`/`pg_restore`. |
| Arquivos enviados | Cloudflare R2 (ou S3) | O arquivo original fica guardado, para refazer a leitura. |
| Login | Auth.js, na tela; a API confere o token | Acesso por caso. |
| Grafo | Neo4j opcional, só para visualizar | O Postgres é a fonte da verdade. |
| Segredos | Variáveis de ambiente da Vercel e do Render | A chave da Anthropic e a chave do juiz ficam só na API. |

**Limites do plano grátis do Render a lembrar:** o web service dorme depois de 15 minutos sem acesso (o primeiro acesso demora), tem 750 horas por mês e perde os arquivos locais a cada deploy. Por isso nada pode ficar em disco na API.

## O repositório

```
rastro/        o motor (leitura, normalização, redes, RIF, cofre, agente): continua igual
api/           FastAPI: rotas, acesso ao banco (SQLAlchemy), fila de trabalhos, Alembic
app/           Next.js: as telas
dados/         corpus sintético: vira a carga inicial do banco
placar/        a medição contra o gabarito (continua fora do app)
```

O `web/` (página de abertura) entra no `app/`. O Streamlit (`app.py`, `tela/`) fica até a tela nova cobrir o fluxo inteiro e depois sai.

## O caminho do dado

```
arquivo ou texto
  → entrada: detecta o formato, propõe o mapa de colunas (a IA sugere, o investigador confirma)
  → valida no formato de modelos.py (BO, Contestacao, Conta) e mostra o que foi recusado e por quê
  → grava (sem duplicar: o mesmo conteúdo enviado duas vezes vira o mesmo registro)
  → fila: ler_bo de cada BO novo (IA + conferência dos trechos)
  → identificadores e ligações contra o que já está no banco
  → redes recalculadas (montar_redes), com as travas
  → aviso no caso, se o BO novo entrou numa rede que já tem caso
```

No começo, as redes são recalculadas inteiras a cada lote (o `montar_redes` é rápido para alguns milhares de BOs). Ligação incremental só se ficar lento.

## O banco de dados (primeira versão)

**Por que Postgres, se a entrada não tem formato fixo:** o que é bagunçado é só a entrada, e ela fica como veio numa coluna `JSONB` (com índice GIN) e no arquivo original no R2; campo novo não pede migração. O que o motor produz tem forma fixa (identificadores, trechos, ligações, redes, casos, pedidos, log), e o trabalho central do Rastro é cruzar por identificador, que é o forte das tabelas e dos joins. De quebra: transação para o cofre e o log encadeado, busca de texto em português nos relatos e `pgvector` para os relatos parecidos do agente.

| Tabela | O que guarda |
|---|---|
| `envios` | cada arquivo ou texto enviado: quem, quando, formato, mapa de colunas, resultado da validação; o registro bruto fica em `bruto` (`JSONB`), como veio |
| `bos`, `contestacoes`, `contas`, `comunicacoes_coaf` | os dados de entrada, no formato de `modelos.py` |
| `leituras` | o resultado de `ler_bo` por BO: cada dado, trecho, aceito ou recusado e o motivo |
| `identificadores` | `chave:...`, `conta:...`, telefone e E2E padronizados, com o BO de onde vieram |
| `ligacoes`, `travas`, `redes` | o que o `montar_redes` devolve, com a versão do cálculo |
| `casos` | o caso: rede de origem, estado, responsáveis, prioridade |
| `eventos_caso` | a linha do tempo: notas, mudanças de estado, BO novo na rede, documentos |
| `pedidos_rif`, `rifs` | o pedido ao COAF simulado e o que voltou (sigiloso, cada abertura vai para o log) |
| `pedidos_judiciais` | as contas pedidas, a fundamentação, a assinatura Ed25519 |
| `extratos` | zona vermelha: só o código do cofre lê, só das contas autorizadas |
| `log` | o log encadeado por hash (quem viu e fez o quê) |
| `trabalhos` | a fila: tipo, estado, progresso, erro |
| `conversas_agente` | as conversas do agente por caso |
| `usuarios`, `acessos` | quem pode ver qual caso |

## A investigação

O caso nasce de uma rede, de um BO ou de uma chave Pix. Os estados:

```
triagem → rede confirmada → RIF pedido → RIF recebido → pedido ao juiz → extrato liberado → relatório final
                                                                              (arquivado, em qualquer ponto)
```

- **Fila de triagem:** redes sem caso, ordenadas por número de vítimas, valor e data do último BO.
- **Linha do tempo:** cada BO que entra, cada pedido e cada resposta, com quem fez.
- **Provas:** cada ligação mostra o motivo e os trechos dos BOs. Ligação "provável" e "jeito" ficam separadas da "certa".
- **Aviso:** um BO novo que cai numa rede com caso aberto avisa o responsável.

## O agente

Hoje: só lê, seis ferramentas fixas sobre o grafo, uma consulta e um relatório (`rastro/policia/agente.py`). Depois:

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
3. **Caso:** grafo, linha do tempo e provas no centro; o agente num painel ao lado; os pedidos (RIF, juiz, cofre) como etapas do caso.
4. **Consulta:** buscar por chave, CPF, conta, telefone ou BO.
5. **Auditoria** e **Como medimos** (o placar).

## As etapas (um PR por linha, em ordem)

| # | O que entra | Pronto quando |
|---|---|---|
| 1 | `api/` com FastAPI, SQLAlchemy, Alembic e a primeira migração; carga do corpus sintético | `pytest` passa com um Postgres local (Docker) e a carga põe os 200 BOs no banco |
| 2 | o motor lê e grava no banco (leituras, identificadores, ligações, redes), no lugar de `saidas/` | as redes do banco são as mesmas da esteira atual, e o placar continua igual |
| 3 | rotas de leitura (BOs, redes, busca) e a fila de trabalhos | um lote enviado pela API é lido em segundo plano, com progresso |
| 4 | `app/` com Next.js: Triagem, Rede e Consulta, lendo a API; deploy na Vercel e no Render | link de prévia por PR funcionando |
| 5 | Entrada em formato genérico (CSV, JSON, planilha, texto), com o mapa de colunas | um CSV com colunas de nomes diferentes entra sem mudar código |
| 6 | Caso: estados, linha do tempo, notas, avisos | o fluxo do caso vai da triagem ao relatório |
| 7 | RIF, pedido ao juiz e cofre como etapas do caso, com o log no banco | a jornada inteira da demo roda na tela nova |
| 8 | agente no caso (perguntas, rascunhos, próximo passo) | cada resposta tem fonte, e o que não tem é descartado |
| 9 | login e acesso por caso; tirar o Streamlit | quem não tem acesso ao caso não vê o caso nem o RIF |

## A decidir

- Nome dos serviços e região do Render (a API e o Postgres na mesma região).
- Quando sair do plano grátis do Render (antes de pôr qualquer dado que não possa ser perdido).
- R2 ou S3 para os arquivos.
- Se o Neo4j continua (só visualização) ou sai.
