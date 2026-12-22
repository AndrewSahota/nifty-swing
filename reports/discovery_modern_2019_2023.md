# NSE Trader - Discovery Bake-Off (2019-2023)

- **Generated (UTC):** `2026-11-23T10:09:55+00:00`
- **Split:** `discovery` (`2019-01-02` → `2023-12-29`)
- **Benchmark:** NIFTY 50 (`^NSEI`) Buy-and-Hold CAGR = **15.06%**
- **Cost & Execution Model:** 0% delivery brokerage, 0.10% STT (buy+sell), 0.0032% NSE txn, 0.015% buy stamp duty, 18% GST, ₹0.00 sell DP, 15.0 bps next-open slippage; whole shares; gap-down open-first stops.

> **Survivorship-Bias Disclaimer:** This backtest uses today's NIFTY 200 constituent universe (`*.NS`), which excludes historically delisted or demoted stocks from 2016-2023. Historical equity-curve returns can therefore be modestly overstated relative to a point-in-time index constituency. Always judge strategies against the NIFTY 50 (`^NSEI`) Buy-and-Hold benchmark and validate final frozen rules once in the locked `2024-2026` out-of-sample vault.

## Summary Comparison

| Strategy | Capital (INR) | Max Pos | Final Equity (INR) | Total Ret % | CAGR % | vs NIFTY % | Max DD % | Sharpe | Calmar | Trades | Win Rate % | PF | Expectancy (INR) | Avg Hold (d) | Charges (INR) | Slippage (INR) | Net PnL (INR) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `momentum_trend` | 50,000 | 3 | 740,702.80 | +1381.41 | 71.66 | +56.60 | 33.41 | 1.91 | 2.15 | 103 | 56.3 | 4.02 | +6,705.85 | 44.8 | 16,782.57 | 22,667.22 | +690,702.80 |
| `ema_regime` | 50,000 | 3 | 127,743.21 | +155.49 | 20.69 | +5.63 | 22.71 | 0.96 | 0.91 | 98 | 45.9 | 2.27 | +793.30 | 46.1 | 5,025.22 | 6,773.95 | +77,743.21 |
| `hv_breakout` | 50,000 | 3 | 69,520.03 | +39.04 | 6.83 | -8.23 | 30.97 | 0.40 | 0.22 | 165 | 37.0 | 1.20 | +118.30 | 26.3 | 6,222.10 | 8,379.41 | +19,520.03 |
| `ema_crossover` | 50,000 | 3 | 120,824.09 | +141.65 | 19.35 | +4.29 | 50.89 | 0.85 | 0.38 | 116 | 37.9 | 1.78 | +610.55 | 46.0 | 5,858.68 | 7,895.40 | +70,824.09 |
| `momentum_trend` | 25,000 | 2 | 457,021.70 | +1728.09 | 79.06 | +63.99 | 36.79 | 1.86 | 2.15 | 68 | 51.5 | 3.61 | +6,353.26 | 45.1 | 10,225.81 | 13,812.55 | +432,021.70 |
| `ema_regime` | 25,000 | 2 | 58,584.48 | +134.34 | 18.62 | +3.55 | 37.52 | 0.85 | 0.50 | 62 | 48.4 | 2.04 | +541.69 | 48.7 | 2,692.40 | 3,628.49 | +33,584.48 |
| `hv_breakout` | 25,000 | 2 | 43,802.40 | +75.21 | 11.90 | -3.16 | 32.91 | 0.54 | 0.36 | 110 | 39.1 | 1.36 | +170.93 | 26.7 | 3,273.80 | 4,409.77 | +18,802.40 |
| `ema_crossover` | 25,000 | 2 | 47,611.44 | +90.45 | 13.78 | -1.28 | 59.46 | 0.61 | 0.23 | 77 | 37.7 | 1.52 | +293.66 | 46.4 | 2,389.78 | 3,219.91 | +22,611.44 |

## Calendar-Year Returns (%)

| Strategy (Capital / Slots) | 2019 | 2020 | 2021 | 2022 | 2023 |
|---|---:|---:|---:|---:|---:|
| `momentum_trend` (INR 50,000 / 3) | +31.7% | +95.4% | +108.0% | +60.8% | +72.2% |
| `ema_regime` (INR 50,000 / 3) | -2.4% | +41.4% | +47.3% | -19.7% | +56.5% |
| `hv_breakout` (INR 50,000 / 3) | -4.7% | -2.3% | +25.2% | +5.0% | +13.5% |
| `ema_crossover` (INR 50,000 / 3) | +9.9% | +5.5% | +55.7% | +1.6% | +31.9% |
| `momentum_trend` (INR 25,000 / 2) | +39.2% | +135.2% | +136.9% | +34.6% | +75.2% |
| `ema_regime` (INR 25,000 / 2) | +10.2% | +35.3% | +71.8% | -35.7% | +42.2% |
| `hv_breakout` (INR 25,000 / 2) | -7.1% | -15.7% | +60.3% | +29.4% | +7.8% |
| `ema_crossover` (INR 25,000 / 2) | +16.9% | -13.9% | +45.1% | -0.5% | +31.1% |

## Execution & Exit Breakdown

| Strategy (Capital / Slots) | Signal | Initial Stop | Trailing Stop | Gap Stop | End of Test | Skipped Unaffordable |
|---|---:|---:|---:|---:|---:|---:|
| `momentum_trend` (INR 50,000 / 3) | 1 | 12 | 71 | 16 | 3 | 0 |
| `ema_regime` (INR 50,000 / 3) | 83 | 11 | 0 | 1 | 3 | 1 |
| `hv_breakout` (INR 50,000 / 3) | 0 | 39 | 108 | 15 | 3 | 1 |
| `ema_crossover` (INR 50,000 / 3) | 113 | 0 | 0 | 0 | 3 | 0 |
| `momentum_trend` (INR 25,000 / 2) | 1 | 9 | 46 | 10 | 2 | 0 |
| `ema_regime` (INR 25,000 / 2) | 55 | 5 | 0 | 0 | 2 | 0 |
| `hv_breakout` (INR 25,000 / 2) | 0 | 24 | 76 | 8 | 2 | 1 |
| `ema_crossover` (INR 25,000 / 2) | 75 | 0 | 0 | 0 | 2 | 0 |
