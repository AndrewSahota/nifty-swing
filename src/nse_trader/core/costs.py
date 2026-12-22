"""Single source of truth for Indian NSE equity delivery costs and slippage."""

from __future__ import annotations

import math

from nse_trader.core.types import ChargeBreakdown, CostConfig, Side


def _validate_non_negative(name: str, value: float) -> None:
    if not math.isfinite(value) or value < 0.0:
        raise ValueError(f"{name} must be finite and >= 0, got {value!r}")


def apply_slippage(raw_price: float, side: Side, slippage_bps: float) -> float:
    """Apply symmetric adverse execution slippage to a raw market price.

    BUY fills higher by ``slippage_bps`` basis points; SELL fills lower by ``slippage_bps``.
    """
    if not math.isfinite(raw_price) or raw_price <= 0.0:
        raise ValueError(f"raw_price must be finite and > 0, got {raw_price!r}")
    _validate_non_negative("slippage_bps", slippage_bps)

    factor = slippage_bps / 10_000.0
    if side is Side.BUY:
        return raw_price * (1.0 + factor)
    if side is Side.SELL:
        effective = raw_price * (1.0 - factor)
        if effective <= 0.0:
            raise ValueError(
                f"slippage_bps={slippage_bps} produces non-positive sell price from {raw_price}"
            )
        return effective
    raise ValueError(f"Unsupported side: {side!r}")


def calculate_charges(
    side: Side,
    qty: int,
    raw_price: float,
    cfg: CostConfig | None = None,
) -> ChargeBreakdown:
    """Calculate exact NSE cash equity delivery charges and slippage for an order fill.

    Statutory taxes and exchange fees are computed on the executed fill turnover
    (``qty * apply_slippage(raw_price, side, cfg.slippage_bps)``).
    """
    config = cfg if cfg is not None else CostConfig()
    if qty < 0:
        raise ValueError(f"qty must be >= 0, got {qty!r}")
    if not math.isfinite(raw_price) or raw_price <= 0.0:
        raise ValueError(f"raw_price must be finite and > 0, got {raw_price!r}")

    _validate_non_negative("brokerage_rate", config.brokerage_rate)
    _validate_non_negative("stt_rate", config.stt_rate)
    _validate_non_negative("exchange_txn_rate", config.exchange_txn_rate)
    _validate_non_negative("sebi_rate", config.sebi_rate)
    _validate_non_negative("stamp_duty_buy_rate", config.stamp_duty_buy_rate)
    _validate_non_negative("gst_rate", config.gst_rate)
    _validate_non_negative("dp_charge_sell_inr", config.dp_charge_sell_inr)
    _validate_non_negative("slippage_bps", config.slippage_bps)

    if qty == 0:
        return ChargeBreakdown(
            brokerage=0.0,
            stt=0.0,
            exchange_txn=0.0,
            sebi_fee=0.0,
            stamp_duty=0.0,
            gst=0.0,
            dp_charge=0.0,
            slippage_cost=0.0,
        )

    effective_price = apply_slippage(raw_price, side, config.slippage_bps)
    turnover = float(qty) * effective_price
    slippage_cost = abs(effective_price - raw_price) * float(qty)

    brokerage = turnover * config.brokerage_rate
    stt = turnover * config.stt_rate
    exchange_txn = turnover * config.exchange_txn_rate
    sebi_fee = turnover * config.sebi_rate
    stamp_duty = turnover * config.stamp_duty_buy_rate if side is Side.BUY else 0.0
    gst = (brokerage + exchange_txn + sebi_fee) * config.gst_rate
    dp_charge = config.dp_charge_sell_inr if side is Side.SELL else 0.0

    return ChargeBreakdown(
        brokerage=brokerage,
        stt=stt,
        exchange_txn=exchange_txn,
        sebi_fee=sebi_fee,
        stamp_duty=stamp_duty,
        gst=gst,
        dp_charge=dp_charge,
        slippage_cost=slippage_cost,
    )


def estimate_buy_cash_required(
    qty: int,
    raw_price: float,
    cfg: CostConfig | None = None,
) -> float:
    """Return total cash outlay (fill notional + explicit charges) for a BUY order."""
    if qty == 0:
        return 0.0
    config = cfg if cfg is not None else CostConfig()
    effective_price = apply_slippage(raw_price, Side.BUY, config.slippage_bps)
    charges = calculate_charges(Side.BUY, qty, raw_price, config)
    return float(qty) * effective_price + charges.explicit_charges
