# NSE Trader - Discovery Bake-Off (2021-2023)

- **Generated (UTC):** `2026-11-23T10:05:47+00:00`
- **Split:** `discovery` (`2021-01-01` → `2023-12-29`)
- **Benchmark:** NIFTY 50 (`^NSEI`) Buy-and-Hold CAGR = **15.79%**
- **Cost & Execution Model:** 0% delivery brokerage, 0.10% STT (buy+sell), 0.0032% NSE txn, 0.015% buy stamp duty, 18% GST, ₹0.00 sell DP, 15.0 bps next-open slippage; whole shares; gap-down open-first stops.

> **Survivorship-Bias Disclaimer:** This backtest uses today's NIFTY 200 constituent universe (`*.NS`), which excludes historically delisted or demoted stocks from 2016-2023. Historical equity-curve returns can therefore be modestly overstated relative to a point-in-time index constituency. Always judge strategies against the NIFTY 50 (`^NSEI`) Buy-and-Hold benchmark and validate final frozen rules once in the locked `2024-2026` out-of-sample vault.

## Summary Comparison

| Strategy | Capital (INR) | Max Pos | Final Equity (INR) | Total Ret % | CAGR % | vs NIFTY % | Max DD % | Sharpe | Calmar | Trades | Win Rate % | PF | Expectancy (INR) | Avg Hold (d) | Charges (INR) | Slippage (INR) | Net PnL (INR) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `momentum_trend` | 50,000 | 3 | 259,127.22 | +418.25 | 73.38 | +57.59 | 33.24 | 1.76 | 2.21 | 63 | 60.3 | 3.78 | +3,319.48 | 45.9 | 5,295.66 | 7,151.62 | +209,127.22 |
| `ema_regime` | 50,000 | 3 | 110,704.65 | +121.41 | 30.45 | +14.66 | 22.05 | 1.35 | 1.38 | 61 | 45.9 | 2.66 | +995.16 | 47.4 | 3,073.25 | 4,144.07 | +60,704.65 |
| `hv_breakout` | 50,000 | 3 | 90,813.81 | +81.63 | 22.09 | +6.30 | 33.34 | 0.92 | 0.66 | 104 | 37.5 | 1.47 | +392.44 | 26.5 | 5,277.03 | 7,109.17 | +40,813.81 |
| `ema_crossover` | 50,000 | 3 | 103,140.89 | +106.28 | 27.40 | +11.61 | 21.56 | 1.26 | 1.27 | 75 | 40.0 | 2.19 | +708.55 | 42.6 | 3,804.02 | 5,127.19 | +53,140.89 |
| `momentum_trend` | 25,000 | 2 | 136,723.59 | +446.89 | 76.53 | +60.74 | 36.22 | 1.69 | 2.11 | 41 | 51.2 | 3.35 | +2,724.97 | 46.8 | 2,776.35 | 3,749.58 | +111,723.59 |
| `ema_regime` | 25,000 | 2 | 43,261.42 | +73.05 | 20.13 | +4.34 | 41.54 | 0.87 | 0.48 | 43 | 39.5 | 1.78 | +424.68 | 44.4 | 1,577.02 | 2,125.17 | +18,261.42 |
| `hv_breakout` | 25,000 | 2 | 52,373.98 | +109.50 | 28.06 | +12.27 | 32.68 | 0.95 | 0.86 | 68 | 38.2 | 1.63 | +402.56 | 27.8 | 2,751.68 | 3,707.66 | +27,373.98 |
| `ema_crossover` | 25,000 | 2 | 54,190.20 | +116.76 | 29.53 | +13.74 | 23.63 | 1.16 | 1.25 | 53 | 39.6 | 2.14 | +550.76 | 40.2 | 2,122.53 | 2,860.77 | +29,190.20 |

## Calendar-Year Returns (%)

| Strategy (Capital / Slots) | 2021 | 2022 | 2023 |
|---|---:|---:|---:|
| `momentum_trend` (INR 50,000 / 3) | +87.6% | +60.7% | +71.9% |
| `ema_regime` (INR 50,000 / 3) | +75.2% | -19.1% | +56.2% |
| `hv_breakout` (INR 50,000 / 3) | +57.4% | +0.6% | +14.7% |
| `ema_crossover` (INR 50,000 / 3) | +47.9% | +5.5% | +32.3% |
| `momentum_trend` (INR 25,000 / 2) | +131.9% | +34.5% | +75.3% |
| `ema_regime` (INR 25,000 / 2) | +102.6% | -40.0% | +42.4% |
| `hv_breakout` (INR 25,000 / 2) | +50.2% | +29.1% | +8.1% |
| `ema_crossover` (INR 25,000 / 2) | +57.0% | +5.2% | +31.3% |

## Execution & Exit Breakdown

| Strategy (Capital / Slots) | Signal | Initial Stop | Trailing Stop | Gap Stop | End of Test | Skipped Unaffordable |
|---|---:|---:|---:|---:|---:|---:|
| `momentum_trend` (INR 50,000 / 3) | 1 | 7 | 40 | 12 | 3 | 0 |
| `ema_regime` (INR 50,000 / 3) | 52 | 6 | 0 | 0 | 3 | 1 |
| `hv_breakout` (INR 50,000 / 3) | 0 | 21 | 71 | 9 | 3 | 0 |
| `ema_crossover` (INR 50,000 / 3) | 72 | 0 | 0 | 0 | 3 | 0 |
| `momentum_trend` (INR 25,000 / 2) | 1 | 6 | 25 | 7 | 2 | 0 |
| `ema_regime` (INR 25,000 / 2) | 35 | 6 | 0 | 0 | 2 | 0 |
| `hv_breakout` (INR 25,000 / 2) | 0 | 12 | 49 | 5 | 2 | 0 |
| `ema_crossover` (INR 25,000 / 2) | 51 | 0 | 0 | 0 | 2 | 0 |
