from __future__ import annotations

import json
from pathlib import Path

from sentinela.simulator.cli import main


def test_cli_generates_dataset(tmp_path: Path) -> None:
    code = main(["--customers", "400", "--days", "20", "--name", "cli", "--out", str(tmp_path)])
    assert code == 0
    manifest = json.loads((tmp_path / "cli" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["config"]["population"]["n_customers"] == 400
    # drift do padrão (dia 120) foi ajustado para caber em 20 dias
    assert manifest["config"]["fraud"]["drift_start_day"] < 20
    assert manifest["stats"]["transactions"] > 0
