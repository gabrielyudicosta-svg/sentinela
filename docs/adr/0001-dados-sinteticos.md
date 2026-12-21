# ADR 0001: Usar um simulador próprio de dados sintéticos

- **Status:** aceito
- **Data:** 2026-12-21

## Contexto

Não existem dados públicos de transações Pix com rótulos de golpe e de contas laranja. Dados reais de clientes não podem ser usados num projeto aberto por causa da LGPD e do sigilo bancário. Conjuntos públicos de fraude (cartão, PaySim) não têm a estrutura de rede, as contestações do MED nem as tipologias de golpe brasileiras.

## Decisão

Construir um simulador próprio, determinístico por semente e configurável por YAML, que gera:

- uma população bancária fictícia (PF, MEI e PJ em vários bancos);
- o comportamento legítimo, incluindo casos que parecem fraude (falsos positivos plantados);
- quadrilhas de contas laranja (novas e alugadas) com fazendas de celulares;
- golpes das tipologias falsa central, falso parente e loja falsa;
- a pulverização do dinheiro em cascata e as contestações no MED;
- uma mudança de tática dos golpistas no meio da janela (drift).

As tabelas observáveis ficam separadas dos rótulos (`labels/`) para impedir vazamento.

## Consequências

- O projeto pode ser publicado e reproduzido por qualquer pessoa.
- O realismo depende das hipóteses do simulador. Elas ficam documentadas em `docs/dados.md` e os parâmetros em `configs/`.
- O risco de o modelo "aprender o simulador" é tratado com ruído, falsos positivos plantados e drift.
- Como o simulador vê todas as instituições, o conjunto tem a visão de um rastreamento coordenado entre bancos, como no MED 2.0. Um banco isolado veria só as contas dele.
