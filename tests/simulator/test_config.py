from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from sentinela.simulator.config import SimConfig, load_config

CONFIGS = Path(__file__).resolve().parents[2] / "configs"


def test_defaults_are_valid() -> None:
    cfg = SimConfig()
    assert cfg.days == 180
    assert (
        cfg.fraud.tactics_after_drift.max_transfer_brl
        < cfg.fraud.tactics_before_drift.max_transfer_brl
    )


@pytest.mark.parametrize("name", ["sim_small.yaml", "sim_default.yaml"])
def test_shipped_configs_load(name: str) -> None:
    cfg = load_config(CONFIGS / name)
    assert cfg.population.n_customers > 0


def test_customer_shares_must_sum_to_one() -> None:
    with pytest.raises(ValidationError, match="somar 1"):
        SimConfig.model_validate(
            {"population": {"share_pf": 0.9, "share_mei": 0.1, "share_pj": 0.1}}
        )


def test_drift_must_fall_inside_window() -> None:
    with pytest.raises(ValidationError, match="drift_start_day"):
        SimConfig.model_validate({"days": 30, "fraud": {"drift_start_day": 30}})


def test_unknown_typology_is_rejected() -> None:
    with pytest.raises(ValidationError, match="tipologias desconhecidas"):
        SimConfig.model_validate({"fraud": {"typology_weights": {"boleto_falso": 1.0}}})


def test_unknown_field_is_rejected() -> None:
    with pytest.raises(ValidationError):
        SimConfig.model_validate({"populacao": {}})
