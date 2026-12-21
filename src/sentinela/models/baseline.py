"""Regra fixa de pontos, no estilo das regras de um banco pequeno.

Serve de régua: o modelo de machine learning só vale a pena se for claramente melhor.
"""

from __future__ import annotations

import polars as pl


def rule_score(df: pl.DataFrame) -> pl.Series:
    """Soma pontos por sinais clássicos de conta laranja. Quanto maior, mais suspeita."""
    score = (
        pl.when(pl.col("med_claims_30d") > 0).then(3).otherwise(0)
        + pl.when((pl.col("fast_out_share_30d") >= 0.3) & (pl.col("fast_out_n_30d") >= 3))
        .then(2)
        .otherwise(0)
        + pl.when(pl.col("device_max_accounts") >= 3).then(2).otherwise(0)
        + pl.when(pl.col("account_age_days") < 30).then(1).otherwise(0)
        + pl.when(pl.col("crypto_out_share_30d") >= 0.5).then(1).otherwise(0)
        # desempate: entre contas com os mesmos pontos, a que repassa mais rápido vem antes
        + pl.col("fast_out_share_30d") * 0.1
    )
    return df.select(score.alias("rule_score")).to_series()
