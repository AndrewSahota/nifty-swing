"""Trading strategies, Protocol, and registry (pure, zero I/O)."""

from nse_trader.strategies.ema_crossover import (
    EmaCrossoverConfig,
    EmaCrossoverStrategy,
    make_ema_regime_strategy,
)
from nse_trader.strategies.hv_breakout import (
    HvBreakoutConfig,
    HvBreakoutStrategy,
    compute_atr_from_frame,
    make_hv_trend_strategy,
)
from nse_trader.strategies.momentum_trend import (
    MomentumTrendConfig,
    MomentumTrendStrategy,
)
from nse_trader.strategies.protocol import (
    Strategy,
    TrailingStopStrategy,
    get_strategy,
    list_strategies,
    register_strategy,
)

__all__ = [
    "EmaCrossoverConfig",
    "EmaCrossoverStrategy",
    "HvBreakoutConfig",
    "HvBreakoutStrategy",
    "MomentumTrendConfig",
    "MomentumTrendStrategy",
    "Strategy",
    "TrailingStopStrategy",
    "compute_atr_from_frame",
    "get_strategy",
    "list_strategies",
    "make_ema_regime_strategy",
    "make_hv_trend_strategy",
    "register_strategy",
]
