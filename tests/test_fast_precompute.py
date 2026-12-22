"""Parity and zero-lookahead verification for vectorized causal strategy precomputation."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from nse_trader.core.types import DailyBar, MarketId, Signal, SplitMode
from nse_trader.engine.backtester import BacktestConfig, run_backtest
from nse_trader.storage.db import Database
from nse_trader.strategies import (
    EmaCrossoverStrategy,
    HvBreakoutStrategy,
    MomentumTrendStrategy,
    make_ema_regime_strategy,
)
from nse_trader.strategies.protocol import PrecomputedStrategy, Strategy, TrailingStopStrategy


class _SlowWrapperStrategy:
    """Wraps a built-in strategy without precompute_signals to force the day-by-day slow path."""

    def __init__(self, inner: Strategy) -> None:
        self._inner = inner
        self.strategy_id = inner.strategy_id

    def generate_signals(
        self,
        as_of: date,
        history: Mapping[str, pd.DataFrame],
        benchmark: pd.DataFrame,
        open_positions: frozenset[str],
    ) -> tuple[Signal, ...]:
        return self._inner.generate_signals(as_of, history, benchmark, open_positions)


class _SlowTrailingWrapperStrategy(_SlowWrapperStrategy):
    """Wraps a TrailingStopStrategy without precompute_signals."""

    def compute_trailing_stop(
        self,
        as_of: date,
        symbol: str,
        entry_price: float,
        highest_close: float,
        current_stop: float | None,
        symbol_history: pd.DataFrame,
    ) -> float | None:
        assert isinstance(self._inner, TrailingStopStrategy)
        return self._inner.compute_trailing_stop(
            as_of, symbol, entry_price, highest_close, current_stop, symbol_history
        )


def _make_synthetic_market() -> tuple[dict[str, pd.DataFrame], pd.DataFrame]:
    rng = np.random.default_rng(42)
    n = 360
    dates = pd.bdate_range("2021-01-04", periods=n)

    bench_rets = rng.normal(0.0008, 0.008, size=n)
    bench_closes = 15_000.0 * np.cumprod(1.0 + bench_rets)
    bench_opens = np.concatenate([[bench_closes[0]], bench_closes[:-1]])
    bench_df = pd.DataFrame(
        {
            "open": bench_opens,
            "high": np.maximum(bench_opens, bench_closes) * 1.006,
            "low": np.minimum(bench_opens, bench_closes) * 0.994,
            "close": bench_closes,
            "volume": np.full(n, 50_000_000.0),
        },
        index=pd.DatetimeIndex(dates, name="trade_date"),
        dtype="float64",
    )

    market: dict[str, pd.DataFrame] = {}
    for idx in range(6):
        drift = 0.0012 if idx % 2 == 0 else 0.0004
        vol = 0.016 + 0.003 * idx
        rets = rng.normal(drift, vol, size=n)
        closes = (300.0 + idx * 150.0) * np.cumprod(1.0 + rets)
        opens = np.concatenate([[closes[0]], closes[:-1]])
        highs = np.maximum(opens, closes) * (1.0 + rng.uniform(0.003, 0.02, size=n))
        lows = np.minimum(opens, closes) * (1.0 - rng.uniform(0.003, 0.02, size=n))
        volumes = rng.uniform(600_000.0, 2_500_000.0, size=n)
        market[f"SYN{idx}.NS"] = pd.DataFrame(
            {
                "open": opens,
                "high": highs,
                "low": lows,
                "close": closes,
                "volume": volumes,
            },
            index=pd.DatetimeIndex(dates, name="trade_date"),
            dtype="float64",
        )
    return market, bench_df


class TestFastPrecomputeParity:
    @pytest.mark.parametrize(
        "factory",
        [
            HvBreakoutStrategy,
            EmaCrossoverStrategy,
            make_ema_regime_strategy,
            MomentumTrendStrategy,
        ],
    )
    def test_fast_precompute_matches_slow_day_by_day_exactly(self, factory: object) -> None:
        assert callable(factory)
        fast_strat = factory()
        assert isinstance(fast_strat, PrecomputedStrategy)
        slow_strat: Strategy = (
            _SlowTrailingWrapperStrategy(fast_strat)
            if isinstance(fast_strat, TrailingStopStrategy)
            else _SlowWrapperStrategy(fast_strat)
        )

        market, bench = _make_synthetic_market()
        cfg = BacktestConfig(
            starting_capital=50_000.0,
            max_positions=3,
            split=SplitMode.DISCOVERY,
            start_date=date(2021, 11, 1),
            end_date=date(2022, 5, 20),
        )

        fast_res = run_backtest(fast_strat, market, bench, cfg)
        slow_res = run_backtest(slow_strat, market, bench, cfg)

        assert len(fast_res.trades) == len(slow_res.trades)
        assert fast_res.final_cash == pytest.approx(slow_res.final_cash, abs=1e-6)
        assert fast_res.final_equity == pytest.approx(slow_res.final_equity, abs=1e-6)
        for ft, st in zip(fast_res.trades, slow_res.trades, strict=True):
            assert ft.symbol == st.symbol
            assert ft.entry_date == st.entry_date
            assert ft.exit_date == st.exit_date
            assert ft.qty == st.qty
            assert ft.exit_reason == st.exit_reason
            assert ft.net_pnl == pytest.approx(st.net_pnl, abs=1e-6)

    @pytest.mark.parametrize(
        "factory",
        [
            HvBreakoutStrategy,
            EmaCrossoverStrategy,
            make_ema_regime_strategy,
            MomentumTrendStrategy,
        ],
    )
    def test_precompute_signals_has_zero_lookahead(self, factory: object) -> None:
        assert callable(factory)
        strat = factory()
        assert isinstance(strat, PrecomputedStrategy)
        market, bench = _make_synthetic_market()
        cutoff = date(2022, 2, 15)

        mutated_market: dict[str, pd.DataFrame] = {}
        for sym, df in market.items():
            m = df.copy()
            after = m.index > pd.Timestamp(cutoff)
            m.loc[after, ["open", "high", "low", "close"]] *= 5.0
            m.loc[after, "volume"] *= 20.0
            mutated_market[sym] = m
        mutated_bench = bench.copy()
        mutated_bench.loc[mutated_bench.index > pd.Timestamp(cutoff), "close"] *= 0.2

        base_pre = strat.precompute_signals(market, bench)
        mut_pre = strat.precompute_signals(mutated_market, mutated_bench)

        base_buys_le = {d: s for d, s in base_pre.buy_signals_by_date.items() if d <= cutoff}
        mut_buys_le = {d: s for d, s in mut_pre.buy_signals_by_date.items() if d <= cutoff}
        assert base_buys_le == mut_buys_le

        base_sells_le = {d: s for d, s in base_pre.sell_signals_by_date.items() if d <= cutoff}
        mut_sells_le = {d: s for d, s in mut_pre.sell_signals_by_date.items() if d <= cutoff}
        assert base_sells_le == mut_sells_le

    def test_bulk_get_all_bars_dataframes_matches_single_queries(self, tmp_path: Path) -> None:
        with Database(tmp_path / "bulk.db") as db:
            bars = [
                DailyBar(
                    "A.NS", MarketId.NSE_EQ, date(2023, 1, 2), 100.0, 105.0, 99.0, 104.0, 10.0
                ),
                DailyBar(
                    "A.NS", MarketId.NSE_EQ, date(2023, 1, 3), 104.0, 108.0, 103.0, 107.0, 12.0
                ),
                DailyBar(
                    "B.NS", MarketId.NSE_EQ, date(2023, 1, 2), 200.0, 210.0, 195.0, 205.0, 20.0
                ),
            ]
            db.upsert_daily_bars(bars)
            bulk = db.get_all_bars_dataframes(date(2023, 1, 2), date(2023, 1, 3))
            assert set(bulk) == {"A.NS", "B.NS"}
            for sym in ("A.NS", "B.NS"):
                single = db.get_bars_dataframe(sym, date(2023, 1, 2), date(2023, 1, 3))
                pd.testing.assert_frame_equal(bulk[sym], single)
