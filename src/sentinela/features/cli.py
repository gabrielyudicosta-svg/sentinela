"""Linha de comando: `sentinela-features --data data/raw/small --out data/processed`."""

from __future__ import annotations

import argparse
import logging
import time
from collections.abc import Sequence
from pathlib import Path

import polars as pl

from sentinela.features.build import build_snapshots, load_tables

log = logging.getLogger("sentinela.features")


def main(argv: Sequence[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    p = argparse.ArgumentParser(
        prog="sentinela-features",
        description="Monta as fotos semanais de cada conta (features point-in-time + rótulo).",
    )
    p.add_argument(
        "--data", required=True, help="pasta gerada pelo simulador (ex.: data/raw/small)"
    )
    p.add_argument(
        "--out", default="data/processed", help="pasta de saída (padrão: data/processed)"
    )
    p.add_argument("--every-days", type=int, default=7, help="intervalo entre fotos, em dias")
    p.add_argument("--warmup-days", type=int, default=14, help="dias de histórico antes da 1ª foto")
    args = p.parse_args(argv)

    t0 = time.perf_counter()
    tables = load_tables(args.data)
    df = build_snapshots(tables, every_days=args.every_days, warmup_days=args.warmup_days)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{Path(args.data).name}_snapshots.parquet"
    df.write_parquet(path)
    log.info("pronto em %.1fs -> %s", time.perf_counter() - t0, path)
    log.info("  fotos (linhas)      %d", df.height)
    log.info("  datas de corte      %d", df["snapshot_at"].n_unique())
    log.info("  laranjas ativas     %d", int(df["is_mule"].sum()))
    log.info("  taxa de positivos   %.4f", df["is_mule"].cast(pl.Float64).mean())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
