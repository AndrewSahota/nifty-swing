"""Deterministic synthetic OHLCV unit tests for hv_breakout, ema_crossover, and report writer."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from nse_trader.core.types import Side, SplitMode
from nse_trader.engine.backtester import BacktestConfig, run_backtest
from nse_trader.engine.report import format_bakeoff_markdown
from nse_trader.strategies import (
    EmaCrossoverStrategy,
    HvBreakoutConfig,
    HvBreakoutStrategy,
    MomentumTrendStrategy,
    compute_atr_from_frame,
    get_strategy,
    list_strategies,
)


def _build_synthetic_series(
    closes: list[float],
    volumes: list[float] | None = None,
    spread: float = 2.0,
    start: str = "2022-01-03",
) -> pd.DataFrame:
    n = len(closes)
    dates = pd.bdate_range(start=start, periods=n)
    # Default 1,000,000 shares @ ~200 INR = ~20 Cr/day median turnover (liquid NSE stock)
    vols = volumes if volumes is not None else [1_000_000.0] * n
    opens = [closes[0], *closes[:-1]]
    highs = [max(o, c) + spread for o, c in zip(opens, closes, strict=True)]
    lows = [max(0.1, min(o, c) - spread) for o, c in zip(opens, closes, strict=True)]
    return pd.DataFrame(
        {
            "open": opens,
            "high": highs,
            "low": lows,
            "close": closes,
            "volume": vols,
        },
        index=pd.DatetimeIndex(dates, name="trade_date"),
        dtype="float64",
    )


class TestRegistry:
    def test_builtin_strategies_registered(self) -> None:
        registered = list_strategies()
        assert "hv_breakout" in registered
        assert "hv_trend" in registered
        assert "ema_crossover" in registered
        assert "ema_regime" in registered
        assert "momentum_trend" in registered
        assert get_strategy("hv_breakout").strategy_id == "hv_breakout"
        assert get_strategy("hv_trend").strategy_id == "hv_trend"
        assert get_strategy("ema_crossover").strategy_id == "ema_crossover"
        assert get_strategy("ema_regime").strategy_id == "ema_regime"
        assert get_strategy("momentum_trend").strategy_id == "momentum_trend"


class TestHvBreakoutStrategy:
    def _make_uptrend_with_breakout(
        self,
        breakout_vol_mult: float = 2.0,
        breakout_jump: float = 15.0,
        base_volume: float = 1_000_000.0,
    ) -> tuple[pd.DataFrame, date]:
        # 210 days of gentle uptrend: 100 -> 200, then flat 20-day consolidation at 200,
        # then final day breaks cleanly above prior 20-day high on high volume.
        closes = list(np.linspace(100.0, 200.0, 190)) + [200.0] * 20
        volumes = [base_volume] * len(closes)
        closes.append(200.0 + breakout_jump)
        volumes.append(base_volume * breakout_vol_mult)
        df = _build_synthetic_series(closes, volumes=volumes, spread=2.0)
        as_of = pd.Timestamp(df.index[-1]).date()
        return df, as_of

    def test_emits_buy_on_confirmed_high_volume_breakout_and_computes_atr_stop(self) -> None:
        stock_df, as_of = self._make_uptrend_with_breakout(breakout_vol_mult=2.2)
        bench_closes = list(np.linspace(15_000.0, 20_000.0, len(stock_df)))
        bench_df = _build_synthetic_series(bench_closes)

        strat = HvBreakoutStrategy()
        signals = strat.generate_signals(
            as_of=as_of,
            history={"WINNER.NS": stock_df},
            benchmark=bench_df,
            open_positions=frozenset(),
        )

        assert len(signals) == 1
        sig = signals[0]
        assert sig.symbol == "WINNER.NS"
        assert sig.side is Side.BUY
        assert sig.trade_date == as_of
        assert sig.stop_price is not None

        expected_atr = compute_atr_from_frame(stock_df, 14)
        assert expected_atr is not None
        expected_stop = float(stock_df["close"].iloc[-1]) - 2.0 * expected_atr
        assert sig.stop_price == pytest.approx(expected_stop)
        assert sig.rank_score > 0.0

    def test_regime_filter_blocks_new_buys_below_nifty_200_sma(self) -> None:
        stock_df, as_of = self._make_uptrend_with_breakout(breakout_vol_mult=2.5)
        # Bearish benchmark: declines steadily so close < SMA(200)
        bear_closes = list(np.linspace(20_000.0, 14_000.0, len(stock_df)))
        bear_df = _build_synthetic_series(bear_closes)

        strat_filtered = HvBreakoutStrategy(HvBreakoutConfig(use_regime_filter=True))
        assert (
            strat_filtered.generate_signals(
                as_of=as_of,
                history={"WINNER.NS": stock_df},
                benchmark=bear_df,
                open_positions=frozenset(),
            )
            == ()
        )

        # Disabling regime filter allows the signal through
        strat_unfiltered = HvBreakoutStrategy(HvBreakoutConfig(use_regime_filter=False))
        sigs = strat_unfiltered.generate_signals(
            as_of=as_of,
            history={"WINNER.NS": stock_df},
            benchmark=bear_df,
            open_positions=frozenset(),
        )
        assert len(sigs) == 1

    def test_low_volume_breakout_rejected(self) -> None:
        stock_df, as_of = self._make_uptrend_with_breakout(breakout_vol_mult=1.2)
        bench_df = _build_synthetic_series(list(np.linspace(15_000.0, 20_000.0, len(stock_df))))

        strat = HvBreakoutStrategy()
        assert (
            strat.generate_signals(
                as_of=as_of,
                history={"WEAKVOL.NS": stock_df},
                benchmark=bench_df,
                open_positions=frozenset(),
            )
            == ()
        )

    def test_illiquid_low_rupee_turnover_and_circuit_lock_rejected(self) -> None:
        # 1,000 shares @ INR 200 = INR 2 Lakh/day (far below INR 10 Cr liquidity floor)
        illiquid_df, as_of = self._make_uptrend_with_breakout(
            breakout_vol_mult=3.0, base_volume=1_000.0
        )
        bench_df = _build_synthetic_series(
            list(np.linspace(15_000.0, 20_000.0, len(illiquid_df)))
        )
        strat = HvBreakoutStrategy()
        assert (
            strat.generate_signals(
                as_of=as_of,
                history={"ILLIQ.NS": illiquid_df},
                benchmark=bench_df,
                open_positions=frozenset(),
            )
            == ()
        )

        # Circuit-locked zero-range signal bar (high == low) rejected even if liquid
        locked_df, as_of2 = self._make_uptrend_with_breakout(breakout_vol_mult=2.5)
        last_close = float(locked_df["close"].iloc[-1])
        locked_df.iloc[-1, locked_df.columns.get_loc("open")] = last_close
        locked_df.iloc[-1, locked_df.columns.get_loc("high")] = last_close
        locked_df.iloc[-1, locked_df.columns.get_loc("low")] = last_close
        assert (
            strat.generate_signals(
                as_of=as_of2,
                history={"LOCKED.NS": locked_df},
                benchmark=bench_df,
                open_positions=frozenset(),
            )
            == ()
        )

    def test_trailing_stop_activates_only_in_profit(self) -> None:
        stock_df, as_of = self._make_uptrend_with_breakout()
        strat = HvBreakoutStrategy()
        last_close = float(stock_df["close"].iloc[-1])

        # Underwater -> None (keep initial stop)
        assert (
            strat.compute_trailing_stop(
                as_of=as_of,
                symbol="WINNER.NS",
                entry_price=last_close + 10.0,
                highest_close=last_close,
                current_stop=180.0,
                symbol_history=stock_df,
            )
            is None
        )

        # In profit -> highest_close - 2.5 * ATR(14)
        atr14 = compute_atr_from_frame(stock_df, 14)
        assert atr14 is not None
        trail = strat.compute_trailing_stop(
            as_of=as_of,
            symbol="WINNER.NS",
            entry_price=last_close - 25.0,
            highest_close=last_close + 5.0,
            current_stop=180.0,
            symbol_history=stock_df,
        )
        assert trail == pytest.approx((last_close + 5.0) - 2.5 * atr14)

    def test_hv_trend_disables_atr_trail_and_exits_below_sma50(self) -> None:
        stock_df, as_of = self._make_uptrend_with_breakout()
        hv_trend = get_strategy("hv_trend")
        assert isinstance(hv_trend, HvBreakoutStrategy)
        last_close = float(stock_df["close"].iloc[-1])

        # Trailing ATR stop must be disabled (returns None even when strongly in profit)
        assert (
            hv_trend.compute_trailing_stop(
                as_of=as_of,
                symbol="WINNER.NS",
                entry_price=last_close - 50.0,
                highest_close=last_close + 10.0,
                current_stop=150.0,
                symbol_history=stock_df,
            )
            is None
        )

        # Open position closing below 50-SMA triggers a SELL signal even in bearish regime
        breakdown = list(np.linspace(150.0, 220.0, 180)) + list(np.linspace(215.0, 140.0, 40))
        bd_df = _build_synthetic_series(breakdown)
        bear_bench = _build_synthetic_series(list(np.linspace(21_000.0, 15_000.0, len(bd_df))))
        bd_as_of = pd.Timestamp(bd_df.index[-1]).date()

        exits = hv_trend.generate_signals(
            as_of=bd_as_of,
            history={"BROKEN.NS": bd_df},
            benchmark=bear_bench,
            open_positions=frozenset({"BROKEN.NS"}),
        )
        assert len(exits) == 1
        assert exits[0].strategy_id == "hv_trend"
        assert exits[0].side is Side.SELL
        assert "SMA(50)" in exits[0].reason


class TestEmaCrossoverStrategy:
    def test_buy_on_bullish_cross_and_sell_on_bearish_cross(self) -> None:
        # Downtrend (EMA9 < EMA21), then sharp rally (EMA9 crosses above EMA21),
        # then sharp drop (EMA9 crosses back below EMA21).
        closes = (
            list(np.linspace(200.0, 120.0, 40))
            + list(np.linspace(125.0, 220.0, 20))
            + list(np.linspace(210.0, 110.0, 20))
        )
        df = _build_synthetic_series(closes)
        strat = EmaCrossoverStrategy()

        buy_dates: list[date] = []
        sell_dates: list[date] = []
        is_open = False

        for i in range(25, len(df)):
            sliced = df.iloc[: i + 1]
            as_of = pd.Timestamp(sliced.index[-1]).date()
            open_pos = frozenset({"EMA.NS"}) if is_open else frozenset()
            sigs = strat.generate_signals(
                as_of=as_of,
                history={"EMA.NS": sliced},
                benchmark=sliced,
                open_positions=open_pos,
            )
            for s in sigs:
                if s.side is Side.BUY:
                    assert s.stop_price is None
                    buy_dates.append(as_of)
                    is_open = True
                elif s.side is Side.SELL:
                    sell_dates.append(as_of)
                    is_open = False

        assert len(buy_dates) == 1
        assert len(sell_dates) == 1
        assert buy_dates[0] < sell_dates[0]

    def test_ema_rejects_illiquid_stock_below_turnover_floor(self) -> None:
        closes = list(np.linspace(200.0, 120.0, 40)) + list(np.linspace(125.0, 220.0, 20))
        # Tiny 1,000-share volume (~INR 1.5 Lakh/day turnover) -> rejected
        illiquid = _build_synthetic_series(closes, volumes=[1_000.0] * len(closes))
        strat = EmaCrossoverStrategy()
        for i in range(25, len(illiquid)):
            sliced = illiquid.iloc[: i + 1]
            as_of = pd.Timestamp(sliced.index[-1]).date()
            sigs = strat.generate_signals(as_of, {"ILLIQ.NS": sliced}, sliced, frozenset())
            assert sigs == ()


class TestMomentumTrendStrategy:
    def test_ranks_smooth_uptrend_higher_than_noisy_and_respects_regime_and_exit(self) -> None:
        n = 220
        # Smooth steady leader: 100 -> 200 with low daily noise
        smooth_closes = [
            100.0 + (100.0 * i / (n - 1)) + (0.4 if i % 2 == 0 else -0.4)
            for i in range(n)
        ]
        # Noisy choppy leader: same total gain 100 -> 200, much higher volatility
        noisy_closes = [
            100.0 + (100.0 * i / (n - 1)) + (6.0 if i % 2 == 0 else -6.0)
            for i in range(n)
        ]
        smooth_df = _build_synthetic_series(smooth_closes, spread=1.0)
        noisy_df = _build_synthetic_series(noisy_closes, spread=2.0)
        bull_bench = _build_synthetic_series(list(np.linspace(15_000.0, 21_000.0, n)))
        bear_bench = _build_synthetic_series(list(np.linspace(21_000.0, 15_000.0, n)))
        as_of = pd.Timestamp(smooth_df.index[-1]).date()

        strat = MomentumTrendStrategy()
        sigs = strat.generate_signals(
            as_of=as_of,
            history={"SMOOTH.NS": smooth_df, "NOISY.NS": noisy_df},
            benchmark=bull_bench,
            open_positions=frozenset(),
        )
        by_sym = {s.symbol: s for s in sigs}
        assert set(by_sym) == {"SMOOTH.NS", "NOISY.NS"}
        assert by_sym["SMOOTH.NS"].rank_score > by_sym["NOISY.NS"].rank_score
        assert by_sym["SMOOTH.NS"].stop_price is not None

        # Bearish benchmark suppresses new buys
        assert (
            strat.generate_signals(
                as_of=as_of,
                history={"SMOOTH.NS": smooth_df},
                benchmark=bear_bench,
                open_positions=frozenset(),
            )
            == ()
        )

        # Open position closing below 100-SMA triggers SELL exit even in bearish regime
        breakdown_closes = list(np.linspace(150.0, 200.0, 160)) + list(
            np.linspace(198.0, 120.0, 60)
        )
        bd_df = _build_synthetic_series(breakdown_closes)
        bd_as_of = pd.Timestamp(bd_df.index[-1]).date()
        exits = strat.generate_signals(
            as_of=bd_as_of,
            history={"BROKEN.NS": bd_df},
            benchmark=bear_bench,
            open_positions=frozenset({"BROKEN.NS"}),
        )
        assert len(exits) == 1
        assert exits[0].side is Side.SELL
        assert exits[0].symbol == "BROKEN.NS"


class TestReportWriter:
    def test_markdown_report_contains_required_sections_and_disclaimer(self) -> None:
        closes = (
            list(np.linspace(200.0, 120.0, 35))
            + list(np.linspace(125.0, 220.0, 25))
            + list(np.linspace(210.0, 140.0, 20))
        )
        df = _build_synthetic_series(closes, start="2023-01-02")
        start_dt = pd.Timestamp(df.index[0]).date()
        end_dt = pd.Timestamp(df.index[-1]).date()
        cfg = BacktestConfig(
            starting_capital=50_000.0,
            max_positions=3,
            split=SplitMode.DISCOVERY,
            start_date=start_dt,
            end_date=end_dt,
        )
        res = run_backtest(EmaCrossoverStrategy(), {"EMA.NS": df}, df, cfg)
        md = format_bakeoff_markdown([res])

        assert "Survivorship-Bias Disclaimer" in md
        assert "NIFTY 50" in md
        assert "`ema_crossover`" in md
        assert "## Summary Comparison" in md
        assert "## Calendar-Year Returns (%)" in md
        assert "## Execution & Exit Breakdown" in md
