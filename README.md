# Rastro

Lê os BOs de golpe em texto livre e liga as vítimas que pagaram para os mesmos destinos. Com a rede montada, a polícia pede o RIF ao COAF (simulado), que devolve o que os bancos já tinham comunicado e aponta a conta central que nenhum BO cita. O extrato só sai do cofre com a assinatura do juiz.

**No ar:** https://rastro-hackia.streamlit.app (abre na página Investigação; o guia no topo leva do lote de BOs até a auditoria).

> Hack IA Brasil 2026, track Segurança. Dados 100% sintéticos; COAF, SEI-C, Sisbajud e MED 2.0 são simulados.

**Este README é o guia para rodar.** A especificação está no [`ESCOPO.md`](ESCOPO.md); as regras para quem vai mexer no código (pessoa ou agente), no [`CLAUDE.md`](CLAUDE.md).

## Sumário

1. [Rodar em um minuto](#1-rodar-em-um-minuto)
2. [O que você precisa](#2-o-que-você-precisa)
3. [Passo a passo](#3-passo-a-passo)
4. [Para um agente (sem terminal interativo)](#4-para-um-agente-sem-terminal-interativo)
5. [Os comandos, um por um](#5-os-comandos-um-por-um)
6. [Replay e ao vivo](#6-replay-e-ao-vivo)
7. [A plataforma do investigador](#7-a-plataforma-do-investigador)
8. [Onde fica cada coisa](#8-onde-fica-cada-coisa)
9. [Testes](#9-testes)
10. [Neo4j (opcional)](#10-neo4j-opcional)
11. [Se algo der errado](#11-se-algo-der-errado)
12. [O que é real e o que é simulado](#12-o-que-é-real-e-o-que-é-simulado)

---

## 1. Rodar em um minuto

Sem chave de API, sem Docker, sem internet depois da instalação.

**Mac ou Linux**

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python rodar.py
```

**Windows (PowerShell)**

```powershell
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python rodar.py
```

O `rodar.py` roda as etapas e sobe duas páginas, sem login. Para parar, `Ctrl+C`.

- **Abertura:** <http://localhost:8000>, com o botão **Entrar na plataforma**.
- **Plataforma do investigador:** <http://localhost:8501>.

## 2. O que você precisa

| Item | Obrigatório? | Para quê |
|---|---|---|
| Python **3.12** | sim | o `networkx` 3.7 não instala em versão mais antiga |
| `pip install -r requirements.txt` | sim | todas as dependências, com versão fixa |
| Chave da Anthropic | **não** | só para o modo ao vivo (seção 6) |
| Docker | **não** | só para o Neo4j (seção 10) |
| Graphviz, Node, `make` | não | nada disso é usado |

Confira a versão antes de criar o ambiente: `python --version` tem que mostrar `3.12.x`.

## 3. Passo a passo

### 3.1 Instalar

```bash
git clone https://github.com/Marcus-Vin/rastro.git
cd rastro
python3.12 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Todos os comandos deste README são dados **na raiz do repositório, com o ambiente ativado**.

### 3.2 Rodar tudo

```bash
python rodar.py
```

O que acontece, em ordem:

1. `rastro.policia` lê os 200 BOs e monta as redes.
2. `rastro.banco` lê as 175 contestações.
3. `rastro.coaf` e `rastro.hub` são pulados (ainda não têm etapa própria).
4. `placar` compara os sistemas com o gabarito.
5. Sobem a abertura (porta 8000) e a plataforma (porta 8501).

### 3.3 Conferir que deu certo

O terminal deve mostrar estas linhas:

```
RASTRO_MODO=replay
rastro.policia: executando
rastro.policia: 200 BOs lidos, 17 redes, 4 travas, 0 falhas; saídas em .../saidas
rastro.banco: executando
rastro.banco: 175 contestações em .../saidas/banco_extracao.json
rastro.coaf: ainda não existe, pulando
rastro.hub: ainda não existe, pulando
placar: executando
busca_exata: 200 BOs, 15 grupos
sistema       acerto  alcance  fusões  contas      R-1
...
Abertura: http://localhost:8000  |  Plataforma: http://localhost:8501
Abrindo a plataforma do investigador...
  Local URL: http://localhost:8501
```

- As duas linhas `ainda não existe, pulando` são esperadas.
- Na primeira vez, o Streamlit pode pedir um e-mail no terminal: aperte Enter para pular.
- Uma etapa com erro não impede as próximas: o `rodar.py` mostra o erro e segue até abrir a tela.

### 3.4 Abrir só a tela

```bash
python rodar.py --so-tela
```

Usa o que já está em `saidas/`. Sem as saídas da etapa da polícia, a tela abre no **modo exemplo** (seção 7).

### 3.5 Conferir os arquivos sem abrir nada

```bash
python verificar_entrega.py          # confere o exemplo da tela
python verificar_entrega.py --real   # lista o que falta para o fluxo real
```

Não sobe servidor, não chama a API e não lê o `.env`, o gabarito nem os extratos. O resultado é uma lista de linhas `INFO:` e `FALTA:`; o código de saída é 0 mesmo com pendências, então leia o texto.

## 4. Para um agente (sem terminal interativo)

Leia o [`CLAUDE.md`](CLAUDE.md) antes de alterar qualquer arquivo. Para **só rodar**, basta esta seção.

### 4.1 Receita que não trava

As três etapas terminam sozinhas e devolvem código de saída:

```bash
python -m rastro.policia     # espera: "200 BOs lidos, 17 redes, 4 travas, 0 falhas"
python -m rastro.banco       # espera: "175 contestações em .../saidas/banco_extracao.json"
python -m placar             # espera: a tabela com busca_exata, policia e cruzado
python -m pytest -q tests/   # espera: 813 passed, 41 skipped
```

A tela é um servidor: **não termina**. Suba em segundo plano e sem o pedido de e-mail:

```bash
STREAMLIT_SERVER_HEADLESS=true python rodar.py --so-tela &
curl -s -o /dev/null -w "%{http_code}\n" http://localhost:8501/_stcore/health   # plataforma; espera: 200
curl -s -o /dev/null -w "%{http_code}\n" http://localhost:8000/                 # abertura; espera: 200
```

- Sem `STREAMLIT_SERVER_HEADLESS=true`, a primeira execução do Streamlit fica parada esperando um e-mail no terminal.
- As portas são fixas no `rodar.py`: 8000 (abertura) e 8501 (plataforma). As duas precisam estar livres.
- No PowerShell: `$env:STREAMLIT_SERVER_HEADLESS="true"; python rodar.py --so-tela`.

### 4.2 Códigos de saída

| Comando | 0 | 1 | 2 |
|---|---|---|---|
| `python -m rastro.policia` | leu e gravou tudo | gravou, mas algum BO falhou ou ficou sem resposta gravada | nada foi gravado |
| `python -m rastro.banco` | leu e gravou tudo | gravou, mas alguma contestação falhou | nada foi gravado (inclusive quando falta resposta gravada) |
| `python rodar.py` | a tela fechou sem erro | a tela não abriu | — |

O `rodar.py` **não** repassa o erro das etapas: para saber se uma etapa falhou, rode a etapa sozinha e leia o código dela.

### 4.3 O que não fazer

- **Não rode no modo ao vivo sem o dono pedir.** `--ao-vivo` e `RASTRO_MODO=ao_vivo` chamam a API, custam dinheiro (cerca de US$ 12 a rodada completa) e gastam o limite do time.
- **Não abra `dados/gabarito.json` nem `dados/extratos.jsonl`.** O gabarito é só do placar; o extrato é a zona vermelha.
- **Não apague `cache/ia/`.** Sem ele o replay para de funcionar.
- **Não faça commit do que as etapas gravam em `saidas/`** sem ser o dono da etapa. Use `git add <caminho>`, nunca `git add .`.
- **Não mude o texto de `rastro/comum/prompts/`:** isso muda o hash e invalida o cache gravado.
- Não rode `tests/test_grafo.py` apontando para o Neo4j de outra pessoa: o teste regrava o banco.

## 5. Os comandos, um por um

| Comando | O que faz | Grava |
|---|---|---|
| `python rodar.py` | todas as etapas em replay, a abertura e a plataforma | tudo abaixo |
| `python rodar.py --so-tela` | só a abertura e a plataforma | nada |
| `python verificar_entrega.py [--real]` | confere os arquivos da demonstração, sem subir nada | nada |
| `python rodar.py --ao-vivo` | as etapas chamando a API (**custa dinheiro**) e a tela | saídas e `cache/ia/` |
| `python -m rastro.policia` | lê os BOs, confere, liga e monta as redes | `saidas/policia_extracao.json`, `grupos_policia.json`, `policia_travas.json`, `policia_ids.json` |
| `python -m rastro.banco` | lê as contestações do MED | `saidas/banco_extracao.json` |
| `python -m rastro.policia.agente --chave 83991234567` | o agente do grafo: o que os BOs já lidos sabem sobre uma chave, um CPF (`--cpf`), uma conta (`--conta`) ou um BO (`--bo`). Só lê; em replay responde o que está em `cache/ia/analisar_grafo/` | nada |
| `python -m placar` | busca exata e placar contra o gabarito | `saidas/grupos_busca_exata.json`, `saidas/placar.json` |
| `python -m placar.prompt_unico` | concorrente "prompt único". **Ainda não tem resposta gravada:** em replay só avisa que falta o cache | `saidas/grupos_prompt_unico.json`, quando houver cache |
| `python -m placar.auditoria` | confere se o corpus não entrega a resposta | nada |
| `python -m streamlit run app.py` | só a plataforma, sem a abertura e sem passar pelo `rodar.py` | nada |
| `python -m tela.gerar_exemplo` | regrava os dados do modo exemplo | `saidas/exemplo/` |
| `python -m pytest -q tests/` | os testes | nada |

Opções das duas esteiras (`rastro.policia` e `rastro.banco`):

| Opção | Efeito | Padrão |
|---|---|---|
| `--entrada ARQ` | outro arquivo `.jsonl` de entrada | `dados/bos.jsonl` ou `dados/contestacoes.jsonl` |
| `--saidas PASTA` | outra pasta de saída | `saidas/` |
| `--limite N` | só os N primeiros | todos |
| `--workers 1-8` | leituras em paralelo | 8 |

Exemplo, sem tocar em `saidas/`:

```bash
python -m rastro.policia --limite 10 --saidas /tmp/rastro_teste
```

## 6. Replay e ao vivo

| | Replay (padrão) | Ao vivo |
|---|---|---|
| Chave de API | não precisa | precisa |
| Custo | zero | só o que não está gravado; cerca de US$ 12 se nada estiver |
| De onde vem a resposta da IA | `cache/ia/<tarefa>/<hash>.json` | do cache quando já existe; senão da API, que é gravada no cache |
| Se faltar resposta gravada | a polícia grava sem aquele BO e sai com código 1; o banco não grava e sai com código 2 | chama a API só para o que falta |

As respostas gravadas em `cache/ia/ler_bo/` e `cache/ia/ler_contestacao/` cobrem o corpus de `dados/`: os 200 BOs e as 175 contestações rodam em replay sem falha.

**Para rodar ao vivo:**

1. Copie `.env.example` para `.env` e preencha `ANTHROPIC_API_KEY`. O `.env` nunca vai para o Git.
2. Teste primeiro com poucas entradas:
   ```bash
   RASTRO_MODO=ao_vivo python -m rastro.policia --limite 3 --saidas /tmp/rastro_teste
   ```
3. Só depois rode tudo: `python rodar.py --ao-vivo`.

Detalhes que enganam:

- O `rodar.py` **força** `RASTRO_MODO=replay`, mesmo que o `.env` diga outra coisa. Com ele, só `--ao-vivo` liga o modo ao vivo.
- Rodando uma etapa direto (`python -m rastro.policia`), vale o `RASTRO_MODO` do ambiente ou do `.env`.
- Um valor desconhecido em `RASTRO_MODO` cai em replay, sem aviso.
- Se aparecer erro 429 (limite de uso), baixe para `--workers 4`.
- O cache depende do texto exato da entrada e do prompt. Um BO novo, ou um BO com uma letra diferente, não tem resposta gravada.

Variáveis de ambiente:

| Variável | Efeito | Padrão |
|---|---|---|
| `RASTRO_MODO` | `replay` ou `ao_vivo` | `replay` |
| `ANTHROPIC_API_KEY` | chave da API, só no `.env` | vazia |
| `RASTRO_TELA` | `exemplo` ou `real`: força de onde a tela lê | decide sozinha (seção 7) |
| `RASTRO_DADOS` | pasta de dados do placar | `dados/` |
| `NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD` | ligam o Neo4j | desligado |
| `RASTRO_NEO4J_RIF` | `1` permite gravar o RIF no Neo4j | desligado |

## 7. A plataforma do investigador

É a ferramenta da polícia, sem login e sem troca de perfil. O banco, o COAF e o juiz aparecem simulados dentro do fluxo.

O processo inteiro acontece numa página só, a **Investigação**. Em cima fica o grafo, que mostra cada passo com os dados reais: os BOs entrando e as redes que o motor montou, a conta que o RIF aponta, as contas do pedido ao juiz e, depois do cofre, o caminho do dinheiro tirado dos extratos. Embaixo ficam as etapas: a atual aberta, as feitas resumidas numa linha. No topo, um guia mostra o passo atual e o botão que faz o passo:

1. **Ler o lote de hoje:** a IA lê cada BO, e o código confere os trechos.
2. **A rede da Ana:** o BO da Ana, de R$ 800, entra numa rede de 7 vítimas (exemplo). Cada ligação tem o motivo e os trechos, e as travas ficam à mostra (homônimo e CPF diferente barrados; chave genérica não liga).
3. **Pedir o RIF ao COAF:** o pedido sai pronto da rede, pelo SEI-C simulado. O RIF aponta a conta central que nenhum BO cita. Cada abertura do RIF fica na auditoria.
4. **Pedir o extrato ao juiz:** a fundamentação vem conta por conta, só com as contas da rede ou do RIF.
5. **O juiz decide:** a assinatura é simulada, mas a Ed25519 é de verdade.
6. **Abrir o cofre:** só as contas autorizadas saem, e o grafo desenha o caminho do dinheiro até a conta central. Se o pedido for alterado depois da assinatura, o cofre recusa.

As outras páginas servem para consultar: **BOs do dia**, **Redes**, **Dossiê da rede**, **Pedidos e cofre**, **Analisar no grafo** (o que os BOs já lidos sabem sobre uma chave Pix, uma conta, um CPF ou um BO; em replay, só as perguntas já gravadas em `cache/ia/analisar_grafo/`), **Ver um BO**, **Auditoria** (a cadeia de registros por hash) e **Como medimos** (o placar contra o gabarito).

**Testar com um BO seu:** na Investigação, depois de ler o lote (ou em BOs do dia), escreva um relato e rode o Rastro. Com a `ANTHROPIC_API_KEY` no `.env`, a IA lê esse BO na hora (uma chamada à API) e a tela mostra se ele entra numa rede. Sem a chave, só o relato de exemplo é lido.

**Modo real e modo exemplo**

| Modo | Quando | De onde lê |
|---|---|---|
| real | existe `saidas/policia_extracao.json` (ou seja, a etapa da polícia já rodou) | `saidas/` e `dados/` |
| exemplo | não existe | `saidas/exemplo/` |

- O modo aparece em "O que está ligado", no pé da barra lateral. `RASTRO_TELA=exemplo` ou `RASTRO_TELA=real` força um dos dois.
- Os números do modo exemplo são ilustrativos. Para avaliar o resultado, use o placar sobre as saídas reais do corpus.

## 8. Onde fica cada coisa

```
rastro/
├── rodar.py            roda as etapas e abre as duas páginas
├── verificar_entrega.py   confere os arquivos da demonstração
├── app.py              entrada da tela (Streamlit)
├── requirements.txt    dependências, com versão fixa
├── .env.example        modelo do .env
├── dados/              o corpus sintético (entrada)
│   ├── bos.jsonl               200 BOs
│   ├── contestacoes.jsonl      175 contestações do MED
│   ├── contas.jsonl            121 contas
│   ├── coaf_comunicacoes.jsonl, rifs.jsonl   o que o COAF simulado sabe
│   ├── gabarito.json           SÓ o placar lê
│   ├── extratos.jsonl          zona vermelha
│   ├── exemplo/                amostra pequena
│   └── ataques/                BOs que tentam enganar a IA
├── cache/ia/           respostas gravadas da IA (replay)
├── saidas/             o que cada etapa grava; a tela lê daqui
│   └── exemplo/                dados do modo exemplo
├── rastro/
│   ├── comum/          modelos, bancos, padronização, citação, IA, prompts
│   ├── policia/        leitura dos BOs, redes, pedido de RIF, agente do grafo, Neo4j
│   ├── banco/          leitura das contestações
│   ├── coaf/           COAF e SEI-C simulados
│   └── hub/            vazio por enquanto (cofre e log)
├── placar/             busca exata, prompt único, placar e auditoria
├── gerador/            como o corpus foi gerado
├── tela/               páginas da plataforma
├── web/                a página de abertura (estática)
├── tests/              testes (pytest)
└── docs/               IDEIA.md, RIF.md, RUBRICA.md
```

Em `saidas/`, só `saidas/exemplo/` está no Git. Os outros arquivos aparecem depois de rodar as etapas.

| Documento | Para quê |
|---|---|
| [`ESCOPO.md`](ESCOPO.md) | a especificação: formatos, regras e algoritmos de cada bloco |
| [`CLAUDE.md`](CLAUDE.md) | como trabalhar no repositório: donos de cada pasta, Git, o que não mexer |
| [`placar/README.md`](placar/README.md) | o que cada métrica do placar mede |
| [`gerador/README.md`](gerador/README.md) | como o corpus é gerado |
| [`docs/RIF.md`](docs/RIF.md) | a pesquisa jurídica do RIF |
| [`PITCH.md`](PITCH.md) | o roteiro do pitch |

## 9. Testes

```bash
python -m pytest -q tests/
```

Resultado esperado: `813 passed, 41 skipped`. Leva poucos segundos e não chama a API.

- Os 41 pulados são os testes do Neo4j, que só rodam com `NEO4J_URI` definido.
- Um bloco só: `python -m pytest -q tests/test_redes.py`.

## 10. Neo4j (opcional)

Serve para ver e consultar as redes no Neo4j Browser. **Nada depende dele:** sem `NEO4J_URI`, tudo roda igual.

1. No `.env`, defina `NEO4J_PASSWORD` e `NEO4J_URI=bolt://localhost:7687`.
2. Suba o banco:
   ```bash
   docker compose --env-file .env -f rastro/policia/docker-compose.neo4j.yml up -d
   ```
3. Rode `python -m rastro.policia`: o grafo é gravado quando as redes são montadas.
4. Abra <http://localhost:7474> e use as consultas de `rastro/policia/consultas.cypher`.

Com o banco fora do ar, a etapa só registra um aviso e segue.

## 11. Se algo der errado

| Sintoma | Causa provável | O que fazer |
|---|---|---|
| `pip install` falha no `networkx==3.7` | Python mais antigo que 3.12 | recrie o `.venv` com Python 3.12 |
| `ModuleNotFoundError` ao rodar | ambiente não ativado, ou comando fora da raiz | ative o `.venv` e volte para a raiz do repositório |
| O terminal para em `Email:` | primeira execução do Streamlit | aperte Enter, ou use `STREAMLIT_SERVER_HEADLESS=true` |
| `sem resposta gravada` na lista de falhas, ou `Replay sem cache` | a entrada ou o prompt mudou e não há resposta gravada | restaure o arquivo (`git status`), ou peça ao dono uma rodada ao vivo |
| `entrada não encontrada` | caminho errado em `--entrada`, ou comando fora da raiz | confira o caminho |
| A tela mostra "modo exemplo" | a etapa da polícia ainda não rodou | rode `python rodar.py` sem `--so-tela` |
| `Port 8501 is already in use`, ou a abertura não responde na 8000 | outra cópia aberta, ou a porta em uso | feche o outro processo; as portas são fixas no `rodar.py` |
| Acentos trocados no Windows | terminal em cp1252 | rode pelo `rodar.py`, que já força UTF-8, ou defina `PYTHONUTF8=1` |
| Erro 429 no modo ao vivo | limite de uso da chave | `--workers 4` |
| `rastro.coaf` ou `rastro.hub: ainda não existe, pulando` | esperado | nada |

## 12. O que é real e o que é simulado

- **Real:** a leitura da IA (do cache, no replay), a conferência dos trechos, as ligações e as travas, o pedido de RIF montado da rede, a assinatura Ed25519 e o log encadeado por hash.
- **Simulado:** o COAF e o SEI-C, a decisão do juiz, Sisbajud e MED 2.0. A demonstração não se conecta a sistemas oficiais.
- **Dados:** todos sintéticos, inclusive BOs, contestações, comunicações ao COAF, contas e extratos. Bancos fictícios.

O RIF é inteligência, não prova: orienta o pedido ao juiz. Titular da conta não é quem comanda a rede. Uma implantação com dados reais exige validação jurídica, acesso por caso e auditoria.
