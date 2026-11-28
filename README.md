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
