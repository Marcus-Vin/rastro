# Rastro

Lê os BOs de golpe em texto livre e liga as vítimas que pagaram para os mesmos destinos. Com a rede montada, a polícia pede o RIF ao COAF (simulado), que devolve o que os bancos já tinham comunicado e aponta a conta central que nenhum BO cita. O extrato só sai do cofre com a assinatura do juiz.

**No ar:** https://rastro-hackia.streamlit.app (abre na página Investigação; o guia no topo leva do lote de BOs até a auditoria).

> Hack IA Brasil 2026, track Segurança. Dados 100% sintéticos; COAF, SEI-C, Sisbajud e MED 2.0 são simulados.

## Como rodar (sem chave de API)

Precisa de Python 3.12.

```
python -m venv .venv
.venv\Scripts\activate          # Windows
source .venv/bin/activate       # Mac/Linux
pip install -r requirements.txt
python rodar.py
```

O projeto roda no modo replay: as respostas da IA já estão gravadas em `cache/ia/`.

## Modo ao vivo (refaz tudo com a IA)

Copie `.env.example` para `.env`, preencha `ANTHROPIC_API_KEY` e troque `RASTRO_MODO=ao_vivo`.

## A API e o grafo (etapas 1 a 3 do `docs/ARQUITETURA.md`)

O Neo4j é obrigatório. Com um Neo4j local (`docker compose --env-file .env -f rastro/policia/docker-compose.neo4j.yml up -d`) e `NEO4J_URI`, `NEO4J_USER` e `NEO4J_PASSWORD` no `.env`:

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
| `GET /trabalhos`, `GET /trabalhos/{id}` | o andamento do lote (`feitos`/`total`, `falhas`, `redes`) |

A fila é uma thread da própria API. Se a API cair no meio de um lote, ele continua de onde parou quando ela voltar.

A esteira da polícia não grava mais em `saidas/`: o placar e a plataforma leem as redes da polícia do grafo.

## Como o projeto está organizado

Ver `ESCOPO.md`.

## O que abre

`python rodar.py` sobe duas páginas, sem login:

- **Abertura**, em http://localhost:8000: o problema, a ponte entre o BO e o COAF e o botão **Entrar na plataforma**.
- **Plataforma do investigador**, em http://localhost:8501: é a ferramenta da polícia. Não há troca de perfil. O banco, o COAF e o juiz aparecem simulados dentro do fluxo.

## A plataforma do investigador

O processo inteiro acontece numa página só, a **Investigação**. Em cima fica o grafo, que mostra cada passo com os dados reais: os BOs entrando e as redes que o motor montou, a conta que o RIF aponta, as contas do pedido ao juiz e, depois do cofre, o caminho do dinheiro tirado dos extratos. Embaixo ficam as etapas: a atual aberta, as feitas resumidas numa linha. No topo, um guia mostra o passo atual e o botão que faz o passo:

1. **Ler o lote de hoje:** a IA lê cada BO, e o código confere os trechos.
2. **A rede da Ana:** o BO da Ana, de R$ 800, entra numa rede de 7 vítimas (exemplo). Cada ligação tem o motivo e os trechos, e as travas ficam à mostra (homônimo e CPF diferente barrados; chave genérica não liga).
3. **Pedir o RIF ao COAF:** o pedido sai pronto da rede, pelo SEI-C simulado. O RIF aponta a conta central que nenhum BO cita. Cada abertura do RIF fica na auditoria.
4. **Pedir o extrato ao juiz:** a fundamentação vem conta por conta, só com as contas da rede ou do RIF.
5. **O juiz decide:** a assinatura é simulada, mas a Ed25519 é de verdade.
6. **Abrir o cofre:** só as contas autorizadas saem, e o grafo desenha o caminho do dinheiro até a conta central. Se o pedido for alterado depois da assinatura, o cofre recusa.

As outras páginas servem para consultar: **BOs do dia**, **Redes**, **Dossiê da rede**, **Pedidos e cofre**, **Auditoria** (a cadeia de registros por hash) e **Como medimos** (o placar contra o gabarito).

**Testar com um BO seu:** na Investigação, depois de ler o lote (ou em BOs do dia), escreva um relato e rode o Rastro. Com a `ANTHROPIC_API_KEY` no `.env`, a IA lê esse BO na hora (uma chamada à API) e a tela mostra se ele entra numa rede. Sem a chave, só o relato de exemplo é lido.

## Iniciar a plataforma

Com o ambiente acima instalado, execute na raiz do repositório:

```bash
python rodar.py
```

O comando força `RASTRO_MODO=replay`, mesmo que o `.env` indique outro modo. Executa as etapas do motor que já existem (`api.carga`, `rastro.policia`, `rastro.banco`, `rastro.coaf`, `rastro.hub` e `placar`), pula as ausentes e abre as duas páginas.

Para abrir só as páginas, com as saídas locais:

```bash
python rodar.py --so-tela
```

Sem leitura da polícia no grafo, a plataforma abre no **modo exemplo**, indicado na própria tela. Os arquivos ficam em `saidas/exemplo/` e podem ser regenerados com `python -m tela.gerar_exemplo`. Os números do modo exemplo são ilustrativos; para avaliar o resultado, use o placar calculado sobre o corpus sintético.

`python rodar.py --ao-vivo` roda as etapas com a chave do `.env`: **chama a API e custa dinheiro**.

## O que é real e o que é simulado

- **Real:** a leitura da IA (do cache, no replay), a conferência dos trechos, as ligações e as travas, o pedido de RIF montado da rede, a assinatura Ed25519 e o log encadeado por hash.
- **Simulado:** o COAF e o SEI-C, a decisão do juiz, Sisbajud e MED 2.0. A demonstração não se conecta a sistemas oficiais.
- **Dados:** todos sintéticos, inclusive BOs, contestações, comunicações ao COAF, contas e extratos. Bancos fictícios.

O RIF é inteligência, não prova: orienta o pedido ao juiz. Titular da conta não é quem comanda a rede. Uma implantação com dados reais exige validação jurídica, acesso por caso e auditoria.
