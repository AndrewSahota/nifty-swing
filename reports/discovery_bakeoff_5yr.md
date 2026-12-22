# NSE Trader - Discovery Bake-Off (2016-2023)

- **Generated (UTC):** `2026-11-23T09:43:45+00:00`
- **Split:** `discovery` (`2019-01-02` → `2023-12-29`)
- **Benchmark:** NIFTY 50 (`^NSEI`) Buy-and-Hold CAGR = **15.06%**
- **Cost & Execution Model:** 0% delivery brokerage, 0.10% STT (buy+sell), 0.0032% NSE txn, 0.015% buy stamp duty, 18% GST, ₹0.00 sell DP, 15.0 bps next-open slippage; whole shares; gap-down open-first stops.

> **Survivorship-Bias Disclaimer:** This backtest uses today's NIFTY 200 constituent universe (`*.NS`), which excludes historically delisted or demoted stocks from 2016-2023. Historical equity-curve returns can therefore be modestly overstated relative to a point-in-time index constituency. Always judge strategies against the NIFTY 50 (`^NSEI`) Buy-and-Hold benchmark and validate final frozen rules once in the locked `2024-2026` out-of-sample vault.

## Summary Comparison

| Strategy | Capital (INR) | Max Pos | Final Equity (INR) | Total Ret % | CAGR % | vs NIFTY % | Max DD % | Sharpe | Calmar | Trades | Win Rate % | PF | Expectancy (INR) | Avg Hold (d) | Charges (INR) | Slippage (INR) | Net PnL (INR) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `hv_breakout` | 50,000 | 3 | 69,520.03 | +39.04 | 6.83 | -8.23 | 30.97 | 0.40 | 0.22 | 165 | 37.0 | 1.20 | +118.30 | 26.3 | 6,222.10 | 8,379.41 | +19,520.03 |
| `ema_crossover` | 50,000 | 3 | 120,824.09 | +141.65 | 19.35 | +4.29 | 50.89 | 0.85 | 0.38 | 116 | 37.9 | 1.78 | +610.55 | 46.0 | 5,858.68 | 7,895.40 | +70,824.09 |
| `hv_breakout` | 25,000 | 2 | 43,802.40 | +75.21 | 11.90 | -3.16 | 32.91 | 0.54 | 0.36 | 110 | 39.1 | 1.36 | +170.93 | 26.7 | 3,273.80 | 4,409.77 | +18,802.40 |
| `ema_crossover` | 25,000 | 2 | 47,611.44 | +90.45 | 13.78 | -1.28 | 59.46 | 0.61 | 0.23 | 77 | 37.7 | 1.52 | +293.66 | 46.4 | 2,389.78 | 3,219.91 | +22,611.44 |

## Calendar-Year Returns (%)

| Strategy (Capital / Slots) | 2019 | 2020 | 2021 | 2022 | 2023 |
|---|---:|---:|---:|---:|---:|
| `hv_breakout` (INR 50,000 / 3) | -4.7% | -2.3% | +25.2% | +5.0% | +13.5% |
| `ema_crossover` (INR 50,000 / 3) | +9.9% | +5.5% | +55.7% | +1.6% | +31.9% |
| `hv_breakout` (INR 25,000 / 2) | -7.1% | -15.7% | +60.3% | +29.4% | +7.8% |
| `ema_crossover` (INR 25,000 / 2) | +16.9% | -13.9% | +45.1% | -0.5% | +31.1% |

## Execution & Exit Breakdown

| Strategy (Capital / Slots) | Signal | Initial Stop | Trailing Stop | Gap Stop | End of Test | Skipped Unaffordable |
|---|---:|---:|---:|---:|---:|---:|
| `hv_breakout` (INR 50,000 / 3) | 0 | 39 | 108 | 15 | 3 | 1 |
| `ema_crossover` (INR 50,000 / 3) | 113 | 0 | 0 | 0 | 3 | 0 |
| `hv_breakout` (INR 25,000 / 2) | 0 | 24 | 76 | 8 | 2 | 1 |
| `ema_crossover` (INR 25,000 / 2) | 75 | 0 | 0 | 0 | 2 | 0 |
