"""Linha de comando: `sentinela-sim --config configs/sim_small.yaml --out data/raw`."""

from __future__ import annotations

import argparse
import logging
import time
from collections.abc import Sequence

from sentinela.simulator.config import SimConfig, load_config
from sentinela.simulator.engine import simulate

log = logging.getLogger("sentinela.simulator")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="sentinela-sim",
        description="Gera um conjunto sintético de transações Pix com golpes e contas laranja.",
    )
    p.add_argument("--config", help="arquivo YAML de configuração (padrão: valores do código)")
    p.add_argument("--out", default="data/raw", help="pasta de saída (padrão: data/raw)")
    p.add_argument("--name", help="sobrescreve o nome da execução (subpasta de saída)")
    p.add_argument("--seed", type=int, help="sobrescreve a semente aleatória")
    p.add_argument("--customers", type=int, help="sobrescreve o número de clientes")
    p.add_argument("--days", type=int, help="sobrescreve a duração em dias")
    return p


def resolve_config(args: argparse.Namespace) -> SimConfig:
    cfg = load_config(args.config) if args.config else SimConfig()
    data = cfg.model_dump()
    if args.name:
        data["name"] = args.name
    if args.seed is not None:
        data["seed"] = args.seed
    if args.days is not None:
        data["days"] = args.days
        drift = data["fraud"]["drift_start_day"]
        if drift is not None and drift >= args.days:
            data["fraud"]["drift_start_day"] = int(args.days * 2 / 3)
    if args.customers is not None:
        data["population"]["n_customers"] = args.customers
    return SimConfig.model_validate(data)


def main(argv: Sequence[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = build_parser().parse_args(argv)
    cfg = resolve_config(args)
    log.info(
        "simulando '%s': %d clientes, %d dias, semente %d",
        cfg.name,
        cfg.population.n_customers,
        cfg.days,
        cfg.seed,
    )
    t0 = time.perf_counter()
    result = simulate(cfg)
    root = result.write(args.out)
    log.info("pronto em %.1fs -> %s", time.perf_counter() - t0, root)
    for key, value in result.stats.items():
        log.info("  %-18s %s", key, value)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
