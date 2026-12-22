"""Unit tests for PaperBroker, idempotent order tickets, cash reservation, and CLI scan/paper."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest

from nse_trader import cli
from nse_trader.brokers import BrokerAdapter, PaperBroker, build_tickets_from_signals
from nse_trader.core.costs import calculate_charges
from nse_trader.core.types import CostConfig, DailyBar, MarketId, Side, Signal
from nse_trader.data.yahoo_feed import IntradayQuote, extract_intraday_quote
from nse_trader.engine.stop_monitor import evaluate_position_stop
from nse_trader.storage.db import Database
from nse_trader.strategies.hv_breakout import HvBreakoutStrategy


class TestPaperBroker:
    def test_implements_broker_adapter_protocol(self, tmp_path: Path) -> None:
        with Database(tmp_path / "paper.db") as db:
            broker = PaperBroker(db=db, starting_capital=50_000.0)
            assert isinstance(broker, BrokerAdapter)
            assert broker.get_cash() == pytest.approx(50_000.0)
            assert broker.get_positions() == {}

    def test_idempotent_ticket_queueing_and_cash_reservation(self, tmp_path: Path) -> None:
        with Database(tmp_path / "paper.db") as db:
            broker = PaperBroker(db=db, starting_capital=50_000.0)
            signals = (
                Signal("hv_breakout", "A.NS", date(2024, 2, 1), Side.BUY, 450.0, 20.0, "hi"),
                Signal("hv_breakout", "B.NS", date(2024, 2, 1), Side.BUY, 900.0, 15.0, "mid"),
                Signal("hv_breakout", "C.NS", date(2024, 2, 1), Side.BUY, 200.0, 10.0, "lo"),
                Signal("hv_breakout", "D.NS", date(2024, 2, 1), Side.BUY, 150.0, 5.0, "extra"),
            )
            refs = {"A.NS": 500.0, "B.NS": 1000.0, "C.NS": 250.0, "D.NS": 200.0}

            tickets = build_tickets_from_signals(
                signals=signals,
                reference_prices=refs,
                max_positions=3,
                broker=broker,
            )
            # Only top 3 slots allocated; D.NS excluded
            assert [t.symbol for t in tickets] == ["A.NS", "B.NS", "C.NS"]

            first_queued = broker.queue_tickets(tickets)
            assert len(first_queued) == 3

            # Re-queueing same tickets is a safe idempotent no-op
            second_queued = broker.queue_tickets(tickets)
            assert second_queued == ()

            # Reserved buy cash never exceeds starting capital
            reserved = broker.get_reserved_buy_cash()
            assert 0.0 < reserved <= 50_000.0

            # Running build_tickets_from_signals again sees 0 open slots -> emits nothing
            again = build_tickets_from_signals(
                signals=signals,
                reference_prices=refs,
                max_positions=3,
                broker=broker,
            )
            assert again == ()

    def test_buy_and_sell_fill_reconciles_cash_and_exact_nse_charges(self, tmp_path: Path) -> None:
        with Database(tmp_path / "paper.db") as db:
            broker = PaperBroker(db=db, starting_capital=50_000.0)
            buy_sig = Signal(
                "hv_breakout", "TCS.NS", date(2024, 3, 1), Side.BUY, 3500.0, 10.0, "breakout"
            )
            tickets = build_tickets_from_signals(
                signals=(buy_sig,),
                reference_prices={"TCS.NS": 3800.0},
                max_positions=3,
                broker=broker,
            )
            assert len(tickets) == 1
            buy_ticket = tickets[0]
            assert buy_ticket.qty == 4  # floor(16666 / ~3810) = 4
            broker.queue_tickets(tickets)

            # Fill BUY at 3820.0
            broker.mark_filled(buy_ticket.idempotency_key, date(2024, 3, 4), 3820.0)
            zero_slip_cfg = CostConfig(slippage_bps=0.0)
            buy_charges = calculate_charges(Side.BUY, 4, 3820.0, zero_slip_cfg).explicit_charges
            expected_cash_after_buy = 50_000.0 - (4 * 3820.0 + buy_charges)
            assert broker.get_cash() == pytest.approx(expected_cash_after_buy)
            assert broker.get_positions() == {"TCS.NS": 4}

            # Double-filling the same ticket must raise ValueError
            with pytest.raises(ValueError, match="FILLED"):
                broker.mark_filled(buy_ticket.idempotency_key, date(2024, 3, 4), 3820.0)

            # Generate and fill SELL at 4100.0
            sell_sig = Signal(
                "hv_breakout", "TCS.NS", date(2024, 3, 20), Side.SELL, None, 0.0, "trail stop"
            )
            sell_tickets = build_tickets_from_signals(
                signals=(sell_sig,),
                reference_prices={"TCS.NS": 4100.0},
                max_positions=3,
                broker=broker,
            )
            assert len(sell_tickets) == 1
            sell_ticket = sell_tickets[0]
            assert sell_ticket.qty == 4
            broker.queue_tickets(sell_tickets)
            broker.mark_filled(sell_ticket.idempotency_key, date(2024, 3, 21), 4100.0)

            sell_charges = calculate_charges(Side.SELL, 4, 4100.0, zero_slip_cfg).explicit_charges
            expected_final_cash = expected_cash_after_buy + (4 * 4100.0 - sell_charges)
            assert broker.get_cash() == pytest.approx(expected_final_cash)
            assert broker.get_positions() == {}

    def test_cancel_ticket_frees_slot(self, tmp_path: Path) -> None:
        with Database(tmp_path / "paper.db") as db:
            broker = PaperBroker(db=db, starting_capital=25_000.0)
            sig = Signal("hv_breakout", "INFY.NS", date(2024, 4, 1), Side.BUY, 1400.0, 5.0, "bo")
            tickets = build_tickets_from_signals((sig,), {"INFY.NS": 1500.0}, 2, broker)
            broker.queue_tickets(tickets)
            assert len(broker.get_pending_tickets()) == 1

            broker.cancel_ticket(tickets[0].idempotency_key)
            assert broker.get_pending_tickets() == ()
            assert broker.get_reserved_buy_cash() == 0.0

    def test_buy_initializes_position_stop_and_sell_clears_it(self, tmp_path: Path) -> None:
        with Database(tmp_path / "stops.db") as db:
            broker = PaperBroker(db=db, starting_capital=50_000.0)
            sig = Signal("hv_breakout", "RELIANCE.NS", date(2024, 5, 1), Side.BUY, 2700.0, 9.0, "b")
            tickets = build_tickets_from_signals((sig,), {"RELIANCE.NS": 2900.0}, 3, broker)
            broker.queue_tickets(tickets)
            broker.mark_filled(tickets[0].idempotency_key, date(2024, 5, 2), 2910.0)

            stop = broker.get_position_stop("RELIANCE.NS")
            assert stop is not None
            assert stop.entry_price == pytest.approx(2910.0)
            assert stop.highest_price == pytest.approx(2910.0)
            assert stop.initial_stop == pytest.approx(2700.0)
            assert stop.active_stop == pytest.approx(2700.0)

            # Upward-only ratchet never lowers stop or high-water mark
            up = broker.update_position_stop(
                "RELIANCE.NS", highest_price=3100.0, active_stop=2850.0
            )
            assert up.highest_price == pytest.approx(3100.0)
            assert up.active_stop == pytest.approx(2850.0)

            down = broker.update_position_stop(
                "RELIANCE.NS", highest_price=2950.0, active_stop=2750.0
            )
            assert down.highest_price == pytest.approx(3100.0)
            assert down.active_stop == pytest.approx(2850.0)

            # Stop exit queues an idempotent SELL ticket and clearing position removes stop row
            sell_t = broker.queue_stop_exit_ticket(
                strategy_id="hv_breakout",
                trade_date=date(2024, 5, 10),
                symbol="RELIANCE.NS",
                reference_price=2845.0,
                active_stop=2850.0,
                reason="STOP hit",
            )
            assert sell_t is not None
            assert sell_t.side is Side.SELL
            assert sell_t.qty == tickets[0].qty
            # Duplicate 30-min trigger must be a safe no-op
            dup = broker.queue_stop_exit_ticket(
                strategy_id="hv_breakout",
                trade_date=date(2024, 5, 10),
                symbol="RELIANCE.NS",
                reference_price=2840.0,
                active_stop=2850.0,
                reason="STOP hit again",
            )
            assert dup is None

            broker.mark_filled(sell_t.idempotency_key, date(2024, 5, 10), 2840.0)
            assert broker.get_positions() == {}
            assert broker.get_position_stop("RELIANCE.NS") is None

    def test_drawdown_kill_switch_blocks_buys_allows_sells_and_resets(self, tmp_path: Path) -> None:
        with Database(tmp_path / "ks.db") as db:
            broker = PaperBroker(db=db, starting_capital=50_000.0, drawdown_kill_switch_pct=15.0)
            # Buy 100 shares at ~450 (full 45,000 allocation in 1-slot test)
            buy_sig = Signal("hv_breakout", "AAA.NS", date(2024, 6, 1), Side.BUY, 400.0, 10.0, "bo")
            buy_t = build_tickets_from_signals((buy_sig,), {"AAA.NS": 450.0}, 1, broker)
            broker.queue_tickets(buy_t)
            broker.mark_filled(buy_t[0].idempotency_key, date(2024, 6, 3), 450.0)

            # Equity climbs -> peak updates upward, kill switch remains armed
            up_status = broker.evaluate_kill_switch({"AAA.NS": 550.0})
            assert not up_status.active
            assert up_status.peak_equity > 59_000.0

            # Equity drops >15% from peak -> kill switch trips
            drop_status = broker.evaluate_kill_switch({"AAA.NS": 420.0})
            assert drop_status.active
            assert drop_status.drawdown_pct >= 15.0
            assert broker.is_kill_switch_active()

            # New BUY signals are blocked, while protective SELL signals still pass through
            mixed = (
                Signal("hv_breakout", "BBB.NS", date(2024, 6, 10), Side.BUY, 90.0, 9.0, "new buy"),
                Signal("hv_breakout", "AAA.NS", date(2024, 6, 10), Side.SELL, None, 0.0, "exit"),
            )
            tickets = build_tickets_from_signals(
                signals=mixed,
                reference_prices={"AAA.NS": 420.0, "BBB.NS": 100.0},
                max_positions=3,
                broker=broker,
            )
            assert [t.side for t in tickets] == [Side.SELL]
            assert [t.symbol for t in tickets] == ["AAA.NS"]

            # Manual reset disarms kill switch and re-anchors peak equity
            reset_status = broker.reset_kill_switch({"AAA.NS": 420.0})
            assert not reset_status.active
            assert reset_status.drawdown_pct == pytest.approx(0.0)
            assert not broker.is_kill_switch_active()

    def test_stale_pending_buy_expiry(self, tmp_path: Path) -> None:
        with Database(tmp_path / "expire.db") as db:
            broker = PaperBroker(db=db, starting_capital=50_000.0)
            old_sig = Signal("hv_breakout", "OLD.NS", date(2024, 7, 1), Side.BUY, 90.0, 5.0, "old")
            new_sig = Signal("hv_breakout", "NEW.NS", date(2024, 7, 2), Side.BUY, 90.0, 5.0, "new")
            old_t = build_tickets_from_signals((old_sig,), {"OLD.NS": 100.0}, 3, broker)
            new_t = build_tickets_from_signals((new_sig,), {"NEW.NS": 100.0}, 3, broker)
            broker.queue_tickets(old_t)
            broker.queue_tickets(new_t)

            expired = broker.expire_stale_buy_tickets(date(2024, 7, 2))
            assert expired == 1
            pending = broker.get_pending_tickets()
            assert [t.symbol for t in pending] == ["NEW.NS"]

    def test_legacy_db_schema_migration_preserves_account(self, tmp_path: Path) -> None:
        db_file = tmp_path / "legacy.db"
        conn = sqlite3.connect(str(db_file))
        conn.execute(
            """
            CREATE TABLE paper_account (
                account_id TEXT PRIMARY KEY,
                starting_capital REAL NOT NULL,
                cash REAL NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "INSERT INTO paper_account VALUES "
            "('default', 50000.0, 42000.0, '2026-11-23T00:00:00+00:00')"
        )
        conn.commit()
        conn.close()

        with Database(db_file) as db:
            state = db.get_paper_account_state("default")
            assert state is not None
            assert state.starting_capital == pytest.approx(50_000.0)
            assert state.cash == pytest.approx(42_000.0)
            assert state.peak_equity == pytest.approx(50_000.0)
            assert state.kill_switch_active is False


class TestStopMonitorAndIntradayWatch:
    @staticmethod
    def _synthetic_history(start: date, days: int, base: float = 100.0) -> pd.DataFrame:
        dates = [pd.Timestamp(start + timedelta(days=i)) for i in range(days)]
        return pd.DataFrame(
            {
                "open": [base + i * 0.5 for i in range(days)],
                "high": [base + i * 0.5 + 2.0 for i in range(days)],
                "low": [base + i * 0.5 - 2.0 for i in range(days)],
                "close": [base + i * 0.5 for i in range(days)],
                "volume": [100_000.0] * days,
            },
            index=pd.DatetimeIndex(dates, name="trade_date"),
            dtype="float64",
        )

    def test_evaluate_position_stop_ratchets_up_and_triggers_gap_or_low(
        self, tmp_path: Path
    ) -> None:
        strategy = HvBreakoutStrategy()
        hist = self._synthetic_history(date(2024, 1, 1), days=25, base=100.0)
        with Database(tmp_path / "mon.db") as db:
            broker = PaperBroker(db=db, starting_capital=50_000.0)
            stop_rec = broker.ensure_position_stop(
                symbol="TEST.NS",
                strategy_id="hv_breakout",
                entry_date=date(2024, 1, 20),
                entry_price=110.0,
                initial_stop=102.0,
            )

            # Rally to 130 -> trailing stop should ratchet well above 102
            rally = evaluate_position_stop(
                stop_record=stop_rec,
                as_of=date(2024, 1, 26),
                day_open=128.0,
                day_high=131.0,
                day_low=127.0,
                day_last=130.0,
                symbol_history=hist,
                strategy=strategy,
            )
            assert not rally.stop_triggered
            assert rally.stop_ratcheted
            assert rally.new_stop is not None and rally.new_stop > 102.0

            updated = broker.update_position_stop(
                "TEST.NS", highest_price=rally.new_high, active_stop=rally.new_stop
            )
            # Gap-down open below active stop triggers GAP STOP at open price
            gap = evaluate_position_stop(
                stop_record=updated,
                as_of=date(2024, 1, 27),
                day_open=updated.active_stop - 5.0 if updated.active_stop else 90.0,
                day_high=updated.active_stop if updated.active_stop else 95.0,
                day_low=updated.active_stop - 8.0 if updated.active_stop else 85.0,
                day_last=updated.active_stop - 3.0 if updated.active_stop else 92.0,
                symbol_history=hist,
                strategy=strategy,
            )
            assert gap.stop_triggered
            assert "GAP STOP" in gap.trigger_reason

    def test_extract_intraday_quote_aggregates_latest_session(self) -> None:
        idx = pd.DatetimeIndex(
            [
                pd.Timestamp("2026-11-25 09:15:00+05:30"),
                pd.Timestamp("2026-11-25 09:20:00+05:30"),
                pd.Timestamp("2026-11-25 09:25:00+05:30"),
            ]
        )
        df = pd.DataFrame(
            {
                "Open": [100.0, 101.0, 102.0],
                "High": [102.5, 104.0, 103.0],
                "Low": [99.5, 100.5, 101.0],
                "Close": [101.0, 103.5, 102.2],
                "Volume": [1000.0, 1500.0, 1200.0],
            },
            index=idx,
        )
        quote = extract_intraday_quote("ABC.NS", df)
        assert quote is not None
        assert quote.trade_date == date(2026, 11, 25)
        assert quote.open_price == pytest.approx(100.0)
        assert quote.high_price == pytest.approx(104.0)
        assert quote.low_price == pytest.approx(99.5)
        assert quote.last_price == pytest.approx(102.2)

    def test_cli_watch_ratchets_stop_and_queues_exit_on_breach(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        db_path = tmp_path / "watch.db"
        with Database(db_path) as db:
            # Seed 25 daily bars for ATR computation
            bars = [
                DailyBar(
                    symbol="WIN.NS",
                    market=MarketId.NSE_EQ,
                    trade_date=date(2026, 10, 1) + timedelta(days=i),
                    open=100.0 + i * 0.5,
                    high=102.0 + i * 0.5,
                    low=98.0 + i * 0.5,
                    close=100.0 + i * 0.5,
                    volume=500_000.0,
                )
                for i in range(25)
            ]
            db.upsert_daily_bars(bars)
            broker = PaperBroker(db=db, starting_capital=50_000.0)
            sig = Signal("hv_breakout", "WIN.NS", date(2026, 10, 25), Side.BUY, 104.0, 10.0, "bo")
            tickets = build_tickets_from_signals((sig,), {"WIN.NS": 112.0}, 3, broker)
            broker.queue_tickets(tickets)
            broker.mark_filled(tickets[0].idempotency_key, date(2026, 10, 26), 112.0)

        # 1st 30m watch: price rallies to 132 -> trailing stop ratchets upward
        monkeypatch.setattr(
            cli,
            "fetch_intraday_quotes",
            lambda symbols, interval="5m": {
                "WIN.NS": IntradayQuote("WIN.NS", date(2026, 10, 27), 129.0, 133.0, 128.0, 132.0)
            },
        )
        rc = cli.main(["watch", "--db", str(db_path), "--capital", "50000"])
        assert rc == 0

        with Database(db_path) as db:
            stop_after = db.get_paper_position_stop("WIN.NS")
            assert stop_after is not None
            assert stop_after.active_stop is not None and stop_after.active_stop > 104.0
            ratcheted_stop = stop_after.active_stop

        # 2nd 30m watch: intraday low drops below ratcheted stop -> SELL ticket queued
        monkeypatch.setattr(
            cli,
            "fetch_intraday_quotes",
            lambda symbols, interval="5m": {
                "WIN.NS": IntradayQuote(
                    "WIN.NS",
                    date(2026, 10, 28),
                    ratcheted_stop + 2.0,
                    ratcheted_stop + 3.0,
                    ratcheted_stop - 1.5,
                    ratcheted_stop - 1.0,
                )
            },
        )
        rc2 = cli.main(["watch", "--db", str(db_path), "--capital", "50000"])
        assert rc2 == 0

        with Database(db_path) as db:
            pending = db.get_paper_orders(status="PENDING_APPROVAL")
            assert len(pending) == 1
            assert pending[0].side is Side.SELL
            assert pending[0].symbol == "WIN.NS"
