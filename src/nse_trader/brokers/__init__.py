"""Broker adapter protocol and SQLite-backed PaperBroker."""

from nse_trader.brokers.paper import (
    DEFAULT_DRAWDOWN_KILL_SWITCH_PCT,
    KillSwitchStatus,
    PaperBroker,
    build_tickets_from_signals,
)
from nse_trader.brokers.protocol import BrokerAdapter

__all__ = [
    "DEFAULT_DRAWDOWN_KILL_SWITCH_PCT",
    "BrokerAdapter",
    "KillSwitchStatus",
    "PaperBroker",
    "build_tickets_from_signals",
]
