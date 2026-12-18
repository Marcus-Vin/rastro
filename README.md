# Rastro

Lê os BOs de golpe em texto livre e liga as vítimas que pagaram para os mesmos destinos. Com a rede montada, a polícia pede o RIF ao COAF (simulado), que devolve o que os bancos já tinham comunicado e aponta a conta central que nenhum BO cita. O extrato só sai do cofre com a assinatura do juiz.

> Dados 100% sintéticos; COAF, SEI-C, Sisbajud e MED 2.0 são simulados.

## Como rodar (sem chave de API)

Precisa de Python 3.12 e Neo4j local (`docker compose --env-file .env -f rastro/policia/docker-compose.neo4j.yml up -d`).

```bash
python -m venv .venv
source .venv/bin/activate       # Mac/Linux (.venv\Scripts\activate no Windows)
pip install -r requirements.txt
```

O projeto roda no modo replay por padrão (`RASTRO_MODO=replay`): as respostas da IA já estão gravadas em `cache/ia/`.

## Modo ao vivo (refaz tudo com a IA)

Copie `.env.example` para `.env`, preencha `ANTHROPIC_API_KEY` e troque `RASTRO_MODO=ao_vivo`.

## A API e o grafo (etapas 1 a 3 do `docs/ARQUITETURA.md`)

Com `NEO4J_URI`, `NEO4J_USER` e `NEO4J_PASSWORD` no `.env`:

```bash
python -m api.carga          # põe os 200 BOs de dados/bos.jsonl no grafo; rodar de novo não muda nada
python -m rastro.policia     # lê os BOs ainda não lidos e grava leituras e redes no grafo (--reler lê todos)
uvicorn api.app:app --reload # GET /saude: o Neo4j no ar e o esquema (api/esquema.cypher) aplicado
```

Rotas da API (só dados da polícia: nada `:Sigiloso` nem do RIF):

| Rota | O que faz |
|---|---|
| `GET /bos?rede=G-1&pagina=1&por_pagina=50` | lista os BOs |
| `GET /bos/{id}` | o BO, a leitura, o que ele cita, ligações e travas |
| `GET /redes`, `GET /redes/{id}` | as redes; a rede com BOs, identificadores, ligações e travas |
| `GET /busca?q=...` | por BO, chave Pix, CPF (6 dígitos do meio ou inteiro), conta, telefone ou E2E |
| `POST /lotes` | `{"bos": [...]}` no formato de `modelos.BO`: grava e põe a leitura na fila (202) |
| `POST /envios/analisar` | detecta formato (CSV, JSON, JSONL, XLSX ou texto), sugere mapa de colunas e devolve prévia |
| `POST /envios` | valida com o mapa, grava `(:Envio)` e `(:BO)-[:VEIO_DE]->(:Envio)` e enfileira os aceitos (202) |
| `GET /envios`, `GET /envios/{id}` | lista ou detalha envios (aceitos, recusados, erros por linha e `trabalho_id`) |
| `GET /triagem` | redes sem caso aberto, ordenadas por nº de BOs, valor citado e data do último BO |
| `POST /casos`, `GET /casos`, `GET /casos/{id}` | abre caso (por rede, BO ou chave Pix), lista e detalha com linha do tempo e avisos |
| `PATCH /casos/{id}`, `POST /casos/{id}/estado`, `POST /casos/{id}/notas` | atualiza título/responsável, avança ou arquiva o estado e registra notas |
| `POST /casos/{id}/rif`, `GET /casos/{id}/rifs` | pede RIF ao COAF simulado (`simulado/coaf.py`) e grava `:RIF:Sigiloso` no caso |
| `POST /casos/{id}/pedidos-judiciais`, `GET /casos/{id}/pedidos-judiciais` | envia pedido ao juiz simulado (`simulado/juiz.py`) e grava decisão assinada (Ed25519) |
| `POST /casos/{id}/pedidos-judiciais/{pid}/extrato`, `GET /casos/{id}/fluxo` | confere assinatura/escopo, grava `[:PAGOU {sigiloso: true}]` e consulta caminho do dinheiro |
| `GET /auditoria`, `GET /auditoria/verificar` | lista nós `:Registro` no Neo4j e verifica a cadeia de hashes SHA-256 |
| `POST /casos/{id}/agente/perguntar`, `GET /casos/{id}/agente/conversas` | perguntas dentro do caso com fontes verificadas e isolamento sigiloso |
| `GET /casos/{id}/agente/proximo-passo`, `POST /casos/{id}/agente/rascunhos`, `GET /agente/triagem` | sugere próximo passo, gera rascunhos verificados (`rif`/`juiz`/`relatorio_final`) e explica a triagem |
| `GET /auth/config`, `POST /auth/usuarios`, `POST /auth/login`, `GET /auth/eu` | login por token Bearer e configuração (`config/auth.json` / `config/auth.local.json`) com opção de desativar cadastro e usar conta mestre local |
| `GET /casos/{id}/acessos`, `POST /casos/{id}/acessos`, `DELETE /casos/{id}/acessos/{email}` | gerencia quem pode acessar cada caso (`401`/`403` para quem não tem permissão) |
| `GET /trabalhos`, `GET /trabalhos/{id}` | o andamento do lote (`feitos`/`total`, `falhas`, `redes`) |

A fila é uma thread da própria API. Se a API cair no meio de um lote, ele continua de onde parou quando ela voltar.

A esteira da polícia grava leituras e redes no Neo4j, e o placar (`python -m placar`) lê as redes da polícia direto do grafo.

## Como o projeto está organizado

Ver `docs/ARQUITETURA.md`.

## O que é real e o que é simulado

- **Real:** a leitura da IA (do cache, no replay), a conferência dos trechos, as ligações e as travas, o pedido de RIF montado da rede, a assinatura Ed25519 e o log encadeado por hash.
- **Simulado:** o COAF e o SEI-C, a decisão do juiz, Sisbajud e MED 2.0.
- **Dados:** todos sintéticos, inclusive BOs, contestações, comunicações ao COAF, contas e extratos. Bancos fictícios.

O RIF é inteligência, não prova: orienta o pedido ao juiz. Titular da conta não é quem comanda a rede. Uma implantação com dados reais exige validação jurídica, acesso por caso e auditoria.
