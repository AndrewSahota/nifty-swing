"""Unit tests for SQLite storage, universe metadata, and OHLCV validation (no network)."""

from __future__ import annotations

import logging
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from nse_trader.core.types import DailyBar, MarketId, OrderTicket, Side, SplitMode
from nse_trader.data import yahoo_feed
from nse_trader.data.universe import (
    BENCHMARK_SYMBOL,
    NIFTY_200_SYMBOLS,
    UniverseEntry,
    get_nifty200_universe,
)
from nse_trader.data.yahoo_feed import sync_universe, validate_ohlcv_dataframe
from nse_trader.storage.db import BacktestRunRecord, Database


def _sample_bar(symbol: str, trade_date: date, close: float) -> DailyBar:
    return DailyBar(
        symbol=symbol,
        market=MarketId.NSE_EQ,
        trade_date=trade_date,
        open=close - 5.0,
        high=close + 10.0,
        low=close - 10.0,
        close=close,
        volume=100_000.0,
    )


class TestUniverse:
    def test_nifty200_universe_shape(self) -> None:
        assert len(NIFTY_200_SYMBOLS) == 200
        assert len(set(NIFTY_200_SYMBOLS)) == 200
        assert all(sym.endswith(".NS") for sym in NIFTY_200_SYMBOLS)

        full = get_nifty200_universe(include_benchmark=True)
        assert len(full) == 201
        assert full[0].symbol == BENCHMARK_SYMBOL
        assert full[0].is_benchmark is True
        assert all(e.market is MarketId.NSE_EQ for e in full)


class TestDatabaseStorage:
    def test_upsert_idempotency_and_date_slicing(self, tmp_path: Path) -> None:
        db_path = tmp_path / "test.db"
        with Database(db_path) as db:
            bars = [
                _sample_bar("RELIANCE.NS", date(2023, 1, 2), 2500.0),
                _sample_bar("RELIANCE.NS", date(2023, 1, 3), 2520.0),
                _sample_bar("RELIANCE.NS", date(2023, 1, 4), 2540.0),
            ]
            assert db.upsert_daily_bars(bars) == 3

            # Upsert same key with revised close must overwrite, not duplicate
            revised = [_sample_bar("RELIANCE.NS", date(2023, 1, 3), 2525.5)]
            assert db.upsert_daily_bars(revised) == 1

            all_bars = db.get_daily_bars("RELIANCE.NS")
            assert len(all_bars) == 3
            assert all_bars[1].close == pytest.approx(2525.5)

            sliced = db.get_daily_bars(
                "RELIANCE.NS",
                start_date=date(2023, 1, 3),
                end_date=date(2023, 1, 4),
            )
            assert [b.trade_date for b in sliced] == [date(2023, 1, 3), date(2023, 1, 4)]

            df = db.get_bars_dataframe("RELIANCE.NS", end_date=date(2023, 1, 3))
            assert list(df.columns) == ["open", "high", "low", "close", "volume"]
            assert len(df) == 2
            assert float(df.iloc[-1]["close"]) == pytest.approx(2525.5)

            assert db.get_latest_trade_date("RELIANCE.NS") == date(2023, 1, 4)
            assert db.get_latest_trade_date("UNKNOWN.NS") is None

            cov = db.get_symbol_coverage()
            assert cov["RELIANCE.NS"].min_date == date(2023, 1, 2)
            assert cov["RELIANCE.NS"].max_date == date(2023, 1, 4)
            assert cov["RELIANCE.NS"].bar_count == 3

            # Pruning bars strictly before 2023-01-03 removes 2023-01-02 only
            assert db.prune_bars_before(date(2023, 1, 3)) == 1
            remaining = db.get_daily_bars("RELIANCE.NS")
            assert [b.trade_date for b in remaining] == [date(2023, 1, 3), date(2023, 1, 4)]

    def test_backtest_run_round_trip(self, tmp_path: Path) -> None:
        with Database(tmp_path / "test.db") as db:
            rec = BacktestRunRecord(
                run_id="run-001",
                strategy_id="hv_breakout",
                split=SplitMode.DISCOVERY,
                start_date=date(2016, 1, 1),
                end_date=date(2023, 12, 31),
                starting_capital=50_000.0,
                max_positions=3,
                cagr_pct=18.5,
                max_drawdown_pct=14.2,
                sharpe=1.25,
                total_trades=42,
                win_rate_pct=47.6,
                net_pnl=145_000.0,
                benchmark_cagr_pct=13.4,
                created_at="2026-01-01T10:00:00+00:00",
            )
            db.save_backtest_run(rec)
            runs = db.list_backtest_runs()
            assert runs == (rec,)

    def test_paper_order_idempotency_and_fill_round_trip(self, tmp_path: Path) -> None:
        with Database(tmp_path / "test.db") as db:
            cash = db.init_paper_account("default", 50_000.0)
            assert cash == pytest.approx(50_000.0)
            # Re-init must preserve updated cash
            db.update_paper_cash("default", 35_000.0)
            assert db.init_paper_account("default", 50_000.0) == pytest.approx(35_000.0)

            buy_ticket = OrderTicket(
                idempotency_key="hv_breakout:2024-01-02:TCS.NS:BUY",
                strategy_id="hv_breakout",
                trade_date=date(2024, 1, 2),
                symbol="TCS.NS",
                side=Side.BUY,
                qty=4,
                reference_price=3750.0,
                stop_price=3500.0,
                status="PENDING_APPROVAL",
                reason="20d high breakout",
            )
            first_insert = db.insert_paper_orders([buy_ticket])
            assert first_insert == (buy_ticket,)
            # Re-running with same idempotency key is a safe no-op
            second_insert = db.insert_paper_orders([buy_ticket])
            assert second_insert == ()

            pending = db.get_paper_orders(status="PENDING_APPROVAL")
            assert pending == (buy_ticket,)

            fill = db.record_paper_fill(
                idempotency_key=buy_ticket.idempotency_key,
                symbol="TCS.NS",
                side=Side.BUY,
                fill_date=date(2024, 1, 3),
                fill_price=3760.0,
                qty=4,
                total_charges=18.5,
            )
            assert fill.qty == 4
            updated_ticket = db.get_paper_order(buy_ticket.idempotency_key)
            assert updated_ticket is not None
            assert updated_ticket.status == "FILLED"
            assert db.get_paper_positions() == {"TCS.NS": 4}

            # Sell all 4 shares -> position disappears from open holdings
            sell_ticket = OrderTicket(
                idempotency_key="hv_breakout:2024-01-20:TCS.NS:SELL",
                strategy_id="hv_breakout",
                trade_date=date(2024, 1, 20),
                symbol="TCS.NS",
                side=Side.SELL,
                qty=4,
                reference_price=3900.0,
                stop_price=None,
                status="PENDING_APPROVAL",
                reason="trailing stop",
            )
            db.insert_paper_orders([sell_ticket])
            db.record_paper_fill(
                idempotency_key=sell_ticket.idempotency_key,
                symbol="TCS.NS",
                side=Side.SELL,
                fill_date=date(2024, 1, 21),
                fill_price=3895.0,
                qty=4,
                total_charges=16.0,
            )
            assert db.get_paper_positions() == {}
            assert len(db.get_paper_fills()) == 2


class TestOhlcvValidationAndFeed:
    def test_validate_ohlcv_drops_dirty_candles_with_logging(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        idx = pd.to_datetime(
            [
                "2023-01-02",  # valid
                "2023-01-03",  # all-NaN batch padding -> ignored quietly
                "2023-01-04",  # partial NaN -> dropped
                "2023-01-05",  # zero price -> dropped
                "2023-01-06",  # high < low -> dropped
                "2023-01-09",  # high < close -> dropped
                "2023-01-10",  # low > open -> dropped
                "2023-01-11",  # negative volume -> dropped
                "2023-01-12",  # valid with zero volume (index like ^NSEI)
            ]
        )
        df = pd.DataFrame(
            {
                "Open": [100.0, np.nan, 100.0, 0.0, 100.0, 100.0, 100.0, 100.0, 102.0],
                "High": [105.0, np.nan, np.nan, 105.0, 95.0, 101.0, 105.0, 105.0, 106.0],
                "Low": [99.0, np.nan, 98.0, 95.0, 102.0, 99.0, 101.0, 99.0, 101.0],
                "Close": [104.0, np.nan, 102.0, 102.0, 100.0, 103.0, 102.0, 104.0, 105.0],
                "Volume": [5000.0, np.nan, 1000.0, 1000.0, 1000.0, 1000.0, 1000.0, -5.0, 0.0],
            },
            index=idx,
        )

        with caplog.at_level(logging.WARNING):
            bars, dropped = validate_ohlcv_dataframe("INFY.NS", df)

        assert len(bars) == 2
        assert [b.trade_date for b in bars] == [date(2023, 1, 2), date(2023, 1, 12)]
        assert dropped == 6
        assert any("dropped invalid OHLCV bar" in rec.message for rec in caplog.records)

    def test_sync_universe_incremental_and_min_bars_without_network(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        dates = pd.bdate_range("2023-01-02", periods=5)
        multi_cols = pd.MultiIndex.from_product(
            [["GOOD.NS", "SHORT.NS"], ["Open", "High", "Low", "Close", "Volume"]]
        )
        data = pd.DataFrame(index=dates, columns=multi_cols, dtype="float64")
        for col_vals in (
            ("GOOD.NS", "Open", [100.0, 101.0, 102.0, 103.0, 104.0]),
            ("GOOD.NS", "High", [105.0, 106.0, 107.0, 108.0, 109.0]),
            ("GOOD.NS", "Low", [99.0, 100.0, 101.0, 102.0, 103.0]),
            ("GOOD.NS", "Close", [104.0, 105.0, 106.0, 107.0, 108.0]),
            ("GOOD.NS", "Volume", [1000.0, 1100.0, 1200.0, 1300.0, 1400.0]),
            ("SHORT.NS", "Open", [np.nan, np.nan, np.nan, 50.0, 51.0]),
            ("SHORT.NS", "High", [np.nan, np.nan, np.nan, 52.0, 53.0]),
            ("SHORT.NS", "Low", [np.nan, np.nan, np.nan, 49.0, 50.0]),
            ("SHORT.NS", "Close", [np.nan, np.nan, np.nan, 51.0, 52.0]),
            ("SHORT.NS", "Volume", [np.nan, np.nan, np.nan, 500.0, 600.0]),
        ):
            data[(col_vals[0], col_vals[1])] = col_vals[2]

        calls: list[tuple[list[str], date, date]] = []

        def fake_download(
            symbols: list[str], start_date: date, end_date: date
        ) -> pd.DataFrame:
            calls.append((list(symbols), start_date, end_date))
            return data

        monkeypatch.setattr(yahoo_feed, "_download_batch", fake_download)

        entries = (
            UniverseEntry("GOOD.NS", MarketId.NSE_EQ),
            UniverseEntry("SHORT.NS", MarketId.NSE_EQ),
        )
        with Database(tmp_path / "sync.db") as db:
            summary1 = sync_universe(
                db=db,
                entries=entries,
                start_date=date(2023, 1, 1),
                end_date=date(2023, 1, 6),
                min_bars=4,
            )
            assert summary1.symbols_synced == 1
            assert summary1.symbols_skipped == 1
            assert summary1.total_bars_written == 5
            assert summary1.skipped_details[0][0] == "SHORT.NS"
            assert "insufficient_history" in summary1.skipped_details[0][1]

            # Second sync up to same end_date: GOOD.NS is up-to-date, only SHORT.NS queried
            calls.clear()
            summary2 = sync_universe(
                db=db,
                entries=entries,
                start_date=date(2023, 1, 1),
                end_date=date(2023, 1, 6),
                min_bars=4,
            )
            assert summary2.symbols_up_to_date == 1
            assert calls[0][0] == ["SHORT.NS"]
