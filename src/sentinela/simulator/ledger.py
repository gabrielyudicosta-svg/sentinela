"""Livro de transações em construção: acumula lotes e entrega colunas ordenadas por tempo."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
from numpy.typing import NDArray

# categorias internas (não vão para a tabela observável, só para rótulos e análise)
CATEGORIES = (
    "p2p",
    "comercio",
    "conta_consumo",
    "salario",
    "fornecedor",
    "repasse_familiar",
    "entre_contas_proprias",
    "compra_cripto",
    "golpe",
    "lavagem",
    "saque_cripto",
)
CAT = {name: i for i, name in enumerate(CATEGORIES)}

INITIATIONS = ("chave", "qrcode", "manual")
INIT = {name: i for i, name in enumerate(INITIATIONS)}

CHANNELS = ("app", "internet_banking")
CHAN = {name: i for i, name in enumerate(CHANNELS)}

COLUMNS = (
    "ts",
    "payer",
    "payee",
    "amount",
    "initiation",
    "channel",
    "device",
    "category",
    "scam_id",
    "hop",
    "ref",
)
"""`ref` é uma referência local usada para ligar contestações MED à transação contestada."""


@dataclass
class Ledger:
    _batches: list[dict[str, NDArray[Any]]] = field(default_factory=list)
    _rows: list[tuple[int, int, int, float, int, int, int, int, int, int, int]] = field(
        default_factory=list
    )
    _next_ref: int = 0

    def add_batch(
        self,
        ts: NDArray[np.int64],
        payer: NDArray[np.int64],
        payee: NDArray[np.int64],
        amount: NDArray[np.float64],
        initiation: NDArray[np.integer] | int,
        channel: NDArray[np.integer] | int,
        device: NDArray[np.int64],
        category: int,
    ) -> None:
        n = int(ts.size)
        if n == 0:
            return
        self._batches.append(
            {
                "ts": ts.astype(np.int64),
                "payer": payer.astype(np.int64),
                "payee": payee.astype(np.int64),
                "amount": np.round(amount, 2).astype(np.float64),
                "initiation": np.broadcast_to(np.asarray(initiation, np.int8), n).copy(),
                "channel": np.broadcast_to(np.asarray(channel, np.int8), n).copy(),
                "device": device.astype(np.int64),
                "category": np.full(n, category, np.int8),
                "scam_id": np.full(n, -1, np.int64),
                "hop": np.full(n, -1, np.int8),
                "ref": np.full(n, -1, np.int64),
            }
        )

    def add_row(
        self,
        ts: int,
        payer: int,
        payee: int,
        amount: float,
        initiation: int,
        channel: int,
        device: int,
        category: int,
        scam_id: int,
        hop: int,
    ) -> int:
        """Adiciona uma transação avulsa (usada pelos golpes) e devolve sua referência."""
        ref = self._next_ref
        self._next_ref += 1
        self._rows.append(
            (
                ts,
                payer,
                payee,
                round(amount, 2),
                initiation,
                channel,
                device,
                category,
                scam_id,
                hop,
                ref,
            )
        )
        return ref

    def finalize(self, horizon: int) -> dict[str, NDArray[Any]]:
        """Concatena tudo, remove o que passa do fim da janela e ordena por tempo."""
        parts = list(self._batches)
        if self._rows:
            cols = list(zip(*self._rows, strict=True))
            dtypes = (
                np.int64,
                np.int64,
                np.int64,
                np.float64,
                np.int8,
                np.int8,
                np.int64,
                np.int8,
                np.int64,
                np.int8,
                np.int64,
            )
            parts.append(
                {
                    name: np.asarray(col, dtype=dt)
                    for name, col, dt in zip(COLUMNS, cols, dtypes, strict=True)
                }
            )
        out = {c: np.concatenate([p[c] for p in parts]) for c in COLUMNS}
        keep = (out["ts"] >= 0) & (out["ts"] < horizon) & (out["payer"] != out["payee"])
        keep &= out["amount"] >= 0.01
        order = np.argsort(out["ts"][keep], kind="stable")
        return {c: v[keep][order] for c, v in out.items()}
