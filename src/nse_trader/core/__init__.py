"""Core immutable domain types, NSE delivery cost kernel, and performance metrics."""

from nse_trader.core.costs import apply_slippage, calculate_charges, estimate_buy_cash_required
from nse_trader.core.metrics import (
    PerformanceMetrics,
    compute_cagr_pct,
    compute_calmar,
    compute_max_drawdown_pct,
    compute_performance_metrics,
    compute_sharpe,
)
from nse_trader.core.types import (
    DISCOVERY_END,
    DISCOVERY_START,
    VAULT_START,
    ChargeBreakdown,
    CostConfig,
    DailyBar,
    ExitReason,
    MarketId,
    OrderTicket,
    Side,
    Signal,
    SplitMode,
    TradeRecord,
)

__all__ = [
    "DISCOVERY_END",
    "DISCOVERY_START",
    "VAULT_START",
    "ChargeBreakdown",
    "CostConfig",
    "DailyBar",
    "ExitReason",
    "MarketId",
    "OrderTicket",
    "PerformanceMetrics",
    "Side",
    "Signal",
    "SplitMode",
    "TradeRecord",
    "apply_slippage",
    "calculate_charges",
    "compute_cagr_pct",
    "compute_calmar",
    "compute_max_drawdown_pct",
    "compute_performance_metrics",
    "compute_sharpe",
    "estimate_buy_cash_required",
]
