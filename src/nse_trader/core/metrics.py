"""Portfolio and trade-level performance metrics (pure, zero I/O)."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from nse_trader.core.types import TradeRecord


@dataclass(frozen=True, slots=True)
class PerformanceMetrics:
    total_return_pct: float
    cagr_pct: float
    max_drawdown_pct: float
    sharpe: float
    calmar: float
    total_trades: int
    winning_trades: int
    losing_trades: int
    win_rate_pct: float
    profit_factor: float
    expectancy_inr: float
    avg_win_inr: float
    avg_loss_inr: float
    avg_holding_days: float
    net_pnl: float
    total_charges: float


def compute_cagr_pct(
    start_equity: float,
    end_equity: float,
    start_date: date,
    end_date: date,
) -> float:
    """Compute Compound Annual Growth Rate in percent over [start_date, end_date]."""
    if start_equity <= 0.0:
        raise ValueError(f"start_equity must be > 0, got {start_equity!r}")
    elapsed_days = (end_date - start_date).days
    if elapsed_days <= 0:
        return 0.0
    if end_equity <= 0.0:
        return -100.0
    years = elapsed_days / 365.25
    ratio = end_equity / start_equity
    return (math.pow(ratio, 1.0 / years) - 1.0) * 100.0


def compute_max_drawdown_pct(equity_curve: Sequence[float]) -> float:
    """Compute maximum peak-to-trough drawdown as a non-negative percentage (0..100)."""
    if not equity_curve:
        return 0.0

    peak = equity_curve[0]
    max_dd = 0.0
    for equity in equity_curve:
        if equity > peak:
            peak = equity
        if peak > 0.0:
            dd = (peak - equity) / peak * 100.0
            if dd > max_dd:
                max_dd = dd
    return max_dd


def compute_sharpe(
    daily_returns: Sequence[float],
    risk_free_rate_annual: float = 0.0,
    trading_days_per_year: int = 252,
) -> float:
    """Compute annualized Sharpe ratio from a sequence of simple daily returns."""
    n = len(daily_returns)
    if n < 2 or trading_days_per_year <= 0:
        return 0.0

    daily_rf = risk_free_rate_annual / float(trading_days_per_year)
    excess = [r - daily_rf for r in daily_returns]
    mean_excess = sum(excess) / float(n)
    variance = sum((x - mean_excess) ** 2 for x in excess) / float(n - 1)
    std_dev = math.sqrt(variance)
    if std_dev == 0.0:
        return 0.0
    return (mean_excess / std_dev) * math.sqrt(float(trading_days_per_year))


def compute_calmar(cagr_pct: float, max_drawdown_pct: float) -> float:
    """Compute Calmar ratio (CAGR % divided by Max Drawdown %)."""
    if max_drawdown_pct <= 0.0:
        return 0.0
    return cagr_pct / max_drawdown_pct


def compute_performance_metrics(
    equity_series: Sequence[tuple[date, float]],
    trades: Sequence[TradeRecord],
    risk_free_rate_annual: float = 0.0,
    trading_days_per_year: int = 252,
) -> PerformanceMetrics:
    """Compute full portfolio and trade metrics from a daily equity curve and closed trades."""
    if not equity_series:
        return PerformanceMetrics(
            total_return_pct=0.0,
            cagr_pct=0.0,
            max_drawdown_pct=0.0,
            sharpe=0.0,
            calmar=0.0,
            total_trades=0,
            winning_trades=0,
            losing_trades=0,
            win_rate_pct=0.0,
            profit_factor=0.0,
            expectancy_inr=0.0,
            avg_win_inr=0.0,
            avg_loss_inr=0.0,
            avg_holding_days=0.0,
            net_pnl=0.0,
            total_charges=0.0,
        )

    start_date, start_equity = equity_series[0]
    end_date, end_equity = equity_series[-1]
    equities = [eq for _, eq in equity_series]

    total_return_pct = (
        ((end_equity - start_equity) / start_equity) * 100.0 if start_equity > 0.0 else 0.0
    )
    cagr_pct = compute_cagr_pct(start_equity, end_equity, start_date, end_date)
    max_dd_pct = compute_max_drawdown_pct(equities)

    daily_returns: list[float] = []
    for idx in range(1, len(equities)):
        prev_eq = equities[idx - 1]
        if prev_eq > 0.0:
            daily_returns.append((equities[idx] - prev_eq) / prev_eq)

    sharpe = compute_sharpe(
        daily_returns,
        risk_free_rate_annual=risk_free_rate_annual,
        trading_days_per_year=trading_days_per_year,
    )
    calmar = compute_calmar(cagr_pct, max_dd_pct)

    total_trades = len(trades)
    wins = [t.net_pnl for t in trades if t.net_pnl > 0.0]
    losses = [t.net_pnl for t in trades if t.net_pnl < 0.0]

    winning_trades = len(wins)
    losing_trades = len(losses)
    win_rate_pct = (winning_trades / total_trades * 100.0) if total_trades > 0 else 0.0

    gross_profit = sum(wins)
    gross_loss_abs = abs(sum(losses))
    if total_trades == 0 or gross_profit == 0.0:
        profit_factor = 0.0
    elif gross_loss_abs == 0.0:
        profit_factor = math.inf
    else:
        profit_factor = gross_profit / gross_loss_abs

    net_pnl = sum(t.net_pnl for t in trades)
    total_charges = sum(t.total_charges for t in trades)
    expectancy_inr = (net_pnl / total_trades) if total_trades > 0 else 0.0
    avg_win_inr = (gross_profit / winning_trades) if winning_trades > 0 else 0.0
    avg_loss_inr = (sum(losses) / losing_trades) if losing_trades > 0 else 0.0
    avg_holding_days = (
        sum(t.holding_days for t in trades) / total_trades if total_trades > 0 else 0.0
    )

    return PerformanceMetrics(
        total_return_pct=total_return_pct,
        cagr_pct=cagr_pct,
        max_drawdown_pct=max_dd_pct,
        sharpe=sharpe,
        calmar=calmar,
        total_trades=total_trades,
        winning_trades=winning_trades,
        losing_trades=losing_trades,
        win_rate_pct=win_rate_pct,
        profit_factor=profit_factor,
        expectancy_inr=expectancy_inr,
        avg_win_inr=avg_win_inr,
        avg_loss_inr=avg_loss_inr,
        avg_holding_days=avg_holding_days,
        net_pnl=net_pnl,
        total_charges=total_charges,
    )
