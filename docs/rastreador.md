# Rastreador em cascata (Fase 3)

O módulo `sentinela.tracer` segue o dinheiro de um Pix contestado pelas transferências seguintes, como o MED 2.0 exige dos bancos desde fevereiro de 2026.

```python
from sentinela.tracer import Tracer
from sentinela.tracer.plot import plot_trace

tracer = Tracer.from_tables(transacoes, contas, clientes)
resultado = tracer.trace([tx_id_contestado], as_of=momento_da_contestacao)
resultado.stats      # roubado, ainda bloqueável, já sacado em cripto
resultado.accounts   # quanto ainda está parado em cada conta
plot_trace(resultado)
```

## Como funciona

1. **Ponto de partida:** os Pix contestados de um golpe.
2. **Só o que o banco sabia:** transferências posteriores a `as_of` (a hora da contestação) não existem para o rastreador.
3. **Nível por nível:** a partir da conta que recebeu, as saídas seguintes levam o dinheiro adiante, até 5 níveis e até 72 horas depois de cada entrada.
4. **Parada:** o rastro termina quando o dinheiro chega a uma corretora de cripto (saiu do sistema) ou fica abaixo de R$ 10.

## Regra de alocação: o dinheiro do golpe sai primeiro

Quando uma conta recebe dinheiro do golpe, as saídas seguintes dela são atribuídas a esse dinheiro, em ordem de tempo, até esgotar o valor rastreado. Cada saída só pode ser atribuída uma vez.

Por que não FIFO (o dinheiro mais antigo sai primeiro)? FIFO exige saber o saldo da conta antes do golpe, e o simulador não guarda saldos. A regra adotada é a mais protetiva para a vítima e combina com o comportamento de uma conta laranja, que repassa o que recebe em minutos. Um banco com acesso aos saldos poderia trocar a regra sem mudar o resto do rastreador.

## Resultados na base pequena

Rastreando cada golpe contestado no momento da contestação (mediana: cerca de 5 horas depois do golpe):

| Métrica | Valor |
| --- | --- |
| Transferências da lavagem encontradas (cobertura) | cerca de 94% |
| Transferências apontadas que eram mesmo do golpe (precisão) | cerca de 90% |
| Valor ainda bloqueável na hora da contestação | cerca de 13% |

**Quanto ainda dá para bloquear, conforme o tempo passa desde o Pix contestado** (cada contestação rastreada separadamente):

| Tempo desde o golpe | Valor ainda parado em contas da cadeia |
| --- | --- |
| 5 minutos | 88% |
| 15 minutos | 57% |
| 30 minutos | 45% |
| 1 hora | 41% |
| 3 horas | 24% |
| 6 horas | 13% |

Esta é a principal conclusão do projeto até aqui: **o rastreamento depois da contestação recupera pouco**, porque a vítima demora horas para perceber o golpe. O valor está em agir **antes**, com o modelo da Fase 2 alertando a conta laranja no momento em que ela recebe o dinheiro.

## Grupos de contas: famílias e quadrilhas

O módulo `sentinela.graph` procura grupos de contas que agem juntas, a partir de uma foto semanal:

1. **Contas de interesse:** repassam dinheiro rápido com frequência, dividem aparelho com 3 ou mais contas, ou receberam contestação no MED.
2. **Rede:** liga as contas de interesse que dividem um aparelho ou trocaram Pix nos últimos 30 dias, sempre com dados anteriores à data da foto.
3. **Grupos:** o algoritmo de Louvain separa a rede em comunidades.
4. **Ranking:** pela velocidade média de repasse dos membros.

O ranking separa dois tipos de grupo que, olhando só os aparelhos, pareceriam iguais. **Famílias** dividem um tablet ou celular antigo, mas quase não repassam dinheiro na hora. **Quadrilhas** dividem aparelhos e fazem o dinheiro circular rápido entre os membros. Na última foto da base pequena, os 3 grupos mais suspeitos são exatamente as 3 quadrilhas do simulador (100%, 75% e 100% de laranjas); os 9 seguintes são famílias, sem nenhuma laranja.

```python
from sentinela.graph import find_groups, plot_group

ultima = fotos.filter(pl.col("snapshot_at") == fotos["snapshot_at"].max())
grupos = find_groups(ultima, account_devices, transacoes)
grupos.groups        # um grupo por linha, do mais suspeito para o menos
plot_group(grupos, 1)
```

## Decisões em aberto

- **Neo4j:** o planejamento previa um banco de grafos. Nesta etapa o rastreamento e os grupos rodam em memória (polars e networkx), porque a rede de contas de interesse tem poucas centenas de nós e o computador de desenvolvimento não tem Docker. O Neo4j volta a fazer sentido com a base completa e com a API da Fase 4.
- **Modelo de grafo (GraphSAGE):** previsto para a Fase 5.
