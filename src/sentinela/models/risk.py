"""O modelo de risco pronto para uso: treinar, salvar, carregar, dar nota e explicar.

O limite de alerta vem da fila do analista: na última data de treino, a conta na posição
`alert_share` (0,5% das contas) define a nota mínima para alertar. Assim o limite em tempo
real gera, em média, o mesmo volume de alertas que a fila semanal.

Uso pela linha de comando:

    uv run python -m sentinela.models.risk --snapshots data/processed/small_snapshots.parquet \\
        --out models/small
"""

from __future__ import annotations

import argparse
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import lightgbm as lgb
import numpy as np
import polars as pl
from numpy.typing import NDArray

from sentinela.features import FEATURES
from sentinela.models.reasons import describe
from sentinela.models.split import temporal_split

PARAMS: dict[str, Any] = {
    "objective": "binary",
    "learning_rate": 0.05,
    "num_leaves": 15,
    "min_data_in_leaf": 20,
    "feature_fraction": 0.8,
    "bagging_fraction": 0.8,
    "bagging_freq": 1,
    "scale_pos_weight": 10,
    "seed": 0,
    "verbose": -1,
}


@dataclass
class RiskModel:
    booster: lgb.Booster
    alert_threshold: float
    watch_threshold: float
    meta: dict[str, Any]

    def predict(self, features: pl.DataFrame) -> NDArray[np.float64]:
        x = features.select(FEATURES).to_numpy()
        return np.asarray(self.booster.predict(x), dtype=np.float64)

    def level(self, score: float) -> str:
        if score >= self.alert_threshold:
            return "alto"
        if score >= self.watch_threshold:
            return "medio"
        return "baixo"

    def reasons(
        self, features: pl.DataFrame, top: int = 3, min_contribution: float = 0.05
    ) -> list[list[dict[str, Any]]]:
        """Para cada linha, as `top` features que mais empurraram a nota para cima.

        Pistas com efeito desprezível (abaixo de `min_contribution`) ficam de fora, para
        não inventar motivo onde a conta é tranquila.
        """
        x = features.select(FEATURES).to_numpy()
        contrib = np.asarray(self.booster.predict(x, pred_contrib=True))[:, :-1]
        out = []
        for row, values in zip(contrib, x, strict=True):
            order = np.argsort(-row)[:top]
            out.append(
                [
                    {
                        "feature": FEATURES[i],
                        "value": float(values[i]),
                        "contribution": round(float(row[i]), 4),
                        "text": describe(FEATURES[i], float(values[i])),
                    }
                    for i in order
                    if row[i] >= min_contribution
                ]
            )
        return out

    def save(self, out_dir: str | Path) -> Path:
        root = Path(out_dir)
        root.mkdir(parents=True, exist_ok=True)
        self.booster.save_model(str(root / "model.txt"))
        meta = {
            **self.meta,
            "alert_threshold": self.alert_threshold,
            "watch_threshold": self.watch_threshold,
            "features": list(FEATURES),
        }
        (root / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        return root

    @classmethod
    def load(cls, model_dir: str | Path) -> RiskModel:
        root = Path(model_dir)
        meta = json.loads((root / "meta.json").read_text(encoding="utf-8"))
        if meta["features"] != list(FEATURES):
            raise ValueError("O modelo salvo usa outras features; treine de novo.")
        return cls(
            booster=lgb.Booster(model_file=str(root / "model.txt")),
            alert_threshold=float(meta["alert_threshold"]),
            watch_threshold=float(meta["watch_threshold"]),
            meta=meta,
        )


def _threshold(scores: NDArray[np.float64], share: float) -> float:
    k = max(1, math.ceil(scores.size * share))
    return float(np.sort(scores)[::-1][k - 1])


def fit_risk_model(
    snapshots: pl.DataFrame,
    alert_share: float = 0.005,
    watch_share: float = 0.02,
    num_boost_round: int = 300,
) -> RiskModel:
    """Treina só com o período de treino (o teste fica de fora para a demo ser honesta)."""
    train, test = temporal_split(snapshots)
    booster = lgb.train(
        PARAMS,
        lgb.Dataset(train.select(FEATURES).to_numpy(), train["is_mule"].to_numpy()),
        num_boost_round=num_boost_round,
    )
    last = train.filter(pl.col("snapshot_at") == train["snapshot_at"].max())
    scores = np.asarray(booster.predict(last.select(FEATURES).to_numpy()), dtype=np.float64)
    meta = {
        "trained_until": str(train["snapshot_at"].max()),
        "test_from": str(test["snapshot_at"].min()) if test.height else None,
        "alert_share": alert_share,
        "watch_share": watch_share,
        "params": PARAMS,
        "num_boost_round": num_boost_round,
    }
    return RiskModel(
        booster=booster,
        alert_threshold=_threshold(scores, alert_share),
        watch_threshold=_threshold(scores, watch_share),
        meta=meta,
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Treina e salva o modelo de risco.")
    parser.add_argument("--snapshots", required=True, help="arquivo de fotos (.parquet)")
    parser.add_argument("--out", required=True, help="pasta onde salvar o modelo")
    args = parser.parse_args(argv)
    model = fit_risk_model(pl.read_parquet(args.snapshots))
    path = model.save(args.out)
    print(f"Modelo salvo em {path}")
    print(
        f"Treinado até {model.meta['trained_until']}; teste a partir de {model.meta['test_from']}"
    )
    print(f"Nota mínima para alerta: {model.alert_threshold:.3f}")


if __name__ == "__main__":
    main()
