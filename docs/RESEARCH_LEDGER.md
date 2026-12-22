# `nse-trader` — Research Ledger (Append-Only)

> **Discipline:** Every strategy bake-off and **every** `--unlock-vault` (`2024-01-01` to present) evaluation MUST be permanently recorded here. Never delete or edit prior vault entries.

## Split Boundaries
- **Discovery Window:** `2016-01-01` through `2023-12-31` (strategy design, sanity checks, bake-off).
- **Locked Out-of-Sample Vault:** `2024-01-01` through present (untouched until Discovery parameters are frozen and explicitly approved).

## Evaluation Log

| Timestamp (UTC) | Split | Strategy | Date Range | Capital (INR) | Max Pos | CAGR % | NIFTY 50 CAGR % | Max DD % | Sharpe | Trades | Win Rate % | Net PnL (INR) | Notes |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 2026-11-23T10:16:12+00:00 | vault | `momentum_trend` | 2024-01-01..2026-11-23 | 50,000 | 3 | 5.32 | 5.60 | 29.81 | 0.35 | 56 | 37.5 | 8,094.99 | Frozen OOS vault eval (10Cr liquidity + circuit guard) |
| 2026-11-23T10:17:17+00:00 | vault | `ema_regime` | 2024-01-01..2026-11-23 | 50,000 | 3 | 6.82 | 5.60 | 32.44 | 0.41 | 62 | 25.8 | 10,517.41 | Frozen OOS vault eval (10Cr liquidity + circuit guard) |
| 2026-11-23T10:17:47+00:00 | vault | `hv_breakout` | 2024-01-01..2026-11-23 | 50,000 | 3 | 6.94 | 5.60 | 22.24 | 0.45 | 78 | 39.7 | 10,717.58 | Frozen OOS vault eval (10Cr liquidity + circuit guard) |
| 2026-11-23T10:18:44+00:00 | vault | `ema_crossover` | 2024-01-01..2026-11-23 | 50,000 | 3 | 4.85 | 5.60 | 39.07 | 0.32 | 101 | 26.7 | 7,337.31 | Frozen OOS vault eval (10Cr liquidity + circuit guard) |
| 2026-11-23T10:19:21+00:00 | vault | `momentum_trend` | 2024-01-01..2026-11-23 | 25,000 | 2 | -4.41 | 5.60 | 31.39 | -0.05 | 37 | 35.1 | -3,058.36 | Frozen OOS vault eval (10Cr liquidity + circuit guard) |
| 2026-11-23T10:20:18+00:00 | vault | `ema_regime` | 2024-01-01..2026-11-23 | 25,000 | 2 | 18.32 | 5.60 | 27.11 | 0.79 | 37 | 27.0 | 15,681.96 | Frozen OOS vault eval (10Cr liquidity + circuit guard) |
| 2026-11-23T10:20:51+00:00 | vault | `hv_breakout` | 2024-01-01..2026-11-23 | 25,000 | 2 | 11.69 | 5.60 | 16.24 | 0.63 | 47 | 44.7 | 9,429.43 | Frozen OOS vault eval (10Cr liquidity + circuit guard) |
| 2026-11-23T10:21:56+00:00 | vault | `ema_crossover` | 2024-01-01..2026-11-23 | 25,000 | 2 | 14.55 | 5.60 | 43.70 | 0.61 | 69 | 26.1 | 12,042.77 | Frozen OOS vault eval (10Cr liquidity + circuit guard) |
| 2026-11-25T10:32:45+00:00 | vault | `hv_breakout` | 2024-01-01..2026-11-23 | 50,000 | 3 | 6.94 | 5.60 | 22.24 | 0.45 | 78 | 39.7 | 10,717.58 | Sizing vault check: equal_slot vs atr_risk(1.5%, 5, 35%) |
| 2026-11-25T10:33:25+00:00 | vault | `hv_breakout` | 2024-01-01..2026-11-23 | 50,000 | 5 | 5.80 | 5.60 | 22.56 | 0.44 | 120 | 42.5 | 8,860.73 | Sizing vault check: equal_slot vs atr_risk(1.5%, 5, 35%) |
| 2026-11-25T10:34:05+00:00 | vault | `hv_breakout` | 2024-01-01..2026-11-23 | 25,000 | 2 | 11.69 | 5.60 | 16.24 | 0.63 | 47 | 44.7 | 9,429.43 | Sizing vault check: equal_slot vs atr_risk(1.5%, 5, 35%) |
| 2026-11-25T10:34:49+00:00 | vault | `hv_breakout` | 2024-01-01..2026-11-23 | 25,000 | 5 | 2.93 | 5.60 | 15.10 | 0.27 | 130 | 36.9 | 2,177.39 | Sizing vault check: equal_slot vs atr_risk(1.5%, 5, 35%) |
| 2026-11-25T11:42:00+00:00 | vault | `hv_breakout` | 2024-01-01..2026-11-23 | 50,000 | 3 | 6.94 | 5.60 | 22.24 | 0.45 | 78 | 39.7 | 10,717.58 | Locked Vault eval: hv_breakout vs hv_trend (2.0 ATR init + 50-SMA exit, no ATR trail) |
| 2026-11-25T11:42:00+00:00 | vault | `hv_trend` | 2024-01-01..2026-11-23 | 50,000 | 3 | 8.57 | 5.60 | 32.97 | 0.50 | 48 | 39.6 | 13,432.82 | Locked Vault eval: hv_breakout vs hv_trend (2.0 ATR init + 50-SMA exit, no ATR trail) |
| 2026-11-25T11:42:00+00:00 | vault | `hv_breakout` | 2024-01-01..2026-11-23 | 25,000 | 2 | 11.69 | 5.60 | 16.24 | 0.63 | 47 | 44.7 | 9,429.43 | Locked Vault eval: hv_breakout vs hv_trend (2.0 ATR init + 50-SMA exit, no ATR trail) |
| 2026-11-25T11:42:00+00:00 | vault | `hv_trend` | 2024-01-01..2026-11-23 | 25,000 | 2 | 15.91 | 5.60 | 30.42 | 0.78 | 30 | 40.0 | 13,327.91 | Locked Vault eval: hv_breakout vs hv_trend (2.0 ATR init + 50-SMA exit, no ATR trail) |
