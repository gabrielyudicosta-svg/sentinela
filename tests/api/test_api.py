"""A API precisa dar a mesma nota das fotos semanais, explicar e decidir o Pix."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import polars as pl
import pytest
from fastapi.testclient import TestClient
from polars.testing import assert_frame_equal

from sentinela.api import Scorer, create_app
from sentinela.features import FEATURES, build_snapshots, load_tables
from sentinela.features.build import Tables
from sentinela.features.live import LiveFeatures
from sentinela.models.risk import RiskModel, fit_risk_model, main
from sentinela.simulator import SimulationResult


@pytest.fixture(scope="module")
def tables(tiny_result: SimulationResult, tmp_path_factory: pytest.TempPathFactory) -> Tables:
    return load_tables(tiny_result.write(tmp_path_factory.mktemp("raw")))


@pytest.fixture(scope="module")
def snapshots(tables: Tables) -> pl.DataFrame:
    return build_snapshots(tables)


@pytest.fixture(scope="module")
def model(snapshots: pl.DataFrame) -> RiskModel:
    return fit_risk_model(snapshots, num_boost_round=50)


@pytest.fixture(scope="module")
def client(tables: Tables, model: RiskModel) -> TestClient:
    scorer = Scorer.from_objects(tables, model)
    return TestClient(create_app(lambda: scorer))


def test_live_matches_snapshots(tables: Tables, snapshots: pl.DataFrame) -> None:
    cut = snapshots["snapshot_at"].unique().sort()[-1]
    weekly = snapshots.filter(pl.col("snapshot_at") == cut)
    ids = [*weekly.filter("is_mule")["account_id"].head(5), *weekly["account_id"].head(5)]
    live = LiveFeatures(tables).at(ids, cut).sort("account_id")
    expected = weekly.filter(pl.col("account_id").is_in(ids)).select("account_id", *FEATURES)
    assert live.height == len(set(ids))
    # mesma conta, mesmos valores (tolerância mínima para a ordem das somas de ponto flutuante)
    assert_frame_equal(live, expected.sort("account_id"), check_dtypes=False)


def test_model_saves_and_loads(model: RiskModel, snapshots: pl.DataFrame, tmp_path: Path) -> None:
    again = RiskModel.load(model.save(tmp_path))
    sample = snapshots.head(20)
    assert (again.predict(sample) == model.predict(sample)).all()
    assert again.alert_threshold == model.alert_threshold > again.watch_threshold


def test_cli_trains_and_saves(snapshots: pl.DataFrame, tmp_path: Path) -> None:
    snapshots.write_parquet(tmp_path / "snaps.parquet")
    main(["--snapshots", str(tmp_path / "snaps.parquet"), "--out", str(tmp_path / "m")])
    assert (tmp_path / "m" / "model.txt").exists()
    assert (tmp_path / "m" / "meta.json").exists()


def test_health(client: TestClient) -> None:
    body = client.get("/health").json()
    assert body["status"] == "ok"
    assert 0 < body["alert_threshold"] < 1


def test_mule_scores_higher_and_has_reasons(
    client: TestClient, snapshots: pl.DataFrame, model: RiskModel
) -> None:
    last = snapshots.filter(pl.col("snapshot_at") == snapshots["snapshot_at"].max())
    scored = last.with_columns(pl.Series("s", model.predict(last))).sort("s", descending=True)
    top = scored.row(0, named=True)
    body = client.get(f"/accounts/{top['account_id']}/risk", params={"at": str(top["snapshot_at"])})
    assert body.status_code == 200
    data = body.json()
    assert data["score"] == pytest.approx(top["s"], abs=1e-3)
    assert data["risk"] == "alto" and data["alert"]
    assert data["reasons"] and all(r["contribution"] > 0 for r in data["reasons"])
    assert isinstance(data["reasons"][0]["text"], str)


def test_pix_decision(client: TestClient, snapshots: pl.DataFrame, model: RiskModel) -> None:
    last = snapshots.filter(pl.col("snapshot_at") == snapshots["snapshot_at"].max())
    scored = last.with_columns(pl.Series("s", model.predict(last))).sort("s")
    calm, risky = scored.row(0, named=True), scored.row(-1, named=True)
    for row, expected in [(calm, "liberar"), (risky, "segurar_para_revisao")]:
        pix = {
            "payer_account_id": 1,
            "payee_account_id": row["account_id"],
            "amount_brl": 500.0,
            "ts": str(row["snapshot_at"]),
        }
        body = client.post("/pix", json=pix).json()
        assert body["decision"] == expected
        assert bool(body["payee"]["reasons"]) == (expected != "liberar")


def test_unknown_account_is_404(client: TestClient, tables: Tables) -> None:
    assert client.get("/accounts/999999999/risk").status_code == 404
    newest = tables.accounts.sort("opened_at").row(-1, named=True)
    before_opening = str(newest["opened_at"] - timedelta(days=1))
    url = f"/accounts/{newest['account_id']}/risk"
    assert client.get(url, params={"at": before_opening}).status_code == 404


def test_bad_pix_is_rejected(client: TestClient) -> None:
    pix = {"payer_account_id": 1, "payee_account_id": 2, "amount_brl": -5}
    assert client.post("/pix", json=pix).status_code == 422


def test_alert_queue_is_sorted_and_explained(client: TestClient, snapshots: pl.DataFrame) -> None:
    when = str(snapshots["snapshot_at"].max())
    body = client.get("/alerts", params={"at": when, "limit": 10}).json()
    scores = [a["score"] for a in body["alerts"]]
    assert scores == sorted(scores, reverse=True)
    assert 0 < len(scores) <= 10
    assert all(a["risk"] != "baixo" and a["top_reason"] for a in body["alerts"])


def test_network_of_an_account(client: TestClient, tables: Tables) -> None:
    busiest = tables.transactions.group_by("payee_account_id").len().sort("len").row(-1)[0]
    body = client.get(f"/accounts/{busiest}/network").json()
    roles = {n["role"] for n in body["nodes"]}
    assert "centro" in roles and "pagador" in roles
    ids = {n["id"] for n in body["nodes"]}
    assert all(e["source"] in ids and e["target"] in ids for e in body["edges"])
    assert client.get("/accounts/999999999/network").status_code == 404


def test_panel_page_is_served(client: TestClient) -> None:
    page = client.get("/painel")
    assert page.status_code == 200
    assert "Painel do analista" in page.text
