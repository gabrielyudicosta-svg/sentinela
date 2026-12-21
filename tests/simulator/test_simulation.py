"""Propriedades que o conjunto simulado precisa respeitar para servir de base aos modelos."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import polars as pl
import pytest

from sentinela.simulator import SimConfig, SimulationResult, simulate
from sentinela.simulator.engine import LABELS, OBSERVABLE
from sentinela.simulator.fraud import split_amount


def test_all_tables_present(tiny_result: SimulationResult) -> None:
    assert set(tiny_result.tables) == set(OBSERVABLE)
    assert set(tiny_result.labels) == set(LABELS)
    for name, df in {**tiny_result.tables, **tiny_result.labels}.items():
        assert df.height > 0, name


def test_is_deterministic(tiny_config: SimConfig, tiny_result: SimulationResult) -> None:
    again = simulate(tiny_config)
    assert again.stats == tiny_result.stats
    assert again.tables["transactions"].equals(tiny_result.tables["transactions"])


def test_observable_tables_do_not_leak_labels(tiny_result: SimulationResult) -> None:
    leaky = {"category", "is_fraud", "is_laundering", "scam_id", "hop", "is_mule", "ring_id"}
    for name, df in tiny_result.tables.items():
        assert not leaky & set(df.columns), name


def test_transactions_are_consistent(tiny_result: SimulationResult) -> None:
    tx = tiny_result.tables["transactions"]
    acc = tiny_result.tables["accounts"]
    cfg = tiny_result.config
    assert tx["ts"].is_sorted()
    assert tx["tx_id"].is_unique().all()
    assert tx["e2e_id"].is_unique().all()
    assert tx["e2e_id"].str.len_chars().unique().to_list() == [32]
    assert (tx["payer_account_id"] != tx["payee_account_id"]).all()
    assert (tx["amount_brl"] > 0).all()
    start = pl.datetime(cfg.start_date.year, cfg.start_date.month, cfg.start_date.day)
    window = tx.select(
        (pl.col("ts") >= start).all().alias("after_start"),
        (pl.col("ts").dt.date().n_unique() <= cfg.days).alias("within_days"),
    )
    assert window.row(0) == (True, True)
    # nenhuma conta movimenta antes de ser aberta
    opened = acc.select("account_id", "opened_at")
    for side in ("payer_account_id", "payee_account_id"):
        joined = tx.join(opened, left_on=side, right_on="account_id")
        assert joined.height == tx.height
        assert (joined["ts"] >= joined["opened_at"]).all()


def test_every_transaction_has_a_label(tiny_result: SimulationResult) -> None:
    tx = tiny_result.tables["transactions"]
    tl = tiny_result.labels["transaction_labels"]
    assert tl.height == tx.height
    assert tl["tx_id"].equals(tx["tx_id"])
    illicit = tl.filter(pl.col("is_fraud") | pl.col("is_laundering"))
    assert illicit["scam_id"].null_count() == 0
    assert tl.filter(~pl.col("is_fraud") & ~pl.col("is_laundering"))["scam_id"].null_count() == (
        tl.height - illicit.height
    )


def test_fraud_flows_through_mule_accounts(tiny_result: SimulationResult) -> None:
    tx = tiny_result.tables["transactions"].join(
        tiny_result.labels["transaction_labels"], on="tx_id"
    )
    mules = set(tiny_result.labels["account_labels"].filter("is_mule")["account_id"].to_list())
    fraud = tx.filter("is_fraud")
    assert fraud.height > 0
    assert set(fraud["payee_account_id"].to_list()) <= mules
    assert not set(fraud["payer_account_id"].to_list()) & mules  # vítimas não são laranjas
    laundering = tx.filter("is_laundering")
    assert set(laundering["payer_account_id"].to_list()) <= mules
    cashout = tx.filter(pl.col("category") == "saque_cripto")
    exchanges = tiny_result.tables["customers"].filter(pl.col("sector") == "corretora_cripto")
    exch_accounts = tiny_result.tables["accounts"].join(exchanges, on="customer_id")
    assert set(cashout["payee_account_id"].to_list()) <= set(exch_accounts["account_id"].to_list())


def test_laundering_happens_after_the_scam(tiny_result: SimulationResult) -> None:
    tx = tiny_result.tables["transactions"].join(
        tiny_result.labels["transaction_labels"], on="tx_id"
    )
    by_scam = (
        tx.filter(pl.col("scam_id").is_not_null())
        .group_by("scam_id")
        .agg(
            pl.col("ts").filter(pl.col("hop") == 0).min().alias("scam_ts"),
            pl.col("ts").filter(pl.col("hop") > 0).min().alias("first_hop_ts"),
        )
    )
    with_hops = by_scam.drop_nulls()
    assert with_hops.height > 0
    assert (with_hops["first_hop_ts"] > with_hops["scam_ts"]).all()


def test_drift_changes_laundering_tactics(tiny_result: SimulationResult) -> None:
    cfg = tiny_result.config
    tx = tiny_result.tables["transactions"].join(
        tiny_result.labels["transaction_labels"], on="tx_id"
    )
    scams = tiny_result.labels["scams"].select("scam_id", "after_drift")
    laundering = tx.filter("is_laundering").join(scams, on="scam_id")
    after = laundering.filter("after_drift")
    assert after.height > 0
    limit = cfg.fraud.tactics_after_drift.max_transfer_brl
    assert after["amount_brl"].max() <= limit + 0.01  # type: ignore[operator]
    levels = (
        tiny_result.labels["scams"].group_by("after_drift").agg(pl.col("laundering_levels").mean())
    )
    mean = dict(zip(levels["after_drift"], levels["laundering_levels"], strict=True))
    assert mean[True] > mean[False]


def test_med_claims_point_to_fraud(tiny_result: SimulationResult) -> None:
    claims = tiny_result.tables["med_claims"]
    assert claims.height > 0
    tx = tiny_result.tables["transactions"].join(
        tiny_result.labels["transaction_labels"], on="tx_id"
    )
    joined = claims.join(tx, on="tx_id", suffix="_tx")
    assert joined.height == claims.height
    assert joined["is_fraud"].all()
    assert (joined["claimed_at"] > joined["ts"]).all()
    assert (joined["claimant_account_id"] == joined["payer_account_id"]).all()


def test_fraud_is_rare_like_real_life(tiny_result: SimulationResult) -> None:
    stats = tiny_result.stats
    assert 0 < stats["illicit_tx_share"] < 0.01
    assert stats["mule_accounts"] / stats["accounts"] < 0.03


def test_mule_rings_share_devices(tiny_result: SimulationResult) -> None:
    labels = tiny_result.labels["account_labels"].filter("is_mule")
    links = tiny_result.tables["account_devices"].join(labels, on="account_id")
    accounts_per_device = links.group_by("device_id").agg(pl.col("account_id").n_unique())
    assert accounts_per_device["account_id"].max() >= 3  # type: ignore[operator]


@pytest.mark.parametrize(
    ("amount", "n", "limit"),
    [(5_000.0, 2, 990.0), (800.0, 3, 990.0), (150_000.0, 1, 990.0), (10.0, 1, 990.0)],
)
def test_split_amount_respects_limit(amount: float, n: int, limit: float) -> None:
    parts = split_amount(np.random.default_rng(0), amount, n, limit)
    assert parts.size >= n
    assert parts.max() <= limit + 1e-6
    assert parts.sum() == pytest.approx(amount)


def test_write_creates_parquet_and_manifest(tiny_result: SimulationResult, tmp_path: Path) -> None:
    root = tiny_result.write(tmp_path)
    assert (root / "manifest.json").exists()
    for name in OBSERVABLE:
        assert (root / f"{name}.parquet").exists()
    for name in LABELS:
        assert (root / "labels" / f"{name}.parquet").exists()
