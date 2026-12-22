"""Strategy 1: High-Volume Breakout in Uptrend + NIFTY Regime + ATR Trailing Stop."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

from nse_trader.core.types import Side, Signal
from nse_trader.strategies.protocol import PrecomputedSignals, register_strategy


@dataclass(frozen=True, slots=True)
class HvBreakoutConfig:
    sma_fast: int = 50
    sma_slow: int = 200
    benchmark_sma: int = 200
    use_regime_filter: bool = True
    breakout_lookback: int = 20
    volume_lookback: int = 20
    min_relative_volume: float = 1.5
    min_median_turnover_inr: float = 100_000_000.0  # INR 10 Cr/day 20d median turnover
    return_lookback: int = 60
    atr_period: int = 14
    initial_stop_atr_mult: float = 2.0
    trailing_stop_atr_mult: float | None = 2.5
    exit_below_sma_fast: bool = False


def compute_atr_series(
    highs: np.ndarray[tuple[int], np.dtype[np.float64]],
    lows: np.ndarray[tuple[int], np.dtype[np.float64]],
    closes: np.ndarray[tuple[int], np.dtype[np.float64]],
    period: int,
) -> np.ndarray[tuple[int], np.dtype[np.float64]]:
    """Compute strictly causal simple ATR(period) aligned with bar index i (uses <= i only)."""
    n = len(closes)
    out = np.full(n, np.nan, dtype="float64")
    if period < 1 or n < period + 1:
        return out
    tr = np.full(n, np.nan, dtype="float64")
    prev_closes = closes[:-1]
    tr[1:] = np.maximum(
        highs[1:] - lows[1:],
        np.maximum(np.abs(highs[1:] - prev_closes), np.abs(lows[1:] - prev_closes)),
    )
    atr_vals = pd.Series(tr).rolling(period, min_periods=period).mean().to_numpy(dtype="float64")
    return atr_vals


def compute_bullish_benchmark_dates(benchmark: pd.DataFrame, period: int) -> set[date]:
    """Return dates where benchmark close > strictly causal SMA(period)."""
    if benchmark.empty or len(benchmark) < period:
        return set()
    closes = benchmark["close"].to_numpy(dtype="float64")
    sma = pd.Series(closes).rolling(period, min_periods=period).mean().to_numpy(dtype="float64")
    dates: list[date] = list(pd.DatetimeIndex(benchmark.index).date)
    mask = np.isfinite(sma) & np.isfinite(closes) & (closes > sma)
    return {dates[int(i)] for i in np.flatnonzero(mask)}


def compute_atr_from_frame(df: pd.DataFrame, period: int) -> float | None:
    """Compute simple Average True Range over the last ``period`` bars strictly <= as_of."""
    if period < 1 or len(df) < period + 1:
        return None
    tail = df.iloc[-(period + 1) :]
    highs = tail["high"].to_numpy(dtype="float64")
    lows = tail["low"].to_numpy(dtype="float64")
    closes = tail["close"].to_numpy(dtype="float64")
    prev_closes = closes[:-1]
    tr = np.maximum(
        highs[1:] - lows[1:],
        np.maximum(np.abs(highs[1:] - prev_closes), np.abs(lows[1:] - prev_closes)),
    )
    atr_val = float(np.mean(tr))
    if not math.isfinite(atr_val) or atr_val <= 0.0:
        return None
    return atr_val


class HvBreakoutStrategy:
    """High-Volume 20-day Breakout with NIFTY 200-SMA regime filter and ATR trailing stop."""

    strategy_id: str = "hv_breakout"

    def __init__(
        self,
        config: HvBreakoutConfig | None = None,
        strategy_id: str = "hv_breakout",
    ) -> None:
        self.strategy_id = strategy_id
        self.config = config if config is not None else HvBreakoutConfig()
        self._min_bars = max(
            self.config.sma_slow,
            self.config.sma_fast,
            self.config.breakout_lookback + 1,
            self.config.volume_lookback + 1,
            self.config.return_lookback + 1,
            self.config.atr_period + 1,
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
        signals: list[Signal] = []

        # Optional trend exit on open positions if close < fast SMA.
        if cfg.exit_below_sma_fast and open_positions:
            for sym in sorted(open_positions):
                df = history.get(sym)
                if df is None or len(df) < cfg.sma_fast:
                    continue
                if pd.Timestamp(df.index[-1]).date() != as_of:
                    continue
                closes = df["close"].iloc[-cfg.sma_fast :].to_numpy(dtype="float64")
                sma_fast_val = float(np.mean(closes))
                if float(closes[-1]) < sma_fast_val:
                    signals.append(
                        Signal(
                            strategy_id=self.strategy_id,
                            symbol=sym,
                            trade_date=as_of,
                            side=Side.SELL,
                            stop_price=None,
                            rank_score=0.0,
                            reason=f"close < SMA({cfg.sma_fast})",
                        )
                    )

        # Market regime gate applies only to opening new long positions.
        if not self._benchmark_is_bullish(benchmark):
            return tuple(signals)

        for sym, df in history.items():
            if sym in open_positions:
                continue
            if len(df) < self._min_bars:
                continue
            if pd.Timestamp(df.index[-1]).date() != as_of:
                continue

            tail = df.iloc[-self._min_bars :]
            closes = tail["close"].to_numpy(dtype="float64")
            highs = tail["high"].to_numpy(dtype="float64")
            lows = tail["low"].to_numpy(dtype="float64")
            volumes = tail["volume"].to_numpy(dtype="float64")

            # Reject circuit-locked zero-range signal bars and illiquid stocks.
            if float(highs[-1]) <= float(lows[-1]):
                continue
            if cfg.min_median_turnover_inr > 0.0:
                turnovers = (
                    closes[-cfg.volume_lookback :] * volumes[-cfg.volume_lookback :]
                )
                if float(np.median(turnovers)) < cfg.min_median_turnover_inr:
                    continue

            today_close = float(closes[-1])
            sma_fast_val = float(np.mean(closes[-cfg.sma_fast :]))
            sma_slow_val = float(np.mean(closes[-cfg.sma_slow :]))
            if not (today_close > sma_fast_val and today_close > sma_slow_val):
                continue

            prior_high = float(np.max(highs[-(cfg.breakout_lookback + 1) : -1]))
            if today_close <= prior_high:
                continue

            avg_vol = float(np.mean(volumes[-(cfg.volume_lookback + 1) : -1]))
            today_vol = float(volumes[-1])
            if avg_vol <= 0.0:
                continue
            rel_vol = today_vol / avg_vol
            if rel_vol < cfg.min_relative_volume:
                continue

            past_close = float(closes[-(cfg.return_lookback + 1)])
            if past_close <= 0.0:
                continue
            ret_60d_pct = ((today_close / past_close) - 1.0) * 100.0

            atr_val = compute_atr_from_frame(tail, cfg.atr_period)
            if atr_val is None:
                continue
            stop_price = today_close - cfg.initial_stop_atr_mult * atr_val
            if stop_price <= 0.0:
                continue

            rank_score = rel_vol * ret_60d_pct
            signals.append(
                Signal(
                    strategy_id=self.strategy_id,
                    symbol=sym,
                    trade_date=as_of,
                    side=Side.BUY,
                    stop_price=stop_price,
                    rank_score=rank_score,
                    reason=(
                        f"{cfg.breakout_lookback}d breakout | rel_vol={rel_vol:.2f}x | "
                        f"ret{cfg.return_lookback}d={ret_60d_pct:+.1f}% | "
                        f"ATR({cfg.atr_period})={atr_val:.2f}"
                    ),
                )
            )

        return tuple(signals)

    def compute_trailing_stop(
        self,
        as_of: date,
        symbol: str,
        entry_price: float,
        highest_close: float,
        current_stop: float | None,
        symbol_history: pd.DataFrame,
    ) -> float | None:
        """Once in profit, ratchet stop upward to highest_close - mult * ATR(14) if enabled."""
        del symbol, current_stop
        trail_mult = self.config.trailing_stop_atr_mult
        if trail_mult is None:
            return None
        if symbol_history.empty or pd.Timestamp(symbol_history.index[-1]).date() > as_of:
            return None
        today_close = float(symbol_history.iloc[-1]["close"])
        if today_close <= entry_price:
            return None
        atr_val = compute_atr_from_frame(symbol_history, self.config.atr_period)
        if atr_val is None:
            return None
        candidate = highest_close - trail_mult * atr_val
        return candidate if candidate > 0.0 else None

    def precompute_signals(
        self,
        market_data: Mapping[str, pd.DataFrame],
        benchmark: pd.DataFrame,
    ) -> PrecomputedSignals:
        """Vectorized strictly causal (<= T) precomputation for fast portfolio backtests."""
        cfg = self.config
        bullish_dates = (
            compute_bullish_benchmark_dates(benchmark, cfg.benchmark_sma)
            if cfg.use_regime_filter
            else None
        )
        buys_by_date: dict[date, list[Signal]] = {}
        sells_by_date: dict[date, dict[str, Signal]] = {}
        atr_by_symbol: dict[str, dict[date, float]] = {}
        has_trail = cfg.trailing_stop_atr_mult is not None and callable(
            getattr(self, "compute_trailing_stop", None)
        )

        for sym, df in market_data.items():
            n = len(df)
            if n == 0:
                continue
            dates: list[date] = list(pd.DatetimeIndex(df.index).date)
            closes = df["close"].to_numpy(dtype="float64")
            highs = df["high"].to_numpy(dtype="float64")
            lows = df["low"].to_numpy(dtype="float64")
            volumes = df["volume"].to_numpy(dtype="float64")

            atr_arr = compute_atr_series(highs, lows, closes, cfg.atr_period)
            if has_trail:
                valid_atr = np.isfinite(atr_arr) & (atr_arr > 0.0)
                atr_by_symbol[sym] = {
                    dates[int(i)]: float(atr_arr[int(i)]) for i in np.flatnonzero(valid_atr)
                }

            close_s = pd.Series(closes)
            sma_fast = close_s.rolling(cfg.sma_fast, min_periods=cfg.sma_fast).mean().to_numpy(
                dtype="float64"
            )

            if cfg.exit_below_sma_fast and n >= cfg.sma_fast:
                sell_mask = np.isfinite(sma_fast) & (closes < sma_fast)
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
                        reason=f"close < SMA({cfg.sma_fast})",
                    )

            if n < self._min_bars:
                continue

            sma_slow = close_s.rolling(cfg.sma_slow, min_periods=cfg.sma_slow).mean().to_numpy(
                dtype="float64"
            )
            prior_high = (
                pd.Series(highs)
                .shift(1)
                .rolling(cfg.breakout_lookback, min_periods=cfg.breakout_lookback)
                .max()
                .to_numpy(dtype="float64")
            )
            avg_vol = (
                pd.Series(volumes)
                .shift(1)
                .rolling(cfg.volume_lookback, min_periods=cfg.volume_lookback)
                .mean()
                .to_numpy(dtype="float64")
            )
            past_close = close_s.shift(cfg.return_lookback).to_numpy(dtype="float64")

            idx_arr = np.arange(n)
            buy_mask = (
                (idx_arr >= self._min_bars - 1)
                & (highs > lows)
                & np.isfinite(sma_fast)
                & np.isfinite(sma_slow)
                & (closes > sma_fast)
                & (closes > sma_slow)
                & np.isfinite(prior_high)
                & (closes > prior_high)
                & np.isfinite(avg_vol)
                & (avg_vol > 0.0)
                & (volumes >= avg_vol * cfg.min_relative_volume)
                & np.isfinite(past_close)
                & (past_close > 0.0)
                & np.isfinite(atr_arr)
                & (atr_arr > 0.0)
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

            for idx_raw in np.flatnonzero(buy_mask):
                i = int(idx_raw)
                dt = dates[i]
                if bullish_dates is not None and dt not in bullish_dates:
                    continue
                today_close = float(closes[i])
                atr_val = float(atr_arr[i])
                stop_price = today_close - cfg.initial_stop_atr_mult * atr_val
                if stop_price <= 0.0:
                    continue
                rel_vol = float(volumes[i]) / float(avg_vol[i])
                ret_60d_pct = ((today_close / float(past_close[i])) - 1.0) * 100.0
                rank_score = rel_vol * ret_60d_pct
                buys_by_date.setdefault(dt, []).append(
                    Signal(
                        strategy_id=self.strategy_id,
                        symbol=sym,
                        trade_date=dt,
                        side=Side.BUY,
                        stop_price=stop_price,
                        rank_score=rank_score,
                        reason=(
                            f"{cfg.breakout_lookback}d breakout | rel_vol={rel_vol:.2f}x | "
                            f"ret{cfg.return_lookback}d={ret_60d_pct:+.1f}% | "
                            f"ATR({cfg.atr_period})={atr_val:.2f}"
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
            trailing_atr_by_symbol=atr_by_symbol,
            trailing_stop_atr_mult=cfg.trailing_stop_atr_mult if has_trail else None,
        )


def make_hv_trend_strategy() -> HvBreakoutStrategy:
    """High-Volume 20-day Breakout with 2.0x ATR initial stop & 50-SMA exit (no ATR trail)."""
    return HvBreakoutStrategy(
        config=HvBreakoutConfig(
            trailing_stop_atr_mult=None,
            exit_below_sma_fast=True,
        ),
        strategy_id="hv_trend",
    )


register_strategy(HvBreakoutStrategy.strategy_id, HvBreakoutStrategy)
register_strategy("hv_trend", make_hv_trend_strategy)
