from __future__ import annotations

from datetime import datetime

import numpy as np
import polars as pl
import pytest

from sentinela.models import average_precision, evaluate_alerts, rule_score, temporal_split


def test_average_precision_perfect_and_worst() -> None:
    y = [1, 0, 1, 0, 0]
    assert average_precision(y, [0.9, 0.1, 0.8, 0.2, 0.3]) == pytest.approx(1.0)
    # positivos nas posições 4 e 5: precisões 1/4 e 2/5
    assert average_precision(y, [0.1, 0.9, 0.2, 0.8, 0.7]) == pytest.approx((1 / 4 + 2 / 5) / 2)


def test_average_precision_without_positives_is_nan() -> None:
    assert np.isnan(average_precision([0, 0], [0.1, 0.2]))


def _toy() -> pl.DataFrame:
    d1, d2 = datetime(2026, 1, 1), datetime(2026, 1, 8)
    return pl.DataFrame(
        {
            "snapshot_at": [d1] * 100 + [d2] * 100,
            "is_mule": [i < 2 for i in range(100)] * 2,
        }
    )


def test_evaluate_alerts_counts_per_date() -> None:
    df = _toy()
    perfect = np.tile(np.arange(100, 0, -1), 2).astype(float)  # positivos no topo
    res = evaluate_alerts(df, perfect, alert_share=0.01)
    assert res["alerts_per_date"] == 1
    assert res["precision"] == 1.0
    assert res["recall"] == 0.5  # só cabe 1 alerta por data, há 2 laranjas por data


def test_temporal_split_keeps_order() -> None:
    df = _toy()
    train, test = temporal_split(df, test_share=0.5)
    assert train["snapshot_at"].max() < test["snapshot_at"].min()  # type: ignore[operator]
    assert train.height + test.height == df.height


def test_rule_score_ranks_classic_mule_first() -> None:
    df = pl.DataFrame(
        {
            "med_claims_30d": [0, 2],
            "fast_out_share_30d": [0.0, 0.8],
            "fast_out_n_30d": [0, 6],
            "device_max_accounts": [1, 5],
            "account_age_days": [2000.0, 10.0],
            "crypto_out_share_30d": [0.0, 0.9],
        }
    )
    score = rule_score(df)
    assert score[1] > score[0]
