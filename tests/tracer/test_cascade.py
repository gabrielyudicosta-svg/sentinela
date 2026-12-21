"""O rastreador precisa seguir o dinheiro certo, sem contar a mesma saída duas vezes
e sem usar transferências que o banco ainda não conhecia."""

from __future__ import annotations

from datetime import datetime, timedelta

import matplotlib
import polars as pl
import pytest

from sentinela.simulator import SimulationResult
from sentinela.tracer import Tracer, evaluate_trace
from sentinela.tracer.plot import plot_trace

matplotlib.use("Agg")

T0 = datetime(2026, 1, 10, 12, 0)
EXCHANGE = 4


def _tx(rows: list[tuple[int, timedelta, int, int, float]]) -> pl.DataFrame:
    return pl.DataFrame(
        {
            "tx_id": [r[0] for r in rows],
            "ts": [T0 + r[1] for r in rows],
            "payer_account_id": [r[2] for r in rows],
            "payee_account_id": [r[3] for r in rows],
            "amount_brl": [r[4] for r in rows],
        },
        schema_overrides={"ts": pl.Datetime("us")},
    )


@pytest.fixture
def chain() -> pl.DataFrame:
    m = timedelta(minutes=1)
    return _tx(
        [
            (1, -60 * m, 2, 9, 500.0),  # saída da laranja ANTES do golpe: não conta
            (2, 0 * m, 1, 2, 1000.0),  # vítima -> laranja 2 (o Pix contestado)
            (3, 5 * m, 2, 3, 600.0),  # laranja 2 -> laranja 3
            (4, 6 * m, 2, EXCHANGE, 400.0),  # laranja 2 -> corretora
            (5, 120 * m, 2, 5, 300.0),  # dinheiro do golpe já esgotado: não conta
            (6, 10 * m, 3, EXCHANGE, 590.0),  # laranja 3 -> corretora
            (7, 3 * 24 * 60 * m, 3, 8, 10.0),  # depois da contestação: não conta
        ]
    )


def test_follows_the_money_until_crypto(chain: pl.DataFrame) -> None:
    res = Tracer(chain, [EXCHANGE]).trace([2], as_of=T0 + timedelta(days=1))
    assert sorted(res.edges["tx_id"].to_list()) == [3, 4, 6]
    still = dict(zip(res.accounts["account_id"], res.accounts["still_here_brl"], strict=True))
    assert still[2] == 0.0
    assert still[3] == pytest.approx(10.0)  # recebeu 600, repassou 590
    assert res.stats["stolen_brl"] == 1000.0
    assert res.stats["blockable_brl"] == pytest.approx(10.0)
    assert res.stats["cashed_out_brl"] == pytest.approx(990.0)
    assert res.stats["levels"] == 2


def test_ignores_what_the_bank_did_not_know_yet(chain: pl.DataFrame) -> None:
    res = Tracer(chain, [EXCHANGE]).trace([2], as_of=T0 + timedelta(minutes=7))
    assert sorted(res.edges["tx_id"].to_list()) == [3, 4]
    assert res.stats["blockable_brl"] == pytest.approx(600.0)  # ainda parado na conta 3


def test_seed_after_as_of_is_ignored(chain: pl.DataFrame) -> None:
    res = Tracer(chain, [EXCHANGE]).trace([2], as_of=T0 - timedelta(minutes=1))
    assert res.edges.height == 0
    assert res.stats["stolen_brl"] == 0.0


def test_one_outflow_is_never_counted_twice() -> None:
    m = timedelta(minutes=1)
    tx = _tx(
        [
            (1, 0 * m, 10, 2, 500.0),  # vítima A
            (2, 1 * m, 11, 2, 500.0),  # vítima B, mesma laranja
            (3, 5 * m, 2, EXCHANGE, 600.0),  # uma única saída de 600
        ]
    )
    res = Tracer(tx, [EXCHANGE]).trace([1, 2], as_of=T0 + timedelta(hours=1))
    assert res.edges["traced_brl"].sum() == pytest.approx(600.0)
    assert res.stats["blockable_brl"] == pytest.approx(400.0)


def test_plot_draws_without_error(chain: pl.DataFrame) -> None:
    res = Tracer(chain, [EXCHANGE]).trace([2], as_of=T0 + timedelta(days=1))
    ax = plot_trace(res)
    assert "bloqueáveis" in ax.get_title()


def test_finds_most_laundering_in_simulated_scams(tiny_result: SimulationResult) -> None:
    t = tiny_result.tables
    labels = tiny_result.labels["transaction_labels"]
    tracer = Tracer.from_tables(t["transactions"], t["accounts"], t["customers"])
    claims = t["med_claims"].join(labels.select("tx_id", "scam_id"), on="tx_id")
    recalls, precisions = [], []
    for (scam_id,), group in claims.group_by(["scam_id"]):
        res = tracer.trace(group["tx_id"].to_list(), as_of=group["claimed_at"].min())
        ev = evaluate_trace(res, t["transactions"], labels, int(scam_id))  # type: ignore[call-overload]
        if ev["tx_expected"] > 0:
            recalls.append(ev["tx_recall"])
        if ev["tx_found"] > 0:
            precisions.append(ev["tx_precision"])
    assert len(recalls) >= 3
    assert sum(recalls) / len(recalls) > 0.8
    assert sum(precisions) / len(precisions) > 0.7
