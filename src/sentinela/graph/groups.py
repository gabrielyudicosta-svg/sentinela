"""Encontra grupos de contas que agem juntas, a partir de uma foto semanal.

1. **Contas de interesse:** repassam dinheiro rápido com frequência, dividem aparelho com
   3 ou mais contas, ou receberam contestação no MED.
2. **Rede:** entre as contas de interesse, liga as que dividem um aparelho e as que
   trocaram Pix nos últimos 30 dias, sempre com dados anteriores à data da foto.
3. **Grupos:** o algoritmo de Louvain separa a rede em comunidades, ou seja, conjuntos de
   contas mais ligadas entre si do que com o resto.
4. **Ranking:** famílias também dividem aparelho, mas quase não repassam dinheiro na hora.
   Quadrilhas dividem aparelho e fazem o dinheiro circular rápido entre os membros.
   Os grupos são ordenados pela velocidade média de repasse dos membros.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import combinations
from typing import TYPE_CHECKING

import networkx as nx
import polars as pl

if TYPE_CHECKING:
    from matplotlib.axes import Axes


@dataclass
class GroupResult:
    groups: pl.DataFrame
    """Um grupo por linha, do mais suspeito para o menos, com a lista de contas."""
    graph: nx.Graph
    """A rede completa das contas de interesse."""
    as_of: datetime


def _interest(snapshot: pl.DataFrame) -> pl.DataFrame:
    return snapshot.filter(
        ((pl.col("fast_out_share_30d") >= 0.2) & (pl.col("fast_out_n_30d") >= 3))
        | (pl.col("device_max_accounts") >= 3)
        | (pl.col("med_claims_30d") > 0)
    )


def find_groups(
    snapshot: pl.DataFrame,
    account_devices: pl.DataFrame,
    transactions: pl.DataFrame,
    min_size: int = 3,
    seed: int = 0,
) -> GroupResult:
    """Monta a rede de uma foto (uma única `snapshot_at`) e devolve os grupos ranqueados."""
    dates = snapshot["snapshot_at"].unique()
    if dates.len() != 1:
        raise ValueError("use as fotos de uma única data de corte (filtre por snapshot_at)")
    as_of: datetime = dates[0]
    interest = _interest(snapshot)
    ids = set(interest["account_id"].to_list())

    graph: nx.Graph = nx.Graph()
    graph.add_nodes_from(ids)

    links = account_devices.filter(
        (pl.col("linked_at") < as_of) & pl.col("account_id").is_in(list(ids))
    )
    for (_device,), part in links.group_by(["device_id"]):
        for a, b in combinations(sorted(set(part["account_id"].to_list())), 2):
            graph.add_edge(a, b, kind="aparelho")

    pix = (
        transactions.filter(
            (pl.col("ts") < as_of)
            & (pl.col("ts") >= as_of - timedelta(days=30))
            & pl.col("payer_account_id").is_in(list(ids))
            & pl.col("payee_account_id").is_in(list(ids))
        )
        .select("payer_account_id", "payee_account_id")
        .unique()
    )
    for a, b in pix.iter_rows():
        if not graph.has_edge(a, b):
            graph.add_edge(a, b, kind="pix")

    graph.remove_nodes_from([n for n, degree in list(graph.degree()) if degree == 0])
    communities = [
        sorted(c) for c in nx.community.louvain_communities(graph, seed=seed) if len(c) >= min_size
    ]

    rows = []
    for members in communities:
        stats = (
            interest.filter(pl.col("account_id").is_in(members))
            .select(
                pl.col("fast_out_share_30d").mean().alias("rapido"),
                (pl.col("device_max_accounts") >= 3).mean().alias("aparelho"),
                pl.col("account_age_days").median().alias("idade"),
                pl.col("med_claims_30d").sum().alias("contestacoes"),
            )
            .row(0, named=True)
        )
        edges = graph.subgraph(members).edges(data=True)
        device_edges = sum(1 for *_, d in edges if d["kind"] == "aparelho")
        rows.append(
            {
                "contas": len(members),
                "repasse_rapido_medio": stats["rapido"],
                "dividem_aparelho": stats["aparelho"],
                "idade_mediana_dias": stats["idade"],
                "contestacoes_30d": stats["contestacoes"],
                "ligacoes_aparelho": device_edges,
                "ligacoes_pix": len(edges) - device_edges,
                "membros": members,
            }
        )
    groups = (
        pl.DataFrame(
            rows,
            schema={
                "contas": pl.Int64,
                "repasse_rapido_medio": pl.Float64,
                "dividem_aparelho": pl.Float64,
                "idade_mediana_dias": pl.Float64,
                "contestacoes_30d": pl.Int64,
                "ligacoes_aparelho": pl.Int64,
                "ligacoes_pix": pl.Int64,
                "membros": pl.List(pl.Int64),
            },
        )
        .sort("repasse_rapido_medio", descending=True)
        .with_row_index("grupo", offset=1)
    )
    return GroupResult(groups=groups, graph=graph, as_of=as_of)


def plot_group(result: GroupResult, grupo: int, ax: Axes | None = None) -> Axes:
    """Desenha um grupo: linhas cheias = Pix entre as contas, tracejadas = mesmo aparelho."""
    import matplotlib.pyplot as plt

    if ax is None:
        _, ax = plt.subplots(figsize=(7, 5))
    row = result.groups.filter(pl.col("grupo") == grupo).row(0, named=True)
    sub = result.graph.subgraph(row["membros"])
    pos = nx.spring_layout(sub, seed=0)
    pix = [(a, b) for a, b, d in sub.edges(data=True) if d["kind"] == "pix"]
    dev = [(a, b) for a, b, d in sub.edges(data=True) if d["kind"] == "aparelho"]
    nx.draw_networkx_edges(sub, pos, edgelist=pix, ax=ax, edge_color="#e74c3c", width=1.5)
    nx.draw_networkx_edges(
        sub, pos, edgelist=dev, ax=ax, edge_color="#7f8c8d", style="dashed", width=1.2
    )
    nx.draw_networkx_nodes(sub, pos, ax=ax, node_color="#34495e", node_size=550)
    nx.draw_networkx_labels(sub, pos, ax=ax, font_size=7, font_color="white")
    ax.set_title(
        f"Grupo {grupo}: {row['contas']} contas, repasse rápido médio de "
        f"{row['repasse_rapido_medio']:.0%}\n"
        "vermelho = trocaram Pix, cinza tracejado = mesmo aparelho"
    )
    ax.axis("off")
    return ax
