"""Desenho do caminho do dinheiro: vítima à esquerda, corretoras de cripto à direita."""

from __future__ import annotations

from typing import TYPE_CHECKING

import polars as pl

from sentinela.tracer.cascade import TraceResult

if TYPE_CHECKING:
    from matplotlib.axes import Axes


def _brl(value: float) -> str:
    """R$ 1.234 (o "\\$" evita que o matplotlib leia o cifrão como fórmula)."""
    return f"R\\$ {value:,.0f}".replace(",", ".")


def plot_trace(
    result: TraceResult,
    ax: Axes | None = None,
    title: str | None = None,
    edge_labels: bool | None = None,
) -> Axes:
    """Desenha a árvore do rastreamento, um nível por coluna.

    Cada caixa é uma conta: em vermelho, as que ainda têm dinheiro do golpe parado
    (bloqueável); em cinza, as corretoras de cripto, por onde o dinheiro saiu do sistema.
    Cada seta mostra quanto dinheiro rastreado passou entre as duas contas; em rastros com
    muitas setas, os valores ficam ocultos para não embaralhar (`edge_labels=True` força).
    """
    import matplotlib.pyplot as plt

    if ax is None:
        _, ax = plt.subplots(figsize=(11, 5))

    victims = result.seeds.select(
        pl.col("payer_account_id").alias("from_account"),
        pl.col("payee_account_id").alias("to_account"),
        pl.col("amount_brl").alias("traced_brl"),
        pl.lit(0, pl.Int16).alias("hop"),
    )
    flows = (
        pl.concat([victims, result.edges.select("from_account", "to_account", "traced_brl", "hop")])
        .group_by("from_account", "to_account")
        .agg(pl.col("traced_brl").sum(), pl.len().alias("n_pix"), pl.col("hop").min())
    )

    # coluna de cada conta = menor nível em que ela aparece
    level: dict[int, int] = {}
    for row in flows.sort("hop").iter_rows(named=True):
        level.setdefault(int(row["from_account"]), int(row["hop"]))
        level.setdefault(int(row["to_account"]), int(row["hop"]) + 1)
    columns: dict[int, list[int]] = {}
    for acc, lvl in sorted(level.items(), key=lambda kv: (kv[1], kv[0])):
        columns.setdefault(lvl, []).append(acc)
    pos: dict[int, tuple[float, float]] = {}
    for lvl, accs in columns.items():
        for i, acc in enumerate(accs):
            pos[acc] = (float(lvl), -(i - (len(accs) - 1) / 2))

    info = {r["account_id"]: r for r in result.accounts.iter_rows(named=True)}
    victim_ids = set(victims["from_account"].to_list())

    show_labels = flows.height <= 10 if edge_labels is None else edge_labels
    for row in flows.iter_rows(named=True):
        (x0, y0), (x1, y1) = pos[int(row["from_account"])], pos[int(row["to_account"])]
        ax.annotate(
            "",
            xy=(x1 - 0.18, y1),
            xytext=(x0 + 0.18, y0),
            arrowprops={"arrowstyle": "->", "color": "#7f8c8d", "lw": 1.2},
        )
        if show_labels:
            label = _brl(row["traced_brl"])
            if row["n_pix"] > 1:
                label += f" ({row['n_pix']} Pix)"
            ax.text(
                (x0 + x1) / 2,
                (y0 + y1) / 2 + 0.12,
                label,
                ha="center",
                fontsize=8,
                color="#34495e",
            )

    for acc, (x, y) in pos.items():
        meta = info.get(acc)
        if acc in victim_ids:
            color, text = "#2980b9", f"vítima\n{acc}"
        elif meta is not None and meta["is_exchange"]:
            color, text = "#95a5a6", f"cripto\n{acc}"
        elif meta is not None and meta["still_here_brl"] >= 1:
            color = "#e74c3c"
            text = f"{acc}\nparado: {_brl(meta['still_here_brl'])}"
        else:
            color, text = "#f39c12", f"{acc}\nrepassou tudo"
        ax.text(
            x,
            y,
            text,
            ha="center",
            va="center",
            fontsize=8,
            color="white",
            bbox={"boxstyle": "round,pad=0.4", "fc": color, "ec": "none"},
        )

    n_levels = max(columns) if columns else 0
    ax.set_xlim(-0.5, n_levels + 0.5)
    tallest = max((len(v) for v in columns.values()), default=1)
    ax.set_ylim(-tallest / 2 - 0.3, tallest / 2 + 0.3)
    ax.set_xticks(range(n_levels + 1), ["vítima"] + [f"nível {i}" for i in range(1, n_levels + 1)])
    ax.set_yticks([])
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    s = result.stats
    ax.set_title(
        title
        or f"Rastreado até {result.as_of:%d/%m %H:%M}: {_brl(s['blockable_brl'])} ainda "
        f"bloqueáveis de {_brl(s['stolen_brl'])}"
    )
    return ax
