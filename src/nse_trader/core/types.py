"""Frozen, slotted domain types and enums for nse-trader."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import StrEnum

DISCOVERY_START = date(2016, 1, 1)
DISCOVERY_END = date(2023, 12, 31)
VAULT_START = date(2024, 1, 1)


class MarketId(StrEnum):
    NSE_EQ = "NSE_EQ"
    CRYPTO_SPOT = "CRYPTO_SPOT"


class Side(StrEnum):
    BUY = "BUY"
    SELL = "SELL"


class SplitMode(StrEnum):
    DISCOVERY = "discovery"  # <= 2023-12-31
    VAULT = "vault"  # >= 2024-01-01 (requires --unlock-vault)


class ExitReason(StrEnum):
    SIGNAL = "signal"
    INITIAL_STOP = "initial_stop"
    TRAILING_STOP = "trailing_stop"
    GAP_STOP = "gap_stop"
    END_OF_TEST = "end_of_test"


class SizingMode(StrEnum):
    EQUAL_SLOT = "equal_slot"
    RANK_WATERFALL = "rank_waterfall"
    TIERED_WATERFALL = "tiered_waterfall"
    ATR_RISK = "atr_risk"


@dataclass(frozen=True, slots=True)
class SizingConfig:
    mode: SizingMode = SizingMode.EQUAL_SLOT
    max_position_pct: float = 35.0
    min_ticket_pct: float = 10.0
    risk_per_trade_pct: float = 1.5


@dataclass(frozen=True, slots=True)
class DailyBar:
    symbol: str
    market: MarketId
    trade_date: date
    open: float
    high: float
    low: float
    close: float
    volume: float


@dataclass(frozen=True, slots=True)
class Signal:
    strategy_id: str
    symbol: str
    trade_date: date  # Signal computed after this day's close (executes next trading day)
    side: Side
    stop_price: float | None  # Initial protective stop for BUY signals
    rank_score: float  # Higher = prioritized when multiple signals compete for a slot
    reason: str


@dataclass(frozen=True, slots=True)
class CostConfig:
    brokerage_rate: float = 0.0  # Zerodha/Dhan equity delivery = 0%
    stt_rate: float = 0.001  # 0.10% on buy AND 0.10% on sell (NSE delivery)
    exchange_txn_rate: float = 0.0000322  # NSE txn ~0.00322%
    sebi_rate: float = 0.000001  # Rs 10 per crore (0.0001%)
    stamp_duty_buy_rate: float = 0.00015  # 0.015% on buy side only
    gst_rate: float = 0.18  # 18% GST on (brokerage + exchange_txn + sebi)
    dp_charge_sell_inr: float = 0.0  # Optional flat sell DP fee (0.0 by default)
    slippage_bps: float = 15.0  # 0.15% realistic next-open slippage per side


@dataclass(frozen=True, slots=True)
class ChargeBreakdown:
    brokerage: float
    stt: float
    exchange_txn: float
    sebi_fee: float
    stamp_duty: float
    gst: float
    dp_charge: float
    slippage_cost: float

    @property
    def explicit_charges(self) -> float:
        """All explicit brokerage, tax, exchange, and DP charges (excluding price slippage)."""
        return (
            self.brokerage
            + self.stt
            + self.exchange_txn
            + self.sebi_fee
            + self.stamp_duty
            + self.gst
            + self.dp_charge
        )

    @property
    def total(self) -> float:
        """Total transaction friction including both explicit charges and slippage."""
        return self.explicit_charges + self.slippage_cost


@dataclass(frozen=True, slots=True)
class OrderTicket:
    idempotency_key: str  # f"{strategy_id}:{trade_date.isoformat()}:{symbol}:{side.value}"
    strategy_id: str
    trade_date: date
    symbol: str
    side: Side
    qty: int
    reference_price: float  # Day T close (for limit price guidance)
    stop_price: float | None
    status: str  # "PENDING_APPROVAL" | "FILLED" | "CANCELLED"
    reason: str


@dataclass(frozen=True, slots=True)
class TradeRecord:
    strategy_id: str
    symbol: str
    entry_date: date
    exit_date: date
    qty: int
    entry_price: float  # Effective fill price after slippage
    exit_price: float  # Effective fill price after slippage
    gross_pnl: float
    total_charges: float
    net_pnl: float
    return_pct: float
    holding_days: int
    exit_reason: ExitReason
