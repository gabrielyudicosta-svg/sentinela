# Dicionário de dados do simulador

Cada execução grava uma pasta `data/raw/<nome>/` com dois grupos de tabelas em Parquet.

- **Tabelas observáveis** (na raiz): o que um banco teria de fato. Features e modelos só podem usar estas.
- **Rótulos** (em `labels/`): o gabarito do simulador. Servem para treinar e avaliar, nunca como feature.

Datas e horas estão no horário local, sem fuso, com precisão de microssegundos.

## Tabelas observáveis

### `customers`

| Coluna | Tipo | Descrição |
| --- | --- | --- |
| customer_id | int64 | Identificador do cliente |
| customer_type | str | `PF`, `MEI` ou `PJ` |
| age | int32, nulo para PJ | Idade |
| uf | str | Estado |
| monthly_income_brl | float64 | Renda mensal (PF) ou faturamento mensal (MEI/PJ) |
| sector | str, nulo | `corretora_cripto` ou `concessionaria` para essas PJ |
| customer_since | datetime | Início do relacionamento |

### `accounts`

| Coluna | Tipo | Descrição |
| --- | --- | --- |
| account_id | int64 | Identificador da conta |
| customer_id | int64 | Titular |
| ispb | str | Código fictício da instituição (8 dígitos, começa com 9) |
| bank_name | str | Nome fictício da instituição |
| opened_at | datetime | Abertura da conta |
| is_primary | bool | Conta principal do cliente |

### `devices` e `account_devices`

`devices` lista cada aparelho (`device_id`, `os`, `first_seen_at`). `account_devices` registra cada vínculo entre conta e aparelho (`account_id`, `device_id`, `linked_at`), inclusive trocas de aparelho durante a janela.

### `pix_keys`

| Coluna | Tipo | Descrição |
| --- | --- | --- |
| key_id | int64 | Identificador da chave |
| account_id | int64 | Conta dona da chave |
| key_type | str | `cpf_cnpj`, `celular`, `email` ou `aleatoria` |
| created_at | datetime | Cadastro da chave |

### `transactions`

| Coluna | Tipo | Descrição |
| --- | --- | --- |
| tx_id | int64 | Identificador sequencial, em ordem de tempo |
| e2e_id | str | Identificador fim a fim no formato do Pix (32 caracteres) |
| ts | datetime | Data e hora |
| payer_account_id | int64 | Conta pagadora |
| payee_account_id | int64 | Conta recebedora |
| amount_brl | float64 | Valor em reais |
| initiation | str | `chave`, `qrcode` ou `manual` |
| channel | str | `app` ou `internet_banking` |
| device_id | int64 | Aparelho usado pelo pagador |

### `med_claims`

Contestações abertas pelas vítimas no Mecanismo Especial de Devolução.

| Coluna | Tipo | Descrição |
| --- | --- | --- |
| claim_id | int64 | Identificador da contestação |
| tx_id | int64 | Transação contestada |
| claimed_at | datetime | Momento da contestação (horas depois do golpe) |
| claimant_account_id | int64 | Conta da vítima |
| amount_brl | float64 | Valor contestado |
| reason | str | Motivo (`golpe`) |

## Rótulos (`labels/`)

### `transaction_labels`

| Coluna | Descrição |
| --- | --- |
| tx_id | Transação |
| category | Categoria interna: `p2p`, `comercio`, `conta_consumo`, `salario`, `fornecedor`, `repasse_familiar`, `entre_contas_proprias`, `compra_cripto`, `golpe`, `lavagem`, `saque_cripto` |
| is_fraud | Pix da vítima para a laranja (o golpe em si) |
| is_laundering | Repasse entre laranjas ou saque em cripto |
| scam_id | Golpe de origem (nulo para transações legítimas) |
| hop | Nível na cascata: 0 = vítima, 1 = primeira laranja repassando, e assim por diante |

### `account_labels`

| Coluna | Descrição |
| --- | --- |
| account_id | Conta |
| is_mule | É conta laranja |
| mule_kind | `nova` (aberta para o golpe) ou `alugada` (conta real emprestada) |
| ring_id | Quadrilha |
| role | `recebedora`, `intermediaria` ou `saque` |
| available_from | Quando a quadrilha passa a usar a conta |
| first_fraud_at | Primeira movimentação ilícita |
| burned_at | Quando a conta sai de circulação (bloqueio ou uso esgotado) |

### `scams` e `rings`

`scams` tem um registro por golpe: tipologia, vítima, recebedora, quadrilha, campanha de loja falsa, valor total, número de níveis da lavagem, se ocorreu depois do drift e se houve contestação. `rings` tem um registro por quadrilha: início, número de membros e de aparelhos.

## Sinais que o simulador planta de propósito

| Sinal | Onde aparece |
| --- | --- |
| Passagem rápida do dinheiro | Laranjas repassam em minutos (horas depois do drift) |
| Fazenda de celulares | Parte das laranjas da mesma quadrilha compartilha aparelhos (outras usam um aparelho próprio) |
| Troca de aparelho | Conta alugada ganha um aparelho novo quando é recrutada |
| Conta recém-aberta | Laranjas novas abrem conta de 1 a 20 dias antes do primeiro uso |
| Muitos pagadores novos | Loja falsa recebe de dezenas de vítimas em poucos dias |
| Saque em cripto | Último nível compra cripto em corretoras |
| Vítimas mais velhas | Golpe da falsa central mira clientes acima de 60 anos |

## Falsos positivos plantados de propósito

| Comportamento legítimo | Por que confunde |
| --- | --- |
| Repasse familiar | Recebe salário e repassa parte em minutos, como uma conta de passagem |
| Clientes novos | Abrem conta durante a janela, como as laranjas novas |
| Lojistas e MEI | Recebem de muitos pagadores diferentes, como a loja falsa |
| Aparelho da família | Um tablet ou celular antigo ligado às contas de 2 a 4 parentes, parecido com a fazenda de celulares |
| Compra legítima de cripto | As mesmas corretoras recebem dinheiro honesto |
| Contas alugadas | São pessoas reais com vida financeira normal antes e depois do recrutamento |
