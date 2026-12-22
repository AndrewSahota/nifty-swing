"""SQLite-backed paper portfolio, stop-loss tracking, drawdown kill switch, and order tickets."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime

from nse_trader.core.costs import calculate_charges, estimate_buy_cash_required
from nse_trader.core.types import CostConfig, OrderTicket, Side, Signal, SizingConfig
from nse_trader.engine.sizer import resolve_effective_limits, size_position
from nse_trader.storage.db import (
    Database,
    PaperAccountState,
    PaperFillRecord,
    PaperPositionStop,
)

DEFAULT_ACCOUNT_ID = "default"
DEFAULT_DRAWDOWN_KILL_SWITCH_PCT = 15.0


def _utc_now_iso() -> str:
    return datetime.now(tz=UTC).replace(microsecond=0).isoformat()


def make_idempotency_key(strategy_id: str, trade_date: date, symbol: str, side: Side) -> str:
    """Build deterministic order idempotency key per ARCHITECTURE.md Section 4.1."""
    return f"{strategy_id}:{trade_date.isoformat()}:{symbol}:{side.value}"


@dataclass(frozen=True, slots=True)
class KillSwitchStatus:
    active: bool
    peak_equity: float
    current_equity: float
    drawdown_pct: float
    limit_pct: float
    reason: str
    triggered_at: str | None


class PaperBroker:
    """SQLite-persisted paper portfolio implementing BrokerAdapter."""

    def __init__(
        self,
        db: Database,
        account_id: str = DEFAULT_ACCOUNT_ID,
        starting_capital: float = 50_000.0,
        cost_config: CostConfig | None = None,
        drawdown_kill_switch_pct: float = DEFAULT_DRAWDOWN_KILL_SWITCH_PCT,
    ) -> None:
        if (
            not math.isfinite(drawdown_kill_switch_pct)
            or drawdown_kill_switch_pct <= 0.0
            or drawdown_kill_switch_pct >= 100.0
        ):
            raise ValueError(
                "drawdown_kill_switch_pct must be strictly between 0 and 100, "
                f"got {drawdown_kill_switch_pct!r}"
            )
        self._db = db
        self._account_id = account_id
        self._cost_config = cost_config if cost_config is not None else CostConfig()
        self._drawdown_kill_switch_pct = drawdown_kill_switch_pct
        self._db.init_paper_account(account_id=account_id, starting_capital=starting_capital)

    @property
    def account_id(self) -> str:
        return self._account_id

    @property
    def cost_config(self) -> CostConfig:
        return self._cost_config

    @property
    def drawdown_kill_switch_pct(self) -> float:
        return self._drawdown_kill_switch_pct

    def get_account_state(self) -> PaperAccountState:
        state = self._db.get_paper_account_state(self._account_id)
        if state is None:
            raise RuntimeError(f"Paper account {self._account_id!r} missing")
        return state

    def get_starting_capital(self) -> float:
        return self.get_account_state().starting_capital

    def get_cash(self) -> float:
        return self.get_account_state().cash

    def is_kill_switch_active(self) -> bool:
        return self.get_account_state().kill_switch_active

    def get_positions(self) -> dict[str, int]:
        return self._db.get_paper_positions()

    def get_position_stop(self, symbol: str) -> PaperPositionStop | None:
        return self._db.get_paper_position_stop(symbol)

    def get_position_stops(self) -> dict[str, PaperPositionStop]:
        return {rec.symbol: rec for rec in self._db.list_paper_position_stops()}

    def ensure_position_stop(
        self,
        *,
        symbol: str,
        strategy_id: str,
        entry_date: date,
        entry_price: float,
        initial_stop: float | None,
    ) -> PaperPositionStop:
        """Return existing stop record or initialize one for a held position."""
        existing = self._db.get_paper_position_stop(symbol)
        if existing is not None:
            return existing
        rec = PaperPositionStop(
            symbol=symbol,
            strategy_id=strategy_id,
            entry_date=entry_date,
            entry_price=entry_price,
            highest_price=entry_price,
            initial_stop=initial_stop,
            active_stop=initial_stop,
            updated_at=_utc_now_iso(),
        )
        self._db.upsert_paper_position_stop(rec)
        return rec

    def update_position_stop(
        self,
        symbol: str,
        *,
        highest_price: float,
        active_stop: float | None,
    ) -> PaperPositionStop:
        """Persist upward-only trailing-stop and high-water-mark updates for a held position."""
        existing = self._db.get_paper_position_stop(symbol)
        if existing is None:
            raise KeyError(f"No tracked stop state for open position {symbol!r}")
        if not math.isfinite(highest_price) or highest_price <= 0.0:
            raise ValueError(f"highest_price must be finite and > 0, got {highest_price!r}")

        new_high = max(existing.highest_price, highest_price)
        new_stop = existing.active_stop
        if active_stop is not None and math.isfinite(active_stop) and active_stop > 0.0:
            new_stop = active_stop if new_stop is None else max(new_stop, active_stop)

        updated = PaperPositionStop(
            symbol=existing.symbol,
            strategy_id=existing.strategy_id,
            entry_date=existing.entry_date,
            entry_price=existing.entry_price,
            highest_price=new_high,
            initial_stop=existing.initial_stop,
            active_stop=new_stop,
            updated_at=_utc_now_iso(),
        )
        self._db.upsert_paper_position_stop(updated)
        return updated

    def compute_total_equity(self, mark_prices: Mapping[str, float]) -> float:
        cash = self.get_cash()
        positions = self.get_positions()
        stops = self.get_position_stops()
        holdings = 0.0
        for sym, qty in positions.items():
            price = mark_prices.get(sym)
            if price is None or not math.isfinite(price) or price <= 0.0:
                stop_rec = stops.get(sym)
                price = stop_rec.entry_price if stop_rec is not None else 0.0
            holdings += float(qty) * price
        return cash + holdings

    def evaluate_kill_switch(self, mark_prices: Mapping[str, float]) -> KillSwitchStatus:
        """Update peak equity and trip the drawdown kill switch if DD >= configured limit."""
        state = self.get_account_state()
        current_equity = self.compute_total_equity(mark_prices)
        peak_equity = max(state.peak_equity, current_equity, state.starting_capital)
        drawdown_pct = (
            ((peak_equity - current_equity) / peak_equity) * 100.0 if peak_equity > 0.0 else 0.0
        )

        active = state.kill_switch_active
        reason = state.kill_switch_reason
        triggered_at = state.kill_switch_triggered_at

        if not active and drawdown_pct >= self._drawdown_kill_switch_pct:
            active = True
            triggered_at = _utc_now_iso()
            reason = (
                f"Account drawdown {drawdown_pct:.2f}% >= {self._drawdown_kill_switch_pct:.1f}% "
                f"limit (equity INR {current_equity:,.2f} vs peak INR {peak_equity:,.2f})"
            )

        if (
            peak_equity != state.peak_equity
            or active != state.kill_switch_active
            or reason != state.kill_switch_reason
            or triggered_at != state.kill_switch_triggered_at
        ):
            self._db.update_paper_risk_state(
                self._account_id,
                peak_equity=peak_equity,
                kill_switch_active=active,
                kill_switch_reason=reason,
                kill_switch_triggered_at=triggered_at,
            )

        return KillSwitchStatus(
            active=active,
            peak_equity=peak_equity,
            current_equity=current_equity,
            drawdown_pct=drawdown_pct,
            limit_pct=self._drawdown_kill_switch_pct,
            reason=reason,
            triggered_at=triggered_at,
        )

    def reset_kill_switch(self, mark_prices: Mapping[str, float]) -> KillSwitchStatus:
        """Manually disarm a tripped kill switch and re-anchor peak_equity to current equity."""
        current_equity = self.compute_total_equity(mark_prices)
        anchored_peak = max(current_equity, 1.0)
        self._db.update_paper_risk_state(
            self._account_id,
            peak_equity=anchored_peak,
            kill_switch_active=False,
            kill_switch_reason="",
            kill_switch_triggered_at=None,
        )
        return KillSwitchStatus(
            active=False,
            peak_equity=anchored_peak,
            current_equity=current_equity,
            drawdown_pct=0.0,
            limit_pct=self._drawdown_kill_switch_pct,
            reason="",
            triggered_at=None,
        )

    def get_tickets(self, status: str | None = None) -> tuple[OrderTicket, ...]:
        return self._db.get_paper_orders(status=status)

    def get_pending_tickets(self) -> tuple[OrderTicket, ...]:
        return self._db.get_paper_orders(status="PENDING_APPROVAL")

    def get_fills(self) -> tuple[PaperFillRecord, ...]:
        return self._db.get_paper_fills()

    def get_reserved_buy_cash(self) -> float:
        """Total cash + estimated charges reserved by currently PENDING_APPROVAL BUY tickets."""
        reserved = 0.0
        for ticket in self.get_pending_tickets():
            if ticket.side is Side.BUY and ticket.qty > 0 and ticket.reference_price > 0.0:
                reserved += estimate_buy_cash_required(
                    qty=ticket.qty,
                    raw_price=ticket.reference_price,
                    cfg=self._cost_config,
                )
        return reserved

    def queue_tickets(self, tickets: Sequence[OrderTicket]) -> tuple[OrderTicket, ...]:
        """Persist order tickets idempotently by idempotency_key. Returns newly queued tickets."""
        return self._db.insert_paper_orders(tickets)

    def queue_stop_exit_ticket(
        self,
        *,
        strategy_id: str,
        trade_date: date,
        symbol: str,
        reference_price: float,
        active_stop: float,
        reason: str,
        dry_run: bool = False,
    ) -> OrderTicket | None:
        """Build (and optionally persist) an idempotent SELL ticket for a stop-loss breach."""
        held_qty = self.get_positions().get(symbol, 0)
        if held_qty <= 0:
            return None
        pending_sells = {t.symbol for t in self.get_pending_tickets() if t.side is Side.SELL}
        if symbol in pending_sells:
            return None

        ticket = OrderTicket(
            idempotency_key=make_idempotency_key(strategy_id, trade_date, symbol, Side.SELL),
            strategy_id=strategy_id,
            trade_date=trade_date,
            symbol=symbol,
            side=Side.SELL,
            qty=held_qty,
            reference_price=reference_price,
            stop_price=active_stop,
            status="PENDING_APPROVAL",
            reason=reason,
        )
        if dry_run:
            return ticket
        inserted = self.queue_tickets((ticket,))
        return inserted[0] if inserted else None

    def expire_stale_buy_tickets(self, as_of: date) -> int:
        """Mark prior-day unapproved BUY tickets as EXPIRED so slots/cash aren't blocked."""
        return self._db.expire_stale_pending_buy_orders(as_of)

    def cancel_ticket(self, idempotency_key: str) -> None:
        ticket = self._db.get_paper_order(idempotency_key)
        if ticket is None:
            raise KeyError(f"Unknown order ticket {idempotency_key!r}")
        if ticket.status == "FILLED":
            raise ValueError(f"Cannot cancel already FILLED order {idempotency_key!r}")
        self._db.update_paper_order_status(idempotency_key, "CANCELLED")

    def mark_filled(self, idempotency_key: str, fill_date: date, fill_price: float) -> None:
        """Confirm a paper order fill at ``fill_price``, charging exact NSE delivery fees."""
        if not math.isfinite(fill_price) or fill_price <= 0.0:
            raise ValueError(f"fill_price must be finite and > 0, got {fill_price!r}")

        ticket = self._db.get_paper_order(idempotency_key)
        if ticket is None:
            raise KeyError(f"Unknown order ticket {idempotency_key!r}")
        if ticket.status != "PENDING_APPROVAL":
            raise ValueError(
                f"Order {idempotency_key!r} is {ticket.status!r}, expected 'PENDING_APPROVAL'"
            )

        # Actual fill_price already reflects execution price, so compute statutory charges
        # with zero synthetic slippage through the single cost kernel.
        actual_cfg = replace(self._cost_config, slippage_bps=0.0)
        charges = calculate_charges(
            side=ticket.side,
            qty=ticket.qty,
            raw_price=fill_price,
            cfg=actual_cfg,
        )
        explicit_fees = charges.explicit_charges
        current_cash = self.get_cash()

        if ticket.side is Side.BUY:
            total_outlay = float(ticket.qty) * fill_price + explicit_fees
            if total_outlay > current_cash + 1e-9:
                raise ValueError(
                    f"Insufficient cash for {idempotency_key}: "
                    f"required {total_outlay:.2f} > available {current_cash:.2f}"
                )
            new_cash = max(0.0, current_cash - total_outlay)
        else:
            held_qty = self.get_positions().get(ticket.symbol, 0)
            if held_qty < ticket.qty:
                raise ValueError(
                    f"Cannot sell {ticket.qty} shares of {ticket.symbol}; only {held_qty} held"
                )
            net_proceeds = float(ticket.qty) * fill_price - explicit_fees
            new_cash = current_cash + net_proceeds

        self._db.record_paper_fill(
            idempotency_key=idempotency_key,
            symbol=ticket.symbol,
            side=ticket.side,
            fill_date=fill_date,
            fill_price=fill_price,
            qty=ticket.qty,
            total_charges=explicit_fees,
        )
        self._db.update_paper_cash(self._account_id, new_cash)

        if ticket.side is Side.BUY:
            self._db.upsert_paper_position_stop(
                PaperPositionStop(
                    symbol=ticket.symbol,
                    strategy_id=ticket.strategy_id,
                    entry_date=fill_date,
                    entry_price=fill_price,
                    highest_price=fill_price,
                    initial_stop=ticket.stop_price,
                    active_stop=ticket.stop_price,
                    updated_at=_utc_now_iso(),
                )
            )
        else:
            remaining = self.get_positions().get(ticket.symbol, 0)
            if remaining <= 0:
                self._db.delete_paper_position_stop(ticket.symbol)


def build_tickets_from_signals(
    signals: Sequence[Signal],
    reference_prices: Mapping[str, float],
    max_positions: int,
    broker: PaperBroker,
    *,
    sizing_cfg: SizingConfig | None = None,
) -> tuple[OrderTicket, ...]:
    """Convert post-close strategy signals into whole-share, cash-reserved OrderTickets.

    Protective SELL tickets are always allowed; new BUY tickets are blocked whenever
    the broker's drawdown kill switch is active.
    """
    if max_positions < 1:
        raise ValueError(f"max_positions must be >= 1, got {max_positions!r}")

    positions = broker.get_positions()
    pending = broker.get_pending_tickets()
    pending_buy_symbols = {t.symbol for t in pending if t.side is Side.BUY}
    pending_sell_symbols = {t.symbol for t in pending if t.side is Side.SELL}

    cash = broker.get_cash()
    reserved_cash = broker.get_reserved_buy_cash()
    available_cash = max(0.0, cash - reserved_cash)

    holdings_value = sum(
        float(qty) * reference_prices.get(sym, 0.0) for sym, qty in positions.items()
    )
    total_equity = cash + holdings_value

    tickets: list[OrderTicket] = []

    # 1. SELL signals on open positions (always allowed, even if kill switch is active)
    for sig in sorted(
        (s for s in signals if s.side is Side.SELL),
        key=lambda s: s.symbol,
    ):
        held_qty = positions.get(sig.symbol, 0)
        if held_qty <= 0 or sig.symbol in pending_sell_symbols:
            continue
        ref_price = reference_prices.get(sig.symbol, 0.0)
        if ref_price <= 0.0:
            continue
        tickets.append(
            OrderTicket(
                idempotency_key=make_idempotency_key(
                    sig.strategy_id, sig.trade_date, sig.symbol, Side.SELL
                ),
                strategy_id=sig.strategy_id,
                trade_date=sig.trade_date,
                symbol=sig.symbol,
                side=Side.SELL,
                qty=held_qty,
                reference_price=ref_price,
                stop_price=None,
                status="PENDING_APPROVAL",
                reason=sig.reason,
            )
        )

    # 2. Kill switch gate: never open new BUY positions while account drawdown kill switch is active
    if broker.is_kill_switch_active():
        return tuple(tickets)

    # 3. BUY signals ranked highest first, reserving cash + charges per queued buy
    eff_max_positions, _, _ = resolve_effective_limits(
        total_equity=total_equity,
        max_positions=max_positions,
        sizing_cfg=sizing_cfg,
    )
    open_slots = max(0, eff_max_positions - len(positions) - len(pending_buy_symbols))
    buy_signals = sorted(
        (s for s in signals if s.side is Side.BUY),
        key=lambda s: (-s.rank_score, s.symbol),
    )

    for sig in buy_signals:
        if open_slots <= 0:
            break
        if sig.symbol in positions or sig.symbol in pending_buy_symbols:
            continue
        ref_price = reference_prices.get(sig.symbol, 0.0)
        if ref_price <= 0.0:
            continue

        sizing = size_position(
            total_equity=total_equity,
            available_cash=available_cash,
            max_positions=max_positions,
            raw_price=ref_price,
            cost_cfg=broker.cost_config,
            sizing_cfg=sizing_cfg,
            stop_price=sig.stop_price,
        )
        if sizing.qty < 1:
            continue

        available_cash = max(0.0, available_cash - sizing.estimated_cash_required)
        open_slots -= 1
        pending_buy_symbols.add(sig.symbol)

        tickets.append(
            OrderTicket(
                idempotency_key=make_idempotency_key(
                    sig.strategy_id, sig.trade_date, sig.symbol, Side.BUY
                ),
                strategy_id=sig.strategy_id,
                trade_date=sig.trade_date,
                symbol=sig.symbol,
                side=Side.BUY,
                qty=sizing.qty,
                reference_price=ref_price,
                stop_price=sig.stop_price,
                status="PENDING_APPROVAL",
                reason=sig.reason,
            )
        )

    return tuple(tickets)
