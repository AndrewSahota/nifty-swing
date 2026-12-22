# NSE Trader - Discovery Bake-Off (2019-2023)

- **Generated (UTC):** `2026-11-25T09:43:42+00:00`
- **Split:** `discovery` (`2019-01-02` → `2023-12-29`)
- **Benchmark:** NIFTY 50 (`^NSEI`) Buy-and-Hold CAGR = **15.06%**
- **Cost & Execution Model:** 0% delivery brokerage, 0.10% STT (buy+sell), 0.0032% NSE txn, 0.015% buy stamp duty, 18% GST, ₹0.00 sell DP, 15.0 bps next-open slippage; whole shares; gap-down open-first stops.

> **Survivorship-Bias Disclaimer:** This backtest uses today's NIFTY 200 constituent universe (`*.NS`), which excludes historically delisted or demoted stocks from 2016-2023. Historical equity-curve returns can therefore be modestly overstated relative to a point-in-time index constituency. Always judge strategies against the NIFTY 50 (`^NSEI`) Buy-and-Hold benchmark and validate final frozen rules once in the locked `2024-2026` out-of-sample vault.

## Summary Comparison

| Strategy | Sizing | Capital (INR) | Final Equity (INR) | Total Ret % | CAGR % | vs NIFTY % | Max DD % | Sharpe | Calmar | Trades | Win Rate % | PF | Expectancy (INR) | Avg Hold (d) | Charges (INR) | Slippage (INR) | Net PnL (INR) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `hv_breakout` | `equal_slot(3)` | 50,000 | 69,520.03 | +39.04 | 6.83 | -8.23 | 30.97 | 0.40 | 0.22 | 165 | 37.0 | 1.20 | +118.30 | 26.3 | 6,222.10 | 8,379.41 | +19,520.03 |
| `hv_breakout` | `waterfall(5, 35%)` | 50,000 | 72,028.83 | +44.06 | 7.59 | -7.47 | 30.56 | 0.43 | 0.25 | 165 | 37.0 | 1.22 | +133.51 | 26.3 | 6,342.99 | 8,542.43 | +22,028.83 |
| `hv_breakout` | `tiered_waterfall` | 50,000 | 75,091.50 | +50.18 | 8.49 | -6.57 | 31.54 | 0.46 | 0.27 | 166 | 36.7 | 1.25 | +151.15 | 26.3 | 6,414.45 | 8,638.96 | +25,091.50 |
| `hv_breakout` | `atr_risk(1.0%, 5, 35%)` | 50,000 | 70,839.09 | +41.68 | 7.23 | -7.83 | 25.32 | 0.59 | 0.29 | 264 | 37.1 | 1.34 | +78.94 | 25.8 | 4,584.92 | 6,175.25 | +20,839.09 |
| `hv_breakout` | `atr_risk(1.5%, 5, 35%)` | 50,000 | 84,066.23 | +68.13 | 10.98 | -4.09 | 27.40 | 0.69 | 0.40 | 250 | 40.0 | 1.39 | +136.26 | 27.4 | 6,115.46 | 8,237.33 | +34,066.23 |
| `hv_breakout` | `atr_risk(2.0%, 5, 35%)` | 50,000 | 82,657.74 | +65.32 | 10.60 | -4.46 | 28.60 | 0.61 | 0.37 | 228 | 38.2 | 1.37 | +143.24 | 26.4 | 6,036.53 | 8,130.92 | +32,657.74 |
| `hv_breakout` | `equal_slot(2)` | 25,000 | 43,802.40 | +75.21 | 11.90 | -3.16 | 32.91 | 0.54 | 0.36 | 110 | 39.1 | 1.36 | +170.93 | 26.7 | 3,273.80 | 4,409.77 | +18,802.40 |
| `hv_breakout` | `waterfall(5, 35%)` | 25,000 | 37,211.75 | +48.85 | 8.30 | -6.76 | 32.28 | 0.46 | 0.26 | 177 | 37.3 | 1.25 | +68.99 | 25.8 | 3,118.83 | 4,200.43 | +12,211.75 |
| `hv_breakout` | `tiered_waterfall` | 25,000 | 43,921.32 | +75.69 | 11.96 | -3.10 | 29.68 | 0.57 | 0.40 | 145 | 35.9 | 1.36 | +130.49 | 25.6 | 3,307.28 | 4,454.85 | +18,921.32 |
| `hv_breakout` | `atr_risk(1.0%, 5, 35%)` | 25,000 | 45,671.24 | +82.68 | 12.84 | -2.22 | 21.06 | 0.93 | 0.61 | 258 | 44.2 | 1.69 | +80.12 | 26.8 | 2,508.35 | 3,379.36 | +20,671.24 |
| `hv_breakout` | `atr_risk(1.5%, 5, 35%)` | 25,000 | 43,370.87 | +73.48 | 11.68 | -3.39 | 26.31 | 0.72 | 0.44 | 250 | 39.6 | 1.43 | +73.48 | 27.0 | 3,079.53 | 4,148.16 | +18,370.87 |
| `hv_breakout` | `atr_risk(2.0%, 5, 35%)` | 25,000 | 44,266.32 | +77.07 | 12.14 | -2.93 | 31.01 | 0.69 | 0.39 | 226 | 39.8 | 1.42 | +85.25 | 27.1 | 3,176.14 | 4,278.32 | +19,266.32 |
| `hv_breakout` | `equal_slot(2)` | 10,000 | 21,082.50 | +110.82 | 16.13 | +1.06 | 31.61 | 0.68 | 0.51 | 109 | 40.4 | 1.56 | +101.67 | 26.7 | 1,314.53 | 1,771.02 | +11,082.50 |
| `hv_breakout` | `waterfall(5, 35%)` | 10,000 | 15,618.94 | +56.19 | 9.35 | -5.71 | 28.69 | 0.51 | 0.33 | 200 | 37.5 | 1.28 | +28.09 | 26.4 | 1,274.78 | 1,716.94 | +5,618.94 |
| `hv_breakout` | `tiered_waterfall` | 10,000 | 18,249.10 | +82.49 | 12.82 | -2.25 | 31.56 | 0.58 | 0.41 | 116 | 40.5 | 1.39 | +71.11 | 26.5 | 1,336.53 | 1,800.35 | +8,249.10 |
| `hv_breakout` | `atr_risk(1.0%, 5, 35%)` | 10,000 | 16,833.41 | +68.33 | 11.00 | -4.06 | 21.26 | 0.80 | 0.52 | 266 | 38.7 | 1.59 | +25.69 | 25.3 | 899.78 | 1,212.17 | +6,833.41 |
| `hv_breakout` | `atr_risk(1.5%, 5, 35%)` | 10,000 | 22,531.62 | +125.32 | 17.69 | +2.62 | 23.99 | 1.00 | 0.74 | 249 | 41.0 | 1.72 | +50.33 | 27.4 | 1,284.09 | 1,730.18 | +12,531.62 |
| `hv_breakout` | `atr_risk(2.0%, 5, 35%)` | 10,000 | 17,448.20 | +74.48 | 11.81 | -3.26 | 34.55 | 0.67 | 0.34 | 240 | 39.2 | 1.39 | +31.03 | 26.2 | 1,243.31 | 1,674.75 | +7,448.20 |

## Calendar-Year Returns (%)

| Strategy (Capital / Sizing) | 2019 | 2020 | 2021 | 2022 | 2023 |
|---|---:|---:|---:|---:|---:|
| `hv_breakout` (INR 50,000 / `equal_slot(3)`) | -4.7% | -2.3% | +25.2% | +5.0% | +13.5% |
| `hv_breakout` (INR 50,000 / `waterfall(5, 35%)`) | -4.8% | -3.6% | +30.0% | +5.9% | +14.1% |
| `hv_breakout` (INR 50,000 / `tiered_waterfall`) | -4.2% | -7.7% | +34.7% | +10.2% | +14.5% |
| `hv_breakout` (INR 50,000 / `atr_risk(1.0%, 5, 35%)`) | -3.8% | -11.3% | +28.4% | -7.0% | +39.0% |
| `hv_breakout` (INR 50,000 / `atr_risk(1.5%, 5, 35%)`) | +5.3% | -3.0% | +27.6% | -5.1% | +36.0% |
| `hv_breakout` (INR 50,000 / `atr_risk(2.0%, 5, 35%)`) | -1.0% | -8.0% | +36.2% | -6.5% | +42.5% |
| `hv_breakout` (INR 25,000 / `equal_slot(2)`) | -7.1% | -15.7% | +60.3% | +29.4% | +7.8% |
| `hv_breakout` (INR 25,000 / `waterfall(5, 35%)`) | -4.8% | -5.6% | +30.9% | +7.2% | +18.0% |
| `hv_breakout` (INR 25,000 / `tiered_waterfall`) | -3.6% | -16.5% | +54.3% | +23.4% | +14.6% |
| `hv_breakout` (INR 25,000 / `atr_risk(1.0%, 5, 35%)`) | -1.1% | -8.6% | +29.0% | +8.8% | +43.9% |
| `hv_breakout` (INR 25,000 / `atr_risk(1.5%, 5, 35%)`) | +5.7% | -1.6% | +25.2% | -1.5% | +35.4% |
| `hv_breakout` (INR 25,000 / `atr_risk(2.0%, 5, 35%)`) | -0.1% | -2.6% | +43.9% | -8.1% | +37.5% |
| `hv_breakout` (INR 10,000 / `equal_slot(2)`) | -7.4% | -15.6% | +58.2% | +33.1% | +28.2% |
| `hv_breakout` (INR 10,000 / `waterfall(5, 35%)`) | +0.7% | -12.1% | +45.4% | +5.7% | +14.8% |
| `hv_breakout` (INR 10,000 / `tiered_waterfall`) | -7.4% | -12.8% | +58.1% | +33.5% | +7.0% |
| `hv_breakout` (INR 10,000 / `atr_risk(1.0%, 5, 35%)`) | -2.0% | -14.9% | +22.2% | +5.3% | +56.9% |
| `hv_breakout` (INR 10,000 / `atr_risk(1.5%, 5, 35%)`) | +6.9% | -6.2% | +33.6% | +10.5% | +52.2% |
| `hv_breakout` (INR 10,000 / `atr_risk(2.0%, 5, 35%)`) | -0.4% | -7.8% | +41.5% | -1.3% | +36.1% |

## Execution & Exit Breakdown

| Strategy (Capital / Sizing) | Signal | Initial Stop | Trailing Stop | Gap Stop | End of Test | Skipped Unaffordable |
|---|---:|---:|---:|---:|---:|---:|
| `hv_breakout` (INR 50,000 / `equal_slot(3)`) | 0 | 39 | 108 | 15 | 3 | 1 |
| `hv_breakout` (INR 50,000 / `waterfall(5, 35%)`) | 0 | 39 | 108 | 15 | 3 | 5315 |
| `hv_breakout` (INR 50,000 / `tiered_waterfall`) | 0 | 39 | 109 | 15 | 3 | 3649 |
| `hv_breakout` (INR 50,000 / `atr_risk(1.0%, 5, 35%)`) | 0 | 67 | 171 | 21 | 5 | 95 |
| `hv_breakout` (INR 50,000 / `atr_risk(1.5%, 5, 35%)`) | 0 | 58 | 164 | 23 | 5 | 391 |
| `hv_breakout` (INR 50,000 / `atr_risk(2.0%, 5, 35%)`) | 0 | 56 | 145 | 22 | 5 | 2769 |
| `hv_breakout` (INR 25,000 / `equal_slot(2)`) | 0 | 24 | 76 | 8 | 2 | 1 |
| `hv_breakout` (INR 25,000 / `waterfall(5, 35%)`) | 0 | 41 | 114 | 18 | 4 | 5242 |
| `hv_breakout` (INR 25,000 / `tiered_waterfall`) | 0 | 38 | 91 | 13 | 3 | 1862 |
| `hv_breakout` (INR 25,000 / `atr_risk(1.0%, 5, 35%)`) | 0 | 61 | 174 | 18 | 5 | 165 |
| `hv_breakout` (INR 25,000 / `atr_risk(1.5%, 5, 35%)`) | 0 | 55 | 168 | 22 | 5 | 793 |
| `hv_breakout` (INR 25,000 / `atr_risk(2.0%, 5, 35%)`) | 0 | 53 | 144 | 24 | 5 | 2180 |
| `hv_breakout` (INR 10,000 / `equal_slot(2)`) | 0 | 23 | 74 | 10 | 2 | 3 |
| `hv_breakout` (INR 10,000 / `waterfall(5, 35%)`) | 0 | 45 | 127 | 24 | 4 | 5020 |
| `hv_breakout` (INR 10,000 / `tiered_waterfall`) | 0 | 26 | 78 | 9 | 3 | 4577 |
| `hv_breakout` (INR 10,000 / `atr_risk(1.0%, 5, 35%)`) | 0 | 70 | 178 | 13 | 5 | 331 |
| `hv_breakout` (INR 10,000 / `atr_risk(1.5%, 5, 35%)`) | 0 | 54 | 165 | 25 | 5 | 413 |
| `hv_breakout` (INR 10,000 / `atr_risk(2.0%, 5, 35%)`) | 0 | 55 | 154 | 26 | 5 | 2094 |
