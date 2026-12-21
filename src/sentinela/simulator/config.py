"""Configuração do simulador, validada com Pydantic e carregada de YAML."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Annotated

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

Prob = Annotated[float, Field(ge=0.0, le=1.0)]
Positive = Annotated[float, Field(gt=0.0)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class PopulationConfig(_Strict):
    """Tamanho e composição da base de clientes."""

    n_customers: Annotated[int, Field(ge=200)] = 50_000
    share_pf: Prob = 0.85
    share_mei: Prob = 0.10
    share_pj: Prob = 0.05
    n_banks: Annotated[int, Field(ge=2, le=40)] = 12
    second_account_prob: Prob = 0.15
    """Probabilidade de um cliente PF ter uma segunda conta em outro banco."""
    new_customer_share: Prob = 0.03
    """Fração de clientes legítimos que abrem conta durante a simulação."""
    n_contacts: Annotated[int, Field(ge=3, le=60)] = 15
    """Tamanho da lista de contatos (familiares e amigos) de cada PF."""
    n_exchanges: Annotated[int, Field(ge=1, le=20)] = 4
    """Quantidade de corretoras de cripto (PJ legítimas) usadas também para saque de golpes."""
    family_device_share: Prob = 0.02
    """Fração de PF com um aparelho da família (tablet, celular antigo) ligado às contas de
    2 a 4 parentes. Falso positivo proposital para o sinal de aparelho compartilhado."""

    @model_validator(mode="after")
    def _shares_sum_to_one(self) -> PopulationConfig:
        total = self.share_pf + self.share_mei + self.share_pj
        if abs(total - 1.0) > 1e-6:
            raise ValueError(f"share_pf + share_mei + share_pj deve somar 1 (soma = {total})")
        return self


class NormalBehaviorConfig(_Strict):
    """Taxas médias por conta e por dia do comportamento legítimo."""

    p2p_rate_pf: Positive = 0.35
    merchant_rate_pf: Positive = 0.45
    bills_per_month_pf: Positive = 4.0
    supplier_rate_pj: Positive = 1.2
    supplier_rate_mei: Positive = 0.25
    employment_rate: Prob = 0.65
    family_pass_through_share: Prob = 0.03
    """Fração de PF que repassa parte do salário para a família minutos depois de receber.
    É um falso positivo proposital: parece conta de passagem, mas é legítimo."""
    activity_sigma: Positive = 0.6
    """Desvio do log do fator de atividade individual (há clientes muito e pouco ativos)."""


class MuleRingConfig(_Strict):
    """Quadrilhas de contas laranja."""

    rings_per_100k_customers: Positive = 60.0
    ring_size_min: Annotated[int, Field(ge=3)] = 8
    ring_size_max: Annotated[int, Field(ge=3)] = 30
    rented_share: Prob = 0.35
    """Fração de laranjas que são contas antigas 'alugadas' (o resto é conta nova)."""
    devices_per_ring_min: Annotated[int, Field(ge=1)] = 2
    devices_per_ring_max: Annotated[int, Field(ge=1)] = 5
    uses_before_burn_min: Annotated[int, Field(ge=1)] = 3
    uses_before_burn_max: Annotated[int, Field(ge=1)] = 15
    new_own_device_prob: Prob = 0.35
    """Chance de uma laranja nova ser movimentada num aparelho só dela (fora da "fazenda")."""
    rented_owner_phone_prob: Prob = 0.4
    """Chance de o dono da conta alugada fazer os repasses no próprio celular."""

    @model_validator(mode="after")
    def _ranges(self) -> MuleRingConfig:
        if self.ring_size_min > self.ring_size_max:
            raise ValueError("ring_size_min > ring_size_max")
        if self.devices_per_ring_min > self.devices_per_ring_max:
            raise ValueError("devices_per_ring_min > devices_per_ring_max")
        if self.uses_before_burn_min > self.uses_before_burn_max:
            raise ValueError("uses_before_burn_min > uses_before_burn_max")
        return self


class LaunderingTactics(_Strict):
    """Como o dinheiro do golpe é pulverizado. Muda depois do drift."""

    hop_delay_median_min: Positive = 4.0
    hop_delay_sigma: Positive = 0.8
    levels_min: Annotated[int, Field(ge=1, le=5)] = 1
    levels_max: Annotated[int, Field(ge=1, le=5)] = 3
    splits_min: Annotated[int, Field(ge=1)] = 1
    splits_max: Annotated[int, Field(ge=1)] = 4
    commission_max: Prob = 0.10
    """Fração máxima que cada laranja retém como 'comissão'."""
    max_transfer_brl: Positive = 50_000.0
    """Teto por transferência (após o drift os golpistas fracionam abaixo de limites)."""
    rented_preference: Prob = 0.35
    """Probabilidade de preferir conta alugada como recebedora inicial."""

    @model_validator(mode="after")
    def _ranges(self) -> LaunderingTactics:
        if self.levels_min > self.levels_max:
            raise ValueError("levels_min > levels_max")
        if self.splits_min > self.splits_max:
            raise ValueError("splits_min > splits_max")
        return self


class FraudConfig(_Strict):
    """Volume e tipologias dos golpes."""

    scams_per_day_per_10k: Positive = 1.2
    typology_weights: dict[str, Positive] = Field(
        default_factory=lambda: {"falsa_central": 0.35, "falso_parente": 0.35, "falsa_venda": 0.30}
    )
    fake_store_victims_min: Annotated[int, Field(ge=1)] = 8
    fake_store_victims_max: Annotated[int, Field(ge=1)] = 40
    med_claim_prob: Prob = 0.65
    claim_delay_median_hours: Positive = 6.0
    claim_blocks_receiver_prob: Prob = 0.5
    """Chance de a contestação levar ao bloqueio da conta recebedora (que sai de circulação)."""
    rings: MuleRingConfig = Field(default_factory=MuleRingConfig)
    tactics_before_drift: LaunderingTactics = Field(default_factory=LaunderingTactics)
    tactics_after_drift: LaunderingTactics = Field(
        default_factory=lambda: LaunderingTactics(
            hop_delay_median_min=90.0,
            hop_delay_sigma=0.9,
            levels_min=2,
            levels_max=5,
            splits_min=2,
            splits_max=6,
            commission_max=0.08,
            max_transfer_brl=990.0,
            rented_preference=0.65,
        )
    )
    drift_start_day: Annotated[int, Field(ge=0)] | None = 120
    """Dia (a partir do início) em que os golpistas mudam de tática. None desliga o drift."""

    @model_validator(mode="after")
    def _known_typologies(self) -> FraudConfig:
        known = {"falsa_central", "falso_parente", "falsa_venda"}
        unknown = set(self.typology_weights) - known
        if unknown:
            raise ValueError(f"tipologias desconhecidas: {sorted(unknown)}; use {sorted(known)}")
        return self


class SimConfig(_Strict):
    """Configuração completa de uma execução do simulador."""

    name: str = "default"
    seed: int = 42
    start_date: date = date(2026, 1, 1)
    days: Annotated[int, Field(ge=14, le=730)] = 180
    population: PopulationConfig = Field(default_factory=PopulationConfig)
    normal: NormalBehaviorConfig = Field(default_factory=NormalBehaviorConfig)
    fraud: FraudConfig = Field(default_factory=FraudConfig)

    @model_validator(mode="after")
    def _drift_inside_window(self) -> SimConfig:
        drift = self.fraud.drift_start_day
        if drift is not None and drift >= self.days:
            raise ValueError(f"drift_start_day ({drift}) precisa ser menor que days ({self.days})")
        return self


def load_config(path: str | Path) -> SimConfig:
    """Lê um arquivo YAML e devolve a configuração validada."""
    with Path(path).open(encoding="utf-8") as fh:
        raw = yaml.safe_load(fh) or {}
    return SimConfig.model_validate(raw)
