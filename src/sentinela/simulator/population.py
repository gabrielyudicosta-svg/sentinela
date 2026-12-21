"""População bancária fictícia: clientes, contas, dispositivos e chaves Pix.

Todos os tempos são inteiros em segundos contados a partir do início da simulação
(meia-noite de `start_date`, horário local). Valores negativos são anteriores ao início.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

from sentinela.simulator.config import SimConfig

DAY = 86_400

KIND_PF, KIND_MEI, KIND_PJ = 0, 1, 2
KIND_NAMES = ("PF", "MEI", "PJ")

OS_NAMES = ("android", "ios", "web")

KEY_TYPES = ("cpf_cnpj", "celular", "email", "aleatoria")

UFS = (
    "SP", "MG", "RJ", "BA", "PR", "RS", "PE", "CE", "PA", "SC", "GO", "MA", "AM", "ES",
    "PB", "RN", "MT", "AL", "PI", "DF", "MS", "SE", "RO", "TO", "AC", "AP", "RR",
)  # fmt: skip
_UF_WEIGHTS = np.array(
    [22.0, 10.0, 8.0, 7.0, 5.5, 5.3, 4.5, 4.3, 4.0, 3.5, 3.3, 3.3, 2.0, 1.9,
     1.9, 1.6, 1.7, 1.5, 1.6, 1.4, 1.3, 1.1, 0.8, 0.7, 0.4, 0.4, 0.3]
)  # fmt: skip
UF_WEIGHTS = _UF_WEIGHTS / _UF_WEIGHTS.sum()

# (nome fictício, é banco digital?) — bancos digitais são mais usados para abrir contas laranja
_BANKS: tuple[tuple[str, bool], ...] = (
    ("Banco Sentinela", False),
    ("Banco Aurora", False),
    ("NovaPag", True),
    ("Banco Ipê", False),
    ("Digi Banco Tucano", True),
    ("Banco Cerrado", False),
    ("Conta Já", True),
    ("Banco Atlântico", False),
    ("Pague Fácil IP", True),
    ("Banco Serra Azul", False),
    ("Banco Pampa", False),
    ("ZapConta", True),
)


def bank_catalog(n_banks: int) -> list[tuple[str, str, bool]]:
    """Lista (ispb fictício, nome, é digital) com `n_banks` instituições."""
    out: list[tuple[str, str, bool]] = []
    for i in range(n_banks):
        name, digital = _BANKS[i] if i < len(_BANKS) else (f"Instituição Fictícia {i}", i % 3 == 0)
        out.append((f"9{i:07d}", name, digital))
    return out


I64 = NDArray[np.int64]
F64 = NDArray[np.float64]
BoolArr = NDArray[np.bool_]


@dataclass
class Population:
    """Estado mutável da população durante a construção da simulação."""

    # clientes
    cust_kind: NDArray[np.int8]
    cust_age: NDArray[np.int16]
    cust_uf: NDArray[np.int8]
    cust_income: F64
    cust_activity: F64
    cust_since: I64
    cust_is_exchange: BoolArr
    cust_is_utility: BoolArr
    # contas
    acc_customer: I64
    acc_bank: NDArray[np.int16]
    acc_opened: I64
    acc_is_primary: BoolArr
    acc_device: I64
    # dispositivos
    dev_os: NDArray[np.int8]
    dev_first_seen: I64
    # vínculos conta x dispositivo (inclui trocas de dispositivo)
    link_account: I64
    link_device: I64
    link_ts: I64
    banks: list[tuple[str, str, bool]]

    @property
    def n_customers(self) -> int:
        return int(self.cust_kind.size)

    @property
    def n_accounts(self) -> int:
        return int(self.acc_customer.size)

    @property
    def n_devices(self) -> int:
        return int(self.dev_os.size)

    def acc_kind(self) -> NDArray[np.int8]:
        return self.cust_kind[self.acc_customer]

    def add_customers(
        self,
        kind: NDArray[np.int8],
        age: NDArray[np.int16],
        uf: NDArray[np.int8],
        income: F64,
        activity: F64,
        since: I64,
    ) -> I64:
        start = self.n_customers
        n = int(kind.size)
        self.cust_kind = np.concatenate([self.cust_kind, kind])
        self.cust_age = np.concatenate([self.cust_age, age])
        self.cust_uf = np.concatenate([self.cust_uf, uf])
        self.cust_income = np.concatenate([self.cust_income, income])
        self.cust_activity = np.concatenate([self.cust_activity, activity])
        self.cust_since = np.concatenate([self.cust_since, since])
        self.cust_is_exchange = np.concatenate([self.cust_is_exchange, np.zeros(n, bool)])
        self.cust_is_utility = np.concatenate([self.cust_is_utility, np.zeros(n, bool)])
        return np.arange(start, start + n, dtype=np.int64)

    def add_devices(self, os_code: NDArray[np.int8], first_seen: I64) -> I64:
        start = self.n_devices
        self.dev_os = np.concatenate([self.dev_os, os_code])
        self.dev_first_seen = np.concatenate([self.dev_first_seen, first_seen])
        return np.arange(start, start + int(os_code.size), dtype=np.int64)

    def add_accounts(
        self,
        customer: I64,
        bank: NDArray[np.int16],
        opened: I64,
        is_primary: BoolArr,
        device: I64,
    ) -> I64:
        start = self.n_accounts
        self.acc_customer = np.concatenate([self.acc_customer, customer])
        self.acc_bank = np.concatenate([self.acc_bank, bank])
        self.acc_opened = np.concatenate([self.acc_opened, opened])
        self.acc_is_primary = np.concatenate([self.acc_is_primary, is_primary])
        self.acc_device = np.concatenate([self.acc_device, device])
        ids = np.arange(start, start + int(customer.size), dtype=np.int64)
        self.link(ids, device, opened)
        return ids

    def link(self, account: I64, device: I64, ts: I64) -> None:
        self.link_account = np.concatenate([self.link_account, account])
        self.link_device = np.concatenate([self.link_device, device])
        self.link_ts = np.concatenate([self.link_ts, ts])


def sample_ages(rng: np.random.Generator, n: int, kind: NDArray[np.int8]) -> NDArray[np.int16]:
    """Idades por faixa etária aproximada da população bancarizada; -1 para PJ."""
    bands = np.array([[18, 24], [25, 34], [35, 44], [45, 59], [60, 74], [75, 90]])
    weights = np.array([0.13, 0.21, 0.21, 0.24, 0.15, 0.06])
    band = rng.choice(len(bands), size=n, p=weights)
    ages = rng.integers(bands[band, 0], bands[band, 1] + 1)
    mei = kind == KIND_MEI
    ages[mei] = rng.integers(20, 66, size=int(mei.sum()))
    ages[kind == KIND_PJ] = -1
    out: NDArray[np.int16] = ages.astype(np.int16)
    return out


def sample_income(rng: np.random.Generator, kind: NDArray[np.int8]) -> F64:
    """Renda mensal (PF) ou faturamento mensal (MEI/PJ) em reais."""
    median = np.select([kind == KIND_PF, kind == KIND_MEI], [2_800.0, 6_000.0], 80_000.0)
    sigma = np.select([kind == KIND_PF, kind == KIND_MEI], [0.8, 0.9], 1.3)
    income: F64 = np.round(median * np.exp(rng.normal(0.0, sigma)), 2)
    return income


def build_population(cfg: SimConfig, rng: np.random.Generator) -> Population:
    """Cria clientes legítimos com suas contas e dispositivos."""
    pc = cfg.population
    n = pc.n_customers
    horizon = cfg.days * DAY
    banks = bank_catalog(pc.n_banks)

    kind = rng.choice(3, size=n, p=[pc.share_pf, pc.share_mei, pc.share_pj]).astype(np.int8)
    age = sample_ages(rng, n, kind)
    uf = rng.choice(len(UFS), size=n, p=UF_WEIGHTS).astype(np.int8)
    income = sample_income(rng, kind)
    activity = np.exp(rng.normal(0.0, cfg.normal.activity_sigma, size=n))

    # há quanto tempo é cliente: até 12 anos antes do início; uma parte abre conta durante a janela
    since = -(rng.uniform(30, 12 * 365, size=n) * DAY).astype(np.int64)
    new = rng.random(n) < pc.new_customer_share
    since[new] = (rng.uniform(0, 0.85, size=int(new.sum())) * horizon).astype(np.int64)

    pop = Population(
        cust_kind=np.empty(0, np.int8),
        cust_age=np.empty(0, np.int16),
        cust_uf=np.empty(0, np.int8),
        cust_income=np.empty(0, np.float64),
        cust_activity=np.empty(0, np.float64),
        cust_since=np.empty(0, np.int64),
        cust_is_exchange=np.empty(0, bool),
        cust_is_utility=np.empty(0, bool),
        acc_customer=np.empty(0, np.int64),
        acc_bank=np.empty(0, np.int16),
        acc_opened=np.empty(0, np.int64),
        acc_is_primary=np.empty(0, bool),
        acc_device=np.empty(0, np.int64),
        dev_os=np.empty(0, np.int8),
        dev_first_seen=np.empty(0, np.int64),
        link_account=np.empty(0, np.int64),
        link_device=np.empty(0, np.int64),
        link_ts=np.empty(0, np.int64),
        banks=banks,
    )
    cust_ids = pop.add_customers(kind, age, uf, income, activity, since)

    # PJ grandes viram concessionárias (contas de consumo) e algumas PJ viram corretoras de cripto
    pj = np.flatnonzero(kind == KIND_PJ)
    by_size = pj[np.argsort(-income[pj])]
    n_util = min(15, max(3, pj.size // 20))
    pop.cust_is_utility[by_size[:n_util]] = True
    exch = by_size[n_util : n_util + pc.n_exchanges]
    pop.cust_is_exchange[exch] = True
    pop.cust_since[exch] = np.minimum(pop.cust_since[exch], -365 * DAY)

    # dispositivo principal: PF/MEI no celular, PJ no internet banking
    os_code = np.where(kind == KIND_PJ, 2, np.where(rng.random(n) < 0.8, 0, 1)).astype(np.int8)
    device_first_seen = pop.cust_since - (rng.uniform(0, 400, size=n) * DAY).astype(np.int64)
    devices = pop.add_devices(os_code, device_first_seen)

    bank = rng.choice(pc.n_banks, size=n).astype(np.int16)
    pop.add_accounts(cust_ids, bank, pop.cust_since.copy(), np.ones(n, bool), devices)

    # segunda conta para parte das PF, em outro banco
    pf = np.flatnonzero(kind == KIND_PF)
    second = pf[rng.random(pf.size) < pc.second_account_prob]
    other_bank = (bank[second] + rng.integers(1, pc.n_banks, size=second.size)) % pc.n_banks
    opened2 = pop.cust_since[second] + (rng.uniform(0, 900, size=second.size) * DAY).astype(
        np.int64
    )
    opened2 = np.minimum(opened2, horizon - 7 * DAY)
    pop.add_accounts(
        second, other_bank.astype(np.int16), opened2, np.zeros(second.size, bool), devices[second]
    )

    # parte das PF tem um segundo celular
    two = pf[rng.random(pf.size) < 0.2]
    extra = pop.add_devices(
        np.where(rng.random(two.size) < 0.8, 0, 1).astype(np.int8), pop.cust_since[two]
    )
    pop.link(two, extra, np.maximum(pop.cust_since[two], 0))
    return pop


def build_contacts(
    pop: Population, rng: np.random.Generator, k: int, exclude: I64 | None = None
) -> I64:
    """Lista de contatos (contas principais de PF) de cada conta, 70% no mesmo estado.

    `exclude` são contas que ninguém tem como contato (ex.: contas abertas só para o golpe).
    Devolve matriz (n_accounts, k); linhas de contas que não são PF ficam com -1.
    """
    contacts = np.full((pop.n_accounts, k), -1, dtype=np.int64)
    acc_kind = pop.acc_kind()
    pf_primary = np.flatnonzero((acc_kind == KIND_PF) & pop.acc_is_primary)
    if exclude is not None and exclude.size:
        pf_primary = pf_primary[~np.isin(pf_primary, exclude)]
    pf_all = np.flatnonzero(acc_kind == KIND_PF)
    acc_uf = pop.cust_uf[pop.acc_customer]
    for uf_code in range(len(UFS)):
        rows = pf_all[acc_uf[pf_all] == uf_code]
        pool = pf_primary[acc_uf[pf_primary] == uf_code]
        if rows.size == 0:
            continue
        local = pool if pool.size > 1 else pf_primary
        same = local[rng.integers(0, local.size, size=(rows.size, k))]
        anywhere = pf_primary[rng.integers(0, pf_primary.size, size=(rows.size, k))]
        contacts[rows] = np.where(rng.random((rows.size, k)) < 0.7, same, anywhere)
    # ninguém é contato de si mesmo
    own = np.arange(pop.n_accounts)[:, None]
    clash = contacts == own
    contacts[clash] = pf_primary[rng.integers(0, pf_primary.size, size=int(clash.sum()))]
    return contacts


def add_family_devices(
    pop: Population, contacts: I64, rng: np.random.Generator, share: float, horizon: int
) -> None:
    """Aparelhos da família: um tablet ou celular antigo ligado às contas de 2 a 4 parentes.

    É legítimo, mas parece a "fazenda de celulares" das quadrilhas.
    """
    pf_primary = np.flatnonzero((pop.acc_kind() == KIND_PF) & pop.acc_is_primary)
    hubs = pf_primary[rng.random(pf_primary.size) < share]
    for hub in hubs:
        size = int(rng.integers(2, 5))
        members = np.unique(np.concatenate([[hub], contacts[hub, : size - 1]]))
        members = members[members >= 0]
        since = int(max(pop.acc_opened[members].max(), 0))
        ts = min(since + int(rng.uniform(0, 400) * DAY), horizon - 1)
        device = pop.add_devices(np.array([int(rng.random() < 0.7)], np.int8), np.array([ts]))
        pop.link(members, np.repeat(device, members.size), np.full(members.size, ts, np.int64))


def build_pix_keys(pop: Population, rng: np.random.Generator) -> dict[str, NDArray[Any]]:
    """Chaves Pix: toda conta principal tem CPF/CNPJ; as demais chaves são sorteadas."""
    n = pop.n_accounts
    n_keys = rng.integers(1, 4, size=n)
    account = np.repeat(np.arange(n, dtype=np.int64), n_keys)
    order_in_acc = np.arange(account.size) - np.repeat(np.cumsum(n_keys) - n_keys, n_keys)
    key_type = rng.choice(4, size=account.size, p=[0.0, 0.45, 0.25, 0.30])
    first = order_in_acc == 0
    key_type[first & pop.acc_is_primary[account]] = 0
    key_type[first & ~pop.acc_is_primary[account]] = 3
    created = pop.acc_opened[account] + (rng.exponential(20, size=account.size) * DAY).astype(
        np.int64
    )
    created[first] = pop.acc_opened[account[first]] + 600
    return {
        "account_id": account,
        "key_type": key_type.astype(np.int8),
        "created_at": created,
    }
