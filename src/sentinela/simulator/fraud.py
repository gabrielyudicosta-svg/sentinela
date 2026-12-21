"""Quadrilhas de contas laranja, golpes contra vítimas e a pulverização do dinheiro.

Fluxo de um golpe:
1. A vítima faz um ou mais Pix para uma conta laranja recebedora (rótulo `golpe`).
2. Em minutos (ou horas, depois do drift) o dinheiro é dividido e repassado por 1 a 5
   níveis de laranjas da mesma quadrilha (rótulo `lavagem`).
3. O último nível compra cripto numa corretora (rótulo `saque_cripto`).
4. Parte das vítimas abre contestação no MED, horas depois. Uma contestação bloqueia a
   conta recebedora, que deixa de ser usada pela quadrilha.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray

from sentinela.simulator.config import LaunderingTactics, SimConfig
from sentinela.simulator.ledger import CAT, CHAN, INIT, Ledger
from sentinela.simulator.normal import HOUR_P
from sentinela.simulator.population import DAY, KIND_PF, UF_WEIGHTS, UFS, Population

I64 = NDArray[np.int64]

ROLE_RECEIVER, ROLE_INTERMEDIARY, ROLE_CASHOUT = "recebedora", "intermediaria", "saque"
NEVER = np.iinfo(np.int64).max


@dataclass
class Mule:
    account: int
    ring_id: int
    kind: str  # "nova" (aberta com documentos falsos) ou "alugada" (conta real emprestada)
    role: str
    available_from: int
    burn_limit: int
    device: int  # dispositivo da "fazenda" da quadrilha usado para movimentar a conta
    uses: int = 0
    burned_at: int = NEVER
    first_fraud_ts: int = NEVER

    def available(self, t: int) -> bool:
        return self.available_from <= t < self.burned_at


@dataclass
class Ring:
    ring_id: int
    start: int
    devices: list[int]
    members: list[Mule] = field(default_factory=list)

    def pick(
        self,
        rng: np.random.Generator,
        t: int,
        role: str,
        exclude: int = -1,
        prefer_kind: str | None = None,
    ) -> Mule | None:
        pool = [
            m for m in self.members if m.role == role and m.account != exclude and m.available(t)
        ]
        if not pool:
            return None
        if prefer_kind is not None:
            preferred = [m for m in pool if m.kind == prefer_kind]
            if preferred:
                pool = preferred
        return pool[int(rng.integers(len(pool)))]


@dataclass
class FraudOutput:
    rings: list[Ring]
    scams: list[dict[str, object]]
    claims: list[tuple[int, int]]  # (ref da transação contestada, instante da contestação)
    skipped: int = 0  # golpes que não aconteceram por falta de laranja disponível


def create_rings(
    pop: Population,
    cfg: SimConfig,
    rng: np.random.Generator,
    aux: np.random.Generator | None = None,
) -> list[Ring]:
    """Cria as quadrilhas: contas novas abertas para o golpe e contas antigas alugadas.

    `aux` é um gerador separado para as escolhas de aparelho. Mantê-lo separado faz com que
    ajustar esses parâmetros não mude as transações geradas com a mesma semente.
    """
    aux = aux if aux is not None else np.random.default_rng([cfg.seed, 7])
    rc = cfg.fraud.rings
    horizon = cfg.days * DAY
    n_rings = max(1, round(rc.rings_per_100k_customers * pop.n_customers / 100_000))

    acc_kind = pop.acc_kind()
    age = pop.cust_age[pop.acc_customer]
    activity = pop.cust_activity[pop.acc_customer]
    rented_pool = np.flatnonzero(
        (acc_kind == KIND_PF)
        & pop.acc_is_primary
        & (pop.acc_opened < 0)
        & (age >= 18)
        & (age <= 60)
        & (activity < np.quantile(activity, 0.35))
    )
    rng.shuffle(rented_pool)
    rented_cursor = 0

    digital = np.array([1.0 if d else 0.35 for _, _, d in pop.banks])
    bank_p = digital / digital.sum()

    rings: list[Ring] = []
    for ring_id in range(n_rings):
        size = int(rng.integers(rc.ring_size_min, rc.ring_size_max + 1))
        # parte das quadrilhas já opera no início; as demais surgem ao longo da janela
        early_ring = rng.random() < 0.3
        start = int((rng.uniform(0, 5) if early_ring else rng.uniform(0, 0.6 * cfg.days)) * DAY)
        n_dev = int(rng.integers(rc.devices_per_ring_min, rc.devices_per_ring_max + 1))
        dev_first = start - (rng.uniform(1, 30, size=n_dev) * DAY).astype(np.int64)
        devices = pop.add_devices(
            np.where(rng.random(n_dev) < 0.9, 0, 1).astype(np.int8), dev_first
        )
        ring = Ring(ring_id=ring_id, start=start, devices=[int(d) for d in devices])

        early = rng.random(size) < 0.4
        avail = np.where(
            early,
            start + rng.uniform(0, 3, size=size) * DAY,
            rng.uniform(start, max(start + DAY, horizon - 5 * DAY), size=size),
        ).astype(np.int64)
        n_recv = max(1, round(0.45 * size))
        n_cash = max(1, round(0.20 * size))
        roles = [ROLE_RECEIVER] * n_recv + [ROLE_CASHOUT] * n_cash
        roles += [ROLE_INTERMEDIARY] * max(1, size - len(roles))
        rng.shuffle(roles)
        size = len(roles)
        if avail.size < size:
            avail = np.concatenate([avail, avail[: size - avail.size]])
        n_rented = min(int(rng.binomial(size, rc.rented_share)), rented_pool.size - rented_cursor)
        kinds = ["alugada"] * n_rented + ["nova"] * (size - n_rented)
        rng.shuffle(kinds)

        for i, (role, kind) in enumerate(zip(roles, kinds, strict=True)):
            device = int(devices[int(rng.integers(n_dev))])
            available_from = int(avail[i])
            burn = int(rng.integers(rc.uses_before_burn_min, rc.uses_before_burn_max + 1))
            if kind == "alugada":
                account = int(rented_pool[rented_cursor])
                rented_cursor += 1
                if aux.random() < rc.rented_owner_phone_prob:
                    # o próprio dono faz os repasses, no celular dele
                    device = int(pop.acc_device[account])
                else:
                    # a quadrilha passa a usar a conta num celular da "fazenda"
                    pop.link(np.array([account]), np.array([device]), np.array([available_from]))
            else:
                if aux.random() < rc.new_own_device_prob:
                    # um aparelho só para esta conta, fora da "fazenda"
                    device = int(
                        pop.add_devices(
                            np.array([0], np.int8), np.array([available_from - 30 * DAY], np.int64)
                        )[0]
                    )
                opened = available_from - int(rng.uniform(1, 20) * DAY)
                young = rng.random() < 0.7
                cust = pop.add_customers(
                    kind=np.array([KIND_PF], np.int8),
                    age=np.array(
                        [rng.integers(18, 31) if young else rng.integers(31, 56)], np.int16
                    ),
                    uf=np.array([rng.choice(len(UFS), p=UF_WEIGHTS)], np.int8),
                    income=np.array([round(1_500.0 * math.exp(rng.normal(0, 0.5)), 2)]),
                    activity=np.array([0.15]),
                    since=np.array([opened], np.int64),
                )
                account = int(
                    pop.add_accounts(
                        cust,
                        np.array([rng.choice(len(pop.banks), p=bank_p)], np.int16),
                        np.array([opened], np.int64),
                        np.array([True]),
                        np.array([device], np.int64),
                    )[0]
                )
            ring.members.append(
                Mule(
                    account=account,
                    ring_id=ring_id,
                    kind=kind,
                    role=role,
                    available_from=available_from,
                    burn_limit=burn,
                    device=device,
                )
            )
        rings.append(ring)
    return rings


def _victim_weights(typology: str, age: NDArray[np.int16]) -> NDArray[np.float64]:
    if typology == "falsa_central":
        w = np.where(age >= 60, 6.0, np.where(age >= 45, 2.0, 0.5))
    elif typology == "falso_parente":
        w = np.where(age >= 45, 3.0, 1.0)
    else:
        w = np.where(age < 45, 2.0, 1.0)
    out: NDArray[np.float64] = w / w.sum()
    return out


_AMOUNT = {  # (mediana em R$, sigma, Pix por vítima mín., máx.)
    "falsa_central": (3_500.0, 0.7, 1, 3),
    "falso_parente": (1_200.0, 0.6, 1, 2),
    "falsa_venda": (280.0, 0.7, 1, 1),
}


def _scam_time(rng: np.random.Generator, typology: str, day: int) -> int:
    if typology == "falsa_central":
        hour = int(rng.integers(9, 19))
    elif typology == "falso_parente":
        hour = int(rng.integers(8, 23))
    else:
        hour = int(rng.choice(24, p=HOUR_P))
    return day * DAY + hour * 3600 + int(rng.integers(0, 3600))


def split_amount(
    rng: np.random.Generator, amount: float, n: int, limit: float, max_parts: int = 15
) -> NDArray[np.float64]:
    """Divide `amount` em ao menos `n` partes desiguais, nenhuma acima de `limit`.

    Quando o teto obriga muitas partes, os golpistas usam valores quase iguais logo abaixo
    do limite (ex.: vários Pix de R$ 990), o que também é um padrão realista.
    """
    need = math.ceil(amount / limit)
    n = max(n, need)
    if n <= max_parts:
        parts: NDArray[np.float64] = amount * rng.dirichlet(np.full(n, 2.0))
        if parts.max() <= limit:
            return parts
    n = max(n, need)
    parts = np.full(n, amount / n) * rng.uniform(0.97, 1.0, size=n)
    parts[-1] += amount - parts.sum()
    if parts.max() > limit:  # o ajuste final estourou o teto: reparte igualmente
        parts = np.full(n + 1, amount / (n + 1))
    return parts


class _Launderer:
    """Executa a pulverização em cascata e grava as transações no livro."""

    def __init__(
        self,
        pop: Population,
        cfg: SimConfig,
        rng: np.random.Generator,
        ledger: Ledger,
        exchanges: I64,
    ) -> None:
        self.pop, self.cfg, self.rng, self.ledger = pop, cfg, rng, ledger
        self.exchanges = exchanges
        self.horizon = cfg.days * DAY
        drift = cfg.fraud.drift_start_day
        self.drift_at = NEVER if drift is None else drift * DAY

    def tactics(self, t: int) -> LaunderingTactics:
        f = self.cfg.fraud
        return f.tactics_after_drift if t >= self.drift_at else f.tactics_before_drift

    def run(
        self,
        ring: Ring,
        mule: Mule,
        amount: float,
        t_in: int,
        level: int,
        levels: int,
        scam_id: int,
    ) -> None:
        rng, tac = self.rng, self.tactics(t_in)
        delay = max(
            20, int(tac.hop_delay_median_min * 60 * math.exp(rng.normal(0, tac.hop_delay_sigma)))
        )
        t = t_in + delay
        if t >= self.horizon:
            return
        fwd = amount * (1.0 - rng.uniform(0.0, tac.commission_max))
        min_chunks = math.ceil(fwd / tac.max_transfer_brl)

        nxt_role = ROLE_CASHOUT if level + 1 >= levels else ROLE_INTERMEDIARY
        if level >= levels or ring.pick(rng, t, nxt_role, exclude=mule.account) is None:
            self._cashout(mule, fwd, t, level, scam_id, min_chunks)
            return

        if level == 1:  # a pulverização acontece na primeira conta
            n_split = int(rng.integers(tac.splits_min, tac.splits_max + 1))
        else:
            n_split = 2 if rng.random() < 0.25 else 1
        parts = split_amount(rng, fwd, n_split, tac.max_transfer_brl)
        for i, part in enumerate(parts):
            nxt = ring.pick(rng, t, nxt_role, exclude=mule.account)
            if nxt is None:
                self._cashout(mule, float(part), t, level, scam_id, 1)
                continue
            tt = t + i * int(rng.integers(10, 240))
            self.ledger.add_row(
                tt,
                mule.account,
                nxt.account,
                float(part),
                INIT["chave"],
                CHAN["app"],
                mule.device,
                CAT["lavagem"],
                scam_id,
                level,
            )
            nxt.first_fraud_ts = min(nxt.first_fraud_ts, tt)
            self.run(ring, nxt, float(part), tt, level + 1, levels, scam_id)

    def _cashout(
        self, mule: Mule, amount: float, t: int, level: int, scam_id: int, min_chunks: int
    ) -> None:
        limit = self.tactics(t).max_transfer_brl
        parts = split_amount(self.rng, amount, max(1, min_chunks), limit, max_parts=10_000)
        for i, part in enumerate(parts):
            exch = int(self.exchanges[int(self.rng.integers(self.exchanges.size))])
            tt = t + i * int(self.rng.integers(30, 300))
            self.ledger.add_row(
                tt,
                mule.account,
                exch,
                float(part),
                INIT["chave"],
                CHAN["app"],
                mule.device,
                CAT["saque_cripto"],
                scam_id,
                level,
            )


def generate_fraud(
    pop: Population, rings: list[Ring], cfg: SimConfig, rng: np.random.Generator, ledger: Ledger
) -> FraudOutput:
    fc = cfg.fraud
    horizon = cfg.days * DAY
    acc_kind = pop.acc_kind()
    mule_accounts = {m.account for r in rings for m in r.members}
    victims = np.flatnonzero((acc_kind == KIND_PF) & pop.acc_is_primary)
    victims = victims[~np.isin(victims, np.fromiter(mule_accounts, np.int64))]
    victim_age = pop.cust_age[pop.acc_customer[victims]]
    exchanges = np.flatnonzero(pop.cust_is_exchange[pop.acc_customer] & pop.acc_is_primary)
    launderer = _Launderer(pop, cfg, rng, ledger, exchanges)

    legit_customers = pop.n_customers - sum(1 for r in rings for m in r.members if m.kind == "nova")
    per_day = fc.scams_per_day_per_10k * legit_customers / 10_000
    weights = {k: v / sum(fc.typology_weights.values()) for k, v in fc.typology_weights.items()}

    # eventos: (instante, tipologia, id da campanha de loja falsa ou -1)
    events: list[tuple[int, str, int]] = []
    for typ in ("falsa_central", "falso_parente"):
        n = int(rng.poisson(per_day * weights.get(typ, 0.0) * cfg.days))
        days = rng.integers(0, cfg.days, size=n)
        events += [(_scam_time(rng, typ, int(d)), typ, -1) for d in days]
    remaining = int(rng.poisson(per_day * weights.get("falsa_venda", 0.0) * cfg.days))
    campaign = 0
    while remaining > 0:
        n_vict = min(
            remaining, int(rng.integers(fc.fake_store_victims_min, fc.fake_store_victims_max + 1))
        )
        first_day = int(rng.integers(0, max(1, cfg.days - 3)))
        span = int(rng.integers(3, 11))
        days = np.clip(first_day + rng.integers(0, span, size=n_vict), 0, cfg.days - 1)
        events += [(_scam_time(rng, "falsa_venda", int(d)), "falsa_venda", campaign) for d in days]
        remaining -= n_vict
        campaign += 1
    events.sort()

    store_receiver: dict[int, tuple[Ring, Mule]] = {}
    scams: list[dict[str, object]] = []
    claims: list[tuple[int, int]] = []
    ring_order = np.arange(len(rings))
    skipped = 0

    def choose_receiver(t: int) -> tuple[Ring, Mule] | None:
        prefer = "alugada" if rng.random() < launderer.tactics(t).rented_preference else "nova"
        for idx in rng.permutation(ring_order):
            ring = rings[int(idx)]
            mule = ring.pick(rng, t, ROLE_RECEIVER, prefer_kind=prefer)
            if mule is not None:
                return ring, mule
        return None

    for t0, typ, camp in events:
        if camp >= 0 and camp in store_receiver and store_receiver[camp][1].available(t0):
            ring, receiver = store_receiver[camp]
        else:
            chosen = choose_receiver(t0)
            if chosen is None:
                skipped += 1
                continue
            ring, receiver = chosen
            if camp >= 0:
                store_receiver[camp] = chosen

        ok = pop.acc_opened[victims] < t0
        if not ok.any():
            continue
        cand, cand_age = victims[ok], victim_age[ok]
        victim = int(cand[rng.choice(cand.size, p=_victim_weights(typ, cand_age))])

        median, sigma, n_min, n_max = _AMOUNT[typ]
        income = float(pop.cust_income[pop.acc_customer[victim]])
        total = min(median * math.exp(rng.normal(0, sigma)), max(50.0, income * 4))
        n_pix = int(rng.integers(n_min, n_max + 1))
        parts = total * rng.dirichlet(np.full(n_pix, 3.0))
        levels = int(
            rng.integers(launderer.tactics(t0).levels_min, launderer.tactics(t0).levels_max + 1)
        )
        scam_id = len(scams)

        refs: list[int] = []
        t = t0
        for part in parts:
            ref = ledger.add_row(
                t,
                victim,
                receiver.account,
                float(part),
                INIT["chave"],
                CHAN["app"],
                int(pop.acc_device[victim]),
                CAT["golpe"],
                scam_id,
                0,
            )
            refs.append(ref)
            receiver.first_fraud_ts = min(receiver.first_fraud_ts, t)
            launderer.run(ring, receiver, float(part), t, 1, levels, scam_id)
            t += int(rng.integers(60, 8 * 60))

        if camp < 0:
            receiver.uses += 1
            if receiver.uses >= receiver.burn_limit:
                receiver.burned_at = min(receiver.burned_at, t)

        claimed = rng.random() < fc.med_claim_prob
        claim_ts = t + int(fc.claim_delay_median_hours * 3600 * math.exp(rng.normal(0, 0.9)))
        if claimed and claim_ts < horizon:
            claims += [(ref, claim_ts) for ref in refs]
            # a contestação pode levar ao bloqueio da recebedora: a quadrilha perde a conta
            if rng.random() < fc.claim_blocks_receiver_prob:
                receiver.burned_at = min(receiver.burned_at, claim_ts)

        scams.append(
            {
                "scam_id": scam_id,
                "typology": typ,
                "victim_account": victim,
                "receiver_account": receiver.account,
                "ring_id": ring.ring_id,
                "campaign_id": camp,
                "start_offset": t0,
                "total_amount": round(float(total), 2),
                "n_victim_pix": n_pix,
                "levels": levels,
                "after_drift": t0 >= launderer.drift_at,
                "med_claimed": bool(claimed and claim_ts < horizon),
            }
        )
    return FraudOutput(rings=rings, scams=scams, claims=claims, skipped=skipped)
