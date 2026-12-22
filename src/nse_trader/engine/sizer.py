"""Whole-share position sizer supporting equal-slot, waterfall, tiered, and ATR-risk modes."""

from __future__ import annotations

import math
from dataclasses import dataclass

from nse_trader.core.costs import apply_slippage, estimate_buy_cash_required
from nse_trader.core.types import CostConfig, Side, SizingConfig, SizingMode


@dataclass(frozen=True, slots=True)
class PositionSize:
    qty: int
    slot_budget: float
    usable_cash: float
    buffered_unit_price: float
    estimated_cash_required: float


def compute_slot_budget(total_equity: float, max_positions: int) -> float:
    """Return the equal-slot capital allocation for a single portfolio slot."""
    if max_positions < 1:
        raise ValueError(f"max_positions must be >= 1, got {max_positions!r}")
    if not math.isfinite(total_equity) or total_equity < 0.0:
        raise ValueError(f"total_equity must be finite and >= 0, got {total_equity!r}")
    return total_equity / float(max_positions)


def resolve_effective_limits(
    total_equity: float,
    max_positions: int,
    sizing_cfg: SizingConfig | None = None,
) -> tuple[int, float, float]:
    """Return ``(effective_max_positions, max_position_pct, min_ticket_pct)`` for equity.

    In ``TIERED_WATERFALL`` mode, concentration automatically widens as the account compounds:
    - < INR 25,000 : up to 3 positions (2 core @ 50% cap + waterfall leftover >= 20% floor)
    - INR 25k-50k  : up to 3 positions (40% cap, 12% floor)
    - INR 50k-100k : up to 5 positions (35% cap, 10% floor)
    - >= INR 100k  : up to 6 positions (25% cap, 8% floor)
    """
    if max_positions < 1:
        raise ValueError(f"max_positions must be >= 1, got {max_positions!r}")
    if not math.isfinite(total_equity) or total_equity < 0.0:
        raise ValueError(f"total_equity must be finite and >= 0, got {total_equity!r}")

    cfg = sizing_cfg if sizing_cfg is not None else SizingConfig()
    if cfg.mode is SizingMode.EQUAL_SLOT:
        return (max_positions, 100.0 / float(max_positions), 0.0)

    if cfg.mode is SizingMode.TIERED_WATERFALL:
        if total_equity < 25_000.0:
            return (3, 50.0, 20.0)
        if total_equity < 50_000.0:
            return (3, 40.0, 12.0)
        if total_equity < 100_000.0:
            return (5, 35.0, 10.0)
        return (6, 25.0, 8.0)

    if not math.isfinite(cfg.max_position_pct) or not (0.0 < cfg.max_position_pct <= 100.0):
        raise ValueError(f"max_position_pct must be in (0, 100], got {cfg.max_position_pct!r}")
    if not math.isfinite(cfg.min_ticket_pct) or not (0.0 <= cfg.min_ticket_pct <= 100.0):
        raise ValueError(f"min_ticket_pct must be in [0, 100], got {cfg.min_ticket_pct!r}")
    return (max_positions, cfg.max_position_pct, cfg.min_ticket_pct)


def format_sizing_label(max_positions: int, sizing_cfg: SizingConfig | None = None) -> str:
    """Return a concise human-readable label for bake-off reports."""
    cfg = sizing_cfg if sizing_cfg is not None else SizingConfig()
    if cfg.mode is SizingMode.EQUAL_SLOT:
        return f"equal_slot({max_positions})"
    if cfg.mode is SizingMode.TIERED_WATERFALL:
        return "tiered_waterfall"
    if cfg.mode is SizingMode.RANK_WATERFALL:
        return f"waterfall({max_positions}, {cfg.max_position_pct:.0f}%)"
    return f"atr_risk({cfg.risk_per_trade_pct:.1f}%, {max_positions}, {cfg.max_position_pct:.0f}%)"


def size_position(
    total_equity: float,
    available_cash: float,
    max_positions: int,
    raw_price: float,
    cost_cfg: CostConfig | None = None,
    *,
    sizing_cfg: SizingConfig | None = None,
    stop_price: float | None = None,
) -> PositionSize:
    """Compute whole-share BUY quantity without ever overspending budget or cash.

    Uses ``core.costs.estimate_buy_cash_required`` as the single cost kernel so slippage
    and all Indian delivery statutory charges are reserved upfront. Returns ``qty = 0``
    cleanly when even 1 share exceeds ``usable_cash``, violates ``min_ticket_pct``, or has
    an invalid/inverted stop distance in ``ATR_RISK`` mode.
    """
    if not math.isfinite(available_cash):
        raise ValueError(f"available_cash must be finite, got {available_cash!r}")
    if not math.isfinite(raw_price) or raw_price <= 0.0:
        raise ValueError(f"raw_price must be finite and > 0, got {raw_price!r}")

    cfg = cost_cfg if cost_cfg is not None else CostConfig()
    scfg = sizing_cfg if sizing_cfg is not None else SizingConfig()
    eff_max_pos, max_pos_pct, min_ticket_pct = resolve_effective_limits(
        total_equity=total_equity,
        max_positions=max_positions,
        sizing_cfg=scfg,
    )

    if scfg.mode is SizingMode.EQUAL_SLOT:
        slot_budget = compute_slot_budget(total_equity, eff_max_pos)
    else:
        slot_budget = total_equity * (max_pos_pct / 100.0)

    usable_cash = max(0.0, min(slot_budget, available_cash))
    buffered_price = estimate_buy_cash_required(1, raw_price, cfg)
    min_ticket_inr = total_equity * (min_ticket_pct / 100.0)

    if usable_cash <= 0.0 or buffered_price <= 0.0:
        return PositionSize(
            qty=0,
            slot_budget=slot_budget,
            usable_cash=usable_cash,
            buffered_unit_price=buffered_price,
            estimated_cash_required=0.0,
        )

    if scfg.mode is not SizingMode.EQUAL_SLOT and usable_cash + 1e-9 < min_ticket_inr:
        return PositionSize(
            qty=0,
            slot_budget=slot_budget,
            usable_cash=usable_cash,
            buffered_unit_price=buffered_price,
            estimated_cash_required=0.0,
        )

    cash_qty = math.floor(usable_cash / buffered_price)

    if scfg.mode is SizingMode.ATR_RISK:
        risk_pct = scfg.risk_per_trade_pct
        if not math.isfinite(risk_pct) or not (0.0 < risk_pct <= 25.0):
            raise ValueError(
                f"risk_per_trade_pct must be in (0, 25], got {risk_pct!r}"
            )
        effective_entry = apply_slippage(raw_price, Side.BUY, cfg.slippage_bps)
        if stop_price is None or not math.isfinite(stop_price) or effective_entry <= stop_price:
            return PositionSize(
                qty=0,
                slot_budget=slot_budget,
                usable_cash=usable_cash,
                buffered_unit_price=buffered_price,
                estimated_cash_required=0.0,
            )
        per_share_risk = effective_entry - stop_price
        risk_budget = total_equity * (scfg.risk_per_trade_pct / 100.0)
        risk_qty = math.floor(risk_budget / per_share_risk)
        qty = min(cash_qty, risk_qty)
    else:
        qty = cash_qty

    # Guard against floating-point rounding causing exact outlay to exceed usable_cash.
    while qty > 0 and estimate_buy_cash_required(qty, raw_price, cfg) > usable_cash:
        qty -= 1

    est_cash = estimate_buy_cash_required(qty, raw_price, cfg) if qty > 0 else 0.0
    if scfg.mode is not SizingMode.EQUAL_SLOT and qty > 0 and est_cash + 1e-9 < min_ticket_inr:
        return PositionSize(
            qty=0,
            slot_budget=slot_budget,
            usable_cash=usable_cash,
            buffered_unit_price=buffered_price,
            estimated_cash_required=0.0,
        )

    return PositionSize(
        qty=qty,
        slot_budget=slot_budget,
        usable_cash=usable_cash,
        buffered_unit_price=buffered_price,
        estimated_cash_required=est_cash,
    )
