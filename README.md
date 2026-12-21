# Sentinela

**Detecção de contas laranja e rastreamento de fraudes no Pix, inspirado no MED 2.0 do Banco Central.**

[![CI](https://github.com/gabrielyudicosta-svg/sentinela/actions/workflows/ci.yml/badge.svg)](https://github.com/gabrielyudicosta-svg/sentinela/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.12-blue)
![Licença](https://img.shields.io/badge/licen%C3%A7a-MIT-green)

![Demonstração do painel do analista](docs/img/demo.gif)

## O problema

Golpes como falsa central, falso parente e loja falsa terminam quase sempre num Pix. Em segundos, o dinheiro da vítima é pulverizado por várias **contas laranja** em bancos diferentes. Quando a vítima contesta, a primeira conta já está vazia.

Desde 2 de fevereiro de 2026, o **MED 2.0** obriga todas as instituições do Pix a rastrear o dinheiro além da primeira conta e a bloquear valores em qualquer ponto da cadeia. Para cumprir isso em minutos, o banco precisa saber **quais contas são laranjas** e **onde o dinheiro está parado**.

## O resultado principal

![Quanto o banco recupera do dinheiro dos golpes](docs/img/impacto.png)

Avaliando cada Pix **no momento em que ele chega** a uma conta, o Sentinela segura o dinheiro do golpe ainda em trânsito: a recuperação sobe de **19% (só MED) para 84%**, e **nenhum** de 1.000 Pix para pessoas honestas foi segurado por engano. O mesmo modelo rodando uma vez por semana recupera só 20%, porque a lavagem acontece em minutos. Método, cenários e limites em [docs/impacto.md](docs/impacto.md).

## O que o Sentinela faz

1. **Score de risco em tempo real** para cada conta que recebe um Pix.
2. **Análise de grafo** para achar contas laranja e quadrilhas pelo comportamento da rede.
3. **Rastreamento em cascata**: dado um Pix contestado, segue o dinheiro pelas transferências seguintes e sugere onde bloquear.
4. **Painel do analista** com o grafo do caso e um relatório escrito por IA generativa, com evidências checadas.

```mermaid
flowchart LR
    SIM[Simulador de Pix] --> FLX[Fluxo de transações]
    SIM --> FEAT[Pipeline de features]
    FEAT --> MOD[Modelos de risco]
    FLX --> API[API de score]
    MOD --> API
    API -->|risco alto| CASOS[Casos e alertas]
    MED[Contestação MED] --> TRC[Rastreador em cascata]
    TRC --> GRAFO[Grafo de contas]
    TRC --> CASOS
    GRAFO --> REL[Relatório do caso]
    CASOS --> PAINEL[Painel do analista]
    REL --> PAINEL
    PAINEL -->|rótulos| RET[Retreino e monitoramento]
    RET --> MOD
```

## Status

| Fase | Entrega | Situação |
| --- | --- | --- |
| 0. Fundação | Repositório, Docker Compose, CI, padrões e ADRs | ✅ pronto |
| 1. Simulador de dados | População, Pix legítimos, golpes, quadrilhas, MED e drift | ✅ pronto |
| 2. Features e modelo | Features point-in-time, baseline de regras, LightGBM, SHAP, MLflow | ✅ pronto |
| 3. Grafo e rastreador | Rastreamento em cascata e detecção de quadrilhas | ✅ pronto |
| 3b. Impacto | Quanto dinheiro o banco recupera: só MED x MED + Sentinela | ✅ pronto |
| 4a. API em tempo real | FastAPI: nota de risco com motivos em português e decisão sobre o Pix | ✅ pronto |
| 4b. Dossiê com IA | Evidências verificáveis, texto do Gemini e conferência contra números inventados | ✅ pronto |
| 4c. Painel do analista | Fila de alertas, rede da conta e dossiê numa tela | ✅ pronto |
| 5. Avançado e portfólio | Streaming, GraphSAGE, drift, deploy da demo | ⬜ |

## Começando

Pré-requisitos: [uv](https://docs.astral.sh/uv/) e, para a infraestrutura, Docker.

```bash
make setup            # cria o ambiente com Python 3.12 e instala tudo
make check            # lint, tipos e testes (o mesmo que o CI roda)
make simulate-small   # ~0,5 milhão de transações em menos de 1 segundo
make simulate         # conjunto de referência: ~9,6 milhões de transações em ~15 segundos
make up               # sobe Postgres, Neo4j, Redis e MLflow
```

Sem `make`: `uv sync --extra dev` e `uv run sentinela-sim --config configs/sim_small.yaml`.

### A API em tempo real

```bash
uv run sentinela-features --data data/raw/small --out data/processed
uv run python -m sentinela.models.risk --snapshots data/processed/small_snapshots.parquet --out models/small
uv run uvicorn sentinela.api.main:app --reload
```

Abra `http://127.0.0.1:8000/docs`. Exemplo de resposta de `GET /accounts/3139/risk?at=2026-03-19T00:00:00` (uma laranja, numa data que o modelo não viu no treino), em cerca de 50 ms:

```json
{
  "account_id": 3139,
  "score": 1.0,
  "risk": "alto",
  "alert": true,
  "reasons": [
    {"feature": "out_devices_30d", "text": "enviou Pix de 2 aparelhos diferentes"},
    {"feature": "fast_out_share_30d", "text": "39% do dinheiro recebido saiu em até 30 minutos"},
    {"feature": "out_in_ratio_30d", "text": "repassou 72% do que recebeu em 30 dias"}
  ]
}
```

`POST /pix` recebe um Pix e responde `liberar`, `liberar_e_monitorar` ou `segurar_para_revisao`.

### O painel do analista

Com a API ligada, abra `http://127.0.0.1:8000/painel`:

![Painel do analista](docs/img/painel.png)

- **Fila de alertas** do momento escolhido, da conta mais suspeita para a menos, com o principal motivo de cada uma.
- **Rede da conta** nos últimos 30 dias: quem mandou dinheiro, para quem ela mandou, corretoras de cripto e contas no mesmo celular. Clicar num vizinho abre a investigação dele.
- **Dossiê do caso** com um clique, escrito pela IA e conferido.

`GET /accounts/{id}/case` devolve o **dossiê do caso**: evidências numeradas (E1, E2...) e um relatório escrito pelo Gemini, que só é aceito se cada número citado existir nas evidências. Sem chave no `.env`, o relatório sai por um modelo pronto. Detalhes em [docs/dossie.md](docs/dossie.md).

Com Docker apenas: `docker compose --profile sim run --rm simulator`.

## O conjunto de dados

Não existem dados públicos de Pix com golpes rotulados, então o projeto traz um **simulador próprio**, determinístico pela semente e configurável por YAML ([ADR 0001](docs/adr/0001-dados-sinteticos.md)).

Na configuração de referência (`configs/sim_default.yaml`, 50 mil clientes, 6 meses):

| Item | Quantidade |
| --- | --- |
| Transações Pix | ~9,6 milhões |
| Golpes | ~920 (falsa central, falso parente, loja falsa) |
| Contas laranja | ~570, em 30 quadrilhas |
| Transações ilícitas | ~0,16% do total |
| Contestações no MED | ~900 |

O simulador planta os sinais que os golpistas deixam (passagem rápida do dinheiro, celulares compartilhados, contas recém-abertas, saque em cripto) e também **falsos positivos de propósito**: quem repassa o salário para a família em minutos, lojistas com muitos pagadores, clientes novos. A partir do dia 120, os golpistas **mudam de tática**: repassam mais devagar, usam mais níveis e fracionam abaixo de R$ 1.000.

Tabelas observáveis e rótulos ficam separados para evitar vazamento. Detalhes em [docs/dados.md](docs/dados.md).

## Estrutura

```text
sentinela/
├── src/sentinela/
│   ├── simulator/      # população, comportamento normal, golpes, lavagem e saída em Parquet
│   ├── features/       # fotos semanais de cada conta, sem olhar o futuro
│   ├── models/         # regra de base, divisão temporal e métricas
│   ├── tracer/         # rastreamento em cascata do dinheiro de um golpe
│   ├── graph/          # rede de contas e detecção de quadrilhas
│   ├── api/            # API em tempo real (FastAPI)
│   ├── case/           # dossiê do caso: evidências, texto da IA e conferência
│   └── impact/         # reencena os golpes com bloqueios e mede o dinheiro recuperado
├── configs/            # configurações do simulador (pequena e de referência)
├── notebooks/          # análises exploratórias e modelagem
├── tests/              # testes de cada módulo
├── docs/               # dicionário de dados, ADRs e planejamento
├── docker-compose.yml  # Postgres, Neo4j, Redis, MLflow e o simulador
└── Makefile
```

## Decisões de arquitetura

- [ADR 0001: simulador próprio de dados sintéticos](docs/adr/0001-dados-sinteticos.md)
- [ADR 0002: o alvo principal do modelo é a conta, não a transação](docs/adr/0002-alvo-e-a-conta.md)

## Mais documentação

- [Dicionário de dados do simulador](docs/dados.md)
- [Features e rótulo da Fase 2](docs/features.md)
- [Rastreador em cascata e quadrilhas da Fase 3](docs/rastreador.md)
- [Impacto: quanto dinheiro o banco recupera](docs/impacto.md)
- [Dossiê do caso com IA](docs/dossie.md)
- [Notebooks de análise](notebooks/)

## Aviso

Projeto de portfólio com dados 100% sintéticos. Bancos, pessoas, códigos ISPB e transações são fictícios. Não tem ligação com o Banco Central nem com o sistema real do MED.

## Licença

MIT
