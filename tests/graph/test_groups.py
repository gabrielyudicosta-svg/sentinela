from __future__ import annotations

from pathlib import Path

import matplotlib
import polars as pl
import pytest

from sentinela.features import build_snapshots, load_tables
from sentinela.graph import find_groups, plot_group
from sentinela.simulator import SimulationResult

matplotlib.use("Agg")


@pytest.fixture(scope="module")
def last_snapshot(
    tiny_result: SimulationResult, tmp_path_factory: pytest.TempPathFactory
) -> pl.DataFrame:
    root: Path = tiny_result.write(tmp_path_factory.mktemp("raw"))
    snaps = build_snapshots(load_tables(root))
    return snaps.filter(pl.col("snapshot_at") == snaps["snapshot_at"].max())


def test_most_suspicious_group_is_a_ring(
    last_snapshot: pl.DataFrame, tiny_result: SimulationResult
) -> None:
    t = tiny_result.tables
    result = find_groups(last_snapshot, t["account_devices"], t["transactions"])
    assert result.groups.height >= 1
    top = result.groups.row(0, named=True)
    mules = set(tiny_result.labels["account_labels"].filter("is_mule")["account_id"].to_list())
    share = sum(1 for a in top["membros"] if a in mules) / len(top["membros"])
    assert share > 0.5
    # o ranking vai do repasse mais rápido para o mais lento
    assert result.groups["repasse_rapido_medio"].is_sorted(descending=True)


def test_requires_a_single_snapshot(
    last_snapshot: pl.DataFrame, tiny_result: SimulationResult
) -> None:
    two_dates = pl.concat(
        [last_snapshot, last_snapshot.with_columns(pl.col("snapshot_at").dt.offset_by("-7d"))]
    )
    t = tiny_result.tables
    with pytest.raises(ValueError, match="única data"):
        find_groups(two_dates, t["account_devices"], t["transactions"])


def test_plot_group(last_snapshot: pl.DataFrame, tiny_result: SimulationResult) -> None:
    t = tiny_result.tables
    result = find_groups(last_snapshot, t["account_devices"], t["transactions"])
    ax = plot_group(result, 1)
    assert "Grupo 1" in ax.get_title()
