"""Orquestra a simulação e monta as tabelas finais (observáveis e rótulos)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime, time
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
from numpy.typing import NDArray

from sentinela import __version__
from sentinela.simulator.config import SimConfig
from sentinela.simulator.fraud import NEVER, create_rings, generate_fraud
from sentinela.simulator.ledger import CATEGORIES, CHANNELS, INITIATIONS, Ledger
from sentinela.simulator.normal import generate_normal
from sentinela.simulator.population import (
    DAY,
    KEY_TYPES,
    KIND_NAMES,
    OS_NAMES,
    UFS,
    add_family_devices,
    build_contacts,
    build_pix_keys,
    build_population,
)

OBSERVABLE = (
    "customers",
    "accounts",
    "devices",
    "account_devices",
    "pix_keys",
    "transactions",
    "med_claims",
)
"""Tabelas que um banco teria. Os modelos só podem usar estas."""

LABELS = ("transaction_labels", "account_labels", "scams", "rings")
"""Gabarito do simulador. Fica em `labels/` e nunca entra como feature."""


@dataclass
class SimulationResult:
    config: SimConfig
    tables: dict[str, pl.DataFrame]
    labels: dict[str, pl.DataFrame]
    stats: dict[str, Any] = field(default_factory=dict)

    def write(self, out_dir: str | Path) -> Path:
        """Grava as tabelas em Parquet e um `manifest.json` com configuração e contagens."""
        root = Path(out_dir) / self.config.name
        (root / "labels").mkdir(parents=True, exist_ok=True)
        for name, df in self.tables.items():
            df.write_parquet(root / f"{name}.parquet")
        for name, df in self.labels.items():
            df.write_parquet(root / "labels" / f"{name}.parquet")
        manifest = {
            "sentinela_version": __version__,
            "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "config": self.config.model_dump(mode="json"),
            "stats": self.stats,
        }
        (root / "manifest.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        return root


def _to_datetime(start: datetime, seconds: NDArray[np.int64]) -> pl.Series:
    """Converte segundos desde o início em datetime local (sem fuso), em microssegundos."""
    base_us = int(start.replace(tzinfo=UTC).timestamp()) * 1_000_000
    return pl.Series(base_us + seconds.astype(np.int64) * 1_000_000).cast(pl.Datetime("us"))


def _nullable_ts(start: datetime, seconds: NDArray[np.int64]) -> pl.Series:
    series = _to_datetime(start, np.where(seconds == NEVER, 0, seconds))
    return pl.select(pl.when(pl.Series(seconds == NEVER)).then(None).otherwise(series)).to_series()


def simulate(cfg: SimConfig) -> SimulationResult:
    """Executa a simulação completa de forma determinística para a semente configurada."""
    rng = np.random.default_rng(cfg.seed)
    horizon = cfg.days * DAY
    start = datetime.combine(cfg.start_date, time())

    pop = build_population(cfg, rng)
    aux = np.random.default_rng([cfg.seed, 7])  # escolhas de aparelho, separadas do resto
    rings = create_rings(pop, cfg, rng, aux)
    fake_accounts = np.array(
        [m.account for r in rings for m in r.members if m.kind == "nova"], dtype=np.int64
    )
    contacts = build_contacts(pop, rng, cfg.population.n_contacts, exclude=fake_accounts)

    ledger = Ledger()
    generate_normal(pop, contacts, cfg, rng, ledger)
    fraud = generate_fraud(pop, rings, cfg, rng, ledger)
    add_family_devices(pop, contacts, aux, cfg.population.family_device_share, horizon)

    tx = ledger.finalize(horizon)
    # uma conta só movimenta depois de aberta
    valid = (pop.acc_opened[tx["payer"]] <= tx["ts"]) & (pop.acc_opened[tx["payee"]] <= tx["ts"])
    tx = {k: v[valid] for k, v in tx.items()}
    n_tx = int(tx["ts"].size)
    tx_id = np.arange(1, n_tx + 1, dtype=np.int64)

    # ----- tabelas observáveis -------------------------------------------------------
    ispb = np.array([b[0] for b in pop.banks])
    bank_name = np.array([b[1] for b in pop.banks])
    sector: list[str | None] = [
        "corretora_cripto" if ex else "concessionaria" if ut else None
        for ex, ut in zip(pop.cust_is_exchange.tolist(), pop.cust_is_utility.tolist(), strict=True)
    ]

    customers = pl.DataFrame(
        {
            "customer_id": np.arange(pop.n_customers, dtype=np.int64),
            "customer_type": np.array(KIND_NAMES)[pop.cust_kind],
            "age": pl.Series(pop.cust_age.astype(np.int32)).replace(-1, None),
            "uf": np.array(UFS)[pop.cust_uf],
            "monthly_income_brl": pop.cust_income,
            "sector": pl.Series(sector, dtype=pl.String),
            "customer_since": _to_datetime(start, pop.cust_since),
        }
    )
    accounts = pl.DataFrame(
        {
            "account_id": np.arange(pop.n_accounts, dtype=np.int64),
            "customer_id": pop.acc_customer,
            "ispb": ispb[pop.acc_bank],
            "bank_name": bank_name[pop.acc_bank],
            "opened_at": _to_datetime(start, pop.acc_opened),
            "is_primary": pop.acc_is_primary,
        }
    )
    devices = pl.DataFrame(
        {
            "device_id": np.arange(pop.n_devices, dtype=np.int64),
            "os": np.array(OS_NAMES)[pop.dev_os],
            "first_seen_at": _to_datetime(start, pop.dev_first_seen),
        }
    )
    account_devices = (
        pl.DataFrame(
            {
                "account_id": pop.link_account,
                "device_id": pop.link_device,
                "linked_at": _to_datetime(start, pop.link_ts),
            }
        )
        .unique(["account_id", "device_id"], keep="first")
        .sort(["account_id", "linked_at"])
    )
    keys = build_pix_keys(pop, rng)
    pix_keys = pl.DataFrame(
        {
            "key_id": np.arange(keys["account_id"].size, dtype=np.int64),
            "account_id": keys["account_id"],
            "key_type": np.array(KEY_TYPES)[keys["key_type"]],
            "created_at": _to_datetime(start, keys["created_at"].astype(np.int64)),
        }
    )
    transactions = (
        pl.DataFrame(
            {
                "tx_id": tx_id,
                "ts": _to_datetime(start, tx["ts"].astype(np.int64)),
                "payer_account_id": tx["payer"],
                "payee_account_id": tx["payee"],
                "amount_brl": tx["amount"],
                "initiation": np.array(INITIATIONS)[tx["initiation"]],
                "channel": np.array(CHANNELS)[tx["channel"]],
                "device_id": tx["device"],
            }
        )
        .with_columns(
            # identificador fim a fim no formato do Pix: E + ISPB + AAAAMMDDHHMM + 11 caracteres
            pl.concat_str(
                pl.lit("E"),
                pl.Series(ispb[pop.acc_bank[tx["payer"]]]),
                pl.col("ts").dt.strftime("%Y%m%d%H%M"),
                pl.col("tx_id").cast(pl.String).str.zfill(11),
            ).alias("e2e_id")
        )
        .select(
            [
                "tx_id",
                "e2e_id",
                "ts",
                "payer_account_id",
                "payee_account_id",
                "amount_brl",
                "initiation",
                "channel",
                "device_id",
            ]
        )
    )

    ref_to_idx = {int(r): i for i, r in enumerate(tx["ref"]) if r >= 0}
    claim_rows = [(ref_to_idx[r], ts) for r, ts in fraud.claims if r in ref_to_idx]
    claim_idx = np.array([c[0] for c in claim_rows], dtype=np.int64)
    claim_ts = np.array([c[1] for c in claim_rows], dtype=np.int64)
    med_claims = pl.DataFrame(
        {
            "claim_id": np.arange(1, claim_idx.size + 1, dtype=np.int64),
            "tx_id": tx_id[claim_idx],
            "claimed_at": _to_datetime(start, claim_ts),
            "claimant_account_id": tx["payer"][claim_idx],
            "amount_brl": tx["amount"][claim_idx],
            "reason": np.full(claim_idx.size, "golpe"),
        }
    ).sort("claimed_at")

    # ----- rótulos -----------------------------------------------------------------
    category = np.array(CATEGORIES)[tx["category"]]
    transaction_labels = pl.DataFrame(
        {
            "tx_id": tx_id,
            "category": category,
            "is_fraud": category == "golpe",
            "is_laundering": np.isin(category, ["lavagem", "saque_cripto"]),
            "scam_id": pl.Series(tx["scam_id"]).replace(-1, None),
            "hop": pl.Series(tx["hop"].astype(np.int16)).replace(-1, None),
        }
    )
    mules = [m for r in fraud.rings for m in r.members]
    mule_df = pl.DataFrame(
        {
            "account_id": np.array([m.account for m in mules], np.int64),
            "mule_kind": [m.kind for m in mules],
            "ring_id": np.array([m.ring_id for m in mules], np.int64),
            "role": [m.role for m in mules],
            "available_from": _to_datetime(
                start, np.array([m.available_from for m in mules], np.int64)
            ),
            "first_fraud_at": _nullable_ts(
                start, np.array([m.first_fraud_ts for m in mules], np.int64)
            ),
            "burned_at": _nullable_ts(start, np.array([m.burned_at for m in mules], np.int64)),
        }
    )
    account_labels = (
        accounts.select("account_id")
        .join(mule_df, on="account_id", how="left")
        .with_columns(pl.col("mule_kind").is_not_null().alias("is_mule"))
        .select(
            [
                "account_id",
                "is_mule",
                "mule_kind",
                "ring_id",
                "role",
                "available_from",
                "first_fraud_at",
                "burned_at",
            ]
        )
    )
    scam_rows = fraud.scams
    scams = pl.DataFrame(
        {
            "scam_id": [s["scam_id"] for s in scam_rows],
            "typology": [s["typology"] for s in scam_rows],
            "victim_account_id": [s["victim_account"] for s in scam_rows],
            "receiver_account_id": [s["receiver_account"] for s in scam_rows],
            "ring_id": [s["ring_id"] for s in scam_rows],
            "campaign_id": pl.Series([s["campaign_id"] for s in scam_rows]).replace(-1, None),
            "started_at": _to_datetime(
                start, np.array([s["start_offset"] for s in scam_rows], np.int64)
            ),
            "total_amount_brl": [s["total_amount"] for s in scam_rows],
            "n_victim_pix": [s["n_victim_pix"] for s in scam_rows],
            "laundering_levels": [s["levels"] for s in scam_rows],
            "after_drift": [s["after_drift"] for s in scam_rows],
            "med_claimed": [s["med_claimed"] for s in scam_rows],
        },
        schema_overrides={
            "scam_id": pl.Int64,
            "victim_account_id": pl.Int64,
            "receiver_account_id": pl.Int64,
            "ring_id": pl.Int64,
        },
    )
    rings_df = pl.DataFrame(
        {
            "ring_id": np.array([r.ring_id for r in fraud.rings], np.int64),
            "started_at": _to_datetime(start, np.array([r.start for r in fraud.rings], np.int64)),
            "n_members": [len(r.members) for r in fraud.rings],
            "n_devices": [len(r.devices) for r in fraud.rings],
        }
    )

    tables = {
        "customers": customers,
        "accounts": accounts,
        "devices": devices,
        "account_devices": account_devices,
        "pix_keys": pix_keys,
        "transactions": transactions,
        "med_claims": med_claims,
    }
    labels = {
        "transaction_labels": transaction_labels,
        "account_labels": account_labels,
        "scams": scams,
        "rings": rings_df,
    }
    n_fraud = int(transaction_labels["is_fraud"].sum())
    n_laund = int(transaction_labels["is_laundering"].sum())
    stats = {
        "customers": pop.n_customers,
        "accounts": pop.n_accounts,
        "devices": pop.n_devices,
        "transactions": n_tx,
        "fraud_tx": n_fraud,
        "laundering_tx": n_laund,
        "illicit_tx_share": round((n_fraud + n_laund) / max(n_tx, 1), 5),
        "scams": len(scam_rows),
        "scams_skipped_no_mule": fraud.skipped,
        "rings": len(fraud.rings),
        "mule_accounts": len(mules),
        "med_claims": int(claim_idx.size),
        "fraud_amount_brl": round(float(tx["amount"][category == "golpe"].sum()), 2),
    }
    return SimulationResult(config=cfg, tables=tables, labels=labels, stats=stats)
