"""Métricas para eventos raros, onde acurácia não serve.

- **Average precision (PR-AUC):** resume a curva precisão x recall. Um modelo aleatório
  tira, em média, a própria taxa de positivos (ex.: 0,005); um perfeito tira 1.
- **Recall com fila fixa:** o banco tem analistas para revisar só um número limitado de
  contas por dia. Em cada data de corte, alertamos as `alert_share` contas com maior nota e
  medimos quantas laranjas ativas caíram nessa fila.
"""

from __future__ import annotations

import numpy as np
import polars as pl
from numpy.typing import ArrayLike


def average_precision(y_true: ArrayLike, score: ArrayLike) -> float:
    """Average precision: média da precisão em cada posição onde aparece um positivo."""
    y = np.asarray(y_true, dtype=bool)
    s = np.asarray(score, dtype=float)
    if y.sum() == 0:
        return float("nan")
    order = np.argsort(-s, kind="stable")
    hits = y[order]
    precision_at_k = np.cumsum(hits) / np.arange(1, hits.size + 1)
    return float(precision_at_k[hits].mean())


def evaluate_alerts(
    df: pl.DataFrame, score: ArrayLike, alert_share: float = 0.01, label: str = "is_mule"
) -> dict[str, float]:
    """Simula a fila do analista: em cada data, alerta as contas de maior nota.

    Devolve precisão (quantos alertas eram laranjas), recall (quantas laranjas foram
    alertadas), alertas por data e average precision.
    """
    scored = df.select("snapshot_at", pl.col(label).alias("y")).with_columns(
        pl.Series("score", np.asarray(score, dtype=float))
    )
    ranked = scored.with_columns(
        pl.col("score").rank("ordinal", descending=True).over("snapshot_at").alias("rank"),
        pl.len().over("snapshot_at").alias("n"),
    ).with_columns((pl.col("rank") <= (pl.col("n") * alert_share).ceil()).alias("alerted"))
    tp = ranked.filter(pl.col("alerted") & pl.col("y")).height
    alerts = ranked.filter("alerted").height
    positives = ranked.filter("y").height
    n_dates = ranked["snapshot_at"].n_unique()
    return {
        "precision": tp / alerts if alerts else float("nan"),
        "recall": tp / positives if positives else float("nan"),
        "alerts_per_date": alerts / n_dates if n_dates else float("nan"),
        "average_precision": average_precision(scored["y"], scored["score"]),
        "positive_rate": positives / ranked.height if ranked.height else float("nan"),
    }
