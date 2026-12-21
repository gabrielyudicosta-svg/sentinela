"""Os endereços da API (rode com `uv run uvicorn sentinela.api.main:app --reload`).

- `GET /health`: a API está de pé? Qual modelo está carregado?
- `GET /accounts/{account_id}/risk`: nota de risco de uma conta, agora ou num instante.
- `GET /alerts`: a fila do analista num instante.
- `GET /accounts/{account_id}/network`: a rede da conta (quem pagou, quem recebeu, celulares).
- `GET /painel`: o painel do analista no navegador.
- `GET /accounts/{account_id}/case`: dossiê do caso, com evidências e relatório.
- `POST /pix`: um Pix chegando. Responde se o banco deve liberar ou segurar para revisão.

A documentação interativa fica em `/docs`.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from sentinela.api.scorer import AccountNotFoundError, Scorer
from sentinela.case import CaseBuilder, write_report
from sentinela.case.network import account_network
from sentinela.case.writer import Complete

PANEL = Path(__file__).parent / "static" / "painel.html"


class Reason(BaseModel):
    feature: str
    value: float
    contribution: float = Field(description="quanto essa pista empurrou a nota para cima")
    text: str


class RiskResponse(BaseModel):
    account_id: int
    at: datetime
    score: float = Field(description="nota de risco de 0 a 1: quanto maior, mais suspeita")
    risk: Literal["baixo", "medio", "alto"]
    alert: bool
    reasons: list[Reason]
    latency_ms: float


class PixRequest(BaseModel):
    payer_account_id: int
    payee_account_id: int
    amount_brl: float = Field(gt=0)
    ts: datetime | None = Field(default=None, description="instante do Pix; vazio = agora")


class EvidenceItem(BaseModel):
    id: str
    topic: str
    text: str


class CaseResponse(BaseModel):
    account_id: int
    at: datetime
    risk: Literal["baixo", "medio", "alto"]
    evidence: list[EvidenceItem]
    linked_accounts: list[int]
    report: str = Field(description="o dossiê em Markdown")
    report_source: Literal["ia", "modelo_pronto"]
    report_problems: list[str] = Field(
        description="por que o texto da IA foi recusado, se foi (vazio = sem problemas)"
    )


class AlertItem(BaseModel):
    account_id: int
    score: float
    risk: Literal["baixo", "medio", "alto"]
    top_reason: str | None
    med_claims_30d: int


class AlertsResponse(BaseModel):
    at: datetime
    alerts: list[AlertItem]


class NetworkNode(BaseModel):
    id: int
    role: Literal["centro", "pagador", "recebedor", "aparelho"]
    is_exchange: bool
    score: float
    risk: Literal["baixo", "medio", "alto"]


class NetworkEdge(BaseModel):
    source: int
    target: int
    kind: Literal["pix", "aparelho"]
    amount: float
    count: int


class NetworkResponse(BaseModel):
    account_id: int
    at: datetime
    nodes: list[NetworkNode]
    edges: list[NetworkEdge]


class PixResponse(BaseModel):
    decision: Literal["liberar", "liberar_e_monitorar", "segurar_para_revisao"]
    message: str
    payee: RiskResponse


DECISIONS: dict[str, tuple[str, str]] = {
    "baixo": ("liberar", "Conta recebedora sem sinais relevantes."),
    "medio": (
        "liberar_e_monitorar",
        "Conta recebedora com alguns sinais; acompanhar as próximas saídas.",
    ),
    "alto": (
        "segurar_para_revisao",
        "Conta recebedora parece laranja: segurar o valor até um analista revisar.",
    ),
}


def create_app(
    get_scorer: Callable[[], Scorer],
    warm_up: bool = False,
    get_complete: Callable[[], Complete | None] = lambda: None,
) -> FastAPI:
    """Monta a API. Com `warm_up`, dados e modelo carregam ao ligar, não no primeiro pedido.

    `get_complete` devolve a função que chama a IA (ou None para o dossiê pronto).
    """
    builders: dict[int, CaseBuilder] = {}

    def case_builder() -> CaseBuilder:
        scorer = get_scorer()
        if id(scorer) not in builders:
            builders[id(scorer)] = CaseBuilder(scorer)
        return builders[id(scorer)]

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        if warm_up:
            get_scorer()
        yield

    app = FastAPI(
        lifespan=lifespan,
        title="Sentinela",
        description="Nota de risco de conta laranja em tempo real, com os motivos.",
        version="0.1.0",
    )

    def _score(account_id: int, at: datetime | None) -> RiskResponse:
        try:
            return RiskResponse.model_validate(get_scorer().score(account_id, at))
        except AccountNotFoundError as err:
            raise HTTPException(404, f"Conta {account_id} não encontrada nessa data.") from err

    @app.get("/health")
    def health() -> dict[str, object]:
        scorer = get_scorer()
        tables = scorer.live.tables
        return {
            "status": "ok",
            "trained_until": scorer.model.meta.get("trained_until"),
            "test_from": scorer.model.meta.get("test_from"),
            "data_start": tables.start,
            "data_end": tables.end,
            "alert_threshold": scorer.model.alert_threshold,
        }

    @app.get("/painel", response_class=HTMLResponse, include_in_schema=False)
    def panel() -> str:
        return PANEL.read_text(encoding="utf-8")

    @app.get("/alerts", response_model=AlertsResponse)
    def alerts(at: datetime | None = None, limit: int = 30) -> AlertsResponse:
        """A fila do analista: contas de risco médio ou alto, da mais suspeita para a menos."""
        scorer = get_scorer()
        when = scorer.now if at is None else at
        return AlertsResponse.model_validate(
            {"at": when, "alerts": scorer.alerts(when, limit=min(limit, 200))}
        )

    @app.get("/accounts/{account_id}/network", response_model=NetworkResponse)
    def network(account_id: int, at: datetime | None = None) -> NetworkResponse:
        """Vizinhança da conta nos últimos 30 dias, com a nota de cada vizinho."""
        scorer = get_scorer()
        when = scorer.now if at is None else at
        try:
            return NetworkResponse.model_validate(account_network(scorer, account_id, when))
        except AccountNotFoundError as err:
            raise HTTPException(404, f"Conta {account_id} não encontrada nessa data.") from err

    @app.get("/accounts/{account_id}/risk", response_model=RiskResponse)
    def account_risk(account_id: int, at: datetime | None = None) -> RiskResponse:
        return _score(account_id, at)

    @app.get("/accounts/{account_id}/case", response_model=CaseResponse)
    def account_case(account_id: int, at: datetime | None = None) -> CaseResponse:
        """Dossiê da conta: evidências e relatório (pela IA, se houver chave)."""
        try:
            case = case_builder().build(account_id, at)
        except AccountNotFoundError as err:
            raise HTTPException(404, f"Conta {account_id} não encontrada nessa data.") from err
        report = write_report(case, get_complete())
        return CaseResponse.model_validate(
            {
                **case.to_dict(),
                "report": report.text,
                "report_source": report.source,
                "report_problems": report.problems,
            }
        )

    @app.post("/pix", response_model=PixResponse)
    def incoming_pix(pix: PixRequest) -> PixResponse:
        payee = _score(pix.payee_account_id, pix.ts)
        decision, message = DECISIONS[payee.risk]
        return PixResponse.model_validate(
            {"decision": decision, "message": message, "payee": payee}
        )

    return app
