"""Honest daily portfolio backtest engine with zero lookahead and locked OOS vault."""

from __future__ import annotations

import math
from bisect import bisect_right
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd

from nse_trader.core.costs import apply_slippage, calculate_charges
from nse_trader.core.metrics import (
    PerformanceMetrics,
    compute_cagr_pct,
    compute_performance_metrics,
)
from nse_trader.core.types import (
    DISCOVERY_END,
    DISCOVERY_START,
    VAULT_START,
    CostConfig,
    ExitReason,
    Side,
    Signal,
    SizingConfig,
    SplitMode,
    TradeRecord,
)
from nse_trader.engine.sizer import resolve_effective_limits, size_position
from nse_trader.strategies.protocol import (
    PrecomputedSignals,
    PrecomputedStrategy,
    Strategy,
    TrailingStopStrategy,
)

DEFAULT_LEDGER_PATH = Path("docs") / "RESEARCH_LEDGER.md"


class VaultLockedError(PermissionError):
    """Raised when attempting to evaluate dates >= 2024-01-01 without --unlock-vault."""


@dataclass(frozen=True, slots=True)
class BacktestConfig:
    starting_capital: float = 50_000.0
    max_positions: int = 3
    split: SplitMode = SplitMode.DISCOVERY
    start_date: date = DISCOVERY_START
    end_date: date = DISCOVERY_END
    cost_config: CostConfig = field(default_factory=CostConfig)
    sizing_config: SizingConfig = field(default_factory=SizingConfig)
    unlock_vault: bool = False
    ledger_path: Path = DEFAULT_LEDGER_PATH
    trailing_atr_period: int | None = None
    trailing_atr_mult: float | None = None
    trail_only_in_profit: bool = True
    notes: str = ""


@dataclass(frozen=True, slots=True)
class BacktestResult:
    strategy_id: str
    config: BacktestConfig
    start_date: date
    end_date: date
    starting_capital: float
    final_cash: float
    final_equity: float
    metrics: PerformanceMetrics
    benchmark_cagr_pct: float
    total_slippage_cost: float
    skipped_unaffordable_count: int
    trades: tuple[TradeRecord, ...]
    equity_curve: tuple[tuple[date, float], ...]


@dataclass(slots=True)
class _OpenPosition:
    symbol: str
    strategy_id: str
    entry_date: date
    qty: int
    entry_price: float
    buy_explicit_charges: float
    buy_slippage_cost: float
    initial_stop: float | None
    current_stop: float | None
    highest_close: float
    is_trailing: bool = False


@dataclass(frozen=True, slots=True)
class _PreparedSeries:
    df: pd.DataFrame
    dates: tuple[date, ...]
    date_to_idx: dict[date, int]
    opens: tuple[float, ...]
    highs: tuple[float, ...]
    lows: tuple[float, ...]
    closes: tuple[float, ...]


@dataclass(frozen=True, slots=True)
class PreparedMarket:
    """Sorted, hard-truncated (<= end_date) market data shared across bake-off runs."""

    end_date: date
    series: Mapping[str, _PreparedSeries]
    benchmark: _PreparedSeries | None
    truncated_frames: Mapping[str, pd.DataFrame]
    truncated_benchmark: pd.DataFrame


def prepare_market_data(
    market_data: Mapping[str, pd.DataFrame],
    benchmark: pd.DataFrame,
    end_date: date,
) -> PreparedMarket:
    """Hard-truncate and index all series strictly <= ``end_date`` once for reuse."""
    prepared_series: dict[str, _PreparedSeries] = {}
    truncated_frames: dict[str, pd.DataFrame] = {}
    for sym, frame in sorted(market_data.items()):
        prep = _prepare_series(frame, max_date=end_date)
        if prep is not None:
            prepared_series[sym] = prep
            truncated_frames[sym] = prep.df

    prepared_bench = _prepare_series(benchmark, max_date=end_date)
    truncated_bench = (
        prepared_bench.df
        if prepared_bench is not None
        else pd.DataFrame(
            columns=["open", "high", "low", "close", "volume"],
            index=pd.DatetimeIndex([], name="trade_date"),
            dtype="float64",
        )
    )
    return PreparedMarket(
        end_date=end_date,
        series=prepared_series,
        benchmark=prepared_bench,
        truncated_frames=truncated_frames,
        truncated_benchmark=truncated_bench,
    )


class _AsOfHistoryView(Mapping[str, pd.DataFrame]):
    """Read-only Mapping guaranteeing every DataFrame is strictly sliced to trade_date <= as_of."""

    __slots__ = ("_as_of", "_cache", "_cutoffs", "_series")

    def __init__(
        self,
        series: Mapping[str, _PreparedSeries],
        as_of: date,
    ) -> None:
        self._series = series
        self._as_of = as_of
        self._cutoffs: dict[str, int] = {}
        for sym, prep in series.items():
            cutoff = bisect_right(prep.dates, as_of)
            if cutoff > 0:
                self._cutoffs[sym] = cutoff
        self._cache: dict[str, pd.DataFrame] = {}

    def __getitem__(self, key: str) -> pd.DataFrame:
        cutoff = self._cutoffs[key]
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        sliced = self._series[key].df.iloc[:cutoff]
        self._cache[key] = sliced
        return sliced

    def __iter__(self) -> Iterator[str]:
        return iter(self._cutoffs)

    def __len__(self) -> int:
        return len(self._cutoffs)


def _validate_config(config: BacktestConfig) -> bool:
    """Validate dates, capital, and Locked Vault guardrails. Returns True if vault run."""
    if not math.isfinite(config.starting_capital) or config.starting_capital <= 0.0:
        raise ValueError(f"starting_capital must be > 0, got {config.starting_capital!r}")
    if config.max_positions < 1:
        raise ValueError(f"max_positions must be >= 1, got {config.max_positions!r}")
    if config.start_date > config.end_date:
        raise ValueError(
            f"start_date ({config.start_date}) cannot be after end_date ({config.end_date})"
        )

    touches_vault = config.split is SplitMode.VAULT or config.end_date >= VAULT_START
    if config.split is SplitMode.DISCOVERY and config.end_date > DISCOVERY_END:
        raise VaultLockedError(
            f"Discovery split cannot exceed {DISCOVERY_END.isoformat()}; "
            f"got end_date={config.end_date.isoformat()}. "
            "Use --split vault --unlock-vault only after Discovery approval."
        )
    if config.split is SplitMode.VAULT and config.start_date < VAULT_START:
        raise ValueError(
            f"Vault split start_date must be >= {VAULT_START.isoformat()}, "
            f"got {config.start_date.isoformat()}"
        )
    if touches_vault and not config.unlock_vault:
        raise VaultLockedError(
            "Out-of-sample Vault (2024-01-01 to present) is locked. "
            "Pass unlock_vault=True / --unlock-vault only after approving Discovery results."
        )
    return touches_vault


def _prepare_series(df: pd.DataFrame, max_date: date) -> _PreparedSeries | None:
    """Sort, truncate strictly to <= max_date, and pre-index OHLC arrays for O(1) lookup."""
    if df.empty:
        return None
    working = df if df.index.is_monotonic_increasing else df.sort_index()
    idx_dates: list[date] = list(pd.DatetimeIndex(working.index).date)
    cutoff = bisect_right(idx_dates, max_date)
    if cutoff == 0:
        return None

    truncated = working if cutoff == len(working) else working.iloc[:cutoff]
    dates_tuple = tuple(idx_dates[:cutoff])
    date_to_idx = {d: i for i, d in enumerate(dates_tuple)}
    return _PreparedSeries(
        df=truncated,
        dates=dates_tuple,
        date_to_idx=date_to_idx,
        opens=tuple(truncated["open"].to_numpy(dtype="float64").tolist()),
        highs=tuple(truncated["high"].to_numpy(dtype="float64").tolist()),
        lows=tuple(truncated["low"].to_numpy(dtype="float64").tolist()),
        closes=tuple(truncated["close"].to_numpy(dtype="float64").tolist()),
    )


def _compute_atr_from_arrays(
    highs: tuple[float, ...],
    lows: tuple[float, ...],
    closes: tuple[float, ...],
    bar_idx: int,
    period: int,
) -> float | None:
    """Compute simple ATR(period) ending at ``bar_idx`` directly from indexed OHLC tuples."""
    if period < 1 or bar_idx < period:
        return None
    total_tr = 0.0
    for i in range(bar_idx - period + 1, bar_idx + 1):
        h = highs[i]
        lo = lows[i]
        prev_c = closes[i - 1]
        tr = max(h - lo, abs(h - prev_c), abs(lo - prev_c))
        total_tr += tr
    atr_val = total_tr / float(period)
    if not math.isfinite(atr_val) or atr_val <= 0.0:
        return None
    return atr_val


def compute_benchmark_cagr_pct(
    benchmark: pd.DataFrame,
    start_date: date,
    end_date: date,
) -> float:
    """Compute NIFTY 50 Buy-and-Hold CAGR (%) over the exact trading dates in [start, end]."""
    prep = _prepare_series(benchmark, max_date=end_date)
    if prep is None:
        return 0.0
    in_window = [
        (d, prep.closes[i])
        for i, d in enumerate(prep.dates)
        if start_date <= d <= end_date
    ]
    if len(in_window) < 2:
        return 0.0
    first_date, first_close = in_window[0]
    last_date, last_close = in_window[-1]
    return compute_cagr_pct(first_close, last_close, first_date, last_date)


def _append_vault_ledger_entry(result: BacktestResult) -> None:
    """Append a permanent record of every unlocked Vault run to docs/RESEARCH_LEDGER.md."""
    ledger_path = result.config.ledger_path
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    if not ledger_path.exists():
        header = (
            "# `nse-trader` — Research Ledger (Append-Only)\n\n"
            "| Timestamp (UTC) | Split | Strategy | Date Range | Capital (INR) | Max Pos "
            "| CAGR % | NIFTY 50 CAGR % | Max DD % | Sharpe | Trades | Win Rate % "
            "| Net PnL (INR) | Notes |\n"
            "|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|\n"
        )
        ledger_path.write_text(header, encoding="utf-8")

    ts = datetime.now(tz=UTC).replace(microsecond=0).isoformat()
    m = result.metrics
    notes = result.config.notes.replace("|", "/").strip() or "Unlocked vault evaluation"
    row = (
        f"| {ts} | {result.config.split.value} | `{result.strategy_id}` "
        f"| {result.start_date.isoformat()}..{result.end_date.isoformat()} "
        f"| {result.starting_capital:,.0f} | {result.config.max_positions} "
        f"| {m.cagr_pct:.2f} | {result.benchmark_cagr_pct:.2f} "
        f"| {m.max_drawdown_pct:.2f} | {m.sharpe:.2f} | {m.total_trades} "
        f"| {m.win_rate_pct:.1f} | {m.net_pnl:,.2f} | {notes} |\n"
    )
    with ledger_path.open("a", encoding="utf-8") as fh:
        fh.write(row)


def _build_simulation_calendar(
    prepared_market: Mapping[str, _PreparedSeries],
    prepared_benchmark: _PreparedSeries | None,
    start_date: date,
    end_date: date,
) -> tuple[date, ...]:
    if prepared_benchmark is not None:
        bench_dates = tuple(
            d for d in prepared_benchmark.dates if start_date <= d <= end_date
        )
        if bench_dates:
            return bench_dates

    union_dates: set[date] = set()
    for prep in prepared_market.values():
        for d in prep.dates:
            if start_date <= d <= end_date:
                union_dates.add(d)
    return tuple(sorted(union_dates))


def run_backtest(
    strategy: Strategy,
    market_data: Mapping[str, pd.DataFrame],
    benchmark: pd.DataFrame,
    config: BacktestConfig | None = None,
    *,
    prepared: PreparedMarket | None = None,
    precomputed: PrecomputedSignals | None = None,
) -> BacktestResult:
    """Run an honest daily portfolio simulation with zero lookahead and exact NSE costs.

    Execution rules:
    1. Day T signals are generated strictly from history sliced to ``trade_date <= T``.
    2. Pending Day T-1 exits and gap-down stops execute on Day T ``open`` first.
       A gap-down open ``<= stop`` fills at ``open - slippage`` (``ExitReason.GAP_STOP``).
    3. Pending Day T-1 buys execute on Day T ``open + slippage`` ranked by ``rank_score``
       descending, sized in whole shares without ever overspending slot budget or cash.
    4. Intraday stops evaluate Day T ``low <= stop`` after open (fills at ``stop - slippage``
       as ``INITIAL_STOP`` or ``TRAILING_STOP``).
    5. Trailing stops ratchet upward post-close using only data ``<= T`` and never move down.
    6. Remaining positions close on the final session's close (``ExitReason.END_OF_TEST``)
       so cash conservation holds identically: ``starting_capital + sum(net_pnl) == final_cash``.
    """
    cfg = config if config is not None else BacktestConfig()
    is_vault_run = _validate_config(cfg)

    # Hard-truncate all input frames at cfg.end_date so post-window bars never exist in memory.
    prep_ctx = (
        prepared
        if (prepared is not None and prepared.end_date == cfg.end_date)
        else prepare_market_data(market_data, benchmark, cfg.end_date)
    )
    prepared_market = prep_ctx.series
    prepared_bench = prep_ctx.benchmark

    fast_signals = precomputed
    if fast_signals is None and isinstance(strategy, PrecomputedStrategy):
        fast_signals = strategy.precompute_signals(
            prep_ctx.truncated_frames,
            prep_ctx.truncated_benchmark,
        )
    sim_dates = _build_simulation_calendar(
        prepared_market=prepared_market,
        prepared_benchmark=prepared_bench,
        start_date=cfg.start_date,
        end_date=cfg.end_date,
    )

    if not sim_dates:
        empty_metrics = compute_performance_metrics([], [])
        empty_result = BacktestResult(
            strategy_id=strategy.strategy_id,
            config=cfg,
            start_date=cfg.start_date,
            end_date=cfg.end_date,
            starting_capital=cfg.starting_capital,
            final_cash=cfg.starting_capital,
            final_equity=cfg.starting_capital,
            metrics=empty_metrics,
            benchmark_cagr_pct=0.0,
            total_slippage_cost=0.0,
            skipped_unaffordable_count=0,
            trades=(),
            equity_curve=(),
        )
        if is_vault_run:
            _append_vault_ledger_entry(empty_result)
        return empty_result

    cost_cfg = cfg.cost_config
    cash = float(cfg.starting_capital)
    open_positions: dict[str, _OpenPosition] = {}
    pending_sells: dict[str, Signal] = {}
    pending_buys: list[Signal] = []
    last_known_close: dict[str, float] = {}
    trades: list[TradeRecord] = []
    equity_curve: list[tuple[date, float]] = []
    total_slippage_cost = 0.0
    skipped_unaffordable = 0

    def close_position(
        pos: _OpenPosition,
        exit_date: date,
        raw_exit_price: float,
        reason: ExitReason,
    ) -> None:
        nonlocal cash, total_slippage_cost
        exit_price = apply_slippage(raw_exit_price, Side.SELL, cost_cfg.slippage_bps)
        sell_charges = calculate_charges(Side.SELL, pos.qty, raw_exit_price, cost_cfg)
        cash += float(pos.qty) * exit_price - sell_charges.explicit_charges

        gross_pnl = float(pos.qty) * (exit_price - pos.entry_price)
        explicit_total = pos.buy_explicit_charges + sell_charges.explicit_charges
        net_pnl = gross_pnl - explicit_total
        entry_outlay = float(pos.qty) * pos.entry_price + pos.buy_explicit_charges
        return_pct = (net_pnl / entry_outlay * 100.0) if entry_outlay > 0.0 else 0.0
        holding_days = (exit_date - pos.entry_date).days

        total_slippage_cost += pos.buy_slippage_cost + sell_charges.slippage_cost
        trades.append(
            TradeRecord(
                strategy_id=pos.strategy_id,
                symbol=pos.symbol,
                entry_date=pos.entry_date,
                exit_date=exit_date,
                qty=pos.qty,
                entry_price=pos.entry_price,
                exit_price=exit_price,
                gross_pnl=gross_pnl,
                total_charges=explicit_total,
                net_pnl=net_pnl,
                return_pct=return_pct,
                holding_days=holding_days,
                exit_reason=reason,
            )
        )
        del open_positions[pos.symbol]

    # Seed last_known_close with bars prior to sim_dates[0] if warm-up history exists.
    first_sim_date = sim_dates[0]
    for sym, series in prepared_market.items():
        prior_idx = bisect_right(series.dates, first_sim_date) - 1
        if prior_idx >= 0 and series.dates[prior_idx] < first_sim_date:
            last_known_close[sym] = series.closes[prior_idx]

    last_idx = len(sim_dates) - 1
    for day_idx, today in enumerate(sim_dates):
        # ------------------------------------------------------------------
        # Phase 1A: Open-of-day Gap-Down Stops & Pending Sell Signals
        # ------------------------------------------------------------------
        for sym in list(open_positions):
            pos = open_positions[sym]
            prep = prepared_market.get(sym)
            if prep is None:
                continue
            bar_idx = prep.date_to_idx.get(today)
            if bar_idx is None:
                continue

            open_price = prep.opens[bar_idx]
            if pos.current_stop is not None and open_price <= pos.current_stop:
                close_position(pos, today, open_price, ExitReason.GAP_STOP)
                pending_sells.pop(sym, None)
            elif sym in pending_sells:
                close_position(pos, today, open_price, ExitReason.SIGNAL)
                pending_sells.pop(sym, None)

        # Discard stale pending sells for symbols not held anymore.
        for sym in list(pending_sells):
            if sym not in open_positions:
                pending_sells.pop(sym, None)

        # ------------------------------------------------------------------
        # Phase 1B: Open-of-day Pending Buy Signals (ranked, whole-share)
        # ------------------------------------------------------------------
        if pending_buys:
            mtm_open = 0.0
            for sym, pos in open_positions.items():
                prep = prepared_market.get(sym)
                bar_idx = prep.date_to_idx.get(today) if prep is not None else None
                ref_p = (
                    prep.opens[bar_idx]
                    if (prep is not None and bar_idx is not None)
                    else last_known_close.get(sym, pos.entry_price)
                )
                mtm_open += float(pos.qty) * ref_p
            total_equity_open = cash + mtm_open
            eff_max_positions, _, _ = resolve_effective_limits(
                total_equity=total_equity_open,
                max_positions=cfg.max_positions,
                sizing_cfg=cfg.sizing_config,
            )
            open_slots = eff_max_positions - len(open_positions)
            if open_slots > 0:
                for sig in pending_buys:
                    if open_slots <= 0:
                        break
                    if sig.symbol in open_positions:
                        continue
                    prep = prepared_market.get(sig.symbol)
                    if prep is None:
                        continue
                    bar_idx = prep.date_to_idx.get(today)
                    if bar_idx is None:
                        continue

                    raw_open = prep.opens[bar_idx]
                    if prep.highs[bar_idx] <= prep.lows[bar_idx]:
                        # Circuit-locked zero-range bar (no realistic ask liquidity at open).
                        continue
                    if sig.stop_price is not None and raw_open <= sig.stop_price:
                        # Overnight gap already invalidated protective stop -> skip broken entry.
                        continue

                    sizing = size_position(
                        total_equity=total_equity_open,
                        available_cash=cash,
                        max_positions=cfg.max_positions,
                        raw_price=raw_open,
                        cost_cfg=cost_cfg,
                        sizing_cfg=cfg.sizing_config,
                        stop_price=sig.stop_price,
                    )
                    if sizing.qty < 1:
                        skipped_unaffordable += 1
                        continue

                    entry_price = apply_slippage(raw_open, Side.BUY, cost_cfg.slippage_bps)
                    buy_charges = calculate_charges(Side.BUY, sizing.qty, raw_open, cost_cfg)
                    outlay = float(sizing.qty) * entry_price + buy_charges.explicit_charges
                    if outlay > cash + 1e-9:
                        raise RuntimeError(
                            f"Cash conservation violated on {sig.symbol} {today}: "
                            f"outlay={outlay:.6f} > cash={cash:.6f}"
                        )
                    cash = max(0.0, cash - outlay)
                    open_positions[sig.symbol] = _OpenPosition(
                        symbol=sig.symbol,
                        strategy_id=sig.strategy_id,
                        entry_date=today,
                        qty=sizing.qty,
                        entry_price=entry_price,
                        buy_explicit_charges=buy_charges.explicit_charges,
                        buy_slippage_cost=buy_charges.slippage_cost,
                        initial_stop=sig.stop_price,
                        current_stop=sig.stop_price,
                        highest_close=raw_open,
                        is_trailing=False,
                    )
                    open_slots -= 1
            pending_buys.clear()

        # ------------------------------------------------------------------
        # Phase 2: Intraday Session Stops (bar.low <= current_stop)
        # ------------------------------------------------------------------
        for sym in list(open_positions):
            pos = open_positions[sym]
            if pos.current_stop is None:
                continue
            prep = prepared_market.get(sym)
            if prep is None:
                continue
            bar_idx = prep.date_to_idx.get(today)
            if bar_idx is None:
                continue

            if prep.lows[bar_idx] <= pos.current_stop:
                reason = (
                    ExitReason.TRAILING_STOP if pos.is_trailing else ExitReason.INITIAL_STOP
                )
                close_position(pos, today, pos.current_stop, reason)

        # ------------------------------------------------------------------
        # Phase 3A: Update End-of-Day Closes
        # ------------------------------------------------------------------
        for sym, series in prepared_market.items():
            bar_idx = series.date_to_idx.get(today)
            if bar_idx is not None:
                last_known_close[sym] = series.closes[bar_idx]

        # On the final day, liquidate remaining positions at close for exact cash reconciliation.
        if day_idx == last_idx:
            for sym in list(open_positions):
                pos = open_positions[sym]
                final_close = last_known_close.get(sym, pos.entry_price)
                close_position(pos, today, final_close, ExitReason.END_OF_TEST)
            equity_curve.append((today, cash))
            continue

        # Mark-to-market EOD equity
        eod_holdings_value = sum(
            float(pos.qty) * last_known_close.get(sym, pos.entry_price)
            for sym, pos in open_positions.items()
        )
        equity_curve.append((today, cash + eod_holdings_value))

        # ------------------------------------------------------------------
        # Phase 3B: Strictly-Sliced Views (<= today) for Trailing Stops & Signals
        # ------------------------------------------------------------------
        if fast_signals is not None:
            # Fast strictly-causal path: O(1) lookup for trailing stops and daily signals.
            for sym, pos in open_positions.items():
                prep = prepared_market.get(sym)
                if prep is None:
                    continue
                bar_idx = prep.date_to_idx.get(today)
                if bar_idx is None:
                    continue

                today_close = prep.closes[bar_idx]
                if pos.entry_date == today:
                    pos.highest_close = today_close
                else:
                    pos.highest_close = max(pos.highest_close, today_close)

                candidate_stop: float | None = None
                if fast_signals.trailing_stop_atr_mult is not None:
                    if today_close > pos.entry_price:
                        atr_map = fast_signals.trailing_atr_by_symbol.get(sym)
                        atr_val = atr_map.get(today) if atr_map is not None else None
                        if atr_val is not None:
                            cand = pos.highest_close - fast_signals.trailing_stop_atr_mult * atr_val
                            if cand > 0.0:
                                candidate_stop = cand
                elif (
                    cfg.trailing_atr_period is not None
                    and cfg.trailing_atr_mult is not None
                    and (not cfg.trail_only_in_profit or today_close > pos.entry_price)
                ):
                    atr_val = _compute_atr_from_arrays(
                        prep.highs, prep.lows, prep.closes, bar_idx, cfg.trailing_atr_period
                    )
                    if atr_val is not None:
                        candidate_stop = pos.highest_close - cfg.trailing_atr_mult * atr_val
                elif isinstance(strategy, TrailingStopStrategy):
                    candidate_stop = strategy.compute_trailing_stop(
                        as_of=today,
                        symbol=sym,
                        entry_price=pos.entry_price,
                        highest_close=pos.highest_close,
                        current_stop=pos.current_stop,
                        symbol_history=prep.df.iloc[: bar_idx + 1],
                    )

                if (
                    candidate_stop is not None
                    and math.isfinite(candidate_stop)
                    and candidate_stop > 0.0
                    and (pos.current_stop is None or candidate_stop > pos.current_stop)
                ):
                    pos.current_stop = candidate_stop
                    if pos.initial_stop is None or candidate_stop > pos.initial_stop:
                        pos.is_trailing = True

            day_sells = fast_signals.sell_signals_by_date.get(today)
            if day_sells and open_positions:
                for sym in open_positions:
                    sell_sig = day_sells.get(sym)
                    if sell_sig is not None:
                        if sell_sig.trade_date > today:
                            raise RuntimeError(
                                f"Lookahead violation: signal {sell_sig} > as_of ({today})"
                            )
                        pending_sells[sym] = sell_sig

            day_buys = fast_signals.buy_signals_by_date.get(today)
            if day_buys:
                fast_buys: list[Signal] = []
                for sig in day_buys:
                    if sig.trade_date > today:
                        raise RuntimeError(
                            f"Lookahead violation: signal {sig} has trade_date > as_of ({today})"
                        )
                    if sig.symbol not in open_positions:
                        fast_buys.append(sig)
                pending_buys = fast_buys
            else:
                pending_buys = []
            continue

        history_as_of = _AsOfHistoryView(prepared_market, as_of=today)
        if prepared_bench is not None:
            bench_cutoff = bisect_right(prepared_bench.dates, today)
            benchmark_as_of = prepared_bench.df.iloc[:bench_cutoff]
        else:
            benchmark_as_of = pd.DataFrame(
                columns=["open", "high", "low", "close", "volume"],
                index=pd.DatetimeIndex([], name="trade_date"),
                dtype="float64",
            )

        # Update trailing stops post-close (ratchets upward only, takes effect on Day T+1)
        for sym, pos in open_positions.items():
            prep = prepared_market.get(sym)
            if prep is None:
                continue
            bar_idx = prep.date_to_idx.get(today)
            if bar_idx is None:
                continue

            today_close = prep.closes[bar_idx]
            if pos.entry_date == today:
                pos.highest_close = today_close
            else:
                pos.highest_close = max(pos.highest_close, today_close)

            candidate_stop = None
            if isinstance(strategy, TrailingStopStrategy):
                sym_hist = history_as_of[sym]
                candidate_stop = strategy.compute_trailing_stop(
                    as_of=today,
                    symbol=sym,
                    entry_price=pos.entry_price,
                    highest_close=pos.highest_close,
                    current_stop=pos.current_stop,
                    symbol_history=sym_hist,
                )
            elif (
                cfg.trailing_atr_period is not None
                and cfg.trailing_atr_mult is not None
                and (not cfg.trail_only_in_profit or today_close > pos.entry_price)
            ):
                atr_val = _compute_atr_from_arrays(
                    prep.highs, prep.lows, prep.closes, bar_idx, cfg.trailing_atr_period
                )
                if atr_val is not None:
                    candidate_stop = pos.highest_close - cfg.trailing_atr_mult * atr_val

            if (
                candidate_stop is not None
                and math.isfinite(candidate_stop)
                and candidate_stop > 0.0
                and (pos.current_stop is None or candidate_stop > pos.current_stop)
            ):
                pos.current_stop = candidate_stop
                if pos.initial_stop is None or candidate_stop > pos.initial_stop:
                    pos.is_trailing = True

        # Generate Day T post-close signals for Day T+1 open execution
        signals: Sequence[Signal] = strategy.generate_signals(
            as_of=today,
            history=history_as_of,
            benchmark=benchmark_as_of,
            open_positions=frozenset(open_positions),
        )
        next_buys: list[Signal] = []
        for sig in signals:
            if sig.trade_date > today:
                raise RuntimeError(
                    f"Lookahead violation: signal {sig} has trade_date > as_of ({today})"
                )
            if sig.side is Side.SELL and sig.symbol in open_positions:
                pending_sells[sig.symbol] = sig
            elif sig.side is Side.BUY and sig.symbol not in open_positions:
                next_buys.append(sig)

        next_buys.sort(key=lambda s: (-s.rank_score, s.symbol))
        pending_buys = next_buys

    metrics = compute_performance_metrics(equity_curve, trades)
    bench_cagr = compute_benchmark_cagr_pct(
        benchmark=benchmark,
        start_date=sim_dates[0],
        end_date=sim_dates[-1],
    )
    final_equity = equity_curve[-1][1] if equity_curve else cash

    result = BacktestResult(
        strategy_id=strategy.strategy_id,
        config=cfg,
        start_date=sim_dates[0],
        end_date=sim_dates[-1],
        starting_capital=cfg.starting_capital,
        final_cash=cash,
        final_equity=final_equity,
        metrics=metrics,
        benchmark_cagr_pct=bench_cagr,
        total_slippage_cost=total_slippage_cost,
        skipped_unaffordable_count=skipped_unaffordable,
        trades=tuple(trades),
        equity_curve=tuple(equity_curve),
    )

    if is_vault_run:
        _append_vault_ledger_entry(result)

    return result
