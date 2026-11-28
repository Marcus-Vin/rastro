# Rastro

O Rastro lê BOs de golpe em texto livre e contestações do MED. A polícia liga os BOs em redes e, com a rede montada, pede o RIF ao COAF, que devolve o que os bancos já tinham comunicado. O extrato só sai com a assinatura do juiz.

> Hack IA Brasil 2026, track Segurança. **Dados 100% sintéticos.** COAF, SEI-C, Sisbajud, SIMBA, DICT e MED 2.0 são simulados. Só bancos fictícios.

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

O `rodar.py` roda as etapas e abre a plataforma em <http://localhost:8501>. Para parar, `Ctrl+C`.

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
3. `rastro.hub` é pulado (a etapa ainda não existe).
4. `placar` compara os sistemas com o gabarito.
5. A plataforma abre no navegador.

### 3.3 Conferir que deu certo

O terminal deve mostrar estas linhas:

```
RASTRO_MODO=replay
rastro.policia: executando
rastro.policia: 200 BOs lidos, 16 redes, 4 travas, 0 falhas; saídas em .../saidas
rastro.banco: executando
rastro.banco: 175 contestações em .../saidas/banco_extracao.json
rastro.hub: ainda não existe, pulando
placar: executando
busca_exata: 200 BOs, 15 grupos
sistema       acerto  alcance  fusões  contas      R-1
...
Abrindo a plataforma do investigador...
  Local URL: http://localhost:8501
```

- `rastro.hub: ainda não existe, pulando` é esperado.
- Na primeira vez, o Streamlit pode pedir um e-mail no terminal: aperte Enter para pular.
- Uma etapa com erro não impede as próximas: o `rodar.py` mostra o erro e segue até abrir a tela.

### 3.4 Abrir só a tela

```bash
python rodar.py --so-tela
```

Usa o que já está em `saidas/`. Sem as saídas da etapa da polícia, a tela abre no **modo exemplo** (seção 7).

## 4. Para um agente (sem terminal interativo)

Leia o [`CLAUDE.md`](CLAUDE.md) antes de alterar qualquer arquivo. Para **só rodar**, basta esta seção.

### 4.1 Receita que não trava

As três etapas terminam sozinhas e devolvem código de saída:

```bash
python -m rastro.policia     # espera: "200 BOs lidos, 16 redes, 4 travas, 0 falhas"
python -m rastro.banco       # espera: "175 contestações em .../saidas/banco_extracao.json"
python -m placar             # espera: a tabela com busca_exata, policia e cruzado
python -m pytest -q tests/   # espera: 546 passed, 24 skipped
```

A tela é um servidor: **não termina**. Suba em segundo plano e sem o pedido de e-mail:

```bash
STREAMLIT_SERVER_HEADLESS=true python rodar.py --so-tela &
curl -s -o /dev/null -w "%{http_code}\n" http://localhost:8501/_stcore/health   # espera: 200
```

- Sem `STREAMLIT_SERVER_HEADLESS=true`, a primeira execução do Streamlit fica parada esperando um e-mail no terminal.
- A porta padrão é a 8501. Para trocar: `STREAMLIT_SERVER_PORT=8600`.
- No PowerShell: `$env:STREAMLIT_SERVER_HEADLESS="true"; python rodar.py --so-tela`.

### 4.2 Códigos de saída

| Comando | 0 | 1 | 2 |
|---|---|---|---|
| `python -m rastro.policia` | leu e gravou tudo | gravou, mas algum BO falhou | nada foi gravado |
| `python -m rastro.banco` | leu e gravou tudo | gravou, mas alguma contestação falhou | nada foi gravado |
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
| `python rodar.py` | todas as etapas em replay e a tela | tudo abaixo |
| `python rodar.py --so-tela` | só a tela | nada |
| `python rodar.py --ao-vivo` | as etapas chamando a API (**custa dinheiro**) e a tela | saídas e `cache/ia/` |
| `python -m rastro.policia` | lê os BOs, confere, liga e monta as redes | `saidas/policia_extracao.json`, `grupos_policia.json`, `policia_travas.json`, `policia_ids.json` |
| `python -m rastro.banco` | lê as contestações do MED | `saidas/banco_extracao.json` |
| `python -m placar` | busca exata e placar contra o gabarito | `saidas/grupos_busca_exata.json`, `saidas/placar.json` |
| `python -m placar.prompt_unico` | concorrente "prompt único". **Ainda não tem resposta gravada:** em replay só avisa que falta o cache | `saidas/grupos_prompt_unico.json`, quando houver cache |
| `python -m placar.auditoria` | confere se o corpus não entrega a resposta | nada |
| `python -m streamlit run app.py` | só a tela, sem passar pelo `rodar.py` | nada |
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
| Custo | zero | cerca de US$ 12 a rodada completa |
| De onde vem a resposta da IA | `cache/ia/<tarefa>/<hash>.json` | da API, e é gravada no cache |
| Se faltar resposta gravada | a etapa avisa qual entrada falta e não grava nada | não se aplica |

As respostas gravadas hoje: 200 em `cache/ia/ler_bo/` e 175 em `cache/ia/ler_contestacao/`. Cobrem exatamente o corpus de `dados/`.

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

A plataforma acompanha o trabalho desde a caixa de entrada de BOs até as redes, seus dossiês e os pedidos ao juiz. Cada ligação mostra o motivo e os trechos de origem.

| Perfil | O que vê e faz |
|---|---|
| **Polícia** | Lê o lote de BOs, consulta redes e dossiês e prepara pedidos. |
| **Banco** | Vê suas contestações e contas suspeitas, com sinais e pesos. |
| **Juiz** | Vê os pedidos pendentes, as contas e a fundamentação; pode assinar ou negar. |

Todos os perfis têm acesso à **Auditoria** da sessão e a **Como medimos**, com o placar e a projeção.

**Modo real e modo exemplo**

| Modo | Quando | De onde lê |
|---|---|---|
| real | existe `saidas/policia_extracao.json` (ou seja, a etapa da polícia já rodou) | `saidas/` e `dados/` |
| exemplo | não existe | `saidas/exemplo/` |

- O modo aparece em "Sobre", no canto da tela. `RASTRO_TELA=exemplo` ou `RASTRO_TELA=real` força um dos dois.
- Os números do modo exemplo são ilustrativos. Para avaliar o resultado, use o placar sobre as saídas reais do corpus.
- **Ler um BO novo na tela** (registrado na hora) precisa da chave da API e do botão "IA ao vivo": não existe resposta gravada para um texto novo.

**Estado atual da tela.** A ponte entre banco e polícia mudou do hub cego para o RIF (aviso no topo do `ESCOPO.md`). O motor já tem o COAF simulado e o pedido de RIF, mas a tela ainda mostra o passo "consultar o banco pelo hub", com um cruzamento de exemplo. O cofre e o log da tela também são versões de exemplo, porque `rastro/hub/` ainda está vazio. No modo real, por isso, a abertura do cofre fica indisponível.

## 8. Onde fica cada coisa

```
rastro/
├── rodar.py            roda as etapas e abre a tela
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
│   ├── policia/        leitura dos BOs, redes, pedido de RIF, Neo4j
│   ├── banco/          leitura das contestações
│   ├── coaf/           COAF e SEI-C simulados
│   └── hub/            vazio por enquanto (cofre e log)
├── placar/             busca exata, prompt único, placar e auditoria
├── gerador/            como o corpus foi gerado
├── tela/               páginas da plataforma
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

Resultado esperado: `546 passed, 24 skipped`. Leva poucos segundos e não chama a API.

- Os 24 pulados são os testes do Neo4j, que só rodam com `NEO4J_URI` definido.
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
| `Replay sem cache para N BO(s)` e código de saída 2 | a entrada ou o prompt mudou e não há resposta gravada | restaure o arquivo (`git status`), ou peça ao dono uma rodada ao vivo |
| `entrada não encontrada` | caminho errado em `--entrada`, ou comando fora da raiz | confira o caminho |
| A tela mostra "modo exemplo" | a etapa da polícia ainda não rodou | rode `python rodar.py` sem `--so-tela` |
| `Port 8501 is already in use` | outra tela aberta | feche a outra, ou use `STREAMLIT_SERVER_PORT=8600` |
| Acentos trocados no Windows | terminal em cp1252 | rode pelo `rodar.py`, que já força UTF-8, ou defina `PYTHONUTF8=1` |
| Erro 429 no modo ao vivo | limite de uso da chave | `--workers 4` |
| `rastro.hub: ainda não existe, pulando` | esperado | nada |

## 12. O que é real e o que é simulado

- **Reais:** a leitura da IA (reutilizada do cache no replay), a conferência de cada trecho contra a fonte, a padronização, as ligações e travas, as redes, o pedido de RIF montado a partir da rede e o placar.
- **Simulados:** COAF, SEI-C, Sisbajud, SIMBA, DICT e MED 2.0. A demonstração não se conecta a nenhum sistema oficial.
- **De exemplo, só na tela:** o cruzamento cifrado do passo do hub (X25519), a assinatura do juiz (Ed25519) e o log encadeado por hash. São demonstração do protocolo, não criptografia auditada.
- **Dados:** todos sintéticos, inclusive BOs, contestações, contas e extratos. "Saídas reais" quer dizer o resultado dos módulos sobre esse corpus sintético, em contraste com as saídas ilustrativas do modo exemplo.

A troca de perfis serve à demonstração dos acessos, e a assinatura representa o papel do juiz na demo. Os pontos jurídicos ainda em aberto estão em `docs/RIF.md` e `docs/IDEIA.md`.
