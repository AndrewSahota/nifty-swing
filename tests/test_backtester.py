"""Tests for zero lookahead, gap-down stops, whole-share sizing, cash conservation, and vault."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from nse_trader.core.costs import apply_slippage, calculate_charges, estimate_buy_cash_required
from nse_trader.core.types import CostConfig, ExitReason, Side, Signal, SplitMode
from nse_trader.engine.backtester import BacktestConfig, VaultLockedError, run_backtest
from nse_trader.engine.sizer import size_position


def _make_df(rows: list[tuple[str, float, float, float, float, float]]) -> pd.DataFrame:
    idx = pd.DatetimeIndex([pd.Timestamp(r[0]) for r in rows], name="trade_date")
    return pd.DataFrame(
        {
            "open": [r[1] for r in rows],
            "high": [r[2] for r in rows],
            "low": [r[3] for r in rows],
            "close": [r[4] for r in rows],
            "volume": [r[5] for r in rows],
        },
        index=idx,
        dtype="float64",
    )


class _RecordingSignalStrategy:
    """Deterministic strategy that inspects received history and emits scripted signals."""

    def __init__(
        self,
        scripted: dict[date, tuple[Signal, ...]],
        strategy_id: str = "test_strat",
    ) -> None:
        self.strategy_id = strategy_id
        self._scripted = scripted
        self.observed_max_dates: dict[date, dict[str, date]] = {}
        self.observed_bench_max: dict[date, date] = {}
        self.recorded_signals: dict[date, tuple[Signal, ...]] = {}

    def generate_signals(
        self,
        as_of: date,
        history: Mapping[str, pd.DataFrame],
        benchmark: pd.DataFrame,
        open_positions: frozenset[str],
    ) -> tuple[Signal, ...]:
        del open_positions
        self.observed_max_dates[as_of] = {
            sym: pd.Timestamp(df.index[-1]).date() for sym, df in history.items() if not df.empty
        }
        if not benchmark.empty:
            self.observed_bench_max[as_of] = pd.Timestamp(benchmark.index[-1]).date()

        # Emit a dynamic signal that depends on the entire visible history of each symbol
        # so any future leakage would alter the rank_score or signal output.
        out: list[Signal] = []
        for sig in self._scripted.get(as_of, ()):
            df = history[sig.symbol]
            # Rank score intentionally depends on sum of all visible closes
            checksum = float(df["close"].sum())
            out.append(
                Signal(
                    strategy_id=sig.strategy_id,
                    symbol=sig.symbol,
                    trade_date=sig.trade_date,
                    side=sig.side,
                    stop_price=sig.stop_price,
                    rank_score=checksum,
                    reason=sig.reason,
                )
            )
        result = tuple(out)
        self.recorded_signals[as_of] = result
        return result


class _TrailingStopTestStrategy:
    """Strategy with explicit trailing stop hook for testing ratchet behavior."""

    strategy_id = "trail_strat"

    def __init__(
        self, buy_date: date, symbol: str, initial_stop: float, trail_offset: float
    ) -> None:
        self._buy_date = buy_date
        self._symbol = symbol
        self._initial_stop = initial_stop
        self._trail_offset = trail_offset

    def generate_signals(
        self,
        as_of: date,
        history: Mapping[str, pd.DataFrame],
        benchmark: pd.DataFrame,
        open_positions: frozenset[str],
    ) -> tuple[Signal, ...]:
        del history, benchmark
        if as_of == self._buy_date and self._symbol not in open_positions:
            return (
                Signal(
                    strategy_id=self.strategy_id,
                    symbol=self._symbol,
                    trade_date=as_of,
                    side=Side.BUY,
                    stop_price=self._initial_stop,
                    rank_score=1.0,
                    reason="entry",
                ),
            )
        return ()

    def compute_trailing_stop(
        self,
        as_of: date,
        symbol: str,
        entry_price: float,
        highest_close: float,
        current_stop: float | None,
        symbol_history: pd.DataFrame,
    ) -> float | None:
        del symbol, current_stop
        assert pd.Timestamp(symbol_history.index[-1]).date() <= as_of
        today_close = float(symbol_history.iloc[-1]["close"])
        if today_close <= entry_price:
            return None
        return highest_close - self._trail_offset


class TestSizer:
    def test_whole_share_sizing_and_unaffordable_skip(self) -> None:
        cfg = CostConfig()
        # Slot budget = 50,000 / 3 = 16,666.67; MRF at 130,000 -> qty == 0
        mrf = size_position(
            total_equity=50_000.0,
            available_cash=50_000.0,
            max_positions=3,
            raw_price=130_000.0,
            cost_cfg=cfg,
        )
        assert mrf.qty == 0
        assert mrf.estimated_cash_required == 0.0

        # Affordable stock at 500 -> whole shares never exceed slot_budget
        normal = size_position(
            total_equity=50_000.0,
            available_cash=50_000.0,
            max_positions=3,
            raw_price=500.0,
            cost_cfg=cfg,
        )
        assert normal.qty == 33
        assert normal.estimated_cash_required <= normal.slot_budget
        assert estimate_buy_cash_required(normal.qty + 1, 500.0, cfg) > normal.slot_budget


class TestBacktesterInvariants:
    def test_zero_lookahead_future_mutation_never_alters_day_t_signals(self) -> None:
        base_rows = [
            ("2023-01-02", 100.0, 102.0, 99.0, 101.0, 1000.0),
            ("2023-01-03", 101.0, 105.0, 100.0, 104.0, 1500.0),  # Day T signal
            ("2023-01-04", 106.0, 110.0, 105.0, 109.0, 2000.0),  # Day T+1 fill at open=106
            ("2023-01-05", 110.0, 112.0, 108.0, 111.0, 1200.0),
            ("2023-01-06", 111.0, 115.0, 110.0, 114.0, 1300.0),
        ]
        mutated_rows = [
            base_rows[0],
            base_rows[1],
            # Wildly mutate all bars AFTER Day T (2023-01-03)
            ("2023-01-04", 106.0, 500.0, 105.0, 490.0, 999999.0),
            ("2023-01-05", 495.0, 900.0, 480.0, 880.0, 999999.0),
            ("2023-01-06", 880.0, 999.0, 870.0, 950.0, 999999.0),
        ]
        day_t = date(2023, 1, 3)
        scripted = {
            day_t: (
                Signal(
                    strategy_id="test_strat",
                    symbol="ABC.NS",
                    trade_date=day_t,
                    side=Side.BUY,
                    stop_price=95.0,
                    rank_score=1.0,
                    reason="breakout",
                ),
            )
        }

        strat_a = _RecordingSignalStrategy(scripted)
        strat_b = _RecordingSignalStrategy(scripted)
        cfg = BacktestConfig(
            starting_capital=50_000.0,
            max_positions=2,
            split=SplitMode.DISCOVERY,
            start_date=date(2023, 1, 2),
            end_date=date(2023, 1, 6),
        )

        res_a = run_backtest(strat_a, {"ABC.NS": _make_df(base_rows)}, _make_df(base_rows), cfg)
        run_backtest(strat_b, {"ABC.NS": _make_df(mutated_rows)}, _make_df(mutated_rows), cfg)

        # Every day's visible history & benchmark strictly ends <= as_of
        for as_of, sym_max in strat_a.observed_max_dates.items():
            assert all(dt <= as_of for dt in sym_max.values())
            assert strat_a.observed_bench_max[as_of] <= as_of

        # Day T signals are bit-for-bit identical despite massive post-T mutations
        assert strat_a.recorded_signals[day_t] == strat_b.recorded_signals[day_t]

        # Entry filled on Day T+1 (2023-01-04) at open=106 + slippage, NEVER Day T close=104
        assert len(res_a.trades) == 1
        trade = res_a.trades[0]
        assert trade.entry_date == date(2023, 1, 4)
        expected_entry = apply_slippage(106.0, Side.BUY, cfg.cost_config.slippage_bps)
        assert trade.entry_price == pytest.approx(expected_entry)

    def test_gap_down_open_below_stop_fills_at_open_minus_slippage(self) -> None:
        # Day 1: signal BUY with stop=100
        # Day 2: fills at open=105, closes at 106 (above stop)
        # Day 3: gaps down to open=92 (below stop=100!) -> MUST fill at 92 - slippage (GAP_STOP)
        rows = [
            ("2023-02-01", 102.0, 105.0, 101.0, 104.0, 1000.0),
            ("2023-02-02", 105.0, 108.0, 104.0, 106.0, 1000.0),
            ("2023-02-03", 92.0, 96.0, 90.0, 95.0, 2000.0),
            ("2023-02-06", 95.0, 97.0, 94.0, 96.0, 1000.0),
        ]
        scripted = {
            date(2023, 2, 1): (
                Signal(
                    strategy_id="test_strat",
                    symbol="GAP.NS",
                    trade_date=date(2023, 2, 1),
                    side=Side.BUY,
                    stop_price=100.0,
                    rank_score=1.0,
                    reason="entry",
                ),
            )
        }
        cfg = BacktestConfig(
            starting_capital=50_000.0,
            max_positions=2,
            split=SplitMode.DISCOVERY,
            start_date=date(2023, 2, 1),
            end_date=date(2023, 2, 6),
        )
        res = run_backtest(
            _RecordingSignalStrategy(scripted),
            {"GAP.NS": _make_df(rows)},
            _make_df(rows),
            cfg,
        )

        assert len(res.trades) == 1
        trade = res.trades[0]
        assert trade.exit_date == date(2023, 2, 3)
        assert trade.exit_reason is ExitReason.GAP_STOP
        expected_exit = apply_slippage(92.0, Side.SELL, cfg.cost_config.slippage_bps)
        assert trade.exit_price == pytest.approx(expected_exit)
        # Never magically filled at stop=100
        assert trade.exit_price < 93.0

    def test_intraday_initial_stop_and_trailing_stop_ratchet(self) -> None:
        # Day 1: signal BUY with initial_stop=95
        # Day 2: fill at open=100 (entry ~100.15), close=110 -> in profit, trail = 110 - 5 = 105
        # Day 3: pullback close=107 -> highest_close stays 110, stop stays 105 (never drops)
        # Day 4: open=106 (> 105), low=104 (<= 105) -> fills at 105 - slippage (TRAILING_STOP)
        rows = [
            ("2023-03-01", 98.0, 100.0, 97.0, 99.0, 1000.0),
            ("2023-03-02", 100.0, 111.0, 99.0, 110.0, 1500.0),
            ("2023-03-03", 109.0, 110.0, 106.0, 107.0, 1200.0),
            ("2023-03-06", 106.0, 108.0, 104.0, 107.0, 1300.0),
            ("2023-03-07", 107.0, 109.0, 106.0, 108.0, 1000.0),
        ]
        strat = _TrailingStopTestStrategy(
            buy_date=date(2023, 3, 1),
            symbol="TRL.NS",
            initial_stop=95.0,
            trail_offset=5.0,
        )
        cfg = BacktestConfig(
            starting_capital=50_000.0,
            max_positions=2,
            split=SplitMode.DISCOVERY,
            start_date=date(2023, 3, 1),
            end_date=date(2023, 3, 7),
        )
        res = run_backtest(strat, {"TRL.NS": _make_df(rows)}, _make_df(rows), cfg)

        assert len(res.trades) == 1
        trade = res.trades[0]
        assert trade.exit_date == date(2023, 3, 6)
        assert trade.exit_reason is ExitReason.TRAILING_STOP
        expected_exit = apply_slippage(105.0, Side.SELL, cfg.cost_config.slippage_bps)
        assert trade.exit_price == pytest.approx(expected_exit)

    def test_unaffordable_stock_skipped_cleanly_and_next_ranked_fills(self) -> None:
        mrf_rows = [
            ("2023-04-03", 125_000.0, 126_000.0, 124_000.0, 125_500.0, 100.0),
            ("2023-04-04", 126_000.0, 127_000.0, 125_000.0, 126_500.0, 100.0),
            ("2023-04-05", 126_500.0, 128_000.0, 126_000.0, 127_000.0, 100.0),
        ]
        cheap_rows = [
            ("2023-04-03", 200.0, 205.0, 198.0, 204.0, 5000.0),
            ("2023-04-04", 205.0, 212.0, 204.0, 210.0, 6000.0),
            ("2023-04-05", 210.0, 216.0, 209.0, 215.0, 5500.0),
        ]
        # MRF has higher close sum -> ranked first, must be skipped without crashing; CHEAP fills
        scripted = {
            date(2023, 4, 3): (
                Signal("test_strat", "MRF.NS", date(2023, 4, 3), Side.BUY, 110_000.0, 10.0, "hi"),
                Signal("test_strat", "CHEAP.NS", date(2023, 4, 3), Side.BUY, 180.0, 5.0, "lo"),
            )
        }
        cfg = BacktestConfig(
            starting_capital=25_000.0,
            max_positions=2,
            split=SplitMode.DISCOVERY,
            start_date=date(2023, 4, 3),
            end_date=date(2023, 4, 5),
        )
        res = run_backtest(
            _RecordingSignalStrategy(scripted),
            {"MRF.NS": _make_df(mrf_rows), "CHEAP.NS": _make_df(cheap_rows)},
            _make_df(cheap_rows),
            cfg,
        )

        assert res.skipped_unaffordable_count == 1
        assert len(res.trades) == 1
        assert res.trades[0].symbol == "CHEAP.NS"
        assert res.trades[0].exit_reason is ExitReason.END_OF_TEST
        assert res.final_cash >= 0.0

    def test_cash_and_charges_conserved_to_the_paisa(self) -> None:
        # Two consecutive round-trips (one signal exit, one end-of-test exit)
        rows = [
            ("2023-05-02", 500.0, 505.0, 495.0, 502.0, 10_000.0),  # BUY signal
            ("2023-05-03", 504.0, 520.0, 503.0, 518.0, 12_000.0),  # BUY fills at 504; SELL signal
            ("2023-05-04", 522.0, 525.0, 515.0, 516.0, 11_000.0),  # SELL fills at 522
            ("2023-05-05", 516.0, 530.0, 514.0, 528.0, 14_000.0),  # BUY signal 2
            ("2023-05-08", 530.0, 540.0, 525.0, 536.0, 13_000.0),  # BUY 2 fills at 530
            ("2023-05-09", 536.0, 542.0, 520.0, 524.0, 10_000.0),  # END_OF_TEST at close=524
        ]
        scripted = {
            date(2023, 5, 2): (
                Signal("test_strat", "CONS.NS", date(2023, 5, 2), Side.BUY, 450.0, 1.0, "buy1"),
            ),
            date(2023, 5, 3): (
                Signal("test_strat", "CONS.NS", date(2023, 5, 3), Side.SELL, None, 1.0, "sell1"),
            ),
            date(2023, 5, 5): (
                Signal("test_strat", "CONS.NS", date(2023, 5, 5), Side.BUY, 450.0, 1.0, "buy2"),
            ),
        }
        cost_cfg = CostConfig()
        cfg = BacktestConfig(
            starting_capital=50_000.0,
            max_positions=3,
            split=SplitMode.DISCOVERY,
            start_date=date(2023, 5, 2),
            end_date=date(2023, 5, 9),
            cost_config=cost_cfg,
        )
        res = run_backtest(
            _RecordingSignalStrategy(scripted),
            {"CONS.NS": _make_df(rows)},
            _make_df(rows),
            cfg,
        )

        assert len(res.trades) == 2
        assert res.trades[0].exit_reason is ExitReason.SIGNAL
        assert res.trades[1].exit_reason is ExitReason.END_OF_TEST

        # Hand-check trade 1 charges against core.costs
        t1 = res.trades[0]
        b1 = calculate_charges(Side.BUY, t1.qty, 504.0, cost_cfg)
        s1 = calculate_charges(Side.SELL, t1.qty, 522.0, cost_cfg)
        assert t1.total_charges == pytest.approx(b1.explicit_charges + s1.explicit_charges)
        assert t1.net_pnl == pytest.approx(t1.gross_pnl - t1.total_charges)

        # Paisa-exact global conservation: starting_capital + sum(net_pnl) == final_cash
        expected_cash = cfg.starting_capital + sum(t.net_pnl for t in res.trades)
        assert res.final_cash == pytest.approx(expected_cash, abs=1e-6)
        assert res.final_equity == pytest.approx(res.final_cash, abs=1e-6)

    def test_circuit_locked_zero_range_entry_bar_is_skipped(self) -> None:
        rows = [
            ("2023-06-01", 100.0, 105.0, 99.0, 104.0, 50_000.0),  # BUY signal
            ("2023-06-02", 109.2, 109.2, 109.2, 109.2, 1_500.0),  # 5% upper circuit lock (H==L)
            ("2023-06-05", 114.6, 114.6, 114.6, 114.6, 1_200.0),
        ]
        scripted = {
            date(2023, 6, 1): (
                Signal("test_strat", "CIRC.NS", date(2023, 6, 1), Side.BUY, 95.0, 1.0, "buy"),
            )
        }
        cfg = BacktestConfig(
            starting_capital=50_000.0,
            max_positions=3,
            split=SplitMode.DISCOVERY,
            start_date=date(2023, 6, 1),
            end_date=date(2023, 6, 5),
        )
        res = run_backtest(
            _RecordingSignalStrategy(scripted),
            {"CIRC.NS": _make_df(rows)},
            _make_df(rows),
            cfg,
        )
        assert res.trades == ()
        assert res.final_cash == pytest.approx(50_000.0)

    def test_vault_lock_refuses_without_unlock_and_logs_when_unlocked(
        self, tmp_path: Path
    ) -> None:
        vault_rows = [
            ("2024-01-02", 100.0, 105.0, 99.0, 104.0, 1000.0),
            ("2024-01-03", 104.0, 108.0, 103.0, 107.0, 1200.0),
        ]
        df = _make_df(vault_rows)
        strat = _RecordingSignalStrategy({})

        # 1. Explicit VAULT split without unlock_vault -> blocked
        locked_vault_cfg = BacktestConfig(
            split=SplitMode.VAULT,
            start_date=date(2024, 1, 2),
            end_date=date(2024, 1, 3),
            unlock_vault=False,
        )
        with pytest.raises(VaultLockedError):
            run_backtest(strat, {"V.NS": df}, df, locked_vault_cfg)

        # 2. Sneaking 2024 end_date under DISCOVERY split -> blocked
        sneaky_discovery_cfg = BacktestConfig(
            split=SplitMode.DISCOVERY,
            start_date=date(2023, 12, 1),
            end_date=date(2024, 1, 3),
            unlock_vault=False,
        )
        with pytest.raises(VaultLockedError):
            run_backtest(strat, {"V.NS": df}, df, sneaky_discovery_cfg)

        # 3. Unlocked vault run succeeds and auto-appends to RESEARCH_LEDGER.md (temp path)
        temp_ledger = tmp_path / "RESEARCH_LEDGER.md"
        unlocked_cfg = BacktestConfig(
            split=SplitMode.VAULT,
            start_date=date(2024, 1, 2),
            end_date=date(2024, 1, 3),
            unlock_vault=True,
            ledger_path=temp_ledger,
            notes="unit test vault unlock",
        )
        res = run_backtest(strat, {"V.NS": df}, df, unlocked_cfg)
        assert res.final_cash == pytest.approx(50_000.0)
        assert temp_ledger.exists()
        ledger_text = temp_ledger.read_text(encoding="utf-8")
        assert "| vault | `test_strat` |" in ledger_text
        assert "2024-01-02..2024-01-03" in ledger_text
        assert "unit test vault unlock" in ledger_text
