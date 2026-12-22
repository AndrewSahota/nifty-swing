"""Unit tests for dynamic sizing modes (rank_waterfall, tiered_waterfall, atr_risk)."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest

from nse_trader.brokers import PaperBroker, build_tickets_from_signals
from nse_trader.core.costs import estimate_buy_cash_required
from nse_trader.core.types import (
    CostConfig,
    Side,
    Signal,
    SizingConfig,
    SizingMode,
    SplitMode,
)
from nse_trader.engine.backtester import BacktestConfig, run_backtest
from nse_trader.engine.sizer import resolve_effective_limits, size_position
from nse_trader.storage.db import Database


class _FixedTwoBuyStrategy:
    """Minimal synthetic strategy emitting two ranked BUY signals on day 2."""

    strategy_id = "test_two_buys"

    def generate_signals(
        self,
        as_of: date,
        history: Mapping[str, pd.DataFrame],
        benchmark: pd.DataFrame,
        open_positions: frozenset[str],
    ) -> tuple[Signal, ...]:
        del benchmark
        if as_of != date(2021, 1, 5):
            return ()
        out: list[Signal] = []
        for sym, score in (("A.NS", 20.0), ("B.NS", 10.0), ("C.NS", 5.0)):
            if sym in history and sym not in open_positions:
                close_p = float(history[sym]["close"].iloc[-1])
                out.append(
                    Signal(
                        strategy_id=self.strategy_id,
                        symbol=sym,
                        trade_date=as_of,
                        side=Side.BUY,
                        stop_price=close_p * 0.94,
                        rank_score=score,
                        reason="test",
                    )
                )
        return tuple(out)


def _make_flat_frame(start: date, days: int, price: float) -> pd.DataFrame:
    dates = [pd.Timestamp(start + timedelta(days=i)) for i in range(days)]
    return pd.DataFrame(
        {
            "open": [price] * days,
            "high": [price * 1.01] * days,
            "low": [price * 0.99] * days,
            "close": [price] * days,
            "volume": [1_000_000.0] * days,
        },
        index=pd.DatetimeIndex(dates, name="trade_date"),
        dtype="float64",
    )


class TestDynamicSizingModes:
    def test_tiered_waterfall_auto_scales_with_equity(self) -> None:
        scfg = SizingConfig(mode=SizingMode.TIERED_WATERFALL)
        assert resolve_effective_limits(10_000.0, 5, scfg) == (3, 50.0, 20.0)
        assert resolve_effective_limits(30_000.0, 5, scfg) == (3, 40.0, 12.0)
        assert resolve_effective_limits(60_000.0, 5, scfg) == (5, 35.0, 10.0)
        assert resolve_effective_limits(120_000.0, 5, scfg) == (6, 25.0, 8.0)

    def test_rank_waterfall_enforces_cap_floor_and_leftover_rollover(self, tmp_path: Path) -> None:
        scfg = SizingConfig(
            mode=SizingMode.RANK_WATERFALL,
            max_position_pct=35.0,
            min_ticket_pct=10.0,
        )
        with Database(tmp_path / "wf.db") as db:
            broker = PaperBroker(db=db, starting_capital=50_000.0)
            # #1 A.NS @ 6,000 -> 2 shares (~12k, leaves ~5.5k from 17.5k cap rolling into pool)
            # #2 B.NS @ 1,000 -> up to 17.5k cap (17 shares ~17k)
            # #3 C.NS @ 1,000 -> up to 17.5k cap (17 shares ~17k)
            # Remaining cash ~3.8k < 5k (10% floor) -> #4 D.NS skipped cleanly
            signals = (
                Signal("hv_breakout", "A.NS", date(2022, 1, 3), Side.BUY, 5600.0, 40.0, "1"),
                Signal("hv_breakout", "B.NS", date(2022, 1, 3), Side.BUY, 940.0, 30.0, "2"),
                Signal("hv_breakout", "C.NS", date(2022, 1, 3), Side.BUY, 940.0, 20.0, "3"),
                Signal("hv_breakout", "D.NS", date(2022, 1, 3), Side.BUY, 940.0, 10.0, "4"),
            )
            refs = {"A.NS": 6000.0, "B.NS": 1000.0, "C.NS": 1000.0, "D.NS": 1000.0}
            tickets = build_tickets_from_signals(
                signals=signals,
                reference_prices=refs,
                max_positions=5,
                broker=broker,
                sizing_cfg=scfg,
            )
            assert [t.symbol for t in tickets] == ["A.NS", "B.NS", "C.NS"]
            assert tickets[0].qty == 2
            assert tickets[1].qty == 17
            assert tickets[2].qty == 17

    def test_atr_risk_adapts_by_volatility_and_fails_closed_on_inverted_stop(self) -> None:
        scfg = SizingConfig(
            mode=SizingMode.ATR_RISK,
            max_position_pct=35.0,
            min_ticket_pct=10.0,
            risk_per_trade_pct=1.5,
        )
        cost_cfg = CostConfig()

        # Calm stock: price 1000, stop 960 (~4% stop) -> 1.5% risk = 750 -> ~18 shares -> capped 35%
        calm = size_position(
            total_equity=50_000.0,
            available_cash=50_000.0,
            max_positions=5,
            raw_price=1000.0,
            cost_cfg=cost_cfg,
            sizing_cfg=scfg,
            stop_price=960.0,
        )
        assert calm.qty == 17  # Capped by 35% (17,500)
        assert calm.estimated_cash_required <= 17_500.0

        # Volatile stock: price 1000, stop 880 (~12% stop) -> 750 / 121.5 = 6 shares (~6,000)
        wild = size_position(
            total_equity=50_000.0,
            available_cash=50_000.0,
            max_positions=5,
            raw_price=1000.0,
            cost_cfg=cost_cfg,
            sizing_cfg=scfg,
            stop_price=880.0,
        )
        assert wild.qty == 6
        assert wild.qty < calm.qty

        # Missing or inverted stop (stop >= raw_price) fails closed with qty = 0
        no_stop = size_position(
            50_000.0, 50_000.0, 5, 1000.0, cost_cfg, sizing_cfg=scfg, stop_price=None
        )
        inverted = size_position(
            50_000.0, 50_000.0, 5, 1000.0, cost_cfg, sizing_cfg=scfg, stop_price=1010.0
        )
        assert no_stop.qty == 0
        assert inverted.qty == 0

    @pytest.mark.parametrize(
        "sizing_cfg",
        [
            SizingConfig(
                mode=SizingMode.RANK_WATERFALL,
                max_position_pct=35.0,
                min_ticket_pct=10.0,
            ),
            SizingConfig(mode=SizingMode.TIERED_WATERFALL),
            SizingConfig(
                mode=SizingMode.ATR_RISK,
                max_position_pct=35.0,
                min_ticket_pct=10.0,
                risk_per_trade_pct=1.5,
            ),
        ],
    )
    def test_backtester_conserves_cash_with_dynamic_modes_and_dp_charge(
        self, sizing_cfg: SizingConfig
    ) -> None:
        start = date(2021, 1, 1)
        market = {
            "A.NS": _make_flat_frame(start, 15, 500.0),
            "B.NS": _make_flat_frame(start, 15, 250.0),
            "C.NS": _make_flat_frame(start, 15, 200.0),
        }
        bench = _make_flat_frame(start, 15, 15_000.0)
        cfg = BacktestConfig(
            starting_capital=10_000.0,
            max_positions=5,
            split=SplitMode.DISCOVERY,
            start_date=date(2021, 1, 4),
            end_date=date(2021, 1, 14),
            cost_config=CostConfig(dp_charge_sell_inr=15.93),
            sizing_config=sizing_cfg,
        )
        res = run_backtest(_FixedTwoBuyStrategy(), market, bench, cfg)
        assert res.trades
        net_sum = sum(t.net_pnl for t in res.trades)
        assert res.final_cash == pytest.approx(10_000.0 + net_sum, abs=1e-6)
        for tr in res.trades:
            assert tr.qty >= 1
            assert estimate_buy_cash_required(tr.qty, 200.0, cfg.cost_config) > 0.0
