"""A rede de uma conta para o painel: de quem recebeu, para quem mandou e com quem divide
celular nos últimos 30 dias, com a nota de risco de cada vizinho."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import polars as pl

from sentinela.api.scorer import AccountNotFoundError, Scorer


def account_network(
    scorer: Scorer, account_id: int, when: datetime, top: int = 8, window_days: int = 30
) -> dict[str, Any]:
    """Nós e ligações da vizinhança da conta, prontos para desenhar."""
    tables = scorer.live.tables
    scores = scorer.scores_at(when)
    if scores.filter(pl.col("account_id") == account_id).height == 0:
        raise AccountNotFoundError(account_id)
    score_of = dict(zip(scores["account_id"], scores["score"], strict=True))
    risk_of = dict(zip(scores["account_id"], scores["risk"], strict=True))
    exchanges = set(
        tables.accounts.join(tables.customers, on="customer_id")
        .filter(pl.col("sector") == "corretora_cripto")["account_id"]
        .to_list()
    )

    recent = tables.transactions.filter(
        pl.col("ts").is_between(when - timedelta(days=window_days), when, closed="left")
    )
    edges: list[dict[str, Any]] = []
    roles: dict[int, str] = {account_id: "centro"}

    def add_pix(side: str, me: str, other: str) -> None:
        flows = (
            recent.filter(pl.col(me) == account_id)
            .group_by(other)
            .agg(pl.col("amount_brl").sum().alias("amount"), pl.len().alias("count"))
            .sort("amount", descending=True)
            .head(top)
        )
        for row in flows.iter_rows(named=True):
            neighbor = int(row[other])
            roles.setdefault(neighbor, side)
            src, dst = (neighbor, account_id) if side == "pagador" else (account_id, neighbor)
            edges.append(
                {
                    "source": src,
                    "target": dst,
                    "kind": "pix",
                    "amount": round(float(row["amount"]), 2),
                    "count": int(row["count"]),
                }
            )

    add_pix("pagador", "payee_account_id", "payer_account_id")
    add_pix("recebedor", "payer_account_id", "payee_account_id")

    links = tables.account_devices.filter(pl.col("linked_at") < when)
    devices = links.filter(pl.col("account_id") == account_id)["device_id"].implode()
    sharers = (
        links.filter(pl.col("device_id").is_in(devices) & (pl.col("account_id") != account_id))[
            "account_id"
        ]
        .unique()
        .sort()
        .head(top)
        .to_list()
    )
    for neighbor in sharers:
        roles.setdefault(int(neighbor), "aparelho")
        edges.append(
            {
                "source": account_id,
                "target": int(neighbor),
                "kind": "aparelho",
                "amount": 0.0,
                "count": 0,
            }
        )

    nodes = [
        {
            "id": node,
            "role": role,
            "is_exchange": node in exchanges,
            "score": round(float(score_of.get(node, 0.0)), 4),
            "risk": risk_of.get(node, "baixo"),
        }
        for node, role in roles.items()
    ]
    return {"account_id": account_id, "at": when, "nodes": nodes, "edges": edges}
