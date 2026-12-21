# ADR 0002: O alvo principal do modelo é a conta, não a transação

- **Status:** aceito
- **Data:** 2026-12-21

## Contexto

Um golpe no Pix tem duas partes: o pagamento da vítima e a lavagem pelas contas laranja. O pagamento da vítima é feito pela própria vítima, no aparelho dela, muitas vezes para alguém "conhecido" segundo o golpista. Visto isoladamente, ele parece legítimo. Já a conta que recebe e repassa o dinheiro mostra um comportamento diferente ao longo do tempo e na rede.

O MED 2.0 também é organizado em torno de contas: rastrear para onde o dinheiro foi e bloquear saldos nas contas da cadeia.

## Decisão

O modelo principal responde: "qual a probabilidade de esta conta estar sendo usada como laranja agora?". As features são calculadas por conta, no instante da decisão (point-in-time). O score é usado em dois momentos:

1. quando um Pix chega a uma conta (bloqueio cautelar se o risco for alto);
2. no rastreamento, para priorizar quais contas da cadeia bloquear.

Um score por transação pode ser adicionado depois, usando o score da conta recebedora como feature.

## Consequências

- O rótulo de treino vem de `labels/account_labels.parquet`, com janela de tempo (a conta só é positiva a partir de `available_from`).
- A divisão de treino e teste precisa ser temporal e também por quadrilha, para medir a capacidade de achar quadrilhas novas.
- Métricas são por conta (recall de laranjas com uma taxa fixa de contas alertadas), e não só por transação.
