# Dossiê do caso com IA (e conferência)

Quando o Sentinela alerta uma conta, o analista precisa de um documento que explique o caso e sirva de base para segurar valores ou encerrar a conta. As novas regras da Febraban e do Banco Central exigem critérios próprios documentados e comunicação formal ao cliente antes do encerramento. O dossiê automatiza o rascunho disso.

Código: [`src/sentinela/case/`](../src/sentinela/case/). Endereço da API: `GET /accounts/{account_id}/case?at=...`.

## Como funciona

1. **Evidências** (`CaseBuilder`): o Sentinela calcula fatos curtos e verificáveis, cada um com um código (E1, E2...), usando só dados anteriores ao instante do caso:
   - a nota de risco e os principais sinais do modelo;
   - Pix recebidos e enviados nos últimos 30 dias;
   - contestações no MED contra a conta;
   - o rastro do dinheiro contestado (quanto a conta repassou, quanto virou cripto, quanto ainda estava parado);
   - aparelhos compartilhados com outras contas.
2. **Redação pela IA** (`write_report`): o Gemini recebe só as evidências e instruções de tom (profissional, sem acusar o cliente, sem revelar critérios internos na comunicação) e escreve o dossiê citando os códigos.
3. **Conferência** (`check_report`): antes de aceitar o texto, o Sentinela verifica que:
   - todo código citado existe;
   - todo número do texto (valores, percentuais, datas, contas) aparece nas evidências.

   Se algo falhar, ou se a IA estiver fora do ar, o dossiê sai pelo **modelo pronto**, com o mesmo conteúdo e redação fixa, e o motivo fica em `report_problems`.

A IA melhora a redação; os fatos vêm sempre do Sentinela. Assim, um texto com número inventado nunca chega ao analista.

## Configuração

Coloque a chave do Google AI Studio no arquivo `.env` da raiz (ele nunca vai para o git):

```
GEMINI_API_KEY=...
```

Sem chave, tudo funciona com o modelo pronto. O modelo do Gemini é escolhido sozinho (o Flash estável mais recente disponível para a chave) ou fixado com `GEMINI_MODEL`.

## Exemplo

Para a conta 3139 em 19/03/2026 (uma laranja "alugada", fora do período de treino), o Gemini escreveu um resumo que cita cada fato, por exemplo: *"Nos últimos 30 dias, foram recebidos 38 Pix no montante total de R$ 10.222,64, provenientes de 14 pagadores distintos [E5]"*. O texto passou na conferência (`report_source: "ia"`, `report_problems: []`).

## Limites

- A conferência pega números e citações inventados, mas não garante que a IA interpretou bem cada fato; o analista continua responsável pela decisão.
- A comunicação ao cliente é um rascunho: o texto final deve seguir o jurídico e as normas da instituição.
- Os testes usam IAs simuladas (uma fiel e uma que inventa números); a chamada real ao Gemini não roda nos testes automáticos.
