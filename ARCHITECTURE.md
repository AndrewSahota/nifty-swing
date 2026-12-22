# `nse-trader` — Architecture & Build Specification

> **Purpose of this document:** Self-contained design blueprint for building `nse-trader` from scratch in `<repo-root>`. Any coding agent can read this file and implement the system step-by-step without guessing data shapes, boundaries, cost math, or validation rules.

---

## 1. Project Overview & Scope

`nse-trader` is a clean-room Python platform for **daily swing trading on Indian NSE cash equities** (starting with liquid **NIFTY 200** stocks), built with honest multi-year backtesting first, a daily post-close signal scanner + SQLite paper portfolio second, and a clean semi-autonomous execution adapter ready for **Zerodha Kite Connect Personal** in Phase 2.

### Core Decisions (Locked)
- **Workspace Isolation:** Lives in its own standalone repository (`nse-trader`), completely decoupled from external projects or brokers.
- **Market Segment (Phase 1):** NSE Cash Equities (long-only delivery, whole shares, no leverage/F&O). Core types include a `MarketId` enum (`NSE_EQ`, `CRYPTO_SPOT`) so Spot Crypto can be added in Phase 2 without rewriting the engine.
- **Timeframe:** **Daily candles (`1d`)** — swing holding period (days to weeks), scanned once per trading day after the 3:30 PM IST market close. No intraday ticks or 24/7 WebSocket servers required.
- **Capital Profile:** Configurable starting capital, designed around a **₹25,000 – ₹50,000** starter account (default **₹50,000**; backtests run on both ₹25k and ₹50k) with **2–3 max concurrent positions** and whole-share integer sizing.
- **Data Source (Phase 1):** Free split/dividend-adjusted daily OHLCV via `yfinance` (`*.NS` tickers + `^NSEI` benchmark), cached locally in SQLite so historical sync runs once and daily refreshes take seconds.
- **Interface (Phase 1):** Clean Python CLI (`nse sync`, `nse backtest`, `nse scan`, `nse paper`) + readable Markdown reports. Telegram alerts and a Web Approval UI are explicitly deferred until a strategy beats NIFTY 50 in the locked `2024–2026` out-of-sample vault.
- **Execution Path:**
  - **Phase 1:** `PaperBroker` (SQLite-backed paper portfolio + daily order tickets).
  - **Phase 2 (Future):** `ZerodhaKiteAdapter` (Kite Connect Personal: ₹0/mo API, ₹0 delivery brokerage, built-in GTT stop-losses). Note SEBI's April 1, 2026 retail algo rules: orders via API require a whitelisted static IP, daily 2FA OAuth login (naturally semi-autonomous), protected limit orders, and stay under 10 orders/sec (no exchange strategy registration needed for daily swing).

### Explicitly Out of Scope (Phase 1)
- No F&O, short selling, or intraday margin trading.
- No real-money order placement or live broker credentials.
- No Web dashboard, Streamlit app, or Telegram bot until a strategy passes the locked vault.
- No paid market data feeds.

---

## 2. Unbreakable Architecture Invariants

Enforce these with an automated test (`tests/test_architecture.py`):

1. **Zero Lookahead Bias:** Signals computed from Day $T$'s close **never** fill at Day $T$'s close. Entries fill at Day $T+1$'s **Open + slippage**. Stop-losses evaluate Day $T+1$'s **Open first** (gap-down through a stop fills at `open - slippage`, never magically at the stop price), then Day $T+1$'s **Low**.
2. **Single Cost Math Kernel:** All Indian delivery transaction costs and slippage calculations live exclusively in `src/nse_trader/core/costs.py`.
3. **Single SQLite Boundary:** `sqlite3.connect` is allowed **only** in `src/nse_trader/storage/db.py`.
4. **One-Way Layer Dependencies:**
   ```text
   core  <--  storage  <--  data
     ^           ^            ^
     |           |            |
   strategies    +-------- engine <---- brokers <---- cli
   ```
   - `core/` must have **zero** imports from `storage`, `data`, `strategies`, `engine`, `brokers`, or `cli`.
   - `strategies/` may import only `core/` (and `numpy`/`pandas`) — never I/O, SQLite, network, or brokers.
5. **Locked Out-of-Sample Vault:**
   - **Discovery Window:** `2016-01-01` through `2023-12-31` (free to inspect and evaluate).
   - **Locked Vault:** `2024-01-01` through present (blocked by default; requires explicit `--unlock-vault` CLI flag and automatically appends a permanent entry to `docs/RESEARCH_LEDGER.md`).
6. **Whole-Share Cash Conservation:** Share quantity is always an integer (`int(math.floor(alloc / price))`). Never spend more cash than available; if 1 share exceeds a slot's allocation (e.g., ultra-high-priced stocks like `MRF.NS`), skip cleanly without crashing.
7. **Zero Silent Exception Swallowing:** No bare `except Exception: pass/continue/return`.

---

## 3. Repository Layout

```text
<repo-root>\
├── ARCHITECTURE.md            # This document
├── GEMINI.md                  # Concise repo rules, boundaries & PowerShell verify commands
├── pyproject.toml             # Python >=3.11, ruff, mypy --strict, pytest, console script `nse`
├── docs/
│   └── RESEARCH_LEDGER.md     # Append-only log of strategy tests & locked vault evaluations
├── reports/                   # Generated Markdown backtest & bake-off reports
├── data/                      # Local SQLite database (gitignored)
│   └── nse_trader.db
├── src/nse_trader/
│   ├── __init__.py
│   ├── core/
│   │   ├── __init__.py
│   │   ├── types.py           # Frozen, slotted domain dataclasses & enums
│   │   ├── costs.py           # Single Indian equity delivery cost & slippage model
│   │   └── metrics.py         # CAGR, Max DD, Sharpe, Calmar, Win Rate, Profit Factor, Expectancy
│   ├── storage/
│   │   ├── __init__.py
│   │   └── db.py              # SQLite schema & repository (only sqlite3.connect site)
│   ├── data/
│   │   ├── __init__.py
│   │   ├── universe.py        # NIFTY 200 constituent list + ^NSEI benchmark + MarketId metadata
│   │   └── yahoo_feed.py      # yfinance downloader + strict OHLCV sanity validator
│   ├── strategies/
│   │   ├── __init__.py
│   │   ├── protocol.py        # Strategy Protocol + registry
│   │   ├── hv_breakout.py     # Strategy 1: High-Volume Breakout + NIFTY Regime + ATR Trailing Stop
│   │   └── ema_crossover.py   # Strategy 2: 9/21 EMA Crossover (YouTube baseline benchmark)
│   ├── engine/
│   │   ├── __init__.py
│   │   ├── sizer.py           # Whole-share position sizer & cash allocator
│   │   ├── backtester.py      # Daily portfolio simulator (next-open fills, gap stops, vault guard)
│   │   └── report.py          # Markdown bake-off & equity comparison report writer
│   ├── brokers/
│   │   ├── __init__.py
│   │   ├── protocol.py        # BrokerAdapter Protocol (Paper now, Zerodha Kite Personal Phase 2)
│   │   └── paper.py           # SQLite-backed paper portfolio + idempotent daily order tickets
│   └── cli.py                 # Entrypoint: `nse sync`, `nse backtest`, `nse scan`, `nse paper`
└── tests/
    ├── test_architecture.py   # AST checks: layer imports, single sqlite3.connect, no silent except
    ├── test_costs.py          # Exact NSE delivery cost calculations
    ├── test_storage.py        # Upsert idempotency, date slicing, paper order/fill round-trips
    ├── test_backtester.py     # Zero lookahead, gap-down stop fills, whole shares, vault lock
    └── test_strategies.py     # Deterministic unit tests on synthetic OHLCV DataFrames
```

---

## 4. Data Shapes, Cost Model & Public Interfaces

### 4.1 Immutable Core Types (`src/nse_trader/core/types.py`)

Use `@dataclass(frozen=True, slots=True)` everywhere:

```python
from dataclasses import dataclass
from datetime import date
from enum import Enum


class MarketId(str, Enum):
    NSE_EQ = "NSE_EQ"
    CRYPTO_SPOT = "CRYPTO_SPOT"


class Side(str, Enum):
    BUY = "BUY"
    SELL = "SELL"


class SplitMode(str, Enum):
    DISCOVERY = "discovery"   # <= 2023-12-31
    VAULT = "vault"           # >= 2024-01-01 (requires --unlock-vault)


class ExitReason(str, Enum):
    SIGNAL = "signal"
    INITIAL_STOP = "initial_stop"
    TRAILING_STOP = "trailing_stop"
    GAP_STOP = "gap_stop"
    END_OF_TEST = "end_of_test"


@dataclass(frozen=True, slots=True)
class DailyBar:
    symbol: str
    market: MarketId
    trade_date: date
    open: float
    high: float
    low: float
    close: float
    volume: float


@dataclass(frozen=True, slots=True)
class Signal:
    strategy_id: str
    symbol: str
    trade_date: date          # Signal computed after this day's close (executes next trading day)
    side: Side
    stop_price: float | None  # Initial protective stop for BUY signals
    rank_score: float         # Higher = prioritized when multiple signals compete for a slot
    reason: str


@dataclass(frozen=True, slots=True)
class CostConfig:
    brokerage_rate: float = 0.0         # Zerodha/Dhan equity delivery = 0%
    stt_rate: float = 0.001             # 0.10% on buy AND 0.10% on sell (NSE delivery)
    exchange_txn_rate: float = 0.0000322  # NSE txn ~0.00322%
    sebi_rate: float = 0.000001         # ₹10 per crore (0.0001%)
    stamp_duty_buy_rate: float = 0.00015  # 0.015% on buy side only
    gst_rate: float = 0.18              # 18% GST on (brokerage + exchange_txn + sebi)
    dp_charge_sell_inr: float = 0.0     # Optional flat sell DP fee (ignored / 0.0 by default per user preference)
    slippage_bps: float = 15.0          # 0.15% realistic next-open slippage per side


@dataclass(frozen=True, slots=True)
class ChargeBreakdown:
    brokerage: float
    stt: float
    exchange_txn: float
    sebi_fee: float
    stamp_duty: float
    gst: float
    dp_charge: float
    slippage_cost: float

    @property
    def total(self) -> float:
        return (
            self.brokerage
            + self.stt
            + self.exchange_txn
            + self.sebi_fee
            + self.stamp_duty
            + self.gst
            + self.dp_charge
            + self.slippage_cost
        )


@dataclass(frozen=True, slots=True)
class OrderTicket:
    idempotency_key: str      # f"{strategy_id}:{trade_date.isoformat()}:{symbol}:{side.value}"
    strategy_id: str
    trade_date: date
    symbol: str
    side: Side
    qty: int
    reference_price: float    # Day T close (for limit price guidance)
    stop_price: float | None
    status: str               # "PENDING_APPROVAL" | "FILLED" | "CANCELLED"
    reason: str


@dataclass(frozen=True, slots=True)
class TradeRecord:
    strategy_id: str
    symbol: str
    entry_date: date
    exit_date: date
    qty: int
    entry_price: float        # Effective fill price after slippage
    exit_price: float         # Effective fill price after slippage
    gross_pnl: float
    total_charges: float
    net_pnl: float
    return_pct: float
    holding_days: int
    exit_reason: ExitReason
```

### 4.2 Cost Kernel (`src/nse_trader/core/costs.py`)
- Pure functions:
  - `apply_slippage(raw_price: float, side: Side, slippage_bps: float) -> float`
    - `BUY`: `raw_price * (1 + slippage_bps / 10_000)`
    - `SELL`: `raw_price * (1 - slippage_bps / 10_000)`
  - `calculate_charges(side: Side, qty: int, raw_price: float, cfg: CostConfig) -> ChargeBreakdown`
- Note on DP charge: Keep `dp_charge_sell_inr` configurable with default **`0.0`** (user explicitly decided not to fuss over the flat ₹16 DP fee or enforce artificial minimum-trade-size floors for it).

### 4.3 Strategy Protocol (`src/nse_trader/strategies/protocol.py`)
```python
class Strategy(Protocol):
    strategy_id: str

    def generate_signals(
        self,
        as_of: date,
        history: Mapping[str, pd.DataFrame],   # Guaranteed sliced to trade_date <= as_of
        benchmark: pd.DataFrame,               # ^NSEI sliced to trade_date <= as_of
        open_positions: frozenset[str],
    ) -> tuple[Signal, ...]: ...
```

### 4.4 Broker Adapter Protocol (`src/nse_trader/brokers/protocol.py`)
```python
class BrokerAdapter(Protocol):
    def get_cash(self) -> float: ...
    def get_positions(self) -> dict[str, int]: ...
    def queue_tickets(self, tickets: Sequence[OrderTicket]) -> tuple[OrderTicket, ...]: ...
    def mark_filled(self, idempotency_key: str, fill_date: date, fill_price: float) -> None: ...
```
- Phase 1 ships `PaperBroker` backed by SQLite.
- Phase 2 adds `ZerodhaKiteAdapter` implementing this exact protocol (with Kite Connect Personal daily 2FA token check + protected limit orders + GTT stop-loss placement).

### 4.5 SQLite Schema (`src/nse_trader/storage/db.py`)
- `daily_bars(symbol TEXT, market TEXT, trade_date TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL, PRIMARY KEY (symbol, trade_date))`
- `backtest_runs(run_id TEXT PRIMARY KEY, strategy_id TEXT, split TEXT, start_date TEXT, end_date TEXT, starting_capital REAL, max_positions INTEGER, cagr_pct REAL, max_drawdown_pct REAL, sharpe REAL, total_trades INTEGER, win_rate_pct REAL, net_pnl REAL, benchmark_cagr_pct REAL, created_at TEXT)`
- `paper_account(account_id TEXT PRIMARY KEY, starting_capital REAL, cash REAL, updated_at TEXT)`
- `paper_orders(idempotency_key TEXT PRIMARY KEY, strategy_id TEXT, trade_date TEXT, symbol TEXT, side TEXT, qty INTEGER, reference_price REAL, stop_price REAL, status TEXT, reason TEXT, created_at TEXT)`
- `paper_fills(fill_id INTEGER PRIMARY KEY AUTOINCREMENT, idempotency_key TEXT UNIQUE, symbol TEXT, side TEXT, fill_date TEXT, fill_price REAL, qty INTEGER, total_charges REAL)`

---

## 5. First Bake-Off Strategies (Phase 1)

Keep parameters simple, transparent, and un-overfit. Always benchmark against **NIFTY 50 (`^NSEI`) Buy-and-Hold** over the exact same dates.

### Strategy 1: `hv_breakout` (High-Volume Breakout in Uptrend)
- **Market Regime Filter (Protects during crashes):** Only open new long positions when `^NSEI` close > its **200-day SMA** (optional toggleable parameter, default `True`).
- **Entry (evaluated at Day $T$ close, fills Day $T+1$ open):**
  1. Stock close > its **50-day SMA** AND **200-day SMA** (confirmed uptrend).
  2. Stock close breaks above the prior **20-day rolling high** (`close > max(high[T-20:T-1])`).
  3. Day $T$ volume $\ge$ **1.5×** the 20-day average volume (institutional participation).
  4. Rank competing signals by `relative_volume * 60d_return_pct` (highest first).
- **Risk & Exit Management (Cut losers small, let winners run):**
  - **Initial Stop-Loss:** `entry_price - 2.0 * ATR(14)` (computed on Day $T$).
  - **Trailing Stop:** Once in profit, trail stop upward using `max(current_stop, highest_close_since_entry - 2.5 * ATR(14))` (never moves down).
  - **Trend Exit:** Also exit on next open if stock closes below its 50-day SMA (optional, or pure ATR trail — keep clean and explicit in config).

### Strategy 2: `ema_crossover` (YouTube 9/21 EMA Baseline)
- **Entry:** 9-day EMA crosses above 21-day EMA on Day $T$ close (fills Day $T+1$ open). Ranked by 20-day relative volume when slots are limited.
- **Exit:** 9-day EMA crosses back below 21-day EMA on Day $T$ close (fills Day $T+1$ open). No extra filters so it serves as an honest apples-to-apples baseline of the YouTube strategy on 10 years of NSE data.

### Sizing Defaults (`engine/sizer.py`)
- Equal-slot portfolio allocation: `slot_budget = total_equity / max_positions` (capped by available cash).
- Default `max_positions`: **3** for ₹50,000 capital (and **2** for ₹25,000 capital).
- `qty = int(math.floor(usable_cash / buffered_price))` — skip cleanly if `qty < 1`.

---

## 6. Top Failure Modes & Fail-Closed Behavior

| Failure Mode | How It Silently Breaks Results | Fail-Closed Guardrail |
|---|---|---|
| **Lookahead & Gap-Down Stops** | Filling on Day $T$ close or assuming a ₹100 stop fills at ₹100 when price gaps open at ₹92 creates fake profits. | Engine strictly executes Day $T$ signals on Day $T+1$ `open + slippage`. Stops check `open <= stop` first (fills at `open - slippage`), then `low <= stop` (fills at `stop - slippage`). |
| **Dirty `yfinance` Candles** | Occasional `NaN`, `0`, `high < low`, or missing split adjustments corrupt indicators and PnL. | `yahoo_feed.py` validates every bar (`open, high, low, close > 0`, `volume >= 0`, `high >= max(open, close)`, `low <= min(open, close)`, `high >= low`), drops invalid rows with explicit logging, and skips symbols with insufficient history. |
| **Survivorship Bias & Vault Burning** | Today's NIFTY 200 omits past delisted/demoted stocks, inflating 2016–2023 returns; tuning on 2024–2026 invalidates OOS testing. | Every Markdown report includes an explicit survivorship-bias disclaimer alongside NIFTY 50 Buy-and-Hold. Vault (`>= 2024-01-01`) throws a hard error unless `--unlock-vault` is passed, and auto-logs every vault run to `docs/RESEARCH_LEDGER.md`. |
| **Duplicate Daily Orders / Cash Over-Allocation** | Re-running `nse scan` twice on the same evening could double-queue buys or overspend ₹50,000 across simultaneous breakouts. | Deterministic `idempotency_key` primary key in `paper_orders` makes re-runs safe no-ops; sizer reserves cash + estimated charges per queued buy. |

---

## 7. CLI Commands (`src/nse_trader/cli.py`)

```powershell
# 1. Download / incrementally update NIFTY 200 + ^NSEI daily bars into SQLite
.venv\Scripts\nse.exe sync

# 2. Run Discovery backtest bake-off (2016-01-01 to 2023-12-31) at ₹25k and ₹50k
.venv\Scripts\nse.exe backtest --strategies hv_breakout,ema_crossover --capital 50000 --max-positions 3
.venv\Scripts\nse.exe backtest --strategies hv_breakout,ema_crossover --capital 25000 --max-positions 2

# 3. ONLY after locking final parameters: run untouched 2024-2026 vault (logs to docs/RESEARCH_LEDGER.md)
.venv\Scripts\nse.exe backtest --strategies hv_breakout,ema_crossover --capital 50000 --max-positions 3 --split vault --unlock-vault

# 4. Run daily post-close scan (after 3:30 PM IST) and queue paper approval tickets
.venv\Scripts\nse.exe scan --strategy hv_breakout

# 5. Inspect paper portfolio, pending tickets, and mark fills
.venv\Scripts\nse.exe paper status
.venv\Scripts\nse.exe paper approve --key <idempotency_key> --fill-price <price>
```

---

## 8. Step-by-Step Build Sequence & Verification

Implement strictly in this order, verifying each step before moving to the next:

### Step 1 — Repo Scaffold, Core Types, Cost Kernel & Architecture Guardrails
- Create `pyproject.toml`, `GEMINI.md`, `.github/workflows/ci.yml` (`ruff`, `mypy --strict`, `pytest`), `docs/RESEARCH_LEDGER.md`, `.gitignore`, `.venv`.
- Include the user's **Git & PR Workflow** rule in `GEMINI.md`: do feature/fix work on short descriptive branches (`feat/...`, `fix/...`) and open PRs into `main` via `gh pr create` so CI checks run before merge; never override global `git config user.name`/`user.email`.
- Implement `core/types.py`, `core/costs.py`, `core/metrics.py`.
- Implement `tests/test_costs.py` and `tests/test_architecture.py`.
- **Verify:**
  ```powershell
  .venv\Scripts\ruff.exe check src tests
  .venv\Scripts\mypy.exe --strict src
  .venv\Scripts\pytest.exe tests/ -q
  ```

### Step 2 — SQLite Storage & NIFTY 200 `yfinance` Feed (`nse sync`)
- Implement `storage/db.py`, `data/universe.py` (NIFTY 200 `.NS` tickers + `^NSEI`), `data/yahoo_feed.py` (incremental sync + candle sanity validation).
- Add `tests/test_storage.py` (temp SQLite DB, no network in unit tests).
- Wire `nse sync` in `cli.py` and run an initial live sync to verify bar coverage (`2016–2026`).
- **Verify:** `ruff`, `mypy --strict`, `pytest tests/ -q`, plus `nse sync` coverage summary.

### Step 3 — Whole-Share Sizer & Honest Portfolio Backtest Engine
- Implement `engine/sizer.py` and `engine/backtester.py` (next-open entries, gap-aware initial & trailing stops, exact `core/costs.py` charges, strict `trade_date <= as_of` slicing, discovery/vault date lock).
- Add `tests/test_backtester.py` proving:
  1. Modifying bars after Day $T$ never alters Day $T$ signals (zero lookahead).
  2. Gap-down open below stop fills at `open - slippage`, not stop price.
  3. Unaffordable stocks (1 share > slot budget) are skipped cleanly.
  4. Cash + charges are conserved to the paisa.
  5. Vault run refuses to execute without `--unlock-vault`.
- **Verify:** `ruff`, `mypy --strict`, `pytest tests/ -q`.

### Step 4 — Strategies (`hv_breakout`, `ema_crossover`) & Bake-Off Report (`nse backtest`)
- Implement `strategies/protocol.py`, `strategies/hv_breakout.py`, `strategies/ema_crossover.py`, and `engine/report.py`.
- Add `tests/test_strategies.py` using deterministic synthetic OHLCV fixtures.
- Run the **Discovery (`2016–2023`) bake-off** at both **₹50,000 (3 slots)** and **₹25,000 (2 slots)** vs. **NIFTY 50 Buy-and-Hold** and generate `reports/discovery_bakeoff.md`.
- **STOP before touching `--unlock-vault`:** Present the Discovery report to the user for review before evaluating `2024–2026`.

### Step 5 — Paper Broker & Daily Post-Close Scanner (`nse scan`, `nse paper`)
- Implement `brokers/protocol.py` and `brokers/paper.py` (idempotent order tickets, cash/position persistence, manual fill confirmation).
- Wire `nse scan` and `nse paper` CLI subcommands and add unit tests.
- **Verify:** Full `ruff`, `mypy --strict`, `pytest tests/ -q`, and a dry-run `nse scan` on the latest synced NSE close.

---

## 9. Copy-Paste Prompt for a New Agent

If you open `<repo-root>` in a fresh chat, you can paste this directly:

> Read `ARCHITECTURE.md` completely first. Follow its exact folder layout, immutable types, layer boundaries, Indian cost kernel, and zero-lookahead rules. Start by implementing **Step 1** and **Step 2**, running `ruff`, `mypy --strict`, and `pytest` after each step, and stop to show me the synced NIFTY 200 data coverage before moving to Step 3. Do NOT run `--unlock-vault` on `2024–2026` until I explicitly approve the Discovery (`2016–2023`) bake-off results.
