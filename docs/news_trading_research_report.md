# How Effective Are News-Based Trading Strategies on Indian NSE Stocks?

> [!IMPORTANT]
> **Bottom Line:** For a retail trader scanning NSE stocks after the 3:30 PM IST close and buying at the next morning's 9:15 AM open on a ₹25,000–₹50,000 account, **standalone news-based trading does not work**. Across 8 years of Discovery data (`2016–2023`, keeping the `2024–2026` Vault untouched), **85% to 93% of positive news moves already happen before you can buy**, and every standalone news, earnings-surprise, or sentiment strategy loses money or trails NIFTY 50 once realistic NSE delivery taxes and news-day slippage are included.
>
> Where news *does* help is **defense, not offense**: avoiding stocks that just suffered a severe negative shock (`-3%` or worse gap-down on heavy volume) adds modest, feed-free risk protection to price-only strategies.

---

## 1. What Global and Indian Research Actually Shows

Academic and institutional studies agree on a sharp divide between **who gets paid by news** and **who gets left holding the bag**:

1. **Speed determines who keeps the profit (Alpha Half-Life):**
   - Institutional high-frequency desks using Bloomberg/RavenPack wires trade news in **milliseconds to seconds** (Riordan et al., 2013; Groß-Klußmann & Hautsch, 2011). Peak volume and bid-ask spread widening occur in the first **2–10 minutes**.
   - Meanwhile, our audit of **1,795 official BSE filings for `RELIANCE.NS` (2019–2023)** showed **80.9%** of corporate announcements drop **after the 3:30 PM IST close**, **11.3%** drop on **weekends/holidays**, and only **7.8%** happen during market hours.
   - Because NSE's pre-open call auction (`09:00–09:12 IST`) absorbs overnight news before `09:15 IST`, a daily post-close system (`15:30 IST` scan → `T+1 09:15 IST` open fill) arrives **18 to 65+ hours late**—after the price has already jumped.

2. **Classic News Patterns vs. Reality:**
   - **Chan (2003, *JFE*) — "Loud News vs. Quiet Drift":** Big moves with headlines tend to drift—*especially after bad news* ("bad news travels slowly")—while big moves without headlines often mean-revert.
   - **Heston & Sinha (2017, *FAJ*) & Tetlock (2007, *JF*):** Daily news sentiment predicts returns for only **1–2 days**, and positive news is priced in much faster than negative news. Weekly aggregated news lasts longer (weeks), but daily retail turnover burns up the edge.
   - **Lopez-Lira & Tang (2023/2026, *JFE*):** Scoring headlines with GPT-4 showed high *pre-cost* paper Sharpe (`~2.97` overnight / `~2.63` intraday), **but the profit completely vanished at ~25 bps per trade in transaction costs** and relied heavily on tiny, illiquid stocks.
   - **Indian Earnings Drift (PEAD):** Older NSE studies (Sen, 2009; Sehgal & Bijoy, 2015) found post-earnings drift, alongside heavy pre-announcement leakage (**32 out of 37 quarters** moved *before* earnings). More recent Indian studies show that in liquid NIFTY 50/200 large caps, that easy post-earnings drift has mostly been arbitraged away.

3. **Why Small Accounts (₹25k–₹50k) Are Hit Twice:**
   - **NSE Delivery Friction:** Statutory taxes/charges alone (`src/nse_trader/core/costs.py`) cost **~0.223% round-trip** (`22.3 bps`: STT 0.10% each side + stamp duty + exchange/SEBI/GST, excluding any optional DP sell fee). Adding `15 bps/side` normal slippage brings round-trip friction to **0.523%**; on volatile news-shock opens (`30–50 bps/side` slippage), round-trip friction reaches **0.823% to 1.223%**.
   - **News Data Feed Costs:** Institutional feeds cost \$28k–\$100k+/yr; even retail news APIs (EODHD \$20–\$100/mo, Finnhub Pro \$50/mo, NewsAPI Business \$449/mo) create a **40% to 1,000%+ annual fee drag** on a ₹50,000 account. Free GDELT 2.0 rate-limits multi-stock queries (`HTTP 429`), and unofficial BSE/NSE scraping endpoints trigger WAF blocks (`HTTP 403`).

---

## 2. How We Tested This on NSE (Zero-Lookahead & Vault-Safe)

Every test stayed strictly inside the **Discovery window (`2016-01-01` to `2023-12-31`)** across three slices (`2016–2023`, `2019–2023`, `2021–2023`) using `nse_trader.engine.backtester.run_backtest`:
- **Locked Vault untouched:** Zero `2024+` data used; `docs/RESEARCH_LEDGER.md` unchanged.
- **Strict Rules:** Day `T` signals fill on Day `T+1` Open + slippage; gap-down stops fill at `open - slippage`; whole shares at ₹50,000 (3 slots) and ₹25,000 (2 slots); `>= ₹10 Cr/day` 20-day median turnover; circuit-locked bars (`high <= low`) skipped; **15 / 30 / 50 bps** per-side slippage stress tested.
- **Real Datasets Collected (strictly IST-causal):**
  - **Track B (Full NIFTY 200 Price/Volume Footprints, 186 stocks, 2016–2023):** Material overnight gap + `>= 2x` volume shocks as an exact proxy for major corporate news events.
  - **Track A.1 (Real Quarterly Earnings Surprises, 98 liquid NIFTY 200 stocks, 2016–2023):** 2,813 quarterly earnings announcements via `yfinance`, verified against official BSE filing timestamps (`>= 15:30 IST` shifted conservatively to `T+1 close -> T+2 open`).
  - **Track A.2 (Real Indian Financial News Sentiment, 50 NIFTY 50 stocks, 2020–2023):** 48,005 bar-matched stock-days of FinBERT-scored news from *Economic Times, Moneycontrol, Business Standard,* and *Financial Express*, conservatively shifted to the next trading day so evening recaps cannot leak.

---

## 3. Track B Results: What Happens After Big NSE News Shocks?

### B.1 Event Study: Overnight Absorption vs. Retail Post-Open Drift (`2016–2023`, 186 NIFTY 200 Stocks)

| Shock Type (`>= 2x` Vol) | Events (N) | Pre-Entry Move (`T-1c -> T+1o`) | Honest Retail Move (`T+1o -> T+20c`) | Net of 15 bps Cost (`0.523%` RT) | Excess vs. NIFTY 50 (Month-Clustered) | Share Absorbed Before You Can Buy |
|---|---:|---:|---:|---:|---:|---:|
| **Positive Gap `>= +3%`** | 1,050 | **+5.82%** | +1.05% (`t = 2.47`) | +0.52% (`t = 1.24`, NS) | **-0.26%** (`t = -0.48`, `p = 0.63`) | **85.1%** |
| **Positive Gap `>= +5%`** | 312 | **+7.78%** | +0.75% (`t = 0.86`, NS) | +0.23% (`t = 0.26`, NS) | **-0.37%** (`t = -0.42`, `p = 0.67`) | **92.6%** |
| **Negative Gap `<= -3%`** | 847 | **-5.13%** | -2.20% at `T+10c` (`t = -4.60`) | -0.32% at `T+20c` | — | Prolonged `T+1..T+10` bleed |
| **Negative Gap `<= -5%`** | 343 | **-6.53%** | -2.97% at `T+10c` (`t = -3.47`) | -0.87% at `T+20c` | — | Prolonged `T+1..T+10` bleed |

**Takeaway:** Once you adjust for NIFTY 50's own upward drift, buying a big positive news gap the next morning produces **negative excess return (`-0.26%` to `-0.37%`) even before costs**. Conversely, bad news shocks bleed significantly over the next 10 trading days (`t = -4.60` / `-3.47`).

### B.2 Chan (2003) Test: "Loud Gap" vs. "Quiet" Breakouts (`hv_breakout`, `2016–2023`, 15 bps)

| Strategy Variant | 20d Raw Drift (`T+1o -> T+20c`) | ₹50k / 3 Slots CAGR (Sharpe) | ₹25k / 2 Slots CAGR (Sharpe) |
|---|---:|---:|---:|
| `hv_baseline` (all breakouts) | +2.05% (54.4% WR) | 6.60% (0.41) | 10.80% (0.54) |
| `hv_quiet_abs_lt2pct` (`|gap| < 2%`) | **+2.10% (54.6% WR)** | 2.19% (0.21) | **14.20% (0.67)** |
| `hv_loud_ge3pct` (news gap `>= +3%`) | **+0.26% (49.0% WR)** | **-5.20% (-0.22)** | **-4.07% (-0.08)** |

**Takeaway:** Chasing breakouts accompanied by loud `>= +3%` news gaps turns profitable trend breakouts into consistent losers (`-5.20%` and `-4.07%` CAGR).

### B.3 "Episodic Pivot" News-Shock Strategy & The Lookahead Illusion (`ep_base`, `2016–2023`)

| Entry Timing / Slippage | ₹50k / 3 Slots CAGR (Max DD, Sharpe) | ₹25k / 2 Slots CAGR (Max DD, Sharpe) | Reality Check |
|---|---:|---:|---|
| `[UNACHIEVABLE_T_OPEN]` (15 bps) | +10.22% (23.1%, 0.62) | +14.31% (31.2%, 0.69) | **Impossible lookahead** (uses Day `T` close to buy Day `T` open) |
| `[UNACHIEVABLE_T_CLOSE]` (15 bps) | -4.40% (54.4%, -0.16) | +3.10% (40.8%, 0.25) | Impossible in daily post-close scan |
| **`HONEST_T1_OPEN` (15 bps)** | **-5.90%** (58.1%, -0.24) | **+1.50%** (48.4%, 0.18) | Fails to beat NIFTY 50 (**13.71%**) |
| **`HONEST_T1_OPEN` (30 bps)** | **-7.59%** (61.7%, -0.34) | **-0.73%** (50.3%, 0.08) | Loses money on both profiles |
| **`HONEST_T1_OPEN` (50 bps)** | **-9.73%** (67.4%, -0.46) | **-3.08%** (51.9%, -0.02) | Severe wealth destruction |

Across `2019–2023` and `2021–2023` too, honest `HONEST_T1_OPEN` on ₹50k/3 slots lost **-6.18%** and **-10.48%** CAGR at 15 bps (and **-11.00%** / **-17.16%** at 50 bps). **This exposes why naive news backtests online look good:** almost all their profit comes from fake same-day fills.

### B.4 Negative-Shock Red-Flag Overlay (Zero External Feeds, `2016–2023`, 15 bps)

Skipping entries on any stock that had a negative gap-down (`<= -3%` on `>= 1.5x` volume) in the prior 20 trading days (`rf_20d_gap3_15x`):

| Baseline Strategy | ₹50k / 3 Slots Baseline → With Veto | ₹25k / 2 Slots Baseline → With Veto |
|---|---|---|
| `hv_breakout` | **6.60% → 10.43% CAGR** (Max DD `31.19% → 27.22%`, Sharpe `0.41 → 0.57`) | **10.80% → 13.16% CAGR** (`rf_10d_shock2x`: `15.11%`) |
| `ema_regime` | **15.20% → 18.79% CAGR** (Sharpe `0.80 → 0.98`) | `12.92% → 12.62%` (flat) |
| `momentum_trend` | **38.30% → 39.63% CAGR** (Max DD `33.49% → 31.42%`) | `40.79% → 40.14%` (slightly lower) |

In `2019–2023` (₹50k/3 slots), `rf_20d_gap3_15x` improved all three baselines (`hv_breakout` `6.83% → 13.64%`, `ema_regime` `20.69% → 27.63%`, `momentum_trend` `71.66% → 73.97%`), and in `2021–2023` (`hv_breakout` `22.09% → 25.29%`, `ema_regime` `30.45% → 31.40%`, `momentum_trend` `73.38% → 80.90%`).

---

## 4. Track A Results: Real Historical Earnings & FinBERT News

### A.1 Quarterly Earnings Surprises (98 NIFTY 200 Stocks, `2016–2023`, NIFTY 50 = `13.71%`)
- **Event Study (`|eps_estimate| >= 0.5`):** Positive surprises (`>= +5%`, `N=877`) showed `+1.99%` raw `T+20` drift, **but benchmark-adjusted (`vs ^NSEI`) with quarter-clustered SEs (`31` quarters)**, `T+20` excess return is only **`+0.74%`** (`t = 1.60`, `p = 0.11`, **not statistically significant**; just `+0.21%` net of 15 bps costs). Over 60 trading days (`~3 months`), excess drift reaches `+2.90%` (`t = 3.42`) vs. `+1.28%` for negative surprises (`~1.62%` spread).
- **Portfolio Backtests (₹50k / 3 slots):**
  - Standalone `pead_pos5_regime_20d`: **-1.31% CAGR** at 15 bps (**-5.87%** at 50 bps).
  - Using positive earnings as a hard entry gate (`hv__earn_pos_gate20d`): **+6.78% CAGR** (starves the portfolio of trades).
  - Using positive earnings as a **tie-breaker rank boost** on `hv_breakout` (`hv__earn_pos_boost20d`) helped `hv_breakout` (`16.12% → 18.82%` on 50k; `12.86% → 19.28%` on 25k), **but hurt `momentum_trend`** (`18.10% → 12.56%` on 50k; `17.96% → 11.26%` on 25k) and only changed `34/223` trades.

### A.2 FinBERT Indian Financial News Sentiment (50 NIFTY 50 Stocks, `2020–2023`, NIFTY 50 = `15.38%`)
- **Event Study Audit:** Naive daily t-stats looked huge (`t = 12.79`), but once overlapping 20-day windows were deduplicated (28-day spacing, month-clustered SEs vs. `^NSEI`), **strongly negative news (`+0.82%` daily / `+0.98%` weekly excess) performed just as well as strongly positive news (`+0.83%` excess)**—reflecting short-term overreaction bounce + survivor beta, not clean news momentum.
- **Portfolio Backtests (₹50k / 3 slots):**
  - Standalone `news_daily_spike_long` (`8.60%` @ 15 bps → **`-0.43%` @ 50 bps**) and `news_weekly_5d_long` (`8.10%` @ 15 bps → **`-1.38%` @ 50 bps**) trailed NIFTY 50 (`15.38%`) and `momentum_trend` (`35.34%`) badly.
  - News overlays were **inconsistent**: `hv__news_pos_gate` lifted `hv_breakout` (`5.95% → 15.52%`) while `mom__news_pos_gate` crushed `momentum_trend` (`35.34% → 12.04%`). `mom__news_neg_veto10d` rose (`35.34% → 41.44%`) from only **9 out of 75** lucky trade swaps, while the shorter 5-day veto (`veto5d`) *dropped* CAGR to `31.39%` (and dropped `hv_breakout` to `2.50%` on 50k / `-2.43%` on 25k).

---

## 5. Final Verdict & Recommendation for `nse-trader`

1. **Do NOT build standalone news-driven or LLM-headline trading strategies.**
   By the time NSE closes at 3:30 PM IST (and given 80.9% of filings arrive after-hours), the overnight gap already eats 85%–93% of positive news alpha before a retail order can fill at 9:15 AM. What little remains is wiped out by Indian STT/stamp duty and news-day open slippage (0.82%–1.22% round-trip), plus news API subscriptions would eat 40%–1,000% of a ₹25k–₹50k account.
2. **Keep price/trend momentum (`momentum_trend` / `ema_regime`) as your core engine.**
   Pure price-and-volume momentum captured `18.1%–38.3%` CAGR across the full `2016–2023` Discovery window without paying for a single news feed.
3. **Only two safe, practical ways to use "news" in `nse-trader`:**
   - **Feed-free price-action red-flag veto (testable later on a feature branch):** Skipping entries on stocks that suffered a `-3%+` gap-down on `>= 1.5x` volume in the prior 20 days improved `hv_breakout`, `ema_regime`, and `momentum_trend` on ₹50k/3 slots at zero API cost (requires formal Discovery freeze before any Vault test).
   - **Manual 30-second human sanity check at `nse paper approve`:** Since `nse-trader` only queues **1–2 finalist tickets** on occasional evenings, checking free NSE announcements/news right before approving a ticket avoids obvious binary landmines (SEBI raids, fraud probes, sudden promoter exits) without spending ₹1 on APIs or distorting automated signals.
