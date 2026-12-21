"""Junta as features ao vivo e o modelo: dada uma conta e um instante, devolve nota e motivos."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import polars as pl

from sentinela.features.build import Tables, load_tables
from sentinela.features.live import LiveFeatures
from sentinela.models.risk import RiskModel


class AccountNotFoundError(LookupError):
    """A conta não existe (ou ainda não tinha sido aberta naquele instante)."""


@dataclass
class Scorer:
    live: LiveFeatures
    model: RiskModel
    _cache: dict[datetime, pl.DataFrame] = field(default_factory=dict, repr=False)

    @classmethod
    def from_paths(cls, data_dir: str | Path, model_dir: str | Path) -> Scorer:
        return cls(LiveFeatures(load_tables(data_dir)), RiskModel.load(model_dir))

    @classmethod
    def from_objects(cls, tables: Tables, model: RiskModel) -> Scorer:
        return cls(LiveFeatures(tables), model)

    @property
    def now(self) -> datetime:
        """O "agora" do mundo simulado: o fim dos dados."""
        return self.live.tables.end

    def scores_at(self, when: datetime) -> pl.DataFrame:
        """Nota de todas as contas num instante: account_id, score, risk e as features.

        Guarda os últimos resultados, porque o painel pede o mesmo instante várias vezes.
        """
        if when not in self._cache:
            features = self.live.all_at(when)
            scores = self.model.predict(features)
            self._cache[when] = features.with_columns(
                pl.Series("score", scores),
                pl.Series("risk", [self.model.level(float(s)) for s in scores]),
            ).sort("score", descending=True)
            while len(self._cache) > 8:
                self._cache.pop(next(iter(self._cache)))
        return self._cache[when]

    def alerts(self, when: datetime, limit: int = 30) -> list[dict[str, Any]]:
        """A fila do analista: as contas de maior nota, com o principal motivo de cada uma."""
        top = self.scores_at(when).filter(pl.col("risk") != "baixo").head(limit)
        reasons = self.model.reasons(top, top=1) if top.height else []
        return [
            {
                "account_id": int(row["account_id"]),
                "score": round(float(row["score"]), 4),
                "risk": row["risk"],
                "top_reason": why[0]["text"] if why else None,
                "med_claims_30d": int(row["med_claims_30d"]),
            }
            for row, why in zip(top.iter_rows(named=True), reasons, strict=True)
        ]

    def raw_score(self, account_id: int, at: datetime) -> float:
        """Só a nota, sem motivos (mais rápido). Conta que ainda não existia: nota 0."""
        features = self.live.at([account_id], at)
        return float(self.model.predict(features)[0]) if features.height else 0.0

    def score(self, account_id: int, at: datetime | None = None) -> dict[str, Any]:
        started = time.perf_counter()
        when = self.now if at is None else at
        features = self.live.at([account_id], when)
        if features.height == 0:
            raise AccountNotFoundError(account_id)
        score = float(self.model.predict(features)[0])
        risk = self.model.level(score)
        # conta tranquila não precisa de motivo: mostrar "pistas" ali só confundiria o analista
        reasons = [] if risk == "baixo" else self.model.reasons(features)[0]
        return {
            "account_id": account_id,
            "at": when,
            "score": round(score, 4),
            "risk": risk,
            "alert": score >= self.model.alert_threshold,
            "reasons": reasons,
            "latency_ms": round((time.perf_counter() - started) * 1000, 1),
        }
