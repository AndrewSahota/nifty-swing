"""Strategy Protocol and registry (strictly pure: imports only core/ and pandas)."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Protocol, runtime_checkable

import pandas as pd

from nse_trader.core.types import Signal


@dataclass(frozen=True, slots=True)
class PrecomputedSignals:
    """Strictly causal (<= T) precomputed daily signals & ATR cache for fast backtests."""

    buy_signals_by_date: Mapping[date, tuple[Signal, ...]]
    sell_signals_by_date: Mapping[date, Mapping[str, Signal]]
    trailing_atr_by_symbol: Mapping[str, Mapping[date, float]] = field(default_factory=dict)
    trailing_stop_atr_mult: float | None = None


@runtime_checkable
class Strategy(Protocol):
    """Daily post-close signal generator receiving strictly sliced history <= as_of."""

    strategy_id: str

    def generate_signals(
        self,
        as_of: date,
        history: Mapping[str, pd.DataFrame],  # Guaranteed sliced to trade_date <= as_of
        benchmark: pd.DataFrame,  # ^NSEI sliced to trade_date <= as_of
        open_positions: frozenset[str],
    ) -> tuple[Signal, ...]: ...


@runtime_checkable
class TrailingStopStrategy(Strategy, Protocol):
    """Optional protocol extension for strategies that ratchet protective stops post-close."""

    def compute_trailing_stop(
        self,
        as_of: date,
        symbol: str,
        entry_price: float,
        highest_close: float,
        current_stop: float | None,
        symbol_history: pd.DataFrame,  # Guaranteed sliced to trade_date <= as_of
    ) -> float | None: ...


@runtime_checkable
class PrecomputedStrategy(Strategy, Protocol):
    """Optional fast-path protocol computing strictly causal (<= T) signals once per window."""

    def precompute_signals(
        self,
        market_data: Mapping[str, pd.DataFrame],  # Guaranteed truncated <= end_date
        benchmark: pd.DataFrame,  # ^NSEI truncated <= end_date
    ) -> PrecomputedSignals: ...


StrategyFactory = Callable[[], Strategy]

_REGISTRY: dict[str, StrategyFactory] = {}


def register_strategy(strategy_id: str, factory: StrategyFactory) -> None:
    """Register a strategy factory by its unique strategy_id."""
    if not strategy_id.strip():
        raise ValueError("strategy_id must be non-empty")
    _REGISTRY[strategy_id] = factory


def get_strategy(strategy_id: str) -> Strategy:
    """Instantiate a registered strategy by strategy_id."""
    if strategy_id not in _REGISTRY:
        available = ", ".join(sorted(_REGISTRY)) or "(none)"
        raise KeyError(f"Unknown strategy {strategy_id!r}. Available: {available}")
    return _REGISTRY[strategy_id]()


def list_strategies() -> tuple[str, ...]:
    """Return all registered strategy IDs sorted alphabetically."""
    return tuple(sorted(_REGISTRY))
