"""Fotos semanais de cada conta, com features calculadas sem olhar o futuro.

Para cada data de corte S (uma "foto"), cada feature usa apenas eventos anteriores a S:
transações com `ts < S`, contestações com `claimed_at < S` e vínculos de aparelho com
`linked_at < S`. O teste `test_features_ignore_the_future` garante isso: apagar tudo o que
acontece depois de S não muda nenhuma feature da foto S.

O rótulo de cada foto diz se a conta era uma laranja em atividade naquele momento:
já disponível para a quadrilha (`available_from <= S`) e ainda não descartada
(`burned_at` posterior a S ou nulo).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import polars as pl

ID_COLUMNS = ("snapshot_at", "account_id")
LABEL_COLUMNS = ("is_mule", "mule_kind", "ring_id", "used_before_snapshot", "after_drift")

FEATURES = (
    # entradas de dinheiro
    "in_n_7d",
    "in_n_30d",
    "in_amount_7d",
    "in_amount_30d",
    "in_payers_30d",
    "new_payer_share_30d",
    # velocidade de passagem
    "fast_out_n_30d",
    "fast_out_share_30d",
    # saídas de dinheiro
    "out_n_7d",
    "out_n_30d",
    "out_amount_30d",
    "out_in_ratio_30d",
    "crypto_out_share_30d",
    "out_devices_30d",
    # perfil da conta e do cliente
    "account_age_days",
    "is_pj",
    "is_mei",
    "monthly_income_brl",
    "in_amount_30d_over_income",
    # aparelhos
    "devices_linked",
    "new_device_7d",
    "device_max_accounts",
    # contestações no MED
    "med_claims_30d",
)
"""Colunas que os modelos podem usar. A idade do titular fica de fora de propósito
(ver `docs/features.md`): o modelo não deve punir um grupo de pessoas."""

FAST_MINUTES = 30


@dataclass(frozen=True)
class Tables:
    transactions: pl.DataFrame
    accounts: pl.DataFrame
    customers: pl.DataFrame
    account_devices: pl.DataFrame
    med_claims: pl.DataFrame
    account_labels: pl.DataFrame
    start: datetime
    end: datetime
    drift_at: datetime | None


def load_tables(data_dir: str | Path) -> Tables:
    """Lê uma pasta gerada pelo simulador (ex.: `data/raw/small`)."""
    import json

    root = Path(data_dir)
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    cfg = manifest["config"]
    start = datetime.fromisoformat(cfg["start_date"])
    drift_day = cfg["fraud"]["drift_start_day"]
    return Tables(
        transactions=pl.read_parquet(root / "transactions.parquet"),
        accounts=pl.read_parquet(root / "accounts.parquet"),
        customers=pl.read_parquet(root / "customers.parquet"),
        account_devices=pl.read_parquet(root / "account_devices.parquet"),
        med_claims=pl.read_parquet(root / "med_claims.parquet"),
        account_labels=pl.read_parquet(root / "labels" / "account_labels.parquet"),
        start=start,
        end=start + timedelta(days=cfg["days"]),
        drift_at=None if drift_day is None else start + timedelta(days=drift_day),
    )


def snapshot_dates(
    start: datetime, end: datetime, every_days: int, warmup_days: int
) -> list[datetime]:
    """Datas de corte: a primeira depois do aquecimento, depois a cada `every_days`."""
    dates = []
    current = start + timedelta(days=warmup_days)
    while current < end:
        dates.append(current)
        current += timedelta(days=every_days)
    return dates


def _incoming_events(t: Tables) -> pl.DataFrame:
    """Uma linha por dinheiro recebido, com a próxima saída da mesma conta."""
    tx = t.transactions
    incoming = (
        tx.select(
            pl.col("payee_account_id").alias("account_id"),
            pl.col("payer_account_id").alias("payer"),
            "ts",
            "amount_brl",
        )
        .sort("ts")
        .with_columns(
            # primeira vez que este pagador manda dinheiro para esta conta?
            (pl.col("ts").rank("ordinal").over("account_id", "payer") == 1).alias("new_payer")
        )
    )
    outgoing = tx.select(
        pl.col("payer_account_id").alias("account_id"), pl.col("ts").alias("next_out_ts")
    ).sort("next_out_ts")
    return incoming.join_asof(
        outgoing,
        left_on="ts",
        right_on="next_out_ts",
        by="account_id",
        strategy="forward",
        check_sortedness=False,
    )


def _outgoing_events(t: Tables) -> pl.DataFrame:
    exchanges = (
        t.accounts.join(t.customers, on="customer_id")
        .filter(pl.col("sector") == "corretora_cripto")
        .select("account_id")
    )
    return t.transactions.select(
        pl.col("payer_account_id").alias("account_id"),
        "ts",
        "amount_brl",
        "device_id",
        pl.col("payee_account_id").is_in(exchanges["account_id"].implode()).alias("to_crypto"),
    )


def _claims_by_receiver(t: Tables) -> pl.DataFrame:
    return t.med_claims.join(
        t.transactions.select("tx_id", pl.col("payee_account_id").alias("account_id")), on="tx_id"
    ).select("account_id", "claimed_at")


def _static_columns(t: Tables) -> pl.DataFrame:
    """O que não muda com o tempo: abertura da conta, tipo de cliente e renda."""
    return t.accounts.join(t.customers, on="customer_id").select(
        "account_id",
        "opened_at",
        (pl.col("customer_type") == "PJ").cast(pl.Int8).alias("is_pj"),
        (pl.col("customer_type") == "MEI").cast(pl.Int8).alias("is_mei"),
        "monthly_income_brl",
    )


def _features_at(
    snap: datetime,
    t: Tables,
    incoming: pl.DataFrame,
    outgoing: pl.DataFrame,
    claims: pl.DataFrame,
    static: pl.DataFrame,
) -> pl.DataFrame:
    d7, d30 = snap - timedelta(days=7), snap - timedelta(days=30)
    fast = timedelta(minutes=FAST_MINUTES)

    inc = incoming.filter((pl.col("ts") >= d30) & (pl.col("ts") < snap))
    # a saída só "conta" se já tinha acontecido na data da foto
    is_fast = (
        pl.col("next_out_ts").is_not_null()
        & (pl.col("next_out_ts") < snap)
        & (pl.col("next_out_ts") - pl.col("ts") <= fast)
    )
    in_feats = inc.group_by("account_id").agg(
        (pl.col("ts") >= d7).sum().alias("in_n_7d"),
        pl.len().alias("in_n_30d"),
        pl.col("amount_brl").filter(pl.col("ts") >= d7).sum().alias("in_amount_7d"),
        pl.col("amount_brl").sum().alias("in_amount_30d"),
        pl.col("payer").n_unique().alias("in_payers_30d"),
        pl.col("new_payer").mean().alias("new_payer_share_30d"),
        is_fast.sum().alias("fast_out_n_30d"),
        is_fast.mean().alias("fast_out_share_30d"),
    )

    out = outgoing.filter((pl.col("ts") >= d30) & (pl.col("ts") < snap))
    out_feats = out.group_by("account_id").agg(
        (pl.col("ts") >= d7).sum().alias("out_n_7d"),
        pl.len().alias("out_n_30d"),
        pl.col("amount_brl").sum().alias("out_amount_30d"),
        (pl.col("amount_brl").filter(pl.col("to_crypto")).sum() / pl.col("amount_brl").sum()).alias(
            "crypto_out_share_30d"
        ),
        pl.col("device_id").n_unique().alias("out_devices_30d"),
    )

    links = t.account_devices.filter(pl.col("linked_at") < snap)
    accounts_per_device = links.group_by("device_id").agg(
        pl.col("account_id").n_unique().alias("accounts_on_device")
    )
    device_feats = (
        links.join(accounts_per_device, on="device_id")
        .group_by("account_id")
        .agg(
            pl.col("device_id").n_unique().alias("devices_linked"),
            (pl.col("linked_at") >= d7).any().cast(pl.Int8).alias("new_device_7d"),
            pl.col("accounts_on_device").max().alias("device_max_accounts"),
        )
    )

    claim_feats = (
        claims.filter((pl.col("claimed_at") >= d30) & (pl.col("claimed_at") < snap))
        .group_by("account_id")
        .agg(pl.len().alias("med_claims_30d"))
    )

    base = static.filter(pl.col("opened_at") < snap).with_columns(
        pl.lit(snap).cast(pl.Datetime("us")).alias("snapshot_at"),
        ((pl.lit(snap) - pl.col("opened_at")).dt.total_hours() / 24).alias("account_age_days"),
    )
    df = (
        base.join(in_feats, on="account_id", how="left")
        .join(out_feats, on="account_id", how="left")
        .join(device_feats, on="account_id", how="left")
        .join(claim_feats, on="account_id", how="left")
        # conta sem nenhuma entrada, saída ou contestação na janela: contagens e frações = 0
        .fill_null(0)
        .with_columns(
            (pl.col("out_amount_30d") / (pl.col("in_amount_30d") + 1.0)).alias("out_in_ratio_30d"),
            (pl.col("in_amount_30d") / (pl.col("monthly_income_brl") + 1.0)).alias(
                "in_amount_30d_over_income"
            ),
        )
    )
    return df


def _attach_labels(df: pl.DataFrame, t: Tables) -> pl.DataFrame:
    labels = t.account_labels.select(
        "account_id", "mule_kind", "ring_id", "available_from", "first_fraud_at", "burned_at"
    )
    snap = pl.col("snapshot_at")
    active = (
        pl.col("mule_kind").is_not_null()
        & (pl.col("available_from") <= snap)
        & (pl.col("burned_at").is_null() | (pl.col("burned_at") > snap))
    )
    drift = pl.lit(False) if t.drift_at is None else snap >= pl.lit(t.drift_at)
    # conta laranja já descartada (bloqueada ou abandonada) não entra mais na fila de análise
    burned = pl.col("burned_at").is_not_null() & (pl.col("burned_at") <= snap)
    return (
        df.join(labels, on="account_id", how="left")
        .filter(~burned)
        .with_columns(
            active.alias("is_mule"),
            (
                active & pl.col("first_fraud_at").is_not_null() & (pl.col("first_fraud_at") < snap)
            ).alias("used_before_snapshot"),
            drift.alias("after_drift"),
        )
        .with_columns(
            pl.when(pl.col("is_mule")).then(pl.col("mule_kind")).alias("mule_kind"),
            pl.when(pl.col("is_mule")).then(pl.col("ring_id")).alias("ring_id"),
        )
    )


def build_snapshots(
    tables: Tables, every_days: int = 7, warmup_days: int = 14, with_labels: bool = True
) -> pl.DataFrame:
    """Monta a tabela de fotos: uma linha por conta e por data de corte."""
    incoming = _incoming_events(tables)
    outgoing = _outgoing_events(tables)
    claims = _claims_by_receiver(tables)
    static = _static_columns(tables)
    frames = [
        _features_at(snap, tables, incoming, outgoing, claims, static)
        for snap in snapshot_dates(tables.start, tables.end, every_days, warmup_days)
    ]
    df = pl.concat(frames, how="vertical").select(*ID_COLUMNS, *FEATURES)
    if with_labels:
        df = _attach_labels(df, tables).select(*ID_COLUMNS, *FEATURES, *LABEL_COLUMNS)
    return df.sort(list(ID_COLUMNS))
