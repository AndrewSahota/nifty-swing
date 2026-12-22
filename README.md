# nse-trader

Daily swing trading research, backtesting, and paper-execution platform for **Indian NSE cash equities** (NIFTY 200 universe).

Built with a strict, clean-room Python architecture: honest multi-year backtesting first, a daily post-close signal scanner and SQLite paper portfolio second, and a broker protocol ready for future Phase 2 live execution.

## Key Features

- **NIFTY 200 Daily Swing Backtester (`1d`)**: Long-only delivery swing strategies (`hv_breakout`, `hv_trend`, `ema_crossover`, `momentum_trend`) evaluated against a `^NSEI` benchmark with realistic Indian delivery transaction costs and whole-share integer sizing.
- **Zero-Lookahead & Architecture Invariants**: Automated enforcement in `tests/test_architecture.py` guarantees next-day Open+slippage fills, gap-down stop handling (Open evaluated before Low), single cost-math kernel (`core/costs.py`), single SQLite boundary (`storage/db.py`), one-way layer imports, and no silent exception swallowing.
- **Locked Out-of-Sample Vault**: Discovery window (`2016-01-01` to `2023-12-31`) is separated from the locked vault (`2024-01-01` to present), which refuses execution without `--unlock-vault` and appends every evaluation permanently to `docs/RESEARCH_LEDGER.md`.
- **SQLite Paper-Execution Engine**: Local WAL-backed SQLite store (`nse_trader.db`) powering idempotent order tickets, cash/position persistence, daily post-close scanning (`nse scan`), and optional 30-minute intraday stop/trailing-stop watching (`nse watch`) with Discord webhook alerts.
- **Lean Remote Ops**: `ops/deploy_nse_trader.sh` and `ops/sync_nse_trader.ps1` deploy the package and systemd timers to a Linux VM using environment variables (`NSE_TRADER_VPS_HOST`, `NSE_TRADER_VPS_USER`, `NSE_TRADER_SSH_KEY`).

## Quickstart

Requires **Python 3.11+**.

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

### Quality Gates

```bash
ruff check src tests
mypy --strict src
pytest tests/ -q
```

### CLI Overview

```bash
nse sync --db data/nse_trader.db --rolling-days 450
nse backtest --db data/nse_trader.db --strategy hv_trend
nse scan --db data/nse_trader.db --strategy hv_trend --capital 50000 --max-positions 3
nse paper status --db data/nse_trader.db --capital 50000
```

See [ARCHITECTURE.md](ARCHITECTURE.md) for the full design specification, layer boundaries, cost math, and strategy protocols, and [docs/RESEARCH_LEDGER.md](docs/RESEARCH_LEDGER.md) for recorded out-of-sample evaluations.

## Disclaimer

This software is for educational and research purposes only. It runs in paper-trading mode with no live broker credentials or real-money order placement.
