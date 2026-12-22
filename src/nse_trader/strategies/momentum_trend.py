"""Strategy 3: Risk-Adjusted Momentum Trend Rotation (NSE liquid leaders + 200-SMA regime)."""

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
class MomentumTrendConfig:
    sma_fast: int = 50
    sma_exit: int = 100
    sma_slow: int = 200
    benchmark_sma: int = 200
    use_regime_filter: bool = True
    mom_short_days: int = 63  # ~3 months
    mom_long_days: int = 126  # ~6 months
    vol_lookback: int = 63
    volume_lookback: int = 20
    min_median_turnover_inr: float = 100_000_000.0  # INR 10 Cr/day
    max_distance_from_high_pct: float = 15.0  # Must be within 15% of 6m high
    atr_period: int = 14
    initial_stop_atr_mult: float = 3.0
    trailing_stop_atr_mult: float = 3.5


class MomentumTrendStrategy:
    """Sharpe-ranked 3M/6M momentum in confirmed uptrend with wide ATR trail & 100-SMA exit."""

    strategy_id: str = "momentum_trend"

    def __init__(self, config: MomentumTrendConfig | None = None) -> None:
        self.config = config if config is not None else MomentumTrendConfig()
        self._min_bars = max(
            self.config.sma_slow,
            self.config.sma_exit,
            self.config.sma_fast,
            self.config.mom_long_days + 1,
            self.config.vol_lookback + 1,
            self.config.volume_lookback,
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

        # 1. Structural trend-breakdown exits on open positions (close < SMA_exit).
        for sym in sorted(open_positions):
            df = history.get(sym)
            if df is None or len(df) < cfg.sma_exit:
                continue
            if pd.Timestamp(df.index[-1]).date() != as_of:
                continue
            closes = df["close"].iloc[-cfg.sma_exit :].to_numpy(dtype="float64")
            sma_exit_val = float(np.mean(closes))
            if float(closes[-1]) < sma_exit_val:
                signals.append(
                    Signal(
                        strategy_id=self.strategy_id,
                        symbol=sym,
                        trade_date=as_of,
                        side=Side.SELL,
                        stop_price=None,
                        rank_score=0.0,
                        reason=f"close < SMA({cfg.sma_exit})",
                    )
                )

        # 2. NIFTY 200-SMA regime gate protects against opening new longs in bear crashes.
        if not self._benchmark_is_bullish(benchmark):
            return tuple(signals)

        # 3. Rank liquid uptrending leaders by volatility-adjusted 3M/6M momentum.
        min_high_ratio = 1.0 - (cfg.max_distance_from_high_pct / 100.0)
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

            # Reject circuit-locked zero-range bars and illiquid stocks.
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

            high_6m = float(np.max(highs[-cfg.mom_long_days :]))
            if high_6m <= 0.0 or today_close < high_6m * min_high_ratio:
                continue

            close_3m_ago = float(closes[-(cfg.mom_short_days + 1)])
            close_6m_ago = float(closes[-(cfg.mom_long_days + 1)])
            if close_3m_ago <= 0.0 or close_6m_ago <= 0.0:
                continue

            ret_3m = (today_close / close_3m_ago) - 1.0
            ret_6m = (today_close / close_6m_ago) - 1.0
            if ret_3m <= 0.0 or ret_6m <= 0.0:
                continue

            vol_slice = closes[-(cfg.vol_lookback + 1) :]
            daily_rets = np.diff(vol_slice) / vol_slice[:-1]
            daily_std = float(np.std(daily_rets, ddof=1))
            if not math.isfinite(daily_std) or daily_std <= 1e-8:
                continue
            ann_vol = daily_std * math.sqrt(252.0)

            blended_ret = 0.5 * ret_3m + 0.5 * ret_6m
            risk_adj_score = blended_ret / ann_vol

            atr_val = compute_atr_from_frame(tail, cfg.atr_period)
            if atr_val is None:
                continue
            stop_price = today_close - cfg.initial_stop_atr_mult * atr_val
            if stop_price <= 0.0:
                continue

            signals.append(
                Signal(
                    strategy_id=self.strategy_id,
                    symbol=sym,
                    trade_date=as_of,
                    side=Side.BUY,
                    stop_price=stop_price,
                    rank_score=risk_adj_score,
                    reason=(
                        f"mom_score={risk_adj_score:.2f} | 3m={ret_3m * 100:+.1f}% | "
                        f"6m={ret_6m * 100:+.1f}% | vol={ann_vol * 100:.1f}%"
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
        """Once in profit, ratchet stop upward to highest_close - 3.5 * ATR(14)."""
        del symbol, current_stop
        if symbol_history.empty or pd.Timestamp(symbol_history.index[-1]).date() > as_of:
            return None
        today_close = float(symbol_history.iloc[-1]["close"])
        if today_close <= entry_price:
            return None
        atr_val = compute_atr_from_frame(symbol_history, self.config.atr_period)
        if atr_val is None:
            return None
        candidate = highest_close - self.config.trailing_stop_atr_mult * atr_val
        return candidate if candidate > 0.0 else None

    def precompute_signals(
        self,
        market_data: Mapping[str, pd.DataFrame],
        benchmark: pd.DataFrame,
    ) -> PrecomputedSignals:
        """Vectorized strictly causal (<= T) precomputation for risk-adjusted momentum."""
        cfg = self.config
        bullish_dates = (
            compute_bullish_benchmark_dates(benchmark, cfg.benchmark_sma)
            if cfg.use_regime_filter
            else None
        )
        buys_by_date: dict[date, list[Signal]] = {}
        sells_by_date: dict[date, dict[str, Signal]] = {}
        atr_by_symbol: dict[str, dict[date, float]] = {}
        has_trail = callable(getattr(self, "compute_trailing_stop", None))
        min_high_ratio = 1.0 - (cfg.max_distance_from_high_pct / 100.0)
        sqrt_252 = math.sqrt(252.0)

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
            if n >= cfg.sma_exit:
                sma_exit = close_s.rolling(cfg.sma_exit, min_periods=cfg.sma_exit).mean().to_numpy(
                    dtype="float64"
                )
                sell_mask = np.isfinite(sma_exit) & (closes < sma_exit)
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
                        reason=f"close < SMA({cfg.sma_exit})",
                    )

            if n < self._min_bars:
                continue

            sma_fast = close_s.rolling(cfg.sma_fast, min_periods=cfg.sma_fast).mean().to_numpy(
                dtype="float64"
            )
            sma_slow = close_s.rolling(cfg.sma_slow, min_periods=cfg.sma_slow).mean().to_numpy(
                dtype="float64"
            )
            high_6m = (
                pd.Series(highs)
                .rolling(cfg.mom_long_days, min_periods=cfg.mom_long_days)
                .max()
                .to_numpy(dtype="float64")
            )
            close_3m = close_s.shift(cfg.mom_short_days).to_numpy(dtype="float64")
            close_6m = close_s.shift(cfg.mom_long_days).to_numpy(dtype="float64")

            daily_rets = np.full(n, np.nan, dtype="float64")
            daily_rets[1:] = np.diff(closes) / closes[:-1]
            daily_std = (
                pd.Series(daily_rets)
                .rolling(cfg.vol_lookback, min_periods=cfg.vol_lookback)
                .std(ddof=1)
                .to_numpy(dtype="float64")
            )

            idx_arr = np.arange(n)
            buy_mask = (
                (idx_arr >= self._min_bars - 1)
                & (highs > lows)
                & np.isfinite(sma_fast)
                & np.isfinite(sma_slow)
                & (closes > sma_fast)
                & (closes > sma_slow)
                & np.isfinite(high_6m)
                & (high_6m > 0.0)
                & (closes >= high_6m * min_high_ratio)
                & np.isfinite(close_3m)
                & (close_3m > 0.0)
                & (closes > close_3m)
                & np.isfinite(close_6m)
                & (close_6m > 0.0)
                & (closes > close_6m)
                & np.isfinite(daily_std)
                & (daily_std > 1e-8)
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
                ret_3m = (today_close / float(close_3m[i])) - 1.0
                ret_6m = (today_close / float(close_6m[i])) - 1.0
                ann_vol = float(daily_std[i]) * sqrt_252
                risk_adj_score = (0.5 * ret_3m + 0.5 * ret_6m) / ann_vol
                buys_by_date.setdefault(dt, []).append(
                    Signal(
                        strategy_id=self.strategy_id,
                        symbol=sym,
                        trade_date=dt,
                        side=Side.BUY,
                        stop_price=stop_price,
                        rank_score=risk_adj_score,
                        reason=(
                            f"mom_score={risk_adj_score:.2f} | 3m={ret_3m * 100:+.1f}% | "
                            f"6m={ret_6m * 100:+.1f}% | vol={ann_vol * 100:.1f}%"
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


register_strategy(MomentumTrendStrategy.strategy_id, MomentumTrendStrategy)
