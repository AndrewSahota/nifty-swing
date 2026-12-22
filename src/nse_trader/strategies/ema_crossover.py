"""Strategy 2: 9/21 EMA Crossover (honest unfiltered YouTube baseline benchmark)."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

from nse_trader.core.types import Side, Signal
from nse_trader.strategies.hv_breakout import (
    compute_atr_from_frame,
    compute_atr_series,
    compute_bullish_benchmark_dates,
)
from nse_trader.strategies.protocol import PrecomputedSignals, register_strategy


@dataclass(frozen=True, slots=True)
class EmaCrossoverConfig:
    fast_period: int = 9
    slow_period: int = 21
    volume_lookback: int = 20
    min_median_turnover_inr: float = 100_000_000.0  # INR 10 Cr/day 20d median turnover
    ema_window_bars: int = 200
    use_regime_filter: bool = False
    benchmark_sma: int = 200
    require_above_sma200: bool = False
    atr_period: int = 14
    stop_atr_mult: float | None = None


class EmaCrossoverStrategy:
    """9/21 EMA crossover baseline (optionally with NIFTY 200-SMA regime & ATR stop)."""

    strategy_id: str = "ema_crossover"

    def __init__(
        self,
        config: EmaCrossoverConfig | None = None,
        strategy_id: str = "ema_crossover",
    ) -> None:
        self.strategy_id = strategy_id
        self.config = config if config is not None else EmaCrossoverConfig()
        if self.config.fast_period >= self.config.slow_period:
            raise ValueError("fast_period must be strictly less than slow_period")
        self._min_bars = max(
            self.config.slow_period + 1,
            self.config.volume_lookback + 1,
            200 if self.config.require_above_sma200 else 0,
            (self.config.atr_period + 1) if self.config.stop_atr_mult is not None else 0,
        )

    def _benchmark_is_bullish(self, benchmark: pd.DataFrame) -> bool:
        if not self.config.use_regime_filter:
            return True
        period = self.config.benchmark_sma
        if len(benchmark) < period:
            return False
        closes = benchmark["close"].iloc[-period:].to_numpy(dtype="float64")
        sma = float(np.mean(closes))
        last_close = float(closes[-1])
        return math.isfinite(sma) and math.isfinite(last_close) and last_close > sma

    def generate_signals(
        self,
        as_of: date,
        history: Mapping[str, pd.DataFrame],
        benchmark: pd.DataFrame,
        open_positions: frozenset[str],
    ) -> tuple[Signal, ...]:
        cfg = self.config
        allow_new_buys = self._benchmark_is_bullish(benchmark)
        signals: list[Signal] = []

        for sym, df in history.items():
            if len(df) < self._min_bars:
                continue
            if pd.Timestamp(df.index[-1]).date() != as_of:
                continue

            tail = df.iloc[-max(cfg.ema_window_bars, self._min_bars) :]
            close_series = tail["close"]
            ema_fast = close_series.ewm(span=cfg.fast_period, adjust=False).mean()
            ema_slow = close_series.ewm(span=cfg.slow_period, adjust=False).mean()

            prev_fast = float(ema_fast.iloc[-2])
            curr_fast = float(ema_fast.iloc[-1])
            prev_slow = float(ema_slow.iloc[-2])
            curr_slow = float(ema_slow.iloc[-1])

            if sym in open_positions:
                if prev_fast >= prev_slow and curr_fast < curr_slow:
                    signals.append(
                        Signal(
                            strategy_id=self.strategy_id,
                            symbol=sym,
                            trade_date=as_of,
                            side=Side.SELL,
                            stop_price=None,
                            rank_score=0.0,
                            reason=f"EMA({cfg.fast_period}) crossed below EMA({cfg.slow_period})",
                        )
                    )
            elif allow_new_buys and prev_fast <= prev_slow and curr_fast > curr_slow:
                high_today = float(tail["high"].iloc[-1])
                low_today = float(tail["low"].iloc[-1])
                if high_today <= low_today:
                    continue

                closes = tail["close"].to_numpy(dtype="float64")
                volumes = tail["volume"].to_numpy(dtype="float64")
                if cfg.min_median_turnover_inr > 0.0:
                    turnovers = (
                        closes[-cfg.volume_lookback :] * volumes[-cfg.volume_lookback :]
                    )
                    if float(np.median(turnovers)) < cfg.min_median_turnover_inr:
                        continue

                if cfg.require_above_sma200:
                    sma200 = float(np.mean(closes[-200:]))
                    if float(closes[-1]) <= sma200:
                        continue

                stop_price: float | None = None
                if cfg.stop_atr_mult is not None:
                    atr_val = compute_atr_from_frame(tail, cfg.atr_period)
                    if atr_val is None:
                        continue
                    candidate = float(closes[-1]) - cfg.stop_atr_mult * atr_val
                    if candidate <= 0.0:
                        continue
                    stop_price = candidate

                avg_vol = float(np.mean(volumes[-(cfg.volume_lookback + 1) : -1]))
                rel_vol = (float(volumes[-1]) / avg_vol) if avg_vol > 0.0 else 0.0
                signals.append(
                    Signal(
                        strategy_id=self.strategy_id,
                        symbol=sym,
                        trade_date=as_of,
                        side=Side.BUY,
                        stop_price=stop_price,
                        rank_score=rel_vol,
                        reason=(
                            f"EMA({cfg.fast_period}) crossed above EMA({cfg.slow_period}) "
                            f"| rel_vol={rel_vol:.2f}x"
                        ),
                    )
                )

        return tuple(signals)

    def precompute_signals(
        self,
        market_data: Mapping[str, pd.DataFrame],
        benchmark: pd.DataFrame,
    ) -> PrecomputedSignals:
        """Vectorized strictly causal (<= T) precomputation for EMA crossover & regime variants."""
        cfg = self.config
        bullish_dates = (
            compute_bullish_benchmark_dates(benchmark, cfg.benchmark_sma)
            if cfg.use_regime_filter
            else None
        )
        buys_by_date: dict[date, list[Signal]] = {}
        sells_by_date: dict[date, dict[str, Signal]] = {}

        for sym, df in market_data.items():
            n = len(df)
            if n < self._min_bars:
                continue
            dates: list[date] = list(pd.DatetimeIndex(df.index).date)
            closes = df["close"].to_numpy(dtype="float64")
            highs = df["high"].to_numpy(dtype="float64")
            lows = df["low"].to_numpy(dtype="float64")
            volumes = df["volume"].to_numpy(dtype="float64")

            close_s = pd.Series(closes)
            ema_fast = close_s.ewm(span=cfg.fast_period, adjust=False).mean().to_numpy(
                dtype="float64"
            )
            ema_slow = close_s.ewm(span=cfg.slow_period, adjust=False).mean().to_numpy(
                dtype="float64"
            )
            prev_fast = np.empty(n, dtype="float64")
            prev_slow = np.empty(n, dtype="float64")
            prev_fast[0] = np.nan
            prev_slow[0] = np.nan
            prev_fast[1:] = ema_fast[:-1]
            prev_slow[1:] = ema_slow[:-1]

            idx_arr = np.arange(n)
            min_idx = self._min_bars - 1

            sell_mask = (idx_arr >= min_idx) & (prev_fast >= prev_slow) & (ema_fast < ema_slow)
            for idx_raw in np.flatnonzero(sell_mask):
                i = int(idx_raw)
                dt = dates[i]
                sells_by_date.setdefault(dt, {})[sym] = Signal(
                    strategy_id=self.strategy_id,
                    symbol=sym,
                    trade_date=dt,
                    side=Side.SELL,
                    stop_price=None,
                    rank_score=0.0,
                    reason=f"EMA({cfg.fast_period}) crossed below EMA({cfg.slow_period})",
                )

            buy_mask = (
                (idx_arr >= min_idx)
                & (prev_fast <= prev_slow)
                & (ema_fast > ema_slow)
                & (highs > lows)
            )
            if cfg.min_median_turnover_inr > 0.0:
                med_turnover = (
                    pd.Series(closes * volumes)
                    .rolling(cfg.volume_lookback, min_periods=cfg.volume_lookback)
                    .median()
                    .to_numpy(dtype="float64")
                )
                buy_mask &= np.isfinite(med_turnover) & (
                    med_turnover >= cfg.min_median_turnover_inr
                )
            if cfg.require_above_sma200:
                sma200 = close_s.rolling(200, min_periods=200).mean().to_numpy(dtype="float64")
                buy_mask &= np.isfinite(sma200) & (closes > sma200)

            atr_arr: np.ndarray[tuple[int], np.dtype[np.float64]] | None = None
            if cfg.stop_atr_mult is not None:
                atr_arr = compute_atr_series(highs, lows, closes, cfg.atr_period)
                buy_mask &= np.isfinite(atr_arr) & (atr_arr > 0.0)

            avg_vol = (
                pd.Series(volumes)
                .shift(1)
                .rolling(cfg.volume_lookback, min_periods=cfg.volume_lookback)
                .mean()
                .to_numpy(dtype="float64")
            )

            for idx_raw in np.flatnonzero(buy_mask):
                i = int(idx_raw)
                dt = dates[i]
                if bullish_dates is not None and dt not in bullish_dates:
                    continue
                stop_price: float | None = None
                if cfg.stop_atr_mult is not None and atr_arr is not None:
                    candidate = float(closes[i]) - cfg.stop_atr_mult * float(atr_arr[i])
                    if candidate <= 0.0:
                        continue
                    stop_price = candidate
                av = float(avg_vol[i])
                rel_vol = (float(volumes[i]) / av) if (math.isfinite(av) and av > 0.0) else 0.0
                buys_by_date.setdefault(dt, []).append(
                    Signal(
                        strategy_id=self.strategy_id,
                        symbol=sym,
                        trade_date=dt,
                        side=Side.BUY,
                        stop_price=stop_price,
                        rank_score=rel_vol,
                        reason=(
                            f"EMA({cfg.fast_period}) crossed above EMA({cfg.slow_period}) "
                            f"| rel_vol={rel_vol:.2f}x"
                        ),
                    )
                )

        sorted_buys: dict[date, tuple[Signal, ...]] = {
            dt: tuple(sorted(sigs, key=lambda s: (-s.rank_score, s.symbol)))
            for dt, sigs in buys_by_date.items()
        }
        return PrecomputedSignals(
            buy_signals_by_date=sorted_buys,
            sell_signals_by_date=sells_by_date,
        )


def make_ema_regime_strategy() -> EmaCrossoverStrategy:
    """Regime-filtered 9/21 EMA strategy with NIFTY 200-SMA gate, stock 200-SMA & 2.5x ATR stop."""
    return EmaCrossoverStrategy(
        config=EmaCrossoverConfig(
            use_regime_filter=True,
            require_above_sma200=True,
            stop_atr_mult=2.5,
        ),
        strategy_id="ema_regime",
    )


register_strategy(EmaCrossoverStrategy.strategy_id, EmaCrossoverStrategy)
register_strategy("ema_regime", make_ema_regime_strategy)
