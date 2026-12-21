"""Comportamento legítimo dos clientes, gerado de forma vetorizada."""

from __future__ import annotations

from datetime import date

import numpy as np
from numpy.typing import NDArray

from sentinela.simulator.config import SimConfig
from sentinela.simulator.ledger import CAT, CHAN, INIT, Ledger
from sentinela.simulator.population import DAY, KIND_MEI, KIND_PF, KIND_PJ, Population

I64 = NDArray[np.int64]
F64 = NDArray[np.float64]

# padrão diário de uso do Pix (pico no almoço e no começo da noite)
_HOUR_WEIGHTS = np.array(
    [0.5, 0.3, 0.2, 0.2, 0.2, 0.4, 1.0, 2.0, 3.5, 4.5, 5.0, 5.5,
     6.0, 5.5, 5.0, 5.0, 5.0, 5.5, 6.0, 6.5, 6.0, 4.5, 3.0, 1.5]
)  # fmt: skip
HOUR_P = _HOUR_WEIGHTS / _HOUR_WEIGHTS.sum()


def sample_times(rng: np.random.Generator, start: I64, end: I64) -> I64:
    """Um instante por linha dentro de [start, end), com o padrão diário de horários."""
    base = start + (rng.random(start.size) * (end - start)).astype(np.int64)
    day0 = (base // DAY) * DAY
    hour = rng.choice(24, size=start.size, p=HOUR_P)
    t = day0 + hour * 3600 + rng.integers(0, 3600, size=start.size)
    out: I64 = np.clip(t, start, end - 1).astype(np.int64)
    return out


def lognormal(rng: np.random.Generator, median: F64 | float, sigma: float, n: int) -> F64:
    out: F64 = np.asarray(median, dtype=np.float64) * np.exp(rng.normal(0.0, sigma, size=n))
    return out


def _expand(rng: np.random.Generator, accounts: I64, expected: F64) -> I64:
    counts = rng.poisson(np.clip(expected, 0.0, None))
    return np.repeat(accounts, counts)


def month_paydays(start: date, horizon: int, day_of_month: int = 5) -> I64:
    """Instantes (em segundos) do dia de pagamento de cada mês dentro da janela."""
    out: list[int] = []
    y, m = start.year, start.month
    while True:
        pay = date(y, m, day_of_month)
        offset = (pay - start).days * DAY
        if offset >= horizon:
            break
        if offset >= 0:
            out.append(offset)
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return np.asarray(out, dtype=np.int64)


def generate_normal(
    pop: Population,
    contacts: I64,
    cfg: SimConfig,
    rng: np.random.Generator,
    ledger: Ledger,
) -> None:
    nb = cfg.normal
    horizon = cfg.days * DAY
    acc_kind = pop.acc_kind()
    cust = pop.acc_customer
    income = pop.cust_income[cust]
    act = pop.cust_activity[cust] * np.where(pop.acc_is_primary, 1.0, 0.3)
    start = np.maximum(pop.acc_opened, 0)
    days_active = np.clip((horizon - start) / DAY, 0.0, None)
    k = contacts.shape[1]

    usable = ~pop.cust_is_exchange[cust] & ~pop.cust_is_utility[cust]
    pf = np.flatnonzero(acc_kind == KIND_PF)
    pf_primary = np.flatnonzero((acc_kind == KIND_PF) & pop.acc_is_primary)
    biz = np.flatnonzero(((acc_kind == KIND_MEI) | (acc_kind == KIND_PJ)) & usable)
    utilities = np.flatnonzero(pop.cust_is_utility[cust] & pop.acc_is_primary)
    exchanges = np.flatnonzero(pop.cust_is_exchange[cust] & pop.acc_is_primary)

    popularity = income[biz] ** 0.7 * rng.uniform(0.2, 1.0, size=biz.size)
    popularity /= popularity.sum()

    def emit(
        payer: I64, payee: I64, amount: F64, ts: I64, init: NDArray[np.integer] | int, category: str
    ) -> None:
        channel = np.where(acc_kind[payer] == KIND_PJ, CHAN["internet_banking"], CHAN["app"])
        ledger.add_batch(
            ts, payer, payee, amount, init, channel, pop.acc_device[payer], CAT[category]
        )

    # 1) Pix entre pessoas (amigos e família)
    payer = _expand(rng, pf, nb.p2p_rate_pf * act[pf] * days_active[pf])
    payee = contacts[payer, rng.integers(0, k, size=payer.size)]
    amount = lognormal(rng, 80.0 * (income[payer] / 2_800.0) ** 0.4, 1.1, payer.size)
    init = np.where(rng.random(payer.size) < 0.9, INIT["chave"], INIT["manual"])
    emit(
        payer,
        payee,
        amount,
        sample_times(rng, start[payer], np.full(payer.size, horizon)),
        init,
        "p2p",
    )

    # 2) compras no comércio (MEI e PJ), maioria por QR Code
    payer = _expand(rng, pf, nb.merchant_rate_pf * act[pf] * days_active[pf])
    payee = biz[rng.choice(biz.size, size=payer.size, p=popularity)]
    amount = lognormal(rng, 60.0 * (income[payer] / 2_800.0) ** 0.3, 1.0, payer.size)
    init = np.where(rng.random(payer.size) < 0.7, INIT["qrcode"], INIT["chave"])
    emit(
        payer,
        payee,
        amount,
        sample_times(rng, start[payer], np.full(payer.size, horizon)),
        init,
        "comercio",
    )

    # 3) contas de consumo (luz, água, telefone)
    payer = _expand(
        rng,
        pf_primary,
        np.full(pf_primary.size, nb.bills_per_month_pf / 30.0) * days_active[pf_primary],
    )
    payee = utilities[rng.integers(0, utilities.size, size=payer.size)]
    amount = lognormal(rng, 150.0, 0.6, payer.size)
    emit(
        payer,
        payee,
        amount,
        sample_times(rng, start[payer], np.full(payer.size, horizon)),
        INIT["qrcode"],
        "conta_consumo",
    )

    # 4) salário: empregadores (PJ e alguns MEI antigos) pagam no dia 5 de manhã
    employers = biz[pop.acc_opened[biz] < 0]
    emp_w = income[employers] / income[employers].sum()
    employed = pf_primary[rng.random(pf_primary.size) < nb.employment_rate]
    employer_of = employers[rng.choice(employers.size, size=employed.size, p=emp_w)]
    paydays = month_paydays(cfg.start_date, horizon)
    if paydays.size and employed.size:
        emp_rep = np.repeat(employed, paydays.size)
        boss_rep = np.repeat(employer_of, paydays.size)
        ts = np.tile(paydays, employed.size) + rng.integers(6 * 3600, 10 * 3600, size=emp_rep.size)
        ok = ts >= start[emp_rep]
        emp_rep, boss_rep, ts = emp_rep[ok], boss_rep[ok], ts[ok]
        salary = income[emp_rep] * rng.uniform(0.97, 1.03, size=emp_rep.size)
        emit(boss_rep, emp_rep, salary, ts, INIT["manual"], "salario")

        # 5) repasse familiar: recebe o salário e manda parte para a família em minutos.
        #    Falso positivo proposital, parecido com uma conta de passagem.
        share_of_employed = nb.family_pass_through_share / max(nb.employment_rate, 1e-9)
        fam_people = employed[rng.random(employed.size) < share_of_employed]
        fam = np.isin(emp_rep, fam_people)
        f_payer = emp_rep[fam]
        f_ts = ts[fam] + rng.integers(5 * 60, 60 * 60, size=f_payer.size)
        f_amount = salary[fam] * rng.uniform(0.4, 0.9, size=f_payer.size)
        emit(f_payer, contacts[f_payer, 0], f_amount, f_ts, INIT["chave"], "repasse_familiar")

    # 6) pagamentos a fornecedores entre empresas
    payer_biz = biz[pop.acc_opened[biz] < horizon]
    rate = np.where(acc_kind[payer_biz] == KIND_PJ, nb.supplier_rate_pj, nb.supplier_rate_mei)
    payer = _expand(rng, payer_biz, rate * act[payer_biz] * days_active[payer_biz])
    payee = biz[rng.choice(biz.size, size=payer.size, p=popularity)]
    is_pj = acc_kind[payer] == KIND_PJ
    median = np.where(is_pj, 3_000.0 * (income[payer] / 80_000.0) ** 0.3, 500.0)
    amount = np.where(
        is_pj, lognormal(rng, median, 1.2, payer.size), lognormal(rng, median, 1.0, payer.size)
    )
    init = np.where(rng.random(payer.size) < 0.6, INIT["chave"], INIT["manual"])
    emit(
        payer,
        payee,
        amount,
        sample_times(rng, start[payer], np.full(payer.size, horizon)),
        init,
        "fornecedor",
    )

    # 7) transferências entre contas do mesmo cliente
    primary_of = np.full(pop.n_customers, -1, dtype=np.int64)
    primary_of[cust[pop.acc_is_primary]] = np.flatnonzero(pop.acc_is_primary)
    second = np.flatnonzero(~pop.acc_is_primary & (acc_kind == KIND_PF))
    payer_second = _expand(rng, second, np.full(second.size, 1.5 / 30.0) * days_active[second])
    owner_primary = primary_of[cust[payer_second]]
    back = rng.random(payer_second.size) < 0.3
    src = np.where(back, payer_second, owner_primary)
    dst = np.where(back, owner_primary, payer_second)
    amount = lognormal(rng, 300.0, 1.0, src.size)
    emit(
        src,
        dst,
        amount,
        sample_times(rng, start[payer_second], np.full(src.size, horizon)),
        INIT["chave"],
        "entre_contas_proprias",
    )

    # 8) compra legítima de cripto: as corretoras também recebem dinheiro honesto
    payer = _expand(rng, pf, 0.01 * act[pf] * days_active[pf])
    payee = exchanges[rng.integers(0, exchanges.size, size=payer.size)]
    amount = lognormal(rng, 400.0, 1.0, payer.size)
    emit(
        payer,
        payee,
        amount,
        sample_times(rng, start[payer], np.full(payer.size, horizon)),
        INIT["chave"],
        "compra_cripto",
    )
