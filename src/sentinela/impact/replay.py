"""Reencena cada golpe com bloqueios e mede quanto dinheiro fica retido.

**A pergunta:** se o banco bloqueasse as contas laranja no momento em que o Sentinela as
alerta, quanto do dinheiro dos golpes ficaria parado no banco, em vez de virar cripto?

**Como funciona.** Para cada golpe:

1. O rastreador segue o caminho completo do dinheiro, como ele aconteceu (sem bloqueio).
2. Reencenamos esse caminho em ordem de tempo. Cada conta tem um instante de bloqueio
   (ou nenhum). Uma conta bloqueada não consegue mais mandar dinheiro: o que está nela,
   ou o que chega depois, fica retido. Se uma conta foi bloqueada no meio do caminho, as
   contas seguintes recebem menos (ou nada).
3. Dinheiro retido = dinheiro parado, no fim, em contas que foram bloqueadas.

**Os dois cenários.**

- **Só MED:** quando a vítima contesta, o banco bloqueia o dinheiro onde ele estiver. Golpe
  que ninguém contestou não tem bloqueio nenhum.
- **MED + Sentinela:** além disso, cada conta alertada pelo modelo é bloqueada depois de
  `review_hours` (o tempo do analista revisar o alerta). Vale o que vier primeiro.

**Escolhas conservadoras.** O modelo só roda uma vez por semana (nas datas de corte), não em
tempo real; o analista leva um tempo para revisar; e um bloqueio que só acontece depois de
`max_block_delay_hours` do início do golpe não conta como recuperação.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

import polars as pl

from sentinela.tracer import Tracer

BLOCK_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    "account_id": pl.Int64,
    "blocked_at": pl.Datetime("us"),
}


@dataclass
class ImpactResult:
    """Resultado golpe a golpe e o resumo dos dois cenários."""

    per_scam: pl.DataFrame
    blocks: pl.DataFrame
    summary: dict[str, Any] = field(default_factory=dict)


def alerts_to_blocks(
    scored: pl.DataFrame,
    score_col: str = "score",
    alert_share: float = 0.005,
    review_hours: float = 24.0,
) -> pl.DataFrame:
    """Transforma a fila de alertas em bloqueios: (conta, instante do bloqueio).

    Em cada data de corte, alerta as `alert_share` contas de maior nota (como em
    `evaluate_alerts`). A conta é bloqueada `review_hours` depois do primeiro alerta.
    """
    ranked = scored.with_columns(
        pl.col(score_col).rank("ordinal", descending=True).over("snapshot_at").alias("_rank"),
        pl.len().over("snapshot_at").alias("_n"),
    ).filter(pl.col("_rank") <= (pl.col("_n") * alert_share).ceil())
    return (
        ranked.group_by("account_id")
        .agg(pl.col("snapshot_at").min().alias("alerted_at"))
        .select(
            pl.col("account_id").cast(pl.Int64),
            (pl.col("alerted_at") + pl.duration(minutes=round(review_hours * 60)))
            .cast(pl.Datetime("us"))
            .alias("blocked_at"),
        )
        .sort("blocked_at")
    )


def replay_scam(
    seeds: pl.DataFrame,
    edges: pl.DataFrame,
    exchanges: set[int],
    block_at: dict[int, datetime],
) -> float:
    """Reencena um golpe com bloqueios e devolve quanto dinheiro ficou retido.

    `seeds` são os Pix da vítima (ts, payee_account_id, amount_brl); `edges` é o caminho
    do dinheiro dado pelo rastreador (ts, from_account, to_account, traced_brl).
    """
    events: list[tuple[datetime, int, int | None, int, float]] = [
        (row["ts"], 0, None, int(row["payee_account_id"]), float(row["amount_brl"]))
        for row in seeds.iter_rows(named=True)
    ]
    events += [
        (row["ts"], 1, int(row["from_account"]), int(row["to_account"]), float(row["traced_brl"]))
        for row in edges.iter_rows(named=True)
    ]
    events.sort(key=lambda e: (e[0], e[1]))

    balance: dict[int, float] = {}
    for ts, _, src, dst, amount in events:
        if src is not None:
            blocked = block_at.get(src)
            if blocked is not None and ts >= blocked:
                continue  # conta bloqueada: a transferência não acontece
            amount = min(amount, balance.get(src, 0.0))
            if amount <= 0:
                continue
            balance[src] -= amount
        balance[dst] = balance.get(dst, 0.0) + amount

    return sum(
        value
        for account, value in balance.items()
        if account not in exchanges and account in block_at
    )


def simulate_impact(
    tracer: Tracer,
    scams: pl.DataFrame,
    transaction_labels: pl.DataFrame,
    med_claims: pl.DataFrame,
    blocks: pl.DataFrame | None = None,
    max_block_delay_hours: float = 7 * 24.0,
    max_depth: int = 5,
    max_hours: float = 72.0,
    credit_prevention: bool = True,
    realtime_score: Callable[[int, datetime], float] | None = None,
    realtime_threshold: float = 0.5,
) -> ImpactResult:
    """Compara, golpe a golpe, o dinheiro retido só com o MED e com MED + Sentinela.

    `scams` escolhe quais golpes entram na conta (por exemplo, só os do período de teste).
    `blocks` vem de `alerts_to_blocks`; sem ele, o cenário Sentinela é igual ao MED.

    `credit_prevention=False` é o cenário pessimista: ignora bloqueios feitos antes do
    golpe começar, como se a quadrilha trocasse na hora a laranja bloqueada por outra que o
    modelo ainda não conhece. A verdade fica entre os dois cenários.

    `realtime_score(conta, instante)` liga o modo **tempo real**: cada vez que o dinheiro do
    golpe chega a uma conta, ela recebe uma nota com o que se sabia até aquele instante. Se
    a nota passa de `realtime_threshold`, o Pix fica segurado e a conta, em revisão. Como o
    bloqueio só nasce do próprio golpe, esse modo não depende de a quadrilha repor laranjas.
    """
    blocks = pl.DataFrame(schema=BLOCK_SCHEMA) if blocks is None else blocks
    model_block = dict(zip(blocks["account_id"], blocks["blocked_at"], strict=True))
    victim_pix = transaction_labels.filter(pl.col("category") == "golpe").select("tx_id", "scam_id")
    claim_at: dict[int, datetime] = dict(
        med_claims.join(victim_pix, on="tx_id")
        .group_by("scam_id")
        .agg(pl.col("claimed_at").min())
        .iter_rows()
    )
    ids_by_scam = {
        int(k[0]): part["tx_id"].to_list()
        for k, part in victim_pix.partition_by("scam_id", as_dict=True).items()
    }

    rows = []
    for scam in scams.select("scam_id", "started_at").iter_rows(named=True):
        scam_id = int(scam["scam_id"])
        tx_ids = ids_by_scam.get(scam_id, [])
        if not tx_ids:
            continue
        start: datetime = scam["started_at"]
        deadline = start + timedelta(hours=max_block_delay_hours)
        full = tracer.trace(tx_ids, as_of=deadline, max_depth=max_depth, max_hours=max_hours)
        involved = set(full.accounts.filter(~pl.col("is_exchange"))["account_id"].to_list())
        claimed: datetime | None = claim_at.get(scam_id)

        med: dict[int, datetime] = {}
        if claimed is not None and claimed < deadline:
            med = dict.fromkeys(involved, claimed)
        both = dict(med)
        caught = False
        for account in involved:
            t = model_block.get(account)
            if t is None or t >= deadline or (not credit_prevention and t <= start):
                continue
            caught = True
            if account not in both or t < both[account]:
                both[account] = t
        if realtime_score is not None:
            for account, t in _realtime_holds(
                full.seeds, full.edges, tracer.exchanges, realtime_score, realtime_threshold
            ).items():
                if t < deadline:
                    caught = True
                    if account not in both or t < both[account]:
                        both[account] = t

        stolen = float(full.seeds["amount_brl"].sum())
        rows.append(
            {
                "scam_id": scam_id,
                "started_at": start,
                "claimed": claimed is not None,
                "stolen_brl": stolen,
                "saved_med_brl": replay_scam(full.seeds, full.edges, tracer.exchanges, med),
                "saved_sentinela_brl": replay_scam(full.seeds, full.edges, tracer.exchanges, both),
                "caught_by_model": caught,
            }
        )

    per_scam = pl.DataFrame(
        rows,
        schema={
            "scam_id": pl.Int64,
            "started_at": pl.Datetime("us"),
            "claimed": pl.Boolean,
            "stolen_brl": pl.Float64,
            "saved_med_brl": pl.Float64,
            "saved_sentinela_brl": pl.Float64,
            "caught_by_model": pl.Boolean,
        },
        orient="row",
    ).with_columns(pl.col(pl.Float64).round(2))
    return ImpactResult(per_scam=per_scam, blocks=blocks, summary=_summarize(per_scam))


def honest_hold_rate(
    score: Callable[[int, datetime], float],
    threshold: float,
    transactions: pl.DataFrame,
    account_labels: pl.DataFrame,
    start: datetime,
    end: datetime,
    n: int = 1000,
    seed: int = 0,
) -> dict[str, float]:
    """O custo do tempo real: quantos Pix para contas honestas seriam segurados por engano.

    Sorteia `n` Pix entre `start` e `end` cujo recebedor não é laranja e dá a nota do
    recebedor no instante de cada um.
    """
    honest = account_labels.filter(~pl.col("is_mule")).select(
        pl.col("account_id").alias("payee_account_id")
    )
    pool = transactions.filter(pl.col("ts").is_between(start, end, closed="left")).join(
        honest, on="payee_account_id", how="semi"
    )
    sample = pool.sample(min(n, pool.height), seed=seed)
    held = sum(
        score(int(row["payee_account_id"]), row["ts"]) >= threshold
        for row in sample.iter_rows(named=True)
    )
    checked = sample.height
    return {
        "pix_checked": float(checked),
        "pix_held": float(held),
        "held_share": held / checked if checked else float("nan"),
    }


def _realtime_holds(
    seeds: pl.DataFrame,
    edges: pl.DataFrame,
    exchanges: set[int],
    score: Callable[[int, datetime], float],
    threshold: float,
) -> dict[int, datetime]:
    """Primeiro instante em que cada conta do caminho, ao receber dinheiro, passa do limite."""
    arrivals = sorted(
        [(row["ts"], int(row["payee_account_id"])) for row in seeds.iter_rows(named=True)]
        + [(row["ts"], int(row["to_account"])) for row in edges.iter_rows(named=True)]
    )
    held: dict[int, datetime] = {}
    for ts, account in arrivals:
        if account in held or account in exchanges:
            continue
        if score(account, ts) >= threshold:
            held[account] = ts
    return held


def _summarize(per_scam: pl.DataFrame) -> dict[str, Any]:
    if per_scam.height == 0:
        return {"scams": 0}
    totals = per_scam.select(
        pl.len().alias("scams"),
        pl.col("claimed").sum().alias("scams_claimed"),
        pl.col("caught_by_model").sum().alias("scams_touched_by_model"),
        pl.col("stolen_brl").sum(),
        pl.col("saved_med_brl").sum(),
        pl.col("saved_sentinela_brl").sum(),
    ).row(0, named=True)
    stolen = totals["stolen_brl"]
    return {
        **totals,
        "saved_med_share": totals["saved_med_brl"] / stolen if stolen else float("nan"),
        "saved_sentinela_share": (
            totals["saved_sentinela_brl"] / stolen if stolen else float("nan")
        ),
    }
