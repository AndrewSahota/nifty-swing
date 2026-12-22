"""Unit tests for the NSE delivery cost kernel, immutable types, and performance metrics."""

from __future__ import annotations

import math
from dataclasses import FrozenInstanceError
from datetime import date

import pytest

from nse_trader.core.costs import (
    apply_slippage,
    calculate_charges,
    estimate_buy_cash_required,
)
from nse_trader.core.metrics import (
    compute_cagr_pct,
    compute_calmar,
    compute_max_drawdown_pct,
    compute_performance_metrics,
    compute_sharpe,
)
from nse_trader.core.types import (
    ChargeBreakdown,
    CostConfig,
    DailyBar,
    ExitReason,
    MarketId,
    Side,
    TradeRecord,
)


class TestSlippage:
    def test_buy_and_sell_slippage_default_15_bps(self) -> None:
        assert apply_slippage(1000.0, Side.BUY, 15.0) == pytest.approx(1001.5)
        assert apply_slippage(1000.0, Side.SELL, 15.0) == pytest.approx(998.5)

    def test_zero_slippage(self) -> None:
        assert apply_slippage(250.5, Side.BUY, 0.0) == pytest.approx(250.5)
        assert apply_slippage(250.5, Side.SELL, 0.0) == pytest.approx(250.5)

    def test_invalid_inputs_raise(self) -> None:
        with pytest.raises(ValueError, match="raw_price"):
            apply_slippage(0.0, Side.BUY, 15.0)
        with pytest.raises(ValueError, match="raw_price"):
            apply_slippage(-10.0, Side.SELL, 15.0)
        with pytest.raises(ValueError, match="slippage_bps"):
            apply_slippage(100.0, Side.BUY, -1.0)
        with pytest.raises(ValueError, match="non-positive"):
            apply_slippage(100.0, Side.SELL, 10_000.0)


class TestDeliveryCharges:
    def test_exact_buy_charges_default_config(self) -> None:
        cfg = CostConfig()
        qty = 100
        raw_price = 500.0

        charges = calculate_charges(Side.BUY, qty, raw_price, cfg)

        effective_price = 500.0 * (1.0 + 15.0 / 10_000.0)  # 500.75
        turnover = qty * effective_price  # 50,075.0
        expected_exchange = turnover * 0.0000322
        expected_sebi = turnover * 0.000001
        expected_gst = (expected_exchange + expected_sebi) * 0.18
        expected_stt = turnover * 0.001
        expected_stamp = turnover * 0.00015
        expected_slippage = (effective_price - raw_price) * qty

        assert charges.brokerage == pytest.approx(0.0)
        assert charges.stt == pytest.approx(expected_stt)
        assert charges.exchange_txn == pytest.approx(expected_exchange)
        assert charges.sebi_fee == pytest.approx(expected_sebi)
        assert charges.stamp_duty == pytest.approx(expected_stamp)
        assert charges.gst == pytest.approx(expected_gst)
        assert charges.dp_charge == pytest.approx(0.0)
        assert charges.slippage_cost == pytest.approx(expected_slippage)

        expected_explicit = (
            expected_stt + expected_exchange + expected_sebi + expected_stamp + expected_gst
        )
        assert charges.explicit_charges == pytest.approx(expected_explicit)
        assert charges.total == pytest.approx(expected_explicit + expected_slippage)

    def test_exact_sell_charges_no_stamp_duty_and_optional_dp(self) -> None:
        default_sell = calculate_charges(Side.SELL, 50, 400.0, CostConfig())
        effective_price = 400.0 * (1.0 - 15.0 / 10_000.0)
        turnover = 50.0 * effective_price

        assert default_sell.stamp_duty == 0.0
        assert default_sell.dp_charge == 0.0
        assert default_sell.stt == pytest.approx(turnover * 0.001)
        assert default_sell.slippage_cost == pytest.approx((400.0 - effective_price) * 50.0)

        with_dp = calculate_charges(Side.SELL, 50, 400.0, CostConfig(dp_charge_sell_inr=15.93))
        assert with_dp.dp_charge == pytest.approx(15.93)
        assert with_dp.total == pytest.approx(default_sell.total + 15.93)

    def test_nonzero_brokerage_included_in_gst_base(self) -> None:
        cfg = CostConfig(brokerage_rate=0.0005, slippage_bps=0.0)
        charges = calculate_charges(Side.BUY, 10, 1000.0, cfg)
        turnover = 10_000.0
        expected_brokerage = turnover * 0.0005
        expected_exchange = turnover * cfg.exchange_txn_rate
        expected_sebi = turnover * cfg.sebi_rate
        expected_gst = (expected_brokerage + expected_exchange + expected_sebi) * 0.18

        assert charges.brokerage == pytest.approx(expected_brokerage)
        assert charges.gst == pytest.approx(expected_gst)
        assert charges.slippage_cost == 0.0

    def test_zero_quantity_has_zero_charges(self) -> None:
        charges = calculate_charges(Side.SELL, 0, 500.0, CostConfig(dp_charge_sell_inr=16.0))
        assert charges == ChargeBreakdown(
            brokerage=0.0,
            stt=0.0,
            exchange_txn=0.0,
            sebi_fee=0.0,
            stamp_duty=0.0,
            gst=0.0,
            dp_charge=0.0,
            slippage_cost=0.0,
        )
        assert charges.total == 0.0

    def test_negative_quantity_raises(self) -> None:
        with pytest.raises(ValueError, match="qty"):
            calculate_charges(Side.BUY, -5, 100.0, CostConfig())

    def test_estimate_buy_cash_required_matches_fill_plus_explicit(self) -> None:
        cfg = CostConfig()
        qty = 25
        raw_price = 600.0
        effective_price = apply_slippage(raw_price, Side.BUY, cfg.slippage_bps)
        charges = calculate_charges(Side.BUY, qty, raw_price, cfg)
        required = estimate_buy_cash_required(qty, raw_price, cfg)
        assert required == pytest.approx(qty * effective_price + charges.explicit_charges)
        assert estimate_buy_cash_required(0, raw_price, cfg) == 0.0


class TestImmutableTypes:
    def test_daily_bar_is_frozen_and_slotted(self) -> None:
        bar = DailyBar(
            symbol="RELIANCE.NS",
            market=MarketId.NSE_EQ,
            trade_date=date(2023, 1, 2),
            open=2500.0,
            high=2550.0,
            low=2490.0,
            close=2540.0,
            volume=1_000_000.0,
        )
        assert not hasattr(bar, "__dict__")
        with pytest.raises(FrozenInstanceError):
            bar.close = 2600.0  # type: ignore[misc]


class TestPerformanceMetrics:
    def test_cagr_and_drawdown_and_calmar(self) -> None:
        # Double equity over ~2 years (731 days ~ 2.00137 years -> ~41.4% CAGR)
        cagr = compute_cagr_pct(50_000.0, 100_000.0, date(2020, 1, 1), date(2022, 1, 1))
        assert cagr == pytest.approx(41.4, rel=1e-2)

        dd = compute_max_drawdown_pct([50_000.0, 60_000.0, 48_000.0, 55_000.0, 45_000.0, 70_000.0])
        assert dd == pytest.approx(25.0)  # peak 60k -> trough 45k = 25%

        calmar = compute_calmar(cagr, dd)
        assert calmar == pytest.approx(cagr / 25.0)
        assert compute_calmar(15.0, 0.0) == 0.0

    def test_sharpe_basic_and_edge_cases(self) -> None:
        assert compute_sharpe([]) == 0.0
        assert compute_sharpe([0.01]) == 0.0
        assert compute_sharpe([0.01, 0.01, 0.01]) == 0.0
        sharpe = compute_sharpe([0.01, 0.02, 0.015, 0.005, 0.025])
        assert sharpe > 0.0

    def test_full_performance_summary(self) -> None:
        equity = [
            (date(2022, 1, 3), 50_000.0),
            (date(2022, 6, 1), 55_000.0),
            (date(2022, 9, 1), 49_500.0),
            (date(2023, 1, 3), 60_000.0),
        ]
        trades = [
            TradeRecord(
                strategy_id="hv_breakout",
                symbol="TCS.NS",
                entry_date=date(2022, 1, 10),
                exit_date=date(2022, 2, 10),
                qty=5,
                entry_price=3000.0,
                exit_price=3600.0,
                gross_pnl=3000.0,
                total_charges=50.0,
                net_pnl=2950.0,
                return_pct=19.67,
                holding_days=31,
                exit_reason=ExitReason.TRAILING_STOP,
            ),
            TradeRecord(
                strategy_id="hv_breakout",
                symbol="INFY.NS",
                entry_date=date(2022, 3, 1),
                exit_date=date(2022, 3, 15),
                qty=10,
                entry_price=1500.0,
                exit_price=1400.0,
                gross_pnl=-1000.0,
                total_charges=40.0,
                net_pnl=-1040.0,
                return_pct=-6.93,
                holding_days=14,
                exit_reason=ExitReason.INITIAL_STOP,
            ),
        ]
        metrics = compute_performance_metrics(equity, trades)
        assert metrics.total_return_pct == pytest.approx(20.0)
        assert metrics.max_drawdown_pct == pytest.approx(10.0)  # 55k -> 49.5k
        assert metrics.total_trades == 2
        assert metrics.winning_trades == 1
        assert metrics.losing_trades == 1
        assert metrics.win_rate_pct == pytest.approx(50.0)
        assert metrics.profit_factor == pytest.approx(2950.0 / 1040.0)
        assert metrics.expectancy_inr == pytest.approx((2950.0 - 1040.0) / 2.0)
        assert metrics.net_pnl == pytest.approx(1910.0)
        assert metrics.total_charges == pytest.approx(90.0)
        assert metrics.avg_holding_days == pytest.approx(22.5)
        assert math.isfinite(metrics.cagr_pct)
