"""O replay precisa reter o dinheiro certo quando uma conta é bloqueada no meio do caminho."""

from __future__ import annotations

from datetime import datetime, timedelta

import polars as pl
import pytest

from sentinela.impact import alerts_to_blocks, honest_hold_rate, replay_scam, simulate_impact
from sentinela.simulator import SimulationResult
from sentinela.tracer import Tracer

T0 = datetime(2026, 1, 10, 12, 0)
M = timedelta(minutes=1)
EXCHANGE = 4

# vítima 1 -> laranja 2 (1000) -> laranja 3 (600) e corretora (400); 3 -> corretora (590)
SEEDS = pl.DataFrame({"ts": [T0], "payee_account_id": [2], "amount_brl": [1000.0]})
EDGES = pl.DataFrame(
    {
        "ts": [T0 + 5 * M, T0 + 6 * M, T0 + 10 * M],
        "from_account": [2, 2, 3],
        "to_account": [3, EXCHANGE, EXCHANGE],
        "traced_brl": [600.0, 400.0, 590.0],
    }
)


def test_no_block_saves_nothing() -> None:
    assert replay_scam(SEEDS, EDGES, {EXCHANGE}, {}) == 0.0


def test_block_before_the_scam_keeps_everything() -> None:
    assert replay_scam(SEEDS, EDGES, {EXCHANGE}, {2: T0 - M}) == pytest.approx(1000.0)


def test_block_in_the_middle_keeps_what_had_not_left() -> None:
    # laranja 2 bloqueada depois de mandar 600 para a 3, antes de mandar 400 para a corretora
    assert replay_scam(SEEDS, EDGES, {EXCHANGE}, {2: T0 + 5.5 * M}) == pytest.approx(400.0)


def test_downstream_block_catches_what_arrives() -> None:
    # só a laranja 3 bloqueada: retém os 600 que chegam (nada sai dela)
    assert replay_scam(SEEDS, EDGES, {EXCHANGE}, {3: T0}) == pytest.approx(600.0)


def test_alerts_become_blocks_after_review() -> None:
    s1, s2 = datetime(2026, 1, 5), datetime(2026, 1, 12)
    scored = pl.DataFrame(
        {
            "snapshot_at": [s1] * 4 + [s2] * 4,
            "account_id": [1, 2, 3, 4] * 2,
            "score": [0.9, 0.1, 0.2, 0.3, 0.1, 0.8, 0.2, 0.95],
        }
    )
    blocks = alerts_to_blocks(scored, alert_share=0.25, review_hours=24)
    got = dict(zip(blocks["account_id"], blocks["blocked_at"], strict=True))
    assert got == {1: s1 + timedelta(days=1), 4: s2 + timedelta(days=1)}


def test_perfect_alerts_beat_med(tiny_result: SimulationResult) -> None:
    t, labels = tiny_result.tables, tiny_result.labels
    tracer = Tracer.from_tables(t["transactions"], t["accounts"], t["customers"])
    args = (tracer, labels["scams"], labels["transaction_labels"], t["med_claims"])

    med_only = simulate_impact(*args)
    s = med_only.summary
    assert s["scams"] > 10
    assert s["saved_sentinela_brl"] == pytest.approx(s["saved_med_brl"])
    assert 0 <= s["saved_med_share"] < 0.5

    # um "modelo perfeito": bloqueia cada laranja no momento em que ela fica disponível
    mules = labels["account_labels"].filter("is_mule")
    blocks = mules.select("account_id", pl.col("available_from").alias("blocked_at"))
    perfect = simulate_impact(*args, blocks=blocks)
    p = perfect.summary
    assert p["saved_sentinela_share"] > 0.9
    per = perfect.per_scam
    assert (per["saved_sentinela_brl"] >= per["saved_med_brl"] - 0.01).all()


def test_realtime_holds_money_when_it_reaches_a_suspicious_account() -> None:
    tx = pl.DataFrame(
        {
            "tx_id": [1, 2, 3, 4],
            "ts": [T0, T0 + 5 * M, T0 + 6 * M, T0 + 10 * M],
            "payer_account_id": [1, 2, 2, 3],
            "payee_account_id": [2, 3, EXCHANGE, EXCHANGE],
            "amount_brl": [1000.0, 600.0, 400.0, 590.0],
        },
        schema_overrides={"ts": pl.Datetime("us")},
    )
    labels = pl.DataFrame(
        {
            "tx_id": [1, 2, 3, 4],
            "category": ["golpe", "lavagem", "lavagem", "saque_cripto"],
            "scam_id": [7, 7, 7, 7],
        }
    )
    scams = pl.DataFrame({"scam_id": [7], "started_at": [T0]})
    claims = pl.DataFrame(
        {"tx_id": [1], "claimed_at": [T0 + timedelta(hours=2)]},
        schema_overrides={"claimed_at": pl.Datetime("us")},
    )
    seen: list[tuple[int, datetime]] = []

    def score(account: int, ts: datetime) -> float:
        seen.append((account, ts))
        return 0.99 if account == 3 else 0.01

    result = simulate_impact(
        Tracer(tx, [EXCHANGE]),
        scams,
        labels,
        claims,
        realtime_score=score,
        realtime_threshold=0.9,
    )
    row = result.per_scam.row(0, named=True)
    assert row["saved_med_brl"] == pytest.approx(10.0)  # na contestação, só sobravam R$ 10
    assert row["saved_sentinela_brl"] == pytest.approx(600.0)  # segurado ao chegar na conta 3
    assert (3, T0 + 5 * M) in seen and all(a != EXCHANGE for a, _ in seen)


def test_honest_hold_rate_counts_only_honest_payees(tiny_result: SimulationResult) -> None:
    t, labels = tiny_result.tables, tiny_result.labels
    start, end = t["transactions"]["ts"].min(), t["transactions"]["ts"].max()
    always = honest_hold_rate(
        lambda a, ts: 1.0, 0.5, t["transactions"], labels["account_labels"], start, end, n=50
    )
    never = honest_hold_rate(
        lambda a, ts: 0.0, 0.5, t["transactions"], labels["account_labels"], start, end, n=50
    )
    assert always["pix_checked"] == 50 and always["held_share"] == 1.0
    assert never["held_share"] == 0.0
