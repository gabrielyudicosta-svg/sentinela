"""Escreve o dossiê do caso: pela IA (Gemini), com conferência, ou pelo modelo pronto.

**Por que conferir a IA.** O dossiê pode levar ao encerramento de uma conta, então não
pode conter nada inventado. A IA recebe só as evidências (E1, E2...) e precisa citá-las.
Depois, `check_report` confere duas coisas:

1. todo código citado (ex.: [E3]) existe;
2. todo número do texto (valores, percentuais, datas, contas) aparece nas evidências.

Se algo falhar, o texto da IA é descartado e o dossiê sai pelo modelo pronto, com os
problemas registrados. A IA melhora a redação; os fatos vêm sempre do Sentinela.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable
from dataclasses import dataclass, field

from sentinela.case.evidence import RISK_LABEL, CaseFile

Complete = Callable[[str, str], str]
"""Uma função que recebe (instruções, pedido) e devolve o texto da IA."""

DECISION_TEXT = {
    "alto": "Recomenda-se segurar os valores recebidos e encaminhar a conta para análise de "
    "encerramento, conforme a política da instituição.",
    "medio": "Recomenda-se monitorar a conta e revisar as próximas movimentações.",
    "baixo": "Não há indício suficiente para medida restritiva; manter o acompanhamento normal.",
}

SYSTEM_PROMPT = """Você é analista de prevenção a fraudes de um banco brasileiro.
Escreva um dossiê em português, em Markdown, com estas seções:
## Resumo
## Evidências
## Recomendação
## Rascunho de comunicação ao cliente

Regras obrigatórias:
- Use SOMENTE as evidências fornecidas. Não invente fatos, valores, datas ou contas.
- Cite o código da evidência entre colchetes em cada afirmação, por exemplo [E2].
- Copie os números exatamente como aparecem nas evidências.
- Tom profissional e neutro. Não acuse o cliente de crime.
- A comunicação ao cliente não deve revelar os critérios internos de detecção; deve
  informar a medida, orientar o cliente a procurar a central de atendimento e explicar
  que ele pode apresentar esclarecimentos.
"""


CUSTOMER_LETTER = [
    "Prezado(a) cliente,",
    "",
    "Identificamos movimentações em sua conta que exigem uma verificação adicional. Por "
    "isso, alguns valores podem ficar temporariamente indisponíveis enquanto concluímos "
    "a análise, conforme as normas aplicáveis e as condições do seu contrato.",
    "",
    "Se desejar apresentar esclarecimentos ou documentos, procure nossa central de "
    "atendimento pelos canais oficiais do banco.",
    "",
    "Atenciosamente,",
    "Equipe de Prevenção a Fraudes",
]


@dataclass
class Report:
    text: str
    source: str
    """'ia' quando o texto da IA passou na conferência; 'modelo_pronto' caso contrário."""
    problems: list[str] = field(default_factory=list)


def build_prompt(case: CaseFile) -> str:
    lines = [f"Conta: {case.account_id}", f"Risco: {RISK_LABEL[case.risk]}", "", "Evidências:"]
    lines += [f"[{e.id}] {e.text}" for e in case.evidence]
    lines += ["", f"Recomendação sugerida pelo sistema: {DECISION_TEXT[case.risk]}"]
    if case.risk != "alto":
        lines += ["", "Sem medida restritiva: na última seção, escreva apenas 'Não se aplica.'"]
    return "\n".join(lines)


def template_report(case: CaseFile) -> str:
    """O dossiê sem IA: mesmo conteúdo, redação fixa."""
    signals = [e for e in case.evidence if e.topic == "motivo"]
    parts = [
        f"# Dossiê da conta {case.account_id}",
        "",
        "## Resumo",
        "",
        f"A conta {case.account_id} recebeu risco **{RISK_LABEL[case.risk]}** [E1]"
        + (
            f", com {len(signals)} sinais principais apontados pelo modelo "
            f"({', '.join(f'[{e.id}]' for e in signals)})."
            if signals
            else "."
        ),
        "",
        "## Evidências",
        "",
        *[f"- **[{e.id}]** {e.text}" for e in case.evidence],
        "",
        "## Recomendação",
        "",
        DECISION_TEXT[case.risk],
        "",
        "## Rascunho de comunicação ao cliente",
        "",
        *(
            CUSTOMER_LETTER
            if case.risk == "alto"
            else ["Não se aplica: nenhuma medida restritiva."]
        ),
    ]
    return "\n".join(parts)


_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_CITATION = re.compile(r"\[(E\d+)\]")


def _numbers(text: str) -> set[str]:
    """Números do texto, sem citações [E3] e normalizados (1.234,56 -> 1234,56)."""
    clean = _CITATION.sub(" ", text)
    found = set()
    for token in _NUMBER.findall(clean):
        if re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?", token):
            token = token.replace(".", "")
        found.add(token)
        found.update(re.split(r"[.,]", token))  # partes de datas e horas: 19/03, 14:30
    return found


def check_report(text: str, case: CaseFile) -> list[str]:
    """Lista os problemas do texto da IA (vazia = aprovado)."""
    problems = []
    valid_ids = {e.id for e in case.evidence}
    cited = set(_CITATION.findall(text))
    for bad in sorted(cited - valid_ids):
        problems.append(f"cita uma evidência que não existe: [{bad}]")
    if not cited:
        problems.append("não cita nenhuma evidência")

    allowed = set().union(*(_numbers(e.text) for e in case.evidence))
    allowed |= _numbers(f"{case.account_id} {DECISION_TEXT[case.risk]}")
    allowed |= {str(i) for i in range(11)}  # listas numeradas e títulos
    for number in sorted(_numbers(text) - allowed):
        problems.append(f"número que não está nas evidências: {number}")
    return problems


def write_report(case: CaseFile, complete: Complete | None = None) -> Report:
    """Dossiê pela IA quando há `complete` e o texto passa na conferência; senão, pronto."""
    if complete is None:
        return Report(template_report(case), "modelo_pronto")
    try:
        text = complete(SYSTEM_PROMPT, build_prompt(case))
    except Exception as err:  # falha de rede, cota, chave inválida...
        return Report(template_report(case), "modelo_pronto", [f"a IA falhou: {err}"])
    problems = check_report(text, case)
    if problems:
        return Report(template_report(case), "modelo_pronto", problems)
    return Report(text, "ia")


_SKIP_MODELS = ("lite", "preview", "exp", "image", "tts", "live", "audio", "embedding", "thinking")


def pick_flash_model(names: list[str]) -> str | None:
    """Escolhe o Gemini Flash estável mais recente numa lista de nomes de modelos.

    Ex.: ["models/gemini-2.5-flash", "models/gemini-3.5-flash", "models/gemini-3.5-flash-lite"]
    -> "gemini-3.5-flash".
    """
    candidates = []
    for full in names:
        name = full.removeprefix("models/")
        if "flash" not in name or any(word in name for word in _SKIP_MODELS):
            continue
        version = tuple(int(n) for n in re.findall(r"\d+", name.split("flash")[0]))
        candidates.append((version, name))
    return max(candidates)[1] if candidates else None


def gemini_complete(model: str | None = None, api_key: str | None = None) -> Complete | None:
    """Função que chama o Gemini, ou None se não houver chave (aí o dossiê sai pronto).

    A chave vem de `GEMINI_API_KEY`. O modelo vem de `GEMINI_MODEL`; se não estiver
    definido, usamos o Gemini Flash estável mais recente disponível para a sua chave.
    Requer o pacote `google-genai`.
    """
    key = api_key or os.environ.get("GEMINI_API_KEY")
    if not key:
        return None
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=key)
    chosen: dict[str, str] = {}

    def model_name() -> str:
        if "name" not in chosen:
            name = model or os.environ.get("GEMINI_MODEL")
            if not name:
                available = [
                    m.name
                    for m in client.models.list()
                    if m.name and "generateContent" in (m.supported_actions or [])
                ]
                name = pick_flash_model(available) or "gemini-2.5-flash"
            chosen["name"] = name
        return chosen["name"]

    def complete(system: str, prompt: str) -> str:
        response = client.models.generate_content(
            model=model_name(),
            contents=prompt,
            config=types.GenerateContentConfig(system_instruction=system, temperature=0.2),
        )
        return response.text or ""

    return complete
