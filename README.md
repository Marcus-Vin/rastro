# Rastro

Lê os BOs de golpe em texto livre e liga as vítimas que pagaram para os mesmos destinos. Com a rede montada, a polícia pede o RIF ao COAF (simulado), que devolve o que os bancos já tinham comunicado e aponta a conta central que nenhum BO cita. O extrato só sai do cofre com a assinatura do juiz.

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

## Como o projeto está organizado

Ver `ESCOPO.md`.

## O que abre

`python rodar.py` sobe duas páginas, sem login:

- **Abertura**, em http://localhost:8000: o problema, a ponte entre o BO e o COAF e o botão **Entrar na plataforma**.
- **Plataforma do investigador**, em http://localhost:8501: é a ferramenta da polícia. Não há troca de perfil. O banco, o COAF e o juiz aparecem simulados dentro do fluxo.

## A plataforma do investigador

No topo de toda página, um guia mostra o passo atual e o botão que faz o passo. Do lote ao cofre são 8 cliques:

1. **Caixa de entrada:** rodar o Rastro no lote do dia. A IA lê cada BO, e o código confere os trechos.
2. **Redes:** o BO da Ana, de R$ 800, entra numa rede de 7 vítimas (exemplo).
3. **Dossiê da rede:** o grafo, cada ligação com o motivo e os trechos, e as travas (homônimo e CPF diferente barrados; chave genérica não liga).
4. **Pedido de RIF ao COAF:** o pedido sai pronto da rede, pelo SEI-C simulado. O RIF aponta a conta central que nenhum BO cita. Cada abertura do RIF fica na auditoria.
5. **Pedido ao juiz:** a fundamentação vem conta por conta, só com as contas da rede ou do RIF.
6. **Assinatura do juiz (simulada):** Ed25519 de verdade, feita pelo guia.
7. **Pedidos e cofre:** o cofre abre só as contas autorizadas e mostra o caminho do dinheiro até a conta central. Se o pedido for alterado depois da assinatura, o cofre recusa.
8. **Auditoria** e **Como medimos:** a cadeia de registros por hash e o placar contra o gabarito.

**Testar com um BO seu:** na Caixa de entrada, escreva um relato e rode o Rastro. Com a `ANTHROPIC_API_KEY` no `.env`, a IA lê esse BO na hora (uma chamada à API) e a tela mostra se ele entra numa rede. Sem a chave, só o relato de exemplo é lido.

## Iniciar a plataforma

Com o ambiente acima instalado, execute na raiz do repositório:

```bash
python rodar.py
```

O comando força `RASTRO_MODO=replay`, mesmo que o `.env` indique outro modo. Executa as etapas do motor que já existem (`rastro.policia`, `rastro.banco`, `rastro.coaf`, `rastro.hub` e `placar`), pula as ausentes e abre as duas páginas.

Para abrir só as páginas, com as saídas locais:

```bash
python rodar.py --so-tela
```

Sem as saídas reais, a plataforma abre no **modo exemplo**, indicado na própria tela. Os arquivos ficam em `saidas/exemplo/` e podem ser regenerados com `python -m tela.gerar_exemplo`. Os números do modo exemplo são ilustrativos; para avaliar o resultado, use o placar calculado sobre o corpus sintético.

`python rodar.py --ao-vivo` roda as etapas com a chave do `.env`: **chama a API e custa dinheiro**.

## O que é real e o que é simulado

- **Real:** a leitura da IA (do cache, no replay), a conferência dos trechos, as ligações e as travas, o pedido de RIF montado da rede, a assinatura Ed25519 e o log encadeado por hash.
- **Simulado:** o COAF e o SEI-C, a decisão do juiz, Sisbajud e MED 2.0. A demonstração não se conecta a sistemas oficiais.
- **Dados:** todos sintéticos, inclusive BOs, contestações, comunicações ao COAF, contas e extratos. Bancos fictícios.

O RIF é inteligência, não prova: orienta o pedido ao juiz. Titular da conta não é quem comanda a rede. Uma implantação com dados reais exige validação jurídica, acesso por caso e auditoria.
