"""Segue o dinheiro de Pix contestados pelas transferências seguintes.

Como o MED 2.0, o rastreador parte de um ou mais Pix contestados e acompanha o valor pelas
contas por onde ele passou, até `max_depth` níveis. Ele só usa o que o banco sabia na hora
da contestação (`as_of`): transferências posteriores não existem para ele.

**Regra de alocação ("o dinheiro do golpe sai primeiro").** Quando uma conta recebe dinheiro
de golpe, as saídas seguintes dessa conta são atribuídas a esse dinheiro, em ordem de
tempo, até esgotar o valor rastreado. É a regra mais conservadora para proteger a vítima e
combina com o comportamento de uma conta laranja, que repassa o que recebe em minutos.
Um banco com acesso aos saldos poderia usar FIFO (o dinheiro mais antigo sai primeiro) ou
divisão proporcional; o simulador não guarda saldos, por isso a escolha documentada aqui.

Cada saída só pode ser atribuída uma vez: se uma conta recebeu dois pedaços do golpe, o
segundo pedaço só "usa" as saídas que o primeiro deixou livres.

O rastro para quando o dinheiro chega a uma corretora de cripto (saiu do sistema), quando o
valor rastreado fica abaixo de `min_amount` ou quando atinge `max_depth` níveis.
"""

from __future__ import annotations

import heapq
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

import polars as pl

EDGE_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    "hop": pl.Int16,
    "tx_id": pl.Int64,
    "ts": pl.Datetime("us"),
    "from_account": pl.Int64,
    "to_account": pl.Int64,
    "tx_amount_brl": pl.Float64,
    "traced_brl": pl.Float64,
    "to_exchange": pl.Boolean,
}


@dataclass
class TraceResult:
    """O caminho do dinheiro e o que ainda está parado em cada conta."""

    seeds: pl.DataFrame
    edges: pl.DataFrame
    accounts: pl.DataFrame
    as_of: datetime
    stats: dict[str, Any] = field(default_factory=dict)


class Tracer:
    """Rastreador reutilizável: indexa as transações uma vez e rastreia vários casos."""

    def __init__(
        self,
        transactions: pl.DataFrame,
        exchange_accounts: pl.Series | list[int] | None = None,
    ) -> None:
        self.tx = transactions.sort("ts")
        self.exchanges = set(
            [] if exchange_accounts is None else [int(a) for a in exchange_accounts]
        )
        self._outgoing: dict[int, pl.DataFrame] = {
            int(key[0]): part.sort("ts")
            for key, part in self.tx.select(
                "tx_id", "ts", "payer_account_id", "payee_account_id", "amount_brl"
            )
            .partition_by("payer_account_id", as_dict=True)
            .items()
        }

    @classmethod
    def from_tables(
        cls, transactions: pl.DataFrame, accounts: pl.DataFrame, customers: pl.DataFrame
    ) -> Tracer:
        """Monta o rastreador sabendo quais contas são de corretoras de cripto."""
        exchanges = accounts.join(customers, on="customer_id").filter(
            pl.col("sector") == "corretora_cripto"
        )["account_id"]
        return cls(transactions, exchanges)

    def trace(
        self,
        tx_ids: list[int],
        as_of: datetime,
        max_depth: int = 5,
        max_hours: float = 72.0,
        min_amount: float = 10.0,
    ) -> TraceResult:
        """Rastreia o dinheiro dos Pix `tx_ids` com o que se sabia até `as_of`."""
        seeds = self.tx.filter(pl.col("tx_id").is_in(tx_ids) & (pl.col("ts") < as_of))
        horizon = timedelta(hours=max_hours)
        used: dict[int, float] = {}  # quanto de cada saída já foi atribuído ao golpe
        edges: list[tuple[Any, ...]] = []
        received: dict[int, float] = {}
        sent: dict[int, float] = {}

        # fila por ordem de chegada do dinheiro: (instante, desempate, conta, valor, nível)
        queue: list[tuple[datetime, int, int, float, int]] = []
        counter = 0
        for row in seeds.iter_rows(named=True):
            acc = int(row["payee_account_id"])
            received[acc] = received.get(acc, 0.0) + float(row["amount_brl"])
            heapq.heappush(queue, (row["ts"], counter, acc, float(row["amount_brl"]), 0))
            counter += 1

        while queue:
            t_in, _, account, amount, hop = heapq.heappop(queue)
            if hop >= max_depth or account in self.exchanges:
                continue
            outs = self._outgoing.get(account)
            if outs is None:
                continue
            limit = min(as_of, t_in + horizon)
            window = outs.filter((pl.col("ts") > t_in) & (pl.col("ts") < limit))
            remaining = amount
            for out in window.iter_rows(named=True):
                if remaining < min_amount:
                    break
                tx_id = int(out["tx_id"])
                free = float(out["amount_brl"]) - used.get(tx_id, 0.0)
                if free <= 0.005:
                    continue
                take = min(remaining, free)
                used[tx_id] = used.get(tx_id, 0.0) + take
                remaining -= take
                to = int(out["payee_account_id"])
                edges.append(
                    (
                        hop + 1,
                        tx_id,
                        out["ts"],
                        account,
                        to,
                        float(out["amount_brl"]),
                        round(take, 2),
                        to in self.exchanges,
                    )
                )
                sent[account] = sent.get(account, 0.0) + take
                received[to] = received.get(to, 0.0) + take
                if take >= min_amount:
                    heapq.heappush(queue, (out["ts"], counter, to, take, hop + 1))
                    counter += 1

        edge_df = pl.DataFrame(edges, schema=EDGE_SCHEMA, orient="row").sort("ts")
        acc_rows = [
            (
                acc,
                round(received.get(acc, 0.0), 2),
                round(sent.get(acc, 0.0), 2),
                acc in self.exchanges,
            )
            for acc in received
        ]
        accounts = (
            pl.DataFrame(
                acc_rows,
                schema={
                    "account_id": pl.Int64,
                    "traced_in_brl": pl.Float64,
                    "traced_out_brl": pl.Float64,
                    "is_exchange": pl.Boolean,
                },
                orient="row",
            )
            .with_columns(
                pl.when(pl.col("is_exchange"))
                .then(0.0)
                .otherwise((pl.col("traced_in_brl") - pl.col("traced_out_brl")).clip(0.0))
                .round(2)
                .alias("still_here_brl")
            )
            .sort("still_here_brl", descending=True)
        )
        stolen = float(seeds["amount_brl"].sum())
        blockable = float(accounts["still_here_brl"].sum())
        cashed_out = float(edge_df.filter("to_exchange")["traced_brl"].sum())
        stats = {
            "stolen_brl": round(stolen, 2),
            "blockable_brl": round(blockable, 2),
            "blockable_share": blockable / stolen if stolen else float("nan"),
            "cashed_out_brl": round(cashed_out, 2),
            "accounts_reached": int(accounts.filter(~pl.col("is_exchange")).height),
            "levels": edge_df["hop"].cast(pl.Int64).max() if edge_df.height else 0,
        }
        return TraceResult(seeds=seeds, edges=edge_df, accounts=accounts, as_of=as_of, stats=stats)


def evaluate_trace(
    result: TraceResult,
    transactions: pl.DataFrame,
    transaction_labels: pl.DataFrame,
    scam_id: int,
) -> dict[str, float]:
    """Compara o rastro com o gabarito do simulador para um golpe.

    - `tx_recall`: das transferências de lavagem do golpe que já tinham acontecido na hora
      da contestação, quantas o rastreador encontrou.
    - `tx_precision`: das transferências que ele apontou, quantas eram mesmo do golpe.
    """
    truth = (
        transaction_labels.filter((pl.col("scam_id") == scam_id) & (pl.col("hop") >= 1))
        .join(transactions.select("tx_id", "ts"), on="tx_id")
        .filter(pl.col("ts") < result.as_of)
    )
    expected = set(truth["tx_id"].to_list())
    found = set(result.edges["tx_id"].to_list())
    hits = found & expected
    return {
        "tx_expected": float(len(expected)),
        "tx_found": float(len(found)),
        "tx_recall": len(hits) / len(expected) if expected else float("nan"),
        "tx_precision": len(hits) / len(found) if found else float("nan"),
    }
