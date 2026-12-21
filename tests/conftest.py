from __future__ import annotations

import pytest

from sentinela.simulator import SimConfig, SimulationResult, simulate


@pytest.fixture(scope="session")
def tiny_config() -> SimConfig:
    return SimConfig.model_validate(
        {
            "name": "tiny",
            "seed": 7,
            "days": 45,
            "population": {"n_customers": 1500},
            "fraud": {"drift_start_day": 30, "scams_per_day_per_10k": 3.0},
        }
    )


@pytest.fixture(scope="session")
def tiny_result(tiny_config: SimConfig) -> SimulationResult:
    return simulate(tiny_config)
