# NSE Trader - Discovery Bake-Off (2016-2023)

- **Generated (UTC):** `2026-11-23T08:47:59+00:00`
- **Split:** `discovery` (`2016-01-04` → `2023-12-29`)
- **Benchmark:** NIFTY 50 (`^NSEI`) Buy-and-Hold CAGR = **13.71%**
- **Cost & Execution Model:** 0% delivery brokerage, 0.10% STT (buy+sell), 0.0032% NSE txn, 0.015% buy stamp duty, 18% GST, ₹0.00 sell DP, 15.0 bps next-open slippage; whole shares; gap-down open-first stops.

> **Survivorship-Bias Disclaimer:** This backtest uses today's NIFTY 200 constituent universe (`*.NS`), which excludes historically delisted or demoted stocks from 2016-2023. Historical equity-curve returns can therefore be modestly overstated relative to a point-in-time index constituency. Always judge strategies against the NIFTY 50 (`^NSEI`) Buy-and-Hold benchmark and validate final frozen rules once in the locked `2024-2026` out-of-sample vault.

## Summary Comparison

| Strategy | Capital (INR) | Max Pos | Final Equity (INR) | Total Ret % | CAGR % | vs NIFTY % | Max DD % | Sharpe | Calmar | Trades | Win Rate % | PF | Expectancy (INR) | Avg Hold (d) | Charges (INR) | Slippage (INR) | Net PnL (INR) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `hv_breakout` | 50,000 | 3 | 146,891.12 | +193.78 | 14.45 | +0.74 | 44.94 | 0.72 | 0.32 | 236 | 41.5 | 1.55 | +410.56 | 26.4 | 12,441.29 | 16,760.87 | +96,891.12 |
| `ema_crossover` | 50,000 | 3 | 757,090.61 | +1414.18 | 40.55 | +26.84 | 50.65 | 1.44 | 0.80 | 211 | 32.2 | 3.11 | +3,351.14 | 40.2 | 24,460.90 | 33,006.97 | +707,090.61 |
| `hv_breakout` | 25,000 | 2 | 70,140.56 | +180.56 | 13.79 | +0.08 | 51.55 | 0.63 | 0.27 | 164 | 38.4 | 1.50 | +275.25 | 25.5 | 5,737.27 | 7,729.28 | +45,140.56 |
| `ema_crossover` | 25,000 | 2 | 339,409.39 | +1257.64 | 38.64 | +24.93 | 55.73 | 1.37 | 0.69 | 138 | 32.6 | 2.75 | +2,278.33 | 41.1 | 13,493.43 | 18,199.91 | +314,409.39 |

## Calendar-Year Returns (%)

| Strategy (Capital / Slots) | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `hv_breakout` (INR 50,000 / 3) | -19.1% | +68.0% | -0.3% | -15.4% | +8.7% | +39.8% | +11.6% | +51.1% |
| `ema_crossover` (INR 50,000 / 3) | -10.4% | +48.9% | -7.5% | -6.7% | +284.6% | +63.8% | +7.6% | +94.0% |
| `hv_breakout` (INR 25,000 / 2) | -22.6% | +84.3% | -9.5% | -25.2% | +29.2% | +20.5% | +14.4% | +63.2% |
| `ema_crossover` (INR 25,000 / 2) | -2.2% | +48.0% | -22.5% | -7.7% | +470.2% | +54.4% | +16.0% | +28.4% |

## Execution & Exit Breakdown

| Strategy (Capital / Slots) | Signal | Initial Stop | Trailing Stop | Gap Stop | End of Test | Skipped Unaffordable |
|---|---:|---:|---:|---:|---:|---:|
| `hv_breakout` (INR 50,000 / 3) | 0 | 53 | 156 | 24 | 3 | 2 |
| `ema_crossover` (INR 50,000 / 3) | 208 | 0 | 0 | 0 | 3 | 0 |
| `hv_breakout` (INR 25,000 / 2) | 0 | 45 | 99 | 18 | 2 | 2 |
| `ema_crossover` (INR 25,000 / 2) | 136 | 0 | 0 | 0 | 2 | 1 |
