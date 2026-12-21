"""O dossiê precisa trazer evidências verificáveis e recusar texto da IA com fatos inventados."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import polars as pl
import pytest
from fastapi.testclient import TestClient

from sentinela.api import Scorer, create_app
from sentinela.api.main import load_dotenv
from sentinela.case import CaseBuilder, CaseFile, check_report, gemini_complete, write_report
from sentinela.case.writer import pick_flash_model
from sentinela.features import build_snapshots, load_tables
from sentinela.models.risk import fit_risk_model
from sentinela.simulator import SimulationResult


@pytest.fixture(scope="module")
def scorer(tiny_result: SimulationResult, tmp_path_factory: pytest.TempPathFactory) -> Scorer:
    tables = load_tables(tiny_result.write(tmp_path_factory.mktemp("raw")))
    model = fit_risk_model(build_snapshots(tables), num_boost_round=50)
    return Scorer.from_objects(tables, model)


@pytest.fixture(scope="module")
def claimed_case(scorer: Scorer) -> CaseFile:
    """O caso da conta que mais recebeu contestações, logo depois da última delas."""
    t = scorer.live.tables
    claims = t.med_claims.join(t.transactions.select("tx_id", "payee_account_id"), on="tx_id")
    top = claims.group_by("payee_account_id").agg(pl.len(), pl.col("claimed_at").max())
    row = top.sort("len", descending=True).row(0, named=True)
    return CaseBuilder(scorer).build(
        row["payee_account_id"], row["claimed_at"] + timedelta(hours=1)
    )


def _ai_copying_evidence(case: CaseFile) -> str:
    lines = [f"- {e.text} [{e.id}]" for e in case.evidence]
    return "## Resumo\n\nConta em análise [E1].\n\n## Evidências\n\n" + "\n".join(lines)


def test_case_has_checkable_evidence(claimed_case: CaseFile) -> None:
    topics = [e.topic for e in claimed_case.evidence]
    assert topics[0] == "nota"
    assert "med" in topics and "rastro" in topics
    assert [e.id for e in claimed_case.evidence] == [
        f"E{i}" for i in range(1, len(claimed_case.evidence) + 1)
    ]
    assert claimed_case.linked_accounts
    assert claimed_case.account_id not in claimed_case.linked_accounts


def test_template_report_passes_its_own_check(claimed_case: CaseFile) -> None:
    report = write_report(claimed_case)
    assert report.source == "modelo_pronto"
    assert check_report(report.text, claimed_case) == []
    for e in claimed_case.evidence:
        assert f"[{e.id}]" in report.text


def test_faithful_ai_text_is_accepted(claimed_case: CaseFile) -> None:
    report = write_report(claimed_case, lambda system, prompt: _ai_copying_evidence(claimed_case))
    assert report.source == "ia"
    assert report.problems == []


def test_invented_number_is_rejected(claimed_case: CaseFile) -> None:
    text = _ai_copying_evidence(claimed_case) + "\nA conta movimentou R$ 98.765,43 [E1]."
    report = write_report(claimed_case, lambda system, prompt: text)
    assert report.source == "modelo_pronto"
    assert any("98765,43" in p for p in report.problems)


def test_invented_citation_is_rejected(claimed_case: CaseFile) -> None:
    text = _ai_copying_evidence(claimed_case) + "\nOutro fato [E99]."
    report = write_report(claimed_case, lambda system, prompt: text)
    assert report.source == "modelo_pronto"
    assert any("[E99]" in p for p in report.problems)


def test_ai_failure_falls_back_to_template(claimed_case: CaseFile) -> None:
    def broken(system: str, prompt: str) -> str:
        raise RuntimeError("cota esgotada")

    report = write_report(claimed_case, broken)
    assert report.source == "modelo_pronto"
    assert "cota esgotada" in report.problems[0]


def test_prompt_carries_only_the_evidence(claimed_case: CaseFile) -> None:
    seen: dict[str, str] = {}

    def spy(system: str, prompt: str) -> str:
        seen["system"], seen["prompt"] = system, prompt
        return _ai_copying_evidence(claimed_case)

    write_report(claimed_case, spy)
    assert "SOMENTE as evidências" in seen["system"]
    for e in claimed_case.evidence:
        assert f"[{e.id}] {e.text}" in seen["prompt"]


def test_case_endpoint(scorer: Scorer, claimed_case: CaseFile) -> None:
    params = {"at": claimed_case.at.isoformat()}
    url = f"/accounts/{claimed_case.account_id}/case"

    plain = TestClient(create_app(lambda: scorer)).get(url, params=params).json()
    assert plain["report_source"] == "modelo_pronto"
    assert len(plain["evidence"]) == len(claimed_case.evidence)

    def ai(system: str, prompt: str) -> str:
        return _ai_copying_evidence(claimed_case)

    with_ai = TestClient(create_app(lambda: scorer, get_complete=lambda: ai))
    assert with_ai.get(url, params=params).json()["report_source"] == "ia"
    assert with_ai.get("/accounts/999999999/case").status_code == 404


def test_no_key_means_no_ai(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert gemini_complete() is None


def test_dotenv_does_not_override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = tmp_path / ".env"
    env.write_text("# comentário\nSENTINELA_X=do_arquivo\nSENTINELA_Y='aspas'\n", encoding="utf-8")
    monkeypatch.setenv("SENTINELA_X", "do_ambiente")
    monkeypatch.delenv("SENTINELA_Y", raising=False)
    load_dotenv(env)
    import os

    assert os.environ["SENTINELA_X"] == "do_ambiente"
    assert os.environ["SENTINELA_Y"] == "aspas"
    monkeypatch.delenv("SENTINELA_Y")


def test_picks_latest_stable_flash_model() -> None:
    names = [
        "models/gemini-2.5-flash",
        "models/gemini-3.5-flash",
        "models/gemini-3.5-flash-lite",
        "models/gemini-3.8-flash-preview-11-2026",
        "models/gemini-3.5-pro",
        "models/text-embedding-004",
    ]
    assert pick_flash_model(names) == "gemini-3.5-flash"
    assert pick_flash_model(["models/gemini-3.5-pro"]) is None
