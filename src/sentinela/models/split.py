"""Divisão de treino e teste no tempo: aprende com o passado, é avaliado no futuro."""

from __future__ import annotations

from datetime import datetime

import polars as pl


def temporal_split(
    df: pl.DataFrame, test_from: datetime | None = None, test_share: float = 0.3
) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Separa as fotos em treino (antes de `test_from`) e teste (a partir de `test_from`).

    Sem `test_from`, usa as últimas datas de corte até somar cerca de `test_share` das fotos.
    """
    dates = df["snapshot_at"].unique().sort()
    if test_from is None:
        n_test = max(1, round(len(dates) * test_share))
        test_from = dates[len(dates) - n_test]
    train = df.filter(pl.col("snapshot_at") < test_from)
    test = df.filter(pl.col("snapshot_at") >= test_from)
    return train, test
