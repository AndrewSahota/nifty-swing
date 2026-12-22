# NSE Trader - Locked Vault Out-of-Sample Report (2024-2026)

- **Generated (UTC):** `2026-11-25T10:34:49+00:00`
- **Split:** `vault` (`2024-01-01` → `2026-11-23`)
- **Benchmark:** NIFTY 50 (`^NSEI`) Buy-and-Hold CAGR = **5.60%**
- **Cost & Execution Model:** 0% delivery brokerage, 0.10% STT (buy+sell), 0.0032% NSE txn, 0.015% buy stamp duty, 18% GST, ₹0.00 sell DP, 15.0 bps next-open slippage; whole shares; gap-down open-first stops.

> **Survivorship-Bias Disclaimer:** This backtest uses today's NIFTY 200 constituent universe (`*.NS`), which excludes historically delisted or demoted stocks from 2016-2023. Historical equity-curve returns can therefore be modestly overstated relative to a point-in-time index constituency. Always judge strategies against the NIFTY 50 (`^NSEI`) Buy-and-Hold benchmark and validate final frozen rules once in the locked `2024-2026` out-of-sample vault.

## Summary Comparison

| Strategy | Sizing | Capital (INR) | Final Equity (INR) | Total Ret % | CAGR % | vs NIFTY % | Max DD % | Sharpe | Calmar | Trades | Win Rate % | PF | Expectancy (INR) | Avg Hold (d) | Charges (INR) | Slippage (INR) | Net PnL (INR) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `hv_breakout` | `equal_slot(3)` | 50,000 | 60,717.58 | +21.44 | 6.94 | +1.35 | 22.24 | 0.45 | 0.31 | 78 | 39.7 | 1.25 | +137.40 | 26.2 | 3,041.70 | 4,096.43 | +10,717.58 |
| `hv_breakout` | `atr_risk(1.5%, 5, 35%)` | 50,000 | 58,860.73 | +17.72 | 5.80 | +0.20 | 22.56 | 0.44 | 0.26 | 120 | 42.5 | 1.24 | +73.84 | 27.4 | 2,801.10 | 3,772.29 | +8,860.73 |
| `hv_breakout` | `equal_slot(2)` | 25,000 | 34,429.43 | +37.72 | 11.69 | +6.10 | 16.24 | 0.63 | 0.72 | 47 | 44.7 | 1.55 | +200.63 | 29.0 | 1,321.32 | 1,779.99 | +9,429.43 |
| `hv_breakout` | `atr_risk(1.5%, 5, 35%)` | 25,000 | 27,177.39 | +8.71 | 2.93 | -2.67 | 15.10 | 0.27 | 0.19 | 130 | 36.9 | 1.12 | +16.75 | 25.8 | 1,296.23 | 1,745.46 | +2,177.39 |

## Calendar-Year Returns (%)

| Strategy (Capital / Sizing) | 2024 | 2025 | 2026 |
|---|---:|---:|---:|
| `hv_breakout` (INR 50,000 / `equal_slot(3)`) | +16.1% | -1.1% | +5.8% |
| `hv_breakout` (INR 50,000 / `atr_risk(1.5%, 5, 35%)`) | +2.3% | +8.8% | +5.8% |
| `hv_breakout` (INR 25,000 / `equal_slot(2)`) | +6.6% | +15.0% | +12.3% |
| `hv_breakout` (INR 25,000 / `atr_risk(1.5%, 5, 35%)`) | -0.8% | +3.6% | +5.8% |

## Execution & Exit Breakdown

| Strategy (Capital / Sizing) | Signal | Initial Stop | Trailing Stop | Gap Stop | End of Test | Skipped Unaffordable |
|---|---:|---:|---:|---:|---:|---:|
| `hv_breakout` (INR 50,000 / `equal_slot(3)`) | 0 | 20 | 46 | 9 | 3 | 1 |
| `hv_breakout` (INR 50,000 / `atr_risk(1.5%, 5, 35%)`) | 0 | 29 | 73 | 13 | 5 | 373 |
| `hv_breakout` (INR 25,000 / `equal_slot(2)`) | 0 | 10 | 30 | 5 | 2 | 1 |
| `hv_breakout` (INR 25,000 / `atr_risk(1.5%, 5, 35%)`) | 0 | 30 | 76 | 19 | 5 | 64 |
