# NSE Trader - Discovery Bake-Off (2019-2023)

- **Generated (UTC):** `2026-11-25T10:01:10+00:00`
- **Split:** `discovery` (`2019-01-02` → `2023-12-29`)
- **Benchmark:** NIFTY 50 (`^NSEI`) Buy-and-Hold CAGR = **15.06%**
- **Cost & Execution Model:** 0% delivery brokerage, 0.10% STT (buy+sell), 0.0032% NSE txn, 0.015% buy stamp duty, 18% GST, ₹15.93 sell DP, 15.0 bps next-open slippage; whole shares; gap-down open-first stops.

> **Survivorship-Bias Disclaimer:** This backtest uses today's NIFTY 200 constituent universe (`*.NS`), which excludes historically delisted or demoted stocks from 2016-2023. Historical equity-curve returns can therefore be modestly overstated relative to a point-in-time index constituency. Always judge strategies against the NIFTY 50 (`^NSEI`) Buy-and-Hold benchmark and validate final frozen rules once in the locked `2024-2026` out-of-sample vault.

## Summary Comparison

| Strategy | Sizing | Capital (INR) | Final Equity (INR) | Total Ret % | CAGR % | vs NIFTY % | Max DD % | Sharpe | Calmar | Trades | Win Rate % | PF | Expectancy (INR) | Avg Hold (d) | Charges (INR) | Slippage (INR) | Net PnL (INR) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `hv_breakout` | `equal_slot(2)` | 10,000 | 17,507.16 | +75.07 | 11.88 | -3.18 | 34.04 | 0.55 | 0.35 | 108 | 39.8 | 1.40 | +69.51 | 27.0 | 2,845.41 | 1,515.60 | +7,507.16 |
| `hv_breakout` | `waterfall(3, 50%)` | 10,000 | 14,787.90 | +47.88 | 8.16 | -6.90 | 36.60 | 0.43 | 0.22 | 117 | 38.5 | 1.24 | +40.92 | 26.4 | 2,991.54 | 1,519.05 | +4,787.90 |
| `hv_breakout` | `tiered_waterfall` | 10,000 | 14,787.90 | +47.88 | 8.16 | -6.90 | 36.60 | 0.43 | 0.22 | 117 | 38.5 | 1.24 | +40.92 | 26.4 | 2,991.54 | 1,519.05 | +4,787.90 |
| `hv_breakout` | `atr_risk(1.5%, 3, 50%)` | 10,000 | 9,098.16 | -9.02 | -1.88 | -16.94 | 47.89 | -0.04 | -0.04 | 168 | 32.7 | 0.92 | -5.37 | 23.4 | 3,446.45 | 1,037.19 | -901.84 |
| `hv_breakout` | `atr_risk(2.0%, 3, 50%)` | 10,000 | 18,660.13 | +86.60 | 13.32 | -1.74 | 36.88 | 0.74 | 0.36 | 154 | 39.0 | 1.64 | +56.23 | 26.7 | 3,439.76 | 1,329.41 | +8,660.13 |
| `hv_breakout` | `atr_risk(2.5%, 3, 50%)` | 10,000 | 14,394.76 | +43.95 | 7.58 | -7.49 | 30.13 | 0.45 | 0.25 | 158 | 37.3 | 1.26 | +27.81 | 26.1 | 3,633.27 | 1,503.73 | +4,394.76 |

## Calendar-Year Returns (%)

| Strategy (Capital / Sizing) | 2019 | 2020 | 2021 | 2022 | 2023 |
|---|---:|---:|---:|---:|---:|
| `hv_breakout` (INR 10,000 / `equal_slot(2)`) | -11.2% | -19.2% | +50.0% | +28.9% | +26.2% |
| `hv_breakout` (INR 10,000 / `waterfall(3, 50%)`) | -11.2% | -23.9% | +61.2% | +33.1% | +1.9% |
| `hv_breakout` (INR 10,000 / `tiered_waterfall`) | -11.2% | -23.9% | +61.2% | +33.1% | +1.9% |
| `hv_breakout` (INR 10,000 / `atr_risk(1.5%, 3, 50%)`) | +3.0% | -23.6% | -5.2% | -12.9% | +40.0% |
| `hv_breakout` (INR 10,000 / `atr_risk(2.0%, 3, 50%)`) | -6.4% | -16.5% | +25.4% | +0.6% | +89.3% |
| `hv_breakout` (INR 10,000 / `atr_risk(2.5%, 3, 50%)`) | -5.0% | -11.5% | +44.9% | -10.9% | +32.7% |

## Execution & Exit Breakdown

| Strategy (Capital / Sizing) | Signal | Initial Stop | Trailing Stop | Gap Stop | End of Test | Skipped Unaffordable |
|---|---:|---:|---:|---:|---:|---:|
| `hv_breakout` (INR 10,000 / `equal_slot(2)`) | 0 | 24 | 72 | 10 | 2 | 4 |
| `hv_breakout` (INR 10,000 / `waterfall(3, 50%)`) | 0 | 27 | 78 | 10 | 2 | 4897 |
| `hv_breakout` (INR 10,000 / `tiered_waterfall`) | 0 | 27 | 78 | 10 | 2 | 4897 |
| `hv_breakout` (INR 10,000 / `atr_risk(1.5%, 3, 50%)`) | 0 | 50 | 106 | 9 | 3 | 570 |
| `hv_breakout` (INR 10,000 / `atr_risk(2.0%, 3, 50%)`) | 0 | 31 | 106 | 14 | 3 | 123 |
| `hv_breakout` (INR 10,000 / `atr_risk(2.5%, 3, 50%)`) | 0 | 37 | 100 | 18 | 3 | 384 |
