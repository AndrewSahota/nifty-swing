"""BrokerAdapter Protocol (PaperBroker in Phase 1, Zerodha Kite Personal in Phase 2)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import Protocol, runtime_checkable

from nse_trader.core.types import OrderTicket


@runtime_checkable
class BrokerAdapter(Protocol):
    def get_cash(self) -> float: ...

    def get_positions(self) -> dict[str, int]: ...

    def queue_tickets(self, tickets: Sequence[OrderTicket]) -> tuple[OrderTicket, ...]: ...

    def mark_filled(self, idempotency_key: str, fill_date: date, fill_price: float) -> None: ...
