"""Live/paper stop-loss breach detection and upward-only trailing-stop ratcheting."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date

import pandas as pd

from nse_trader.storage.db import PaperPositionStop
from nse_trader.strategies.protocol import Strategy, TrailingStopStrategy


@dataclass(frozen=True, slots=True)
class StopCheckOutcome:
    symbol: str
    strategy_id: str
    as_of: date
    day_open: float
    day_high: float
    day_low: float
    day_last: float
    prev_stop: float | None
    new_stop: float | None
    prev_high: float
    new_high: float
    stop_ratcheted: bool
    stop_triggered: bool
    trigger_price: float | None
    trigger_reason: str


def _with_observation_bar(
    symbol_history: pd.DataFrame,
    *,
    as_of: date,
    day_open: float,
    day_high: float,
    day_low: float,
    day_last: float,
) -> pd.DataFrame:
    """Return a copy of ``symbol_history`` strictly <= ``as_of`` with today's bar upserted."""
    cutoff = pd.Timestamp(as_of)
    if symbol_history.empty:
        return pd.DataFrame(
            {
                "open": [day_open],
                "high": [day_high],
                "low": [day_low],
                "close": [day_last],
                "volume": [0.0],
            },
            index=pd.DatetimeIndex([cutoff], name="trade_date"),
            dtype="float64",
        )

    sliced = symbol_history.loc[symbol_history.index < cutoff].copy()
    today_row = pd.DataFrame(
        {
            "open": [day_open],
            "high": [day_high],
            "low": [day_low],
            "close": [day_last],
            "volume": [0.0],
        },
        index=pd.DatetimeIndex([cutoff], name="trade_date"),
        dtype="float64",
    )
    if sliced.empty:
        return today_row
    return pd.concat([sliced, today_row])


def evaluate_position_stop(
    *,
    stop_record: PaperPositionStop,
    as_of: date,
    day_open: float,
    day_high: float,
    day_low: float,
    day_last: float,
    symbol_history: pd.DataFrame,
    strategy: Strategy,
) -> StopCheckOutcome:
    """Evaluate gap-down/intraday stop breach first, then ratchet trailing stop upward.

    Works identically for both 30-min intraday paper checks (``nse watch``) and daily
    post-close scans (``nse scan``). Stops strictly ratchet upward and never move down.
    """
    for label, val in (
        ("day_open", day_open),
        ("day_high", day_high),
        ("day_low", day_low),
        ("day_last", day_last),
    ):
        if not math.isfinite(val) or val <= 0.0:
            raise ValueError(f"{label} must be finite and > 0, got {val!r}")

    prev_stop = stop_record.active_stop
    prev_high = stop_record.highest_price

    # 1. Check stop-loss breach strictly open-first (gap-down), then intraday low.
    if prev_stop is not None and math.isfinite(prev_stop) and prev_stop > 0.0:
        if day_open <= prev_stop:
            return StopCheckOutcome(
                symbol=stop_record.symbol,
                strategy_id=stop_record.strategy_id,
                as_of=as_of,
                day_open=day_open,
                day_high=day_high,
                day_low=day_low,
                day_last=day_last,
                prev_stop=prev_stop,
                new_stop=prev_stop,
                prev_high=prev_high,
                new_high=prev_high,
                stop_ratcheted=False,
                stop_triggered=True,
                trigger_price=day_open,
                trigger_reason=(
                    f"GAP STOP hit: open {day_open:,.2f} <= active stop {prev_stop:,.2f}"
                ),
            )
        if day_low <= prev_stop:
            ref_exit = min(day_last, prev_stop)
            return StopCheckOutcome(
                symbol=stop_record.symbol,
                strategy_id=stop_record.strategy_id,
                as_of=as_of,
                day_open=day_open,
                day_high=day_high,
                day_low=day_low,
                day_last=day_last,
                prev_stop=prev_stop,
                new_stop=prev_stop,
                prev_high=prev_high,
                new_high=prev_high,
                stop_ratcheted=False,
                stop_triggered=True,
                trigger_price=ref_exit,
                trigger_reason=(
                    f"STOP hit: low {day_low:,.2f} <= active stop {prev_stop:,.2f} "
                    f"(last {day_last:,.2f})"
                ),
            )

    # 2. Still alive: update high-water mark and ratchet trailing stop upward only.
    new_high = max(prev_high, day_last)
    new_stop = prev_stop
    stop_ratcheted = False

    if isinstance(strategy, TrailingStopStrategy):
        enriched_history = _with_observation_bar(
            symbol_history,
            as_of=as_of,
            day_open=day_open,
            day_high=day_high,
            day_low=day_low,
            day_last=day_last,
        )
        candidate = strategy.compute_trailing_stop(
            as_of=as_of,
            symbol=stop_record.symbol,
            entry_price=stop_record.entry_price,
            highest_close=new_high,
            current_stop=prev_stop,
            symbol_history=enriched_history,
        )
        if (
            candidate is not None
            and math.isfinite(candidate)
            and candidate > 0.0
            and (prev_stop is None or candidate > prev_stop + 1e-6)
        ):
            new_stop = candidate
            stop_ratcheted = True

    return StopCheckOutcome(
        symbol=stop_record.symbol,
        strategy_id=stop_record.strategy_id,
        as_of=as_of,
        day_open=day_open,
        day_high=day_high,
        day_low=day_low,
        day_last=day_last,
        prev_stop=prev_stop,
        new_stop=new_stop,
        prev_high=prev_high,
        new_high=new_high,
        stop_ratcheted=stop_ratcheted,
        stop_triggered=False,
        trigger_price=None,
        trigger_reason="",
    )
