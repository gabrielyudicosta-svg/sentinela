"""Junta as evidências de um caso: fatos com número, cada um com um código (E1, E2...).

O dossiê, seja o pronto ou o escrito pela IA, só pode afirmar o que está aqui. Por isso
cada evidência é uma frase curta e verificável, calculada só com dados anteriores a `at`.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from typing import Any

import polars as pl

from sentinela.api.scorer import Scorer
from sentinela.models.reasons import brl
from sentinela.tracer import Tracer


@dataclass
class Evidence:
    id: str
    topic: str
    text: str


@dataclass
class CaseFile:
    account_id: int
    at: datetime
    score: float
    risk: str
    evidence: list[Evidence] = field(default_factory=list)
    linked_accounts: list[int] = field(default_factory=list)

    def add(self, topic: str, text: str) -> None:
        self.evidence.append(Evidence(f"E{len(self.evidence) + 1}", topic, text))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


RISK_LABEL = {"baixo": "baixo", "medio": "médio", "alto": "alto"}


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _date(ts: datetime) -> str:
    return f"{ts:%d/%m/%Y às %H:%M}"


class CaseBuilder:
    """Monta o arquivo do caso de uma conta num instante."""

    def __init__(self, scorer: Scorer, window_days: int = 30) -> None:
        self.scorer = scorer
        tables = scorer.live.tables
        self.tx = tables.transactions
        self.claims = tables.med_claims
        self.devices = tables.account_devices
        self.tracer = Tracer.from_tables(tables.transactions, tables.accounts, tables.customers)
        self.window = timedelta(days=window_days)

    def build(self, account_id: int, at: datetime | None = None) -> CaseFile:
        result = self.scorer.score(account_id, at)  # levanta AccountNotFoundError
        when: datetime = result["at"]
        case = CaseFile(account_id, when, result["score"], result["risk"])
        score_txt = f"{result['score']:.2f}".replace(".", ",")
        case.add(
            "nota",
            f"Nota de risco {score_txt} (risco {RISK_LABEL[result['risk']]}) em {_date(when)}.",
        )
        for reason in result["reasons"]:
            case.add("motivo", f"Sinal do modelo: {reason['text']}.")

        since = when - self.window
        recent = self.tx.filter(pl.col("ts").is_between(since, when, closed="left"))
        self._incoming(case, recent)
        self._claims(case, since, when)
        self._devices(case, when)
        return case

    def _incoming(self, case: CaseFile, recent: pl.DataFrame) -> None:
        inc = recent.filter(pl.col("payee_account_id") == case.account_id)
        out = recent.filter(pl.col("payer_account_id") == case.account_id)
        if inc.height:
            case.add(
                "entradas",
                f"Nos últimos 30 dias recebeu {inc.height} Pix, somando "
                f"{brl(float(inc['amount_brl'].sum()))}, de "
                f"{inc['payer_account_id'].n_unique()} pagadores diferentes.",
            )
        if out.height:
            case.add(
                "saidas",
                f"Nos últimos 30 dias enviou {out.height} Pix, somando "
                f"{brl(float(out['amount_brl'].sum()))}.",
            )

    def _claims(self, case: CaseFile, since: datetime, when: datetime) -> None:
        mine = self.claims.join(
            self.tx.select("tx_id", "payee_account_id", pl.col("ts").alias("pix_ts")), on="tx_id"
        ).filter(
            (pl.col("payee_account_id") == case.account_id)
            & pl.col("claimed_at").is_between(since, when, closed="left")
        )
        if mine.height == 0:
            case.add("med", "Nenhuma contestação no MED contra a conta nos últimos 30 dias.")
            return
        case.add(
            "med",
            f"{_plural(mine.height, 'contestação', 'contestações')} no MED contra a conta "
            f"nos últimos 30 dias, somando "
            f"{brl(float(mine['amount_brl'].sum()))}; a mais recente em "
            f"{_date(mine['claimed_at'].max())}.",  # type: ignore[arg-type]
        )
        trace = self.tracer.trace(mine["tx_id"].to_list(), as_of=when)
        stats = trace.stats
        if trace.edges.height:
            forwarded = float(
                trace.edges.filter(pl.col("from_account") == case.account_id)["traced_brl"].sum()
            )
            case.add(
                "rastro",
                f"Do dinheiro contestado, {brl(forwarded)} foram repassados pela conta; o rastro "
                f"alcançou {stats['accounts_reached']} contas em {stats['levels']} níveis.",
            )
            case.add(
                "rastro",
                f"Do total contestado, {brl(stats['cashed_out_brl'])} já chegaram a corretoras de "
                f"cripto e {brl(stats['blockable_brl'])} ainda estavam parados em contas.",
            )
            others = set(trace.accounts["account_id"].to_list()) - {case.account_id}
            exchanges = set(trace.accounts.filter("is_exchange")["account_id"].to_list())
            case.linked_accounts.extend(sorted(others - exchanges))

    def _devices(self, case: CaseFile, when: datetime) -> None:
        links = self.devices.filter(pl.col("linked_at") < when)
        mine = links.filter(pl.col("account_id") == case.account_id)["device_id"]
        if mine.len() == 0:
            return
        sharing = (
            links.filter(
                pl.col("device_id").is_in(mine.implode())
                & (pl.col("account_id") != case.account_id)
            )["account_id"]
            .unique()
            .sort()
            .to_list()
        )
        if not sharing:
            used = _plural(mine.n_unique(), "aparelho", "aparelhos")
            case.add("aparelhos", f"A conta usa {used}, sem compartilhar com outras contas.")
            return
        shown = ", ".join(str(a) for a in sharing[:5])
        extra = f" e mais {len(sharing) - 5}" if len(sharing) > 5 else ""
        case.add(
            "aparelhos",
            f"Os aparelhos da conta também são usados por "
            f"{_plural(len(sharing), 'outra conta', 'outras contas')} "
            f"({shown}{extra}).",
        )
        for account in sharing:
            if account not in case.linked_accounts:
                case.linked_accounts.append(account)
