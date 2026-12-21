"""Frases em português para explicar ao analista por que uma conta ficou suspeita."""

from __future__ import annotations

from collections.abc import Callable

_TEXTS: dict[str, Callable[[float], str]] = {
    "in_n_7d": lambda v: f"recebeu {v:.0f} Pix nos últimos 7 dias",
    "in_n_30d": lambda v: f"recebeu {v:.0f} Pix nos últimos 30 dias",
    "in_amount_7d": lambda v: f"recebeu {brl(v)} nos últimos 7 dias",
    "in_amount_30d": lambda v: f"recebeu {brl(v)} nos últimos 30 dias",
    "in_payers_30d": lambda v: f"recebeu de {v:.0f} pessoas diferentes em 30 dias",
    "new_payer_share_30d": lambda v: f"{v:.0%} dos Pix recebidos vieram de quem nunca tinha pago",
    "fast_out_n_30d": lambda v: f"{v:.0f} vezes o dinheiro saiu em até 30 minutos depois de entrar",
    "fast_out_share_30d": lambda v: f"{v:.0%} do dinheiro recebido saiu em até 30 minutos",
    "out_n_7d": lambda v: f"fez {v:.0f} Pix de saída nos últimos 7 dias",
    "out_n_30d": lambda v: f"fez {v:.0f} Pix de saída nos últimos 30 dias",
    "out_amount_30d": lambda v: f"enviou {brl(v)} nos últimos 30 dias",
    "out_in_ratio_30d": lambda v: f"repassou {v:.0%} do que recebeu em 30 dias",
    "crypto_out_share_30d": lambda v: f"{v:.0%} das saídas foram para corretoras de cripto",
    "out_devices_30d": lambda v: f"enviou Pix de {v:.0f} aparelhos diferentes",
    "account_age_days": lambda v: f"conta aberta há {v:.0f} dias",
    "is_pj": lambda v: "conta de empresa" if v else "conta de pessoa física",
    "is_mei": lambda v: "conta de MEI" if v else "não é MEI",
    "monthly_income_brl": lambda v: f"renda mensal declarada de {brl(v)}",
    "in_amount_30d_over_income": lambda v: f"recebeu {v:.1f} vezes a renda declarada em 30 dias",
    "devices_linked": lambda v: f"{v:.0f} aparelhos ligados à conta",
    "new_device_7d": lambda v: "aparelho novo nos últimos 7 dias" if v else "sem aparelho novo",
    "device_max_accounts": lambda v: f"um aparelho dela é usado por {v:.0f} contas",
    "med_claims_30d": lambda v: f"{v:.0f} contestações no MED contra ela em 30 dias",
}


def brl(value: float) -> str:
    """Valor em reais no formato brasileiro: R$ 1.234,56."""
    return "R$ " + f"{value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def describe(feature: str, value: float) -> str:
    """Frase curta para uma feature e o valor dela na conta."""
    text = _TEXTS.get(feature)
    return text(value) if text else f"{feature} = {value:g}"
