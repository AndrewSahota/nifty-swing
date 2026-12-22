"""Markdown bake-off and equity comparison report writer."""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from nse_trader.core.types import ExitReason
from nse_trader.engine.backtester import BacktestResult
from nse_trader.engine.sizer import format_sizing_label


def _fmt_pf(pf: float) -> str:
    if math.isinf(pf):
        return "inf"
    return f"{pf:.2f}"


def _yearly_returns(result: BacktestResult) -> dict[int, float]:
    """Compute calendar-year percentage returns from the daily equity curve."""
    if not result.equity_curve:
        return {}
    by_year: dict[int, list[float]] = {}
    for dt, eq in result.equity_curve:
        by_year.setdefault(dt.year, []).append(eq)

    out: dict[int, float] = {}
    prev_year_end: float | None = None
    for year in sorted(by_year):
        values = by_year[year]
        start_val = prev_year_end if prev_year_end is not None else values[0]
        end_val = values[-1]
        if start_val > 0.0:
            out[year] = ((end_val - start_val) / start_val) * 100.0
        else:
            out[year] = 0.0
        prev_year_end = end_val
    return out


def format_bakeoff_markdown(
    results: Sequence[BacktestResult],
    title: str = "NSE Trader — Strategy Bake-Off Report",
) -> str:
    """Render a readable Markdown comparison report with survivorship-bias disclaimer."""
    if not results:
        return f"# {title}\n\nNo backtest results provided.\n"

    generated = datetime.now(tz=UTC).replace(microsecond=0).isoformat()
    sample = results[0]
    cost = sample.config.cost_config

    lines: list[str] = [
        f"# {title}",
        "",
        f"- **Generated (UTC):** `{generated}`",
        f"- **Split:** `{sample.config.split.value}` "
        f"(`{sample.start_date.isoformat()}` → `{sample.end_date.isoformat()}`)",
        f"- **Benchmark:** NIFTY 50 (`^NSEI`) Buy-and-Hold CAGR = "
        f"**{sample.benchmark_cagr_pct:.2f}%**",
        f"- **Cost & Execution Model:** 0% delivery brokerage, "
        f"{cost.stt_rate * 100:.2f}% STT (buy+sell), "
        f"{cost.exchange_txn_rate * 100:.4f}% NSE txn, "
        f"{cost.stamp_duty_buy_rate * 100:.3f}% buy stamp duty, "
        f"{cost.gst_rate * 100:.0f}% GST, "
        f"₹{cost.dp_charge_sell_inr:.2f} sell DP, "
        f"{cost.slippage_bps:.1f} bps next-open slippage; whole shares; gap-down open-first stops.",
        "",
        "> **Survivorship-Bias Disclaimer:** This backtest uses today's NIFTY 200 constituent "
        "universe (`*.NS`), which excludes historically delisted or demoted stocks from "
        "2016-2023. Historical equity-curve returns can therefore be modestly overstated relative "
        "to a point-in-time index constituency. Always judge strategies against the NIFTY 50 "
        "(`^NSEI`) Buy-and-Hold benchmark and validate final frozen rules once in the locked "
        "`2024-2026` out-of-sample vault.",
        "",
        "## Summary Comparison",
        "",
        "| Strategy | Sizing | Capital (INR) | Final Equity (INR) | Total Ret % | CAGR % "
        "| vs NIFTY % | Max DD % | Sharpe | Calmar | Trades | Win Rate % | PF "
        "| Expectancy (INR) | Avg Hold (d) | Charges (INR) | Slippage (INR) | Net PnL (INR) |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]

    for res in results:
        m = res.metrics
        excess_cagr = m.cagr_pct - res.benchmark_cagr_pct
        sizing_lbl = format_sizing_label(res.config.max_positions, res.config.sizing_config)
        lines.append(
            f"| `{res.strategy_id}` | `{sizing_lbl}` | {res.starting_capital:,.0f} "
            f"| {res.final_equity:,.2f} | {m.total_return_pct:+.2f} | {m.cagr_pct:.2f} "
            f"| {excess_cagr:+.2f} | {m.max_drawdown_pct:.2f} | {m.sharpe:.2f} "
            f"| {m.calmar:.2f} | {m.total_trades} | {m.win_rate_pct:.1f} "
            f"| {_fmt_pf(m.profit_factor)} | {m.expectancy_inr:+,.2f} "
            f"| {m.avg_holding_days:.1f} | {m.total_charges:,.2f} "
            f"| {res.total_slippage_cost:,.2f} | {m.net_pnl:+,.2f} |"
        )

    # Year-by-year returns breakdown
    all_years = sorted({yr for res in results for yr in _yearly_returns(res)})
    if all_years:
        lines.extend(
            [
                "",
                "## Calendar-Year Returns (%)",
                "",
                "| Strategy (Capital / Sizing) | "
                + " | ".join(str(y) for y in all_years)
                + " |",
                "|---|" + "|".join("---:" for _ in all_years) + "|",
            ]
        )
        for res in results:
            yr_map = _yearly_returns(res)
            cap = f"{res.starting_capital:,.0f}"
            sizing_lbl = format_sizing_label(res.config.max_positions, res.config.sizing_config)
            label = f"`{res.strategy_id}` (INR {cap} / `{sizing_lbl}`)"
            cells = [
                f"{yr_map[y]:+.1f}%" if y in yr_map else "—"
                for y in all_years
            ]
            lines.append(f"| {label} | " + " | ".join(cells) + " |")

    # Exit-reason breakdown and skipped unaffordable orders
    lines.extend(
        [
            "",
            "## Execution & Exit Breakdown",
            "",
            "| Strategy (Capital / Sizing) | Signal | Initial Stop | Trailing Stop "
            "| Gap Stop | End of Test | Skipped Unaffordable |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for res in results:
        counts = Counter(t.exit_reason for t in res.trades)
        cap = f"{res.starting_capital:,.0f}"
        sizing_lbl = format_sizing_label(res.config.max_positions, res.config.sizing_config)
        label = f"`{res.strategy_id}` (INR {cap} / `{sizing_lbl}`)"
        lines.append(
            f"| {label} "
            f"| {counts[ExitReason.SIGNAL]} "
            f"| {counts[ExitReason.INITIAL_STOP]} "
            f"| {counts[ExitReason.TRAILING_STOP]} "
            f"| {counts[ExitReason.GAP_STOP]} "
            f"| {counts[ExitReason.END_OF_TEST]} "
            f"| {res.skipped_unaffordable_count} |"
        )

    lines.append("")
    return "\n".join(lines)


def write_bakeoff_report(
    results: Sequence[BacktestResult],
    output_path: Path,
    title: str = "NSE Trader — Strategy Bake-Off Report",
) -> Path:
    """Write the Markdown bake-off report to ``output_path`` and return the path."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    content = format_bakeoff_markdown(results, title=title)
    output_path.write_text(content, encoding="utf-8")
    return output_path
