# NSE Trader - Discovery Bake-Off (2021-2023)

- **Generated (UTC):** `2026-11-25T09:55:25+00:00`
- **Split:** `discovery` (`2021-01-01` → `2023-12-29`)
- **Benchmark:** NIFTY 50 (`^NSEI`) Buy-and-Hold CAGR = **15.79%**
- **Cost & Execution Model:** 0% delivery brokerage, 0.10% STT (buy+sell), 0.0032% NSE txn, 0.015% buy stamp duty, 18% GST, ₹0.00 sell DP, 15.0 bps next-open slippage; whole shares; gap-down open-first stops.

> **Survivorship-Bias Disclaimer:** This backtest uses today's NIFTY 200 constituent universe (`*.NS`), which excludes historically delisted or demoted stocks from 2016-2023. Historical equity-curve returns can therefore be modestly overstated relative to a point-in-time index constituency. Always judge strategies against the NIFTY 50 (`^NSEI`) Buy-and-Hold benchmark and validate final frozen rules once in the locked `2024-2026` out-of-sample vault.

## Summary Comparison

| Strategy | Sizing | Capital (INR) | Final Equity (INR) | Total Ret % | CAGR % | vs NIFTY % | Max DD % | Sharpe | Calmar | Trades | Win Rate % | PF | Expectancy (INR) | Avg Hold (d) | Charges (INR) | Slippage (INR) | Net PnL (INR) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `hv_breakout` | `equal_slot(3)` | 50,000 | 90,813.81 | +81.63 | 22.09 | +6.30 | 33.34 | 0.92 | 0.66 | 104 | 37.5 | 1.47 | +392.44 | 26.5 | 5,277.03 | 7,109.17 | +40,813.81 |
| `hv_breakout` | `waterfall(5, 35%)` | 50,000 | 91,068.36 | +82.14 | 22.21 | +6.41 | 32.71 | 0.92 | 0.68 | 115 | 37.4 | 1.46 | +357.12 | 26.0 | 5,481.15 | 7,384.02 | +41,068.36 |
| `hv_breakout` | `tiered_waterfall` | 50,000 | 91,152.10 | +82.30 | 22.24 | +6.45 | 32.70 | 0.92 | 0.68 | 115 | 37.4 | 1.46 | +357.84 | 26.0 | 5,478.88 | 7,380.97 | +41,152.10 |
| `hv_breakout` | `atr_risk(1.0%, 5, 35%)` | 50,000 | 77,207.38 | +54.41 | 15.64 | -0.15 | 21.09 | 1.10 | 0.74 | 164 | 40.9 | 1.70 | +165.90 | 26.8 | 3,099.13 | 4,175.46 | +27,207.38 |
| `hv_breakout` | `atr_risk(1.5%, 5, 35%)` | 50,000 | 94,604.19 | +89.21 | 23.77 | +7.98 | 27.75 | 1.24 | 0.86 | 160 | 40.0 | 1.71 | +278.78 | 27.4 | 4,354.46 | 5,867.42 | +44,604.19 |
| `hv_breakout` | `atr_risk(2.0%, 5, 35%)` | 50,000 | 86,358.83 | +72.72 | 20.06 | +4.26 | 29.69 | 0.96 | 0.68 | 153 | 39.9 | 1.52 | +237.64 | 25.8 | 4,438.85 | 5,980.19 | +36,358.83 |
| `hv_breakout` | `equal_slot(2)` | 25,000 | 52,373.98 | +109.50 | 28.06 | +12.27 | 32.68 | 0.95 | 0.86 | 68 | 38.2 | 1.63 | +402.56 | 27.8 | 2,751.68 | 3,707.66 | +27,373.98 |
| `hv_breakout` | `waterfall(5, 35%)` | 25,000 | 46,274.38 | +85.10 | 22.87 | +7.08 | 32.34 | 0.93 | 0.71 | 107 | 37.4 | 1.48 | +198.83 | 26.5 | 2,712.62 | 3,654.45 | +21,274.38 |
| `hv_breakout` | `tiered_waterfall` | 25,000 | 43,846.48 | +75.39 | 20.67 | +4.88 | 30.80 | 0.82 | 0.67 | 105 | 33.3 | 1.48 | +179.49 | 25.6 | 2,448.78 | 3,298.96 | +18,846.48 |
| `hv_breakout` | `atr_risk(1.0%, 5, 35%)` | 25,000 | 43,845.90 | +75.38 | 20.67 | +4.88 | 21.34 | 1.32 | 0.97 | 168 | 43.5 | 1.91 | +112.18 | 26.2 | 1,707.42 | 2,300.80 | +18,845.90 |
| `hv_breakout` | `atr_risk(1.5%, 5, 35%)` | 25,000 | 44,032.75 | +76.13 | 20.84 | +5.05 | 25.09 | 1.14 | 0.83 | 164 | 41.5 | 1.62 | +116.05 | 27.4 | 2,191.85 | 2,953.06 | +19,032.75 |
| `hv_breakout` | `atr_risk(2.0%, 5, 35%)` | 25,000 | 44,212.14 | +76.85 | 21.01 | +5.22 | 26.68 | 1.02 | 0.79 | 156 | 41.0 | 1.55 | +123.15 | 25.6 | 2,354.37 | 3,171.89 | +19,212.14 |
| `hv_breakout` | `equal_slot(2)` | 10,000 | 20,808.38 | +108.08 | 27.77 | +11.98 | 32.04 | 0.96 | 0.87 | 68 | 39.7 | 1.65 | +158.95 | 27.8 | 1,060.04 | 1,428.35 | +10,808.38 |
| `hv_breakout` | `waterfall(5, 35%)` | 10,000 | 20,416.36 | +104.16 | 26.96 | +11.17 | 29.84 | 1.09 | 0.90 | 126 | 41.3 | 1.62 | +82.67 | 26.4 | 1,056.84 | 1,423.99 | +10,416.36 |
| `hv_breakout` | `tiered_waterfall` | 10,000 | 23,243.60 | +132.44 | 32.59 | +16.80 | 33.04 | 1.07 | 0.99 | 75 | 41.3 | 1.77 | +176.58 | 27.1 | 1,125.38 | 1,516.57 | +13,243.60 |
| `hv_breakout` | `atr_risk(1.0%, 5, 35%)` | 10,000 | 15,415.95 | +54.16 | 15.58 | -0.22 | 19.45 | 1.10 | 0.80 | 167 | 43.1 | 1.74 | +32.43 | 26.4 | 605.97 | 816.44 | +5,415.95 |
| `hv_breakout` | `atr_risk(1.5%, 5, 35%)` | 10,000 | 22,559.80 | +125.60 | 31.28 | +15.48 | 24.92 | 1.54 | 1.25 | 159 | 40.3 | 2.01 | +78.99 | 27.5 | 891.22 | 1,201.23 | +12,559.80 |
| `hv_breakout` | `atr_risk(2.0%, 5, 35%)` | 10,000 | 19,055.47 | +90.55 | 24.07 | +8.28 | 25.04 | 1.14 | 0.96 | 156 | 41.7 | 1.64 | +58.05 | 26.4 | 958.63 | 1,291.62 | +9,055.47 |

## Calendar-Year Returns (%)

| Strategy (Capital / Sizing) | 2021 | 2022 | 2023 |
|---|---:|---:|---:|
| `hv_breakout` (INR 50,000 / `equal_slot(3)`) | +57.4% | +0.6% | +14.7% |
| `hv_breakout` (INR 50,000 / `waterfall(5, 35%)`) | +60.2% | +1.6% | +11.9% |
| `hv_breakout` (INR 50,000 / `tiered_waterfall`) | +60.4% | +1.8% | +11.7% |
| `hv_breakout` (INR 50,000 / `atr_risk(1.0%, 5, 35%)`) | +14.9% | -4.2% | +40.3% |
| `hv_breakout` (INR 50,000 / `atr_risk(1.5%, 5, 35%)`) | +47.3% | -8.8% | +40.8% |
| `hv_breakout` (INR 50,000 / `atr_risk(2.0%, 5, 35%)`) | +32.4% | -6.1% | +38.9% |
| `hv_breakout` (INR 25,000 / `equal_slot(2)`) | +50.2% | +29.1% | +8.1% |
| `hv_breakout` (INR 25,000 / `waterfall(5, 35%)`) | +60.6% | +2.8% | +12.1% |
| `hv_breakout` (INR 25,000 / `tiered_waterfall`) | +33.3% | +13.6% | +15.8% |
| `hv_breakout` (INR 25,000 / `atr_risk(1.0%, 5, 35%)`) | +20.1% | +4.0% | +40.5% |
| `hv_breakout` (INR 25,000 / `atr_risk(1.5%, 5, 35%)`) | +44.4% | -6.3% | +30.2% |
| `hv_breakout` (INR 25,000 / `atr_risk(2.0%, 5, 35%)`) | +46.0% | -5.5% | +28.2% |
| `hv_breakout` (INR 10,000 / `equal_slot(2)`) | +47.1% | +32.1% | +7.0% |
| `hv_breakout` (INR 10,000 / `waterfall(5, 35%)`) | +52.1% | +5.4% | +27.3% |
| `hv_breakout` (INR 10,000 / `tiered_waterfall`) | +45.2% | +38.5% | +15.6% |
| `hv_breakout` (INR 10,000 / `atr_risk(1.0%, 5, 35%)`) | +9.1% | +4.0% | +35.8% |
| `hv_breakout` (INR 10,000 / `atr_risk(1.5%, 5, 35%)`) | +36.9% | +10.8% | +48.8% |
| `hv_breakout` (INR 10,000 / `atr_risk(2.0%, 5, 35%)`) | +42.8% | +0.3% | +33.0% |

## Execution & Exit Breakdown

| Strategy (Capital / Sizing) | Signal | Initial Stop | Trailing Stop | Gap Stop | End of Test | Skipped Unaffordable |
|---|---:|---:|---:|---:|---:|---:|
| `hv_breakout` (INR 50,000 / `equal_slot(3)`) | 0 | 21 | 71 | 9 | 3 | 0 |
| `hv_breakout` (INR 50,000 / `waterfall(5, 35%)`) | 0 | 25 | 77 | 10 | 3 | 4029 |
| `hv_breakout` (INR 50,000 / `tiered_waterfall`) | 0 | 25 | 77 | 10 | 3 | 4011 |
| `hv_breakout` (INR 50,000 / `atr_risk(1.0%, 5, 35%)`) | 0 | 35 | 108 | 16 | 5 | 69 |
| `hv_breakout` (INR 50,000 / `atr_risk(1.5%, 5, 35%)`) | 0 | 36 | 103 | 16 | 5 | 664 |
| `hv_breakout` (INR 50,000 / `atr_risk(2.0%, 5, 35%)`) | 0 | 37 | 94 | 18 | 4 | 2466 |
| `hv_breakout` (INR 25,000 / `equal_slot(2)`) | 0 | 12 | 49 | 5 | 2 | 0 |
| `hv_breakout` (INR 25,000 / `waterfall(5, 35%)`) | 0 | 21 | 73 | 10 | 3 | 4047 |
| `hv_breakout` (INR 25,000 / `tiered_waterfall`) | 0 | 26 | 66 | 10 | 3 | 321 |
| `hv_breakout` (INR 25,000 / `atr_risk(1.0%, 5, 35%)`) | 0 | 34 | 113 | 16 | 5 | 89 |
| `hv_breakout` (INR 25,000 / `atr_risk(1.5%, 5, 35%)`) | 0 | 35 | 106 | 18 | 5 | 52 |
| `hv_breakout` (INR 25,000 / `atr_risk(2.0%, 5, 35%)`) | 0 | 36 | 98 | 17 | 5 | 1877 |
| `hv_breakout` (INR 10,000 / `equal_slot(2)`) | 0 | 12 | 48 | 6 | 2 | 1 |
| `hv_breakout` (INR 10,000 / `waterfall(5, 35%)`) | 0 | 24 | 85 | 13 | 4 | 3419 |
| `hv_breakout` (INR 10,000 / `tiered_waterfall`) | 0 | 13 | 53 | 6 | 3 | 3322 |
| `hv_breakout` (INR 10,000 / `atr_risk(1.0%, 5, 35%)`) | 0 | 38 | 107 | 17 | 5 | 181 |
| `hv_breakout` (INR 10,000 / `atr_risk(1.5%, 5, 35%)`) | 0 | 31 | 104 | 19 | 5 | 756 |
| `hv_breakout` (INR 10,000 / `atr_risk(2.0%, 5, 35%)`) | 0 | 32 | 98 | 21 | 5 | 1626 |
