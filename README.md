# nifty-swing

A daily swing trading backtester, post-close NIFTY 200 scanner, and local SQLite paper-trading engine for Indian equities.

## Why I built this

Most retail backtests look great on paper only because they quietly cheat: filling orders on the same bar that triggered the signal, ignoring Indian delivery brokerage/STT/slippage, or endlessly tweaking parameters on the same data until the equity curve looks nice.

I built `nifty-swing` to force honesty into my own research: realistic INR 25k-50k retail sizing (whole shares only), automated tests that fail if lookahead bias slips in, and a locked 2024-2026 out-of-sample vault that stays closed until a strategy is finalized on 2016-2023 data.

## What it does

- **Backtests daily swing ideas on NIFTY 200** (`hv_breakout`, `hv_trend`, `momentum_trend`, `ema_crossover`, `ema_regime`) against NIFTY 50 (`^NSEI`) with Indian delivery costs built in.
- **Guards against lookahead in CI**: `tests/test_architecture.py` enforces next-day Open fills with slippage, gap-down stops at Open, a single cost kernel, and one-way module imports.
- **Locks out-of-sample data**: the 2024-2026 vault refuses to run without `--unlock-vault` and appends every run permanently to `docs/RESEARCH_LEDGER.md`.
- **Runs paper trades locally**: stores positions, cash, and order tickets in a WAL-mode SQLite database (`nse_trader.db`), with a 15% drawdown kill switch, Discord alerts, and lightweight Linux `systemd` deployment scripts (`ops/`).

## Quick start

Requires Python 3.11+.

```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\Activate.ps1
pip install -e ".[dev]"

# Sync market data, run a backtest, and scan for post-close signals
nse sync --db data/nse_trader.db --rolling-days 450
nse backtest --db data/nse_trader.db --strategy hv_trend
nse scan --db data/nse_trader.db --strategy hv_trend --capital 50000 --max-positions 3
nse paper status --db data/nse_trader.db --capital 50000
```

Run checks:

```bash
ruff check src tests
mypy --strict src
pytest tests/ -q
```

## Deep dive & disclaimer

For layer boundaries, cost formulas, and recorded out-of-sample runs, see [ARCHITECTURE.md](ARCHITECTURE.md) and [docs/RESEARCH_LEDGER.md](docs/RESEARCH_LEDGER.md).

This project is strictly for research and paper trading. It does not include broker credentials or place real-money orders.
