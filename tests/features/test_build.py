"""As fotos precisam ser corretas e, acima de tudo, não podem olhar o futuro."""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from itertools import pairwise
from pathlib import Path

import polars as pl
import pytest

from sentinela.features import FEATURES, build_snapshots, load_tables
from sentinela.features.build import Tables, snapshot_dates
from sentinela.features.cli import main
from sentinela.simulator import SimulationResult


@pytest.fixture(scope="module")
def tables(tiny_result: SimulationResult, tmp_path_factory: pytest.TempPathFactory) -> Tables:
    root = tiny_result.write(tmp_path_factory.mktemp("raw"))
    return load_tables(root)


@pytest.fixture(scope="module")
def snapshots(tables: Tables) -> pl.DataFrame:
    return build_snapshots(tables)


def test_one_row_per_account_and_date(snapshots: pl.DataFrame) -> None:
    assert snapshots.select("snapshot_at", "account_id").is_unique().all()
    assert snapshots.height > 0
    assert snapshots.select(FEATURES).null_count().sum_horizontal().item() == 0


def test_snapshot_dates(tables: Tables) -> None:
    dates = snapshot_dates(tables.start, tables.end, every_days=7, warmup_days=14)
    assert dates[0] == tables.start + timedelta(days=14)
    assert all(b - a == timedelta(days=7) for a, b in pairwise(dates))
    assert dates[-1] < tables.end


def test_only_open_accounts_are_scored(snapshots: pl.DataFrame, tables: Tables) -> None:
    joined = snapshots.join(tables.accounts.select("account_id", "opened_at"), on="account_id")
    assert (joined["opened_at"] < joined["snapshot_at"]).all()
    assert (snapshots["account_age_days"] >= 0).all()


def test_features_ignore_the_future(tables: Tables, snapshots: pl.DataFrame) -> None:
    """Apagar tudo o que acontece depois de uma data de corte não muda as features dela."""
    cut = snapshots["snapshot_at"].unique().sort()[2]
    truncated = replace(
        tables,
        transactions=tables.transactions.filter(pl.col("ts") < cut),
        med_claims=tables.med_claims.filter(pl.col("claimed_at") < cut),
        account_devices=tables.account_devices.filter(pl.col("linked_at") < cut),
    )
    past_only = build_snapshots(truncated).filter(pl.col("snapshot_at") == cut)
    full = snapshots.filter(pl.col("snapshot_at") == cut)
    cols = ["account_id", *FEATURES]
    assert past_only.select(cols).sort("account_id").equals(full.select(cols).sort("account_id"))


def test_labels_follow_the_mule_lifecycle(snapshots: pl.DataFrame, tables: Tables) -> None:
    mules = snapshots.filter("is_mule").join(
        tables.account_labels.select("account_id", "available_from", "burned_at"), on="account_id"
    )
    assert mules.height > 0
    assert (mules["available_from"] <= mules["snapshot_at"]).all()
    burned = mules.filter(pl.col("burned_at").is_not_null())
    assert (burned["burned_at"] > burned["snapshot_at"]).all()
    assert (
        snapshots.filter(~pl.col("is_mule"))["mule_kind"].null_count()
        == snapshots.filter(~pl.col("is_mule")).height
    )


def test_mules_look_different(snapshots: pl.DataFrame) -> None:
    """Sanidade: os sinais plantados pelo simulador aparecem nas features."""
    means = snapshots.group_by("is_mule").agg(
        pl.col("fast_out_share_30d").mean(), pl.col("account_age_days").median()
    )
    m = {row["is_mule"]: row for row in means.iter_rows(named=True)}
    assert m[True]["fast_out_share_30d"] > 3 * m[False]["fast_out_share_30d"]
    assert m[True]["account_age_days"] < m[False]["account_age_days"]


def test_cli_writes_parquet(tiny_result: SimulationResult, tmp_path: Path) -> None:
    root = tiny_result.write(tmp_path / "raw")
    assert main(["--data", str(root), "--out", str(tmp_path / "processed")]) == 0
    out = pl.read_parquet(tmp_path / "processed" / f"{root.name}_snapshots.parquet")
    assert set(FEATURES) <= set(out.columns)
