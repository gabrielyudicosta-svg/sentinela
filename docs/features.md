# Features e rótulo (Fase 2)

O módulo `sentinela.features` transforma as tabelas do simulador em **fotos semanais**: uma linha por conta e por data de corte, com features calculadas só com o que se sabia até aquela data.

```bash
uv run sentinela-features --data data/raw/small --out data/processed
```

## Regra de ouro: nada do futuro

Para uma foto na data **S**, toda feature usa apenas:

- transações com `ts < S`;
- contestações no MED com `claimed_at < S`;
- vínculos de aparelho com `linked_at < S`.

Uma saída de dinheiro só conta como "rápida" se ela também aconteceu antes de S. O teste `test_features_ignore_the_future` apaga tudo o que vem depois de S e confere que nenhuma feature muda.

## Rótulo

`is_mule` é verdadeiro quando, na data S, a conta era uma laranja em atividade:

- a quadrilha já podia usar a conta (`available_from <= S`);
- a conta ainda não tinha sido descartada (`burned_at` nulo ou posterior a S).

Contas laranja já descartadas (bloqueadas ou abandonadas) saem das fotos seguintes, porque não entrariam mais na fila do analista. A coluna `used_before_snapshot` separa as laranjas que já movimentaram dinheiro de golpe das que ainda estão "paradas", que são muito mais difíceis de detectar.

## Dicionário das features

Janelas de 7 e 30 dias terminam na data de corte, sem incluí-la.

| Feature | Descrição |
| --- | --- |
| `in_n_7d`, `in_n_30d` | Quantidade de Pix recebidos |
| `in_amount_7d`, `in_amount_30d` | Valor recebido (R$) |
| `in_payers_30d` | Pagadores diferentes |
| `new_payer_share_30d` | Fração dos Pix recebidos vindos de quem nunca tinha pago a conta antes |
| `fast_out_n_30d` | Entradas seguidas de uma saída em até 30 minutos |
| `fast_out_share_30d` | A mesma coisa, como fração das entradas |
| `out_n_7d`, `out_n_30d` | Quantidade de Pix enviados |
| `out_amount_30d` | Valor enviado (R$) |
| `out_in_ratio_30d` | Enviado ÷ (recebido + 1) |
| `crypto_out_share_30d` | Fração do valor enviado que foi para corretoras de cripto |
| `out_devices_30d` | Aparelhos diferentes usados para enviar |
| `account_age_days` | Idade da conta na data de corte |
| `is_pj`, `is_mei` | Tipo de cliente |
| `monthly_income_brl` | Renda (PF) ou faturamento (MEI/PJ) declarado |
| `in_amount_30d_over_income` | Recebido em 30 dias ÷ renda mensal |
| `devices_linked` | Aparelhos vinculados à conta |
| `new_device_7d` | Ganhou um aparelho novo nos últimos 7 dias |
| `device_max_accounts` | Maior número de contas ligadas a um mesmo aparelho desta conta |
| `med_claims_30d` | Contestações no MED contra Pix recebidos pela conta |

## O que ficou de fora de propósito

- **Idade do titular.** Golpistas preferem recrutar jovens como laranjas e o modelo poderia aprender a desconfiar de quem é jovem. Um banco não deve negar serviço por idade. A idade fica nos dados para **auditar** o modelo (comparar a taxa de alertas por faixa etária), não para alimentá-lo.
- **Conta principal ou secundária.** No simulador, só contas principais viram laranja. O modelo aprenderia um atalho que não vale no mundo real.

## Armadilhas conhecidas

- **Frações com poucos casos:** 1 entrada seguida de 1 saída rápida vira 100%. Por isso existem as versões em contagem (`fast_out_n_30d`) ao lado das frações.
- **Drift:** depois do dia de mudança de tática, as laranjas repassam mais devagar e usam mais contas alugadas. Avaliar o modelo só antes do drift superestima o desempenho.
