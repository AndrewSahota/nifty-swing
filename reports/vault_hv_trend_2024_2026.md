# NSE Trader - Locked Vault Out-of-Sample Report (2024-2026)

- **Generated (UTC):** `2026-11-25T11:42:00+00:00`
- **Split:** `vault` (`2024-01-01` → `2026-11-23`)
- **Benchmark:** NIFTY 50 (`^NSEI`) Buy-and-Hold CAGR = **5.60%**
- **Cost & Execution Model:** 0% delivery brokerage, 0.10% STT (buy+sell), 0.0032% NSE txn, 0.015% buy stamp duty, 18% GST, ₹0.00 sell DP, 15.0 bps next-open slippage; whole shares; gap-down open-first stops.

> **Survivorship-Bias Disclaimer:** This backtest uses today's NIFTY 200 constituent universe (`*.NS`), which excludes historically delisted or demoted stocks from 2016-2023. Historical equity-curve returns can therefore be modestly overstated relative to a point-in-time index constituency. Always judge strategies against the NIFTY 50 (`^NSEI`) Buy-and-Hold benchmark and validate final frozen rules once in the locked `2024-2026` out-of-sample vault.

## Summary Comparison

| Strategy | Sizing | Capital (INR) | Final Equity (INR) | Total Ret % | CAGR % | vs NIFTY % | Max DD % | Sharpe | Calmar | Trades | Win Rate % | PF | Expectancy (INR) | Avg Hold (d) | Charges (INR) | Slippage (INR) | Net PnL (INR) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `hv_breakout` | `equal_slot(3)` | 50,000 | 60,717.58 | +21.44 | 6.94 | +1.35 | 22.24 | 0.45 | 0.31 | 78 | 39.7 | 1.25 | +137.40 | 26.2 | 3,041.70 | 4,096.43 | +10,717.58 |
| `hv_trend` | `equal_slot(3)` | 50,000 | 63,432.82 | +26.87 | 8.57 | +2.97 | 32.97 | 0.50 | 0.26 | 48 | 39.6 | 1.41 | +279.85 | 43.9 | 1,785.67 | 2,405.60 | +13,432.82 |
| `hv_breakout` | `equal_slot(2)` | 25,000 | 34,429.43 | +37.72 | 11.69 | +6.10 | 16.24 | 0.63 | 0.72 | 47 | 44.7 | 1.55 | +200.63 | 29.0 | 1,321.32 | 1,779.99 | +9,429.43 |
| `hv_trend` | `equal_slot(2)` | 25,000 | 38,327.91 | +53.31 | 15.91 | +10.32 | 30.42 | 0.78 | 0.52 | 30 | 40.0 | 1.80 | +444.26 | 47.4 | 881.71 | 1,188.51 | +13,327.91 |

## Calendar-Year Returns (%)

| Strategy (Capital / Sizing) | 2024 | 2025 | 2026 |
|---|---:|---:|---:|
| `hv_breakout` (INR 50,000 / `equal_slot(3)`) | +16.1% | -1.1% | +5.8% |
| `hv_trend` (INR 50,000 / `equal_slot(3)`) | +3.9% | +14.3% | +6.9% |
| `hv_breakout` (INR 25,000 / `equal_slot(2)`) | +6.6% | +15.0% | +12.3% |
| `hv_trend` (INR 25,000 / `equal_slot(2)`) | +11.8% | +27.3% | +7.7% |

## Execution & Exit Breakdown

| Strategy (Capital / Sizing) | Signal | Initial Stop | Trailing Stop | Gap Stop | End of Test | Skipped Unaffordable |
|---|---:|---:|---:|---:|---:|---:|
| `hv_breakout` (INR 50,000 / `equal_slot(3)`) | 0 | 20 | 46 | 9 | 3 | 1 |
| `hv_trend` (INR 50,000 / `equal_slot(3)`) | 22 | 21 | 0 | 2 | 3 | 0 |
| `hv_breakout` (INR 25,000 / `equal_slot(2)`) | 0 | 10 | 30 | 5 | 2 | 1 |
| `hv_trend` (INR 25,000 / `equal_slot(2)`) | 14 | 12 | 0 | 2 | 2 | 0 |
