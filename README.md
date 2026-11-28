# Rastro

Lê BOs de golpe em texto livre e cruza com as contestações do banco **sem que um lado veja o dado do outro**. O cofre com os dados sigilosos só abre com a assinatura do juiz.

> Hack IA Brasil 2026, track Segurança. Dados 100% sintéticos; Sisbajud, SIMBA, DICT e MED 2.0 são simulados.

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

## A plataforma do investigador

A plataforma acompanha o trabalho desde a caixa de entrada de BOs até as redes, seus dossiês e os pedidos ao juiz. Cada ligação mostra o motivo e os trechos de origem, e a consulta pelo hub mantém a visão própria de cada perfil. O cofre só libera os extratos das contas autorizadas após conferir a assinatura do pedido.

| Perfil | O que vê e faz |
|---|---|
| **Polícia** | Lê o lote de BOs, consulta redes e dossiês e prepara pedidos. No hub, vê quais identificadores seus bateram e quantas contestações têm; abre o cofre das contas autorizadas após a assinatura. |
| **Banco** | Vê suas contestações e contas suspeitas, com sinais e pesos. No resultado do hub, vê somente quantos identificadores bateram. |
| **Juiz** | Vê os pedidos pendentes, as contas e a fundamentação; pode assinar ou negar. |

Todos os perfis têm acesso à **Auditoria** da sessão e a **Como medimos**, com o placar e a projeção.

## Iniciar a plataforma

Com o ambiente acima instalado, execute na raiz do repositório:

```bash
python rodar.py
```

O comando força `RASTRO_MODO=replay`, mesmo que o ambiente ou o `.env` indiquem outro modo. Executa, em ordem, `rastro.policia`, `rastro.banco`, `rastro.hub` e `placar`, quando seus pontos de entrada existem. Etapas ausentes são puladas; erros são mostrados e a execução segue até abrir a tela com `python -m streamlit run app.py`.

Para usar diretamente as saídas locais e abrir só a tela:

```bash
python rodar.py --so-tela
```

Sem as saídas reais, a tela abre no **modo exemplo**, indicado na própria plataforma. Os arquivos ficam em `saidas/exemplo/` e podem ser regenerados com:

```bash
python -m tela.gerar_exemplo
```

Indicadores do modo exemplo são ilustrativos. Para avaliar o resultado, use o placar calculado sobre as saídas reais do corpus sintético. Em replay, as leituras já gravadas vêm de `cache/ia/`; se faltar uma resposta, a etapa informa o erro e a tela ainda pode usar as saídas locais disponíveis.

Para executar as etapas ao vivo com a chave configurada no `.env`, a opção explícita é `python rodar.py --ao-vivo`. Ela define `RASTRO_MODO=ao_vivo` nos processos e mostra um aviso: **chama a API e custa dinheiro**. Apenas alterar o `.env` não ativa esse modo ao iniciar por `rodar.py`.

## O que é real e o que é simulado

- **Reais:** a leitura da IA (reutilizada do cache no replay), a conferência dos trechos, as ligações e travas, o PSI com X25519, a assinatura Ed25519 e o log encadeado por hash.
- **Simulados:** Sisbajud, SIMBA, DICT e MED 2.0; a demonstração não se conecta a esses sistemas oficiais.
- **Dados:** todos são sintéticos, inclusive BOs, contestações, contas e extratos. “Saídas reais” significa resultados dos módulos sobre esse corpus sintético, em contraste com as saídas ilustrativas do modo exemplo.

O PSI é uma demonstração do protocolo; em produção, biblioteca auditada e enclave. A troca de perfis serve à demonstração dos acessos, e a assinatura representa o papel do juiz na demo. O hub segue o recorte de `ESCOPO.md`; a divergência jurídica registrada em `docs/IDEIA.md` ainda precisa ser resolvida antes de uma implantação com dados reais.
