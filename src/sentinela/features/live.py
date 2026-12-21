"""Features de uma ou poucas contas num instante qualquer, para responder em tempo real.

As fotos semanais (`build_snapshots`) calculam tudo para todas as contas de uma vez. A API
precisa do contrário: as features de **uma** conta, **agora**. `LiveFeatures` prepara os
eventos uma única vez e, a cada pedido, filtra só as contas pedidas e reaproveita
exatamente o mesmo cálculo das fotos. O teste `test_live_matches_snapshots` garante que os
dois caminhos dão o mesmo resultado.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime

import polars as pl

from sentinela.features.build import (
    FEATURES,
    Tables,
    _claims_by_receiver,
    _features_at,
    _incoming_events,
    _outgoing_events,
    _static_columns,
)


class LiveFeatures:
    """Calcula as features de contas específicas em qualquer instante."""

    def __init__(self, tables: Tables) -> None:
        self.tables = tables
        self._incoming = _incoming_events(tables)
        self._outgoing = _outgoing_events(tables)
        self._claims = _claims_by_receiver(tables)
        self._static = _static_columns(tables)

    def at(self, account_ids: list[int], when: datetime) -> pl.DataFrame:
        """Uma linha por conta pedida (que já existia em `when`), com `account_id` e FEATURES."""
        ids = pl.Series(account_ids, dtype=pl.Int64).implode()
        mine = pl.col("account_id").is_in(ids)
        devices = self.tables.account_devices.filter(mine)["device_id"].implode()
        # para contar quantas contas usam o mesmo celular, precisamos das outras contas também
        links = self.tables.account_devices.filter(pl.col("device_id").is_in(devices))
        df = _features_at(
            when,
            replace(self.tables, account_devices=links),
            self._incoming.filter(mine),
            self._outgoing.filter(mine),
            self._claims.filter(mine),
            self._static.filter(mine),
        )
        return df.filter(mine).select("account_id", *FEATURES)

    def all_at(self, when: datetime) -> pl.DataFrame:
        """As features de todas as contas abertas em `when` (para montar a fila do dia)."""
        df = _features_at(
            when, self.tables, self._incoming, self._outgoing, self._claims, self._static
        )
        return df.select("account_id", *FEATURES)
