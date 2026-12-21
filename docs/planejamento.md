# Sentinela — Planejamento técnico

Plataforma de detecção de contas laranja e rastreamento de fraudes no Pix

Versão de 21/12/2026. Fonte viva: o doc do projeto; esta cópia acompanha o repositório.

## Resumo executivo

O Sentinela é uma plataforma antifraude que detecta contas laranja na rede de transações Pix e segue o dinheiro de um golpe pelas contas por onde ele passou, para o banco bloquear e devolver o valor a tempo.

Ele junta quatro peças: um **score de risco em tempo real** para cada Pix recebido, uma **análise de grafo** que encontra contas laranja pelo comportamento da rede, um **rastreador em cascata** inspirado no MED 2.0 do Banco Central e um **painel do analista** em que a IA generativa escreve o relatório de cada caso.

O projeto usa apenas dados sintéticos gerados por um simulador próprio. Ele é feito para portfólio, mas segue a arquitetura, as métricas e as restrições de um sistema bancário real.

## Contexto e problema

Fraude é hoje um dos maiores custos operacionais dos bancos brasileiros, e o Pix virou o principal canal para escoar o dinheiro dos golpes.

- **Perdas totais:** segundo a Febraban, as perdas com golpes subiram de R$ 8,6 bilhões em 2023 para R$ 10,1 bilhões em 2024, alta de 17% ([TNH1/Folhapress](https://www.tnh1.com.br/noticia/nid/prejuizo-com-golpe-financeiro-subiu-a-mais-de-r-10-bi-ano-passado-diz-febraban/)).
- **Pix:** dados do Banco Central obtidos pelo Estadão apontam R$ 4,9 bilhões de prejuízo com fraudes no Pix em 2024, cerca de 70% acima de 2023. A taxa de recuperação de valores contestados em 2025 ficou perto de 9% ([Canaltech](https://canaltech.com.br/mercado/pix-mais-seguro-nova-regra-de-reembolso-vira-obrigatoria-em-fevereiro/)).

### Como o golpe escoa o dinheiro

O golpista convence a vítima a fazer um Pix (falsa central, falso parente, falsa venda). Em segundos, o valor é pulverizado em várias **contas laranja**: contas abertas com documentos roubados, compradas ou “alugadas” de terceiros. Quando a vítima contesta, o dinheiro já saiu da primeira conta, e o bloqueio não alcança nada.

### O que mudou com o MED 2.0

O Mecanismo Especial de Devolução (MED) 2.0 ficou obrigatório para todas as instituições do Pix em 2 de fevereiro de 2026 ([Agência Brasil](https://agenciabrasil.ebc.com.br/economia/noticia/2026-02/novas-regras-de-seguranca-do-pix-entram-em-vigor-veja-mudancas)). As mudanças que importam para este projeto:

- O rastreamento não para mais na primeira conta: segue o dinheiro pelas contas intermediárias, e o bloqueio pode acontecer em qualquer etapa da cadeia.
- A instituição de origem deve comunicar a recebedora em até 30 minutos.
- Valores suspeitos podem ficar sob bloqueio cautelar por até 11 dias durante a análise.
- A vítima pode pedir a devolução pelo próprio app, sem atendimento humano, o que aumenta o volume de casos a analisar.

**O problema que o Sentinela ataca:** cumprir o MED 2.0 exige que o banco saiba, em minutos, quais contas da cadeia são laranjas e onde o dinheiro está parado. Isso é um problema de dados em grafo e de decisão em tempo real, não de análise manual.

## Para que serve e como ajuda o banco

O Sentinela ajuda o banco a perder menos dinheiro com golpes, a cumprir os prazos do MED 2.0 e a gastar menos horas de analista por caso.

### Quem usa

| Usuário | O que precisa | O que o Sentinela entrega |
| --- | --- | --- |
| Analista de prevenção a fraudes | Decidir rápido se bloqueia uma conta ou transação | Fila de alertas priorizada, com explicação de cada score e o grafo da conta |
| Time de operações do MED | Responder a contestações dentro do prazo | Rastreamento automático da cadeia e lista de contas onde o dinheiro está parado |
| Gestor de fraude e risco | Saber quanto está perdendo e se o modelo funciona | Métricas de perda evitada, falsos positivos e tempo de resposta |
| Compliance e auditoria | Justificar cada bloqueio para o cliente e o regulador | Relatório do caso com os motivos da decisão e trilha de auditoria |

### Casos de uso

1. **Pix recebido suspeito:** um Pix entra numa conta do banco. Em menos de 100 ms o Sentinela calcula o risco da conta recebedora ser laranja. Se o risco for alto, o valor vai para bloqueio cautelar e abre um alerta.
2. **Contestação de golpe (MED):** uma vítima contesta um Pix. O Sentinela segue o dinheiro pelas transferências seguintes, mostra onde cada parte está e sugere quais contas bloquear.
3. **Varredura de contas laranja:** todo dia, uma análise do grafo completo encontra contas com comportamento de laranja antes de serem usadas num golpe grande.
4. **Investigação de quadrilha:** o analista abre um caso e vê a comunidade de contas ligadas a ele, com dispositivos e chaves Pix em comum.

### Valor para o banco

- **Menos perda direta:** cada conta laranja bloqueada a tempo devolve dinheiro à vítima e reduz o ressarcimento pago pelo banco.
- **Conformidade regulatória:** ajuda a cumprir o prazo de 30 minutos para comunicar a outra instituição e o rastreamento em cadeia.
- **Produtividade:** o relatório gerado pela IA reduz o tempo de análise de cada caso.
- **Menos atrito com bons clientes:** o modelo mede o custo de bloquear uma pessoa inocente, e não só de deixar passar uma fraude.
- **Reputação:** a instituição deixa de ser vista como “banco de laranja”.

## Escopo

O projeto é entregue em duas camadas: um MVP completo de ponta a ponta e uma versão avançada que adiciona tempo real e deep learning em grafos.

**MVP (o que tem que funcionar de ponta a ponta)**

- Simulador de transações Pix com clientes, contas, dispositivos e cinco tipologias de golpe.
- Pipeline de features (comportamentais e de grafo) em lote.
- Modelo de risco de conta laranja (LightGBM) com explicação SHAP.
- API de score em FastAPI.
- Rastreador em cascata a partir de um Pix contestado.
- Painel do analista com fila de alertas, grafo do caso e relatório gerado por LLM.
- Docker Compose para subir tudo com um comando, testes e CI.

**Versão avançada**

- Streaming das transações (Redpanda) e features em tempo real (Redis).
- Modelo de grafo (GraphSAGE) comparado com o LightGBM.
- Detecção de comunidades (quadrilhas) com Louvain.
- Monitoramento de drift e retreino com o feedback do analista.
- Deploy público com demo e dados sintéticos.

**Fora de escopo**

- Integração real com o SPI, o DICT ou o sistema do MED do Banco Central.
- Dados reais de clientes.
- Autenticação corporativa (SSO) e multi-instituição.
- Fraude de cartão de crédito.

## Arquitetura da solução

A arquitetura tem três frentes que se encontram no caso: o lote treina os modelos, o tempo real dá o score de cada Pix, e a contestação dispara o rastreamento do dinheiro.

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

Lote e modelos\
Tempo real\
Contestação (MED 2.0)\
Simulador de Pix · clientes, contas e golpes\
Fluxo de transações · Redpanda (streaming)\
Contestação MED · vítima pede a devolução\
Pipeline de features · Polars + DuckDB, Parquet\
API de score · FastAPI + Redis, p95 < 100 ms\
Rastreador em cascata · segue o dinheiro até 5 níveis\
Modelos de risco · LightGBM, GraphSAGE, MLflow\
Casos e alertas · PostgreSQL e auditoria\
Grafo de contas · Neo4j: caminhos e comunidades\
Retreino e monitoramento · drift e rótulos do analista\
Painel do analista · React: fila, grafo, decisão\
Relatório do caso · LLM com evidências checadas\
histórico · cada Pix · Pix contestado · treino · se risco alto · consulta caminhos · novo modelo · fila priorizada · contexto do caso

Um Pix suspeito vira alerta pela API de score; um Pix contestado vira caso pelo rastreador. Os dois chegam ao painel do analista, cuja decisão volta como rótulo para o retreino dos modelos.

## Stack tecnológica

A stack é Python no back-end e na ciência de dados, React no painel e componentes open source que rodam em Docker, todos comuns em times de fraude de bancos e fintechs.

| Camada | Tecnologia | Por que esta escolha |
| --- | --- | --- |
| Linguagem e ambiente | Python 3.12, uv, Ruff, mypy | Padrão de mercado em dados; uv deixa o ambiente reproduzível |
| Simulador de dados | Python + NumPy + Faker (pt\_BR) | Gera clientes, CPFs fictícios, chaves Pix e golpes com controle total |
| Processamento de dados | Polars + DuckDB, arquivos Parquet | Rápido em uma máquina só, sem precisar de cluster |
| Banco transacional | PostgreSQL | Guarda transações, alertas, casos e decisões do analista |
| Banco de grafo | Neo4j Community | Consultas de caminho do dinheiro (Cypher) e visualização de redes |
| Algoritmos de grafo | NetworkX, Neo4j GDS | PageRank, centralidade, comunidades (Louvain) |
| Modelo tabular | LightGBM | Melhor custo-benefício para dados tabulares desbalanceados |
| Modelo de grafo | PyTorch Geometric (GraphSAGE) | Aprende o padrão da vizinhança de cada conta |
| Explicabilidade | SHAP | Mostra por que cada conta recebeu aquele score |
| Experimentos e modelos | MLflow | Versiona experimentos, métricas e modelos promovidos |
| Monitoramento de modelo | Evidently | Drift de dados e de predição |
| API | FastAPI + Pydantic | Assíncrona, tipada, com documentação OpenAPI automática |
| Streaming (avançado) | Redpanda (compatível com Kafka) | Simula o fluxo contínuo de Pix sem a complexidade do Kafka |
| Features em tempo real | Redis | Contadores de janela (ex.: Pix recebidos na última hora) com baixa latência |
| IA generativa | API do Claude (Anthropic), saída estruturada em JSON | Escreve o relatório do caso a partir dos fatos do sistema |
| Painel | React + TypeScript (Vite), Cytoscape.js, TanStack Query | Interface profissional com grafo interativo |
| Observabilidade | Prometheus + Grafana | Latência, volume e taxa de alertas da API |
| Infra e CI | Docker Compose, GitHub Actions, pytest | Sobe tudo com um comando; testes a cada push |

## Dados: simulador sintético

Todo o projeto roda sobre um simulador próprio que gera uma população bancária fictícia e injeta golpes com rótulo conhecido. Isso resolve a falta de dados públicos de Pix e evita qualquer dado pessoal real.

### Entidades geradas

| Entidade | Atributos principais |
| --- | --- |
| Cliente | id, faixa etária, UF, renda estimada, tipo (PF, MEI, PJ), data de abertura da conta |
| Conta | id, banco (ISPB fictício), agência, idade da conta, saldo |
| Chave Pix | tipo (CPF, e-mail, celular, aleatória), data de cadastro |
| Dispositivo | id, sistema operacional, primeiro uso, contas vinculadas |
| Transação Pix | id (E2E), origem, destino, valor, data e hora, canal, dispositivo, descrição |
| Contestação MED | id, transação, data, motivo, resultado |

### Comportamento normal

- Salário no início do mês, contas fixas, Pix para amigos e família em horários típicos.
- Comércio (MEI e PJ) recebendo muitos Pix pequenos de pessoas diferentes, para não confundir lojista com laranja.
- Sazonalidade: fim de semana, datas comemorativas e Black Friday.

### Tipologias de golpe injetadas

| Tipologia | Como aparece nos dados |
| --- | --- |
| Falsa central / falso funcionário | Vítima idosa faz Pix alto e fora do padrão para conta nova, seguido de pulverização |
| Falso parente (WhatsApp) | Pix médio para conta sem histórico com a vítima, frequentemente à noite |
| Falsa venda / marketplace | Muitas vítimas pagando valores parecidos para a mesma conta em poucos dias |
| Conta laranja alugada | Conta antiga e pouco usada que de repente recebe e repassa valores altos em minutos |
| Rede de laranjas (pulverização) | Dinheiro passa por 2 a 5 níveis de contas em vários bancos e termina em saque ou cripto |

### Parâmetros e entrega

- Escala padrão: 50 mil clientes, 6 meses, cerca de 10 milhões de transações; fraude abaixo de 0,5% das transações, como na vida real.
- Tudo configurável por YAML e reproduzível por semente aleatória.
- Saída em Parquet, com o rótulo (golpe, tipologia, conta laranja) separado das features para evitar vazamento.
- **Mudança de padrão (drift):** a partir do mês 5, os golpistas mudam de tática, para testar o monitoramento.

## Modelagem

O alvo principal é a **conta**, não a transação: o modelo responde “qual a probabilidade desta conta ser laranja agora?”. Esse score é usado tanto na entrada de cada Pix quanto no rastreamento.

### Famílias de features

| Família | Exemplos |
| --- | --- |
| Perfil da conta | Idade da conta, tipo de cliente, renda declarada vs. volume movimentado |
| Velocidade | Pix recebidos na última 1 h / 24 h / 7 d, valor total, nº de pagadores distintos |
| Passagem (pass-through) | % do valor recebido que sai em até 10 min; saldo médio que fica na conta |
| Novidade | % de pagadores que nunca transacionaram com a conta; chave Pix recém-criada |
| Dispositivo | Contas por dispositivo, troca recente de dispositivo, dispositivo ligado a conta já marcada |
| Grafo | Grau de entrada e saída, PageRank, distância até uma conta laranja conhecida, tamanho da comunidade |
| Contestações | Nº de MED recebidos pela conta e pelos vizinhos |

Todas as features são calculadas **até o instante da decisão** (point-in-time), para que o modelo nunca veja o futuro.

### Modelos

1. **Baseline de regras:** regras simples como as de um banco pequeno (ex.: conta com menos de 30 dias que repassa mais de 80% em 10 min). Serve de régua.
2. **LightGBM (modelo principal):** dados tabulares desbalanceados, com peso de classe e calibração de probabilidade.
3. **GraphSAGE (avançado):** aprende com a vizinhança de cada conta; o embedding gerado também vira feature do LightGBM.
4. **Comunidades (Louvain):** agrupa contas que agem juntas, para investigação de quadrilhas.

### Validação

- Divisão **temporal** (treina nos meses 1–4, valida no 5, testa no 6), nunca aleatória.
- Métricas de modelo: PR-AUC, recall a uma taxa fixa de alertas e calibração.
- Escolha do limiar pelo **custo**: perda média de uma fraude que passa vs. custo de bloquear um cliente legítimo.

### Explicabilidade

Cada score sai com os 3 a 5 fatores que mais pesaram (SHAP), traduzidos para linguagem de negócio. Exemplo: “Repassou 94% do valor recebido em 4 minutos” ou “Dispositivo compartilhado com 6 outras contas”. Isso alimenta o painel e o relatório do caso.

## Rastreamento em cascata

Dado um Pix contestado, o rastreador segue o dinheiro pelas transferências seguintes e devolve uma lista priorizada de contas e valores a bloquear, como o MED 2.0 exige.

### Como funciona

1. **Entrada:** o id da transação contestada, o valor e o horário.
2. **Busca no grafo:** a partir da conta recebedora, percorre as transferências de saída feitas **depois** do Pix contestado, até 5 níveis e dentro de uma janela de tempo (ex.: 72 h).
3. **Alocação do valor:** em cada conta, reparte o valor rastreado entre as saídas pela regra **FIFO** (o primeiro dinheiro que entrou é o primeiro que sai). Assim, o dinheiro da vítima não é confundido com o saldo legítimo da conta.
4. **Corte:** para de seguir um caminho quando o valor rastreado fica abaixo de um mínimo (ex.: R$ 10) ou quando o dinheiro sai do sistema (saque, compra de cripto).
5. **Priorização:** ordena as contas por valor rastreado ainda em saldo × score de conta laranja.
6. **Saída:** a árvore do caminho do dinheiro, o valor bloqueável em cada conta e a sugestão de bloqueio cautelar.

### Por que é um diferencial

- Mostra entendimento do problema regulatório atual, não só de machine learning.
- A regra de alocação (FIFO vs. proporcional) é uma decisão de negócio que você pode discutir na entrevista.
- Pode ser medido: % do valor da vítima localizado e % ainda bloqueável em cada minuto depois do golpe.

**Implementação:** consulta Cypher de caminhos temporais no Neo4j para buscar as transferências, e o algoritmo de alocação em Python, com testes unitários para cada tipologia de pulverização.

## IA generativa: relatório do caso

O LLM não decide nada: ele escreve. A decisão vem do modelo e das regras; a IA generativa transforma os fatos do caso num relatório que o analista lê em 30 segundos.

**Entrada (montada pelo sistema, nunca texto livre do usuário):** score e fatores SHAP, árvore do rastreamento, histórico da conta, tipologia mais provável e contas da mesma comunidade.

**Saída (JSON validado com Pydantic):**

- Resumo do caso em 3 a 5 frases.
- Tipologia provável e o porquê.
- Evidências, cada uma ligada a um dado do sistema (id da transação ou da feature).
- Ação recomendada (bloquear, monitorar, liberar), sempre como sugestão.
- Rascunho do texto para a comunicação com a outra instituição no MED.

**Guard-rails**

- Toda afirmação precisa citar um id existente; o sistema checa e rejeita relatórios com evidência inventada.
- Dados pessoais são mascarados antes de ir para o LLM (CPF vira “\***.123.456-**”, nomes viram pseudônimos).
- Avaliação: um conjunto de 50 casos com relatório de referência, medindo fidelidade aos fatos e utilidade.

## Painel do analista

O painel é onde o banco vê valor: uma tela de trabalho para o analista decidir rápido e com segurança.

| Tela | O que mostra |
| --- | --- |
| Fila de alertas | Casos ordenados por risco × valor, com SLA (tempo restante para agir) |
| Detalhe do caso | Score, fatores explicados, relatório da IA e histórico da conta |
| Grafo do dinheiro | Árvore interativa do rastreamento: contas, valores, bancos e onde o dinheiro está parado |
| Rede da conta | Comunidade de contas ligadas por transações, dispositivos e chaves |
| Visão gerencial | Perda evitada, falsos positivos, tempo médio de resposta, drift do modelo |

Cada decisão do analista (“fraude confirmada”, “falso alarme”) vira rótulo novo para o retreino e fica registrada para auditoria.

## MLOps, qualidade, segurança e LGPD

A camada de engenharia é o que transforma um notebook num sistema que um banco colocaria em produção.

**MLOps**

- MLflow registra cada treino (dados, parâmetros, métricas) e só promove um modelo se ele bater o atual no conjunto de teste temporal.
- A API carrega o modelo pela versão promovida, sem redeploy.
- Evidently gera um relatório semanal de drift; drift acima do limite abre um alerta.
- Retreino usa os rótulos confirmados pelos analistas.

**Qualidade de software**

- Testes unitários (simulador, features, rastreador), testes de integração da API e testes de dados (schema e valores com Pandera).
- GitHub Actions roda lint, tipos e testes a cada push.
- Teste de carga com Locust para provar a latência p95 abaixo de 100 ms.

**Segurança e LGPD**

- Apenas dados sintéticos no repositório; nenhum CPF real.
- Mascaramento de dados pessoais nos logs e antes de chamar o LLM.
- Chaves de API em variáveis de ambiente, nunca no código.
- Trilha de auditoria: quem decidiu o quê, quando e com base em qual versão do modelo.
- Checagem de viés: taxa de alertas por faixa etária e UF, para o modelo não penalizar um grupo injustamente.

## Métricas de sucesso

O projeto é julgado por metas de negócio e de engenharia, não só pela acurácia do modelo. As metas abaixo são alvos iniciais para os dados sintéticos e serão ajustadas depois do primeiro baseline.

| Métrica | Tipo | Meta inicial |
| --- | --- | --- |
| Valor de fraude localizado pelo rastreador | Negócio | ≥ 80% do valor contestado |
| Valor ainda bloqueável no momento do alerta | Negócio | ≥ 50% do valor contestado |
| Contas laranja detectadas antes do primeiro golpe | Negócio | ≥ 40% |
| Recall de contas laranja com 1% de contas alertadas | Modelo | Superar o baseline de regras em pelo menos 30% |
| PR-AUC | Modelo | Superar o baseline de regras |
| Falsos positivos por alerta confirmado | Negócio | ≤ 5 |
| Latência do score (p95) | Engenharia | < 100 ms |
| Tempo do rastreamento de um caso | Engenharia | < 5 s |
| Relatórios da IA com evidência válida | IA generativa | 100% (os inválidos são rejeitados) |

## Roadmap por fases

O MVP fica pronto em cerca de 11 semanas e a versão de portfólio completa em 14, considerando de 10 a 12 horas de dedicação por semana.

| Fase | Semanas | Entregas |
| --- | --- | --- |
| 0. Fundação | 1 | Repositório, Docker Compose, CI no GitHub Actions; padrões de código, ADR inicial e este planejamento em docs/ |
| 1. Simulador de dados | 2 e 3 | População, Pix normais e as 5 tipologias de golpe, com drift; dataset em Parquet e notebook de análise exploratória |
| 2. Features e modelo | 4 a 6 | Features point-in-time, baseline de regras e LightGBM; SHAP, MLflow e avaliação com divisão temporal |
| **Gate** | | LightGBM supera o baseline de regras no teste temporal |
| 3. Grafo e rastreador | 7 e 8 | Neo4j, features de grafo e comunidades com Louvain; rastreador em cascata com alocação FIFO e testes por tipologia |
| 4. API, IA e painel | 9 a 11 | API de score e de rastreamento, relatório do caso com LLM; painel do analista em React com fila, grafo e feedback |
| **Gate** | | MVP pronto, sobe inteiro com um único comando |
| 5. Avançado e portfólio | 12 a 14 | Streaming, GraphSAGE, monitoramento de drift e deploy da demo; README, vídeo de 2 minutos e artigo técnico |

Estimativa com cerca de 10 a 12 horas de dedicação por semana\
0\. Fundação · Semana 1 · Repositório, Docker Compose, CI no GitHub Actions · Padrões de código, ADR inicial e este planejamento em docs/\
1\. Simulador de dados · Semanas 2 e 3 · População, Pix normais e as 5 tipologias de golpe, com drift · Dataset em Parquet e notebook de análise exploratória\
2\. Features e modelo · Semanas 4 a 6 · Features point-in-time, baseline de regras e LightGBM · SHAP, MLflow e avaliação com divisão temporal\
Gate: LightGBM supera o baseline de regras no teste temporal\
3\. Grafo e rastreador · Semanas 7 e 8 · Neo4j, features de grafo e comunidades com Louvain · Rastreador em cascata com alocação FIFO e testes por tipologia\
4\. API, IA e painel · Semanas 9 a 11 · API de score e de rastreamento, relatório do caso com LLM · Painel do analista em React com fila, grafo e feedback\
Gate: MVP pronto, sobe inteiro com um único comando\
5\. Avançado e portfólio · Semanas 12 a 14 · Streaming, GraphSAGE, monitoramento de drift e deploy da demo · README, vídeo de 2 minutos e artigo técnico

Cada fase termina com algo que funciona e pode ir para o GitHub. Os dois gates impedem avançar com um modelo pior que regras simples ou com um MVP quebrado.

## Estrutura do repositório

Um monorrepo, com cada módulo testável separadamente.

```text
sentinela/
├── simulator/        # gerador de população, transações e golpes (config YAML)
├── features/         # features comportamentais e de grafo, point-in-time
├── models/           # baseline de regras, LightGBM, GraphSAGE, treino e avaliação
├── tracer/           # rastreamento em cascata (Cypher + alocação FIFO)
├── api/              # FastAPI: /score, /trace, /cases, /feedback
├── reports/          # relatório do caso com LLM, prompts, validação e avaliação
├── streaming/        # produtor e consumidor Redpanda (avançado)
├── dashboard/        # React + TypeScript
├── monitoring/       # Evidently, Prometheus, Grafana
├── tests/
├── docs/             # arquitetura, ADRs, model card, este planejamento
├── docker-compose.yml
└── README.md
```

## Riscos e decisões em aberto

| Risco | Impacto | Como mitigar |
| --- | --- | --- |
| Dados sintéticos fáceis demais (o modelo acerta tudo) | O resultado não convence | Ruído, lojistas parecidos com laranjas, golpes que mudam de tática e laranjas “discretas” |
| Escopo grande demais | Projeto fica pela metade | Entregar o MVP de ponta a ponta antes de qualquer item avançado |
| Neo4j e streaming pesam no deploy | Demo cara ou lenta | Demo pública com volume reduzido; streaming só no ambiente local |
| LLM inventa evidência | Relatório não confiável | Saída estruturada + checagem de ids + conjunto de avaliação |
| Custo da API do LLM | Gasto sem controle | Cache de relatórios e geração só quando o analista abre o caso |

**Decisões em aberto**

- Painel em React desde o início ou um protótipo rápido em Streamlit primeiro?
- Alocação do rastreamento: FIFO ou proporcional ao saldo?
- Onde hospedar a demo pública (VM própria, Render, Fly.io)?
- Ritmo de dedicação por semana, que define o prazo real de cada fase.

## Como apresentar no portfólio

O recrutador precisa entender o valor em 30 segundos e conseguir aprofundar se quiser.

- **README com história:** o problema (perdas com golpes e MED 2.0), a solução, o diagrama de arquitetura, um GIF do painel e os resultados contra o baseline.
- **Demo online** com dados sintéticos e um caso de golpe pronto para explorar.
- **Vídeo de 2 minutos** mostrando um golpe acontecendo e o Sentinela seguindo o dinheiro.
- **Model card** e **ADRs** (registros de decisões de arquitetura) na pasta docs.
- **Artigo no LinkedIn ou Medium:** “Como construí um rastreador de contas laranja inspirado no MED 2.0”.
- **Roteiro de entrevista:** saiba explicar por que o alvo é a conta, a divisão temporal, o limiar por custo e a regra FIFO.

## Fontes

- [Novas regras de segurança do Pix entram em vigor — Agência Brasil](https://agenciabrasil.ebc.com.br/economia/noticia/2026-02/novas-regras-de-seguranca-do-pix-entram-em-vigor-veja-mudancas)
- [Pix mais seguro: nova regra de reembolso vira obrigatória em fevereiro — Canaltech](https://canaltech.com.br/mercado/pix-mais-seguro-nova-regra-de-reembolso-vira-obrigatoria-em-fevereiro/)
- [Prejuízo com golpe financeiro subiu a mais de R$ 10 bi, diz Febraban — TNH1/Folhapress](https://www.tnh1.com.br/noticia/nid/prejuizo-com-golpe-financeiro-subiu-a-mais-de-r-10-bi-ano-passado-diz-febraban/)
