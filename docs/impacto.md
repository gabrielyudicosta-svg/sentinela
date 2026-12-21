# Impacto: quanto dinheiro o banco recupera

A pergunta que um diretor de banco faria: **se eu usar o Sentinela, quanto do dinheiro dos golpes eu deixo de perder?**

Código: [`src/sentinela/impact/replay.py`](../src/sentinela/impact/replay.py). Análise: [`notebooks/04_impacto.ipynb`](../notebooks/04_impacto.ipynb).

## Método

Para cada golpe do período de teste:

1. O rastreador segue o caminho completo do dinheiro, como aconteceu sem nenhum bloqueio (até 5 níveis, até 7 dias depois do início do golpe).
2. Esse caminho é **reencenado em ordem de tempo**, com um instante de bloqueio para cada conta. Uma conta bloqueada não envia mais nada: o que está nela, ou o que chega depois, fica retido. Se uma conta do meio é bloqueada, as seguintes recebem menos.
3. **Recuperado** = dinheiro que termina parado em contas bloqueadas. O que chega à corretora de cripto está perdido.

| Cenário | Quando cada conta é bloqueada |
| --- | --- |
| Só MED | No instante da contestação da vítima. Golpe não contestado: nenhum bloqueio. |
| MED + Sentinela | O que vier primeiro: a contestação ou 24h depois do primeiro alerta do modelo (tempo de revisão do analista). |

Os alertas seguem a mesma fila da Fase 2: em cada data de corte semanal, as 0,5% contas de maior nota.

### Otimista x pessimista

O simulador não faz a quadrilha reagir aos bloqueios. Por isso medimos dois limites:

- **Otimista** (`credit_prevention=True`): uma laranja bloqueada antes do golpe recebe o Pix da vítima e o dinheiro fica retido. Equivale a dizer que a quadrilha não consegue repor a laranja a tempo.
- **Pessimista** (`credit_prevention=False`): bloqueios feitos antes do golpe começar são ignorados, como se a quadrilha trocasse na hora a laranja bloqueada por outra que o modelo ainda não conhece. Só conta o dinheiro pego em trânsito.

A realidade fica entre os dois e depende de quão rápido a quadrilha consegue outra conta.

### Tempo real

Com `realtime_score`, o replay imita a API: cada vez que o dinheiro do golpe **chega** a uma conta, ela recebe a nota daquele instante, calculada só com o que tinha acontecido antes. Se a nota passa do limite de alerta, o Pix fica segurado ali e a conta entra em revisão. O bloqueio nasce do próprio golpe, então este cenário não depende de a quadrilha repor laranjas.

O custo é medido por `honest_hold_rate`: sorteamos Pix do período de teste destinados a contas honestas e contamos quantos o mesmo limite seguraria.

## Resultados

Base pequena (`sim_small`), 3 semanas de teste, todas depois da mudança de tática dos golpistas:

| Cenário | Recuperado |
| --- | --- |
| Só MED | 19% (R$ 7,4 mil de R$ 38,1 mil) |
| Sentinela semanal, pessimista | 20% |
| Sentinela semanal, otimista | 97% |
| **Sentinela em tempo real** | **84%** |

Custo do tempo real: 0 de 1.000 Pix para contas honestas segurados por engano.

Numa base intermediária (20 mil clientes, 76 golpes no teste), com um modelo mais fraco (precisão de 45% na fila semanal), o padrão se repete: 27% só com MED, 31% semanal pessimista, 87% semanal otimista e **87% em tempo real**, com 2 de 1.000 Pix honestos segurados (0,2%).

## O que isso significa

1. **O modelo semanal não protege o dinheiro em trânsito.** A lavagem leva minutos; uma nota por semana mais 24h de revisão chega depois (19% → 20% no cenário pessimista).
2. **O tempo real protege.** Dando a nota no instante em que o Pix chega, o mesmo modelo segura o dinheiro antes de ele seguir para a próxima conta: 84%, sem depender de a quadrilha não repor laranjas.
3. **O custo é baixo.** O limite de alerta, calibrado para a fila de 0,5% das contas, quase não segura Pix de pessoas honestas.

Essa medição foi o que definiu a Fase 4: a API em tempo real ([`src/sentinela/api/`](../src/sentinela/api/)).

## Limites

- Amostra pequena: 12 golpes na base pequena.
- O tempo real usa o histórico da conta: uma laranja totalmente nova, no primeiro uso, só é pega pelos sinais de aparelho e cadastro ou numa conta seguinte do caminho.
- Segurar um Pix por suspeita depende das regras do arranjo Pix e da política do banco; aqui a decisão é só simulada.
- Dados sintéticos; a quadrilha simulada não se adapta aos bloqueios.
- O custo dos bloqueios indevidos não entra na conta. Na base pequena, 4 das 40 contas alertadas no teste eram honestas; por isso o alerta passa por um analista antes do bloqueio.
- O cenário MED usa o mesmo rastreador do Sentinela, então mede o MED 2.0 bem implementado, não o MED real de hoje.
