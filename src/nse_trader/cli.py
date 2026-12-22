"""Command-line entrypoint for nse-trader."""

from __future__ import annotations

import argparse
import logging
import statistics
import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pandas as pd

# Import strategies package so built-in strategies register themselves.
import nse_trader.strategies  # noqa: F401
from nse_trader.brokers.paper import (
    DEFAULT_DRAWDOWN_KILL_SWITCH_PCT,
    PaperBroker,
    build_tickets_from_signals,
)
from nse_trader.core.costs import apply_slippage, calculate_charges
from nse_trader.core.types import (
    DISCOVERY_END,
    DISCOVERY_START,
    VAULT_START,
    CostConfig,
    MarketId,
    OrderTicket,
    Side,
    SizingConfig,
    SizingMode,
    SplitMode,
)
from nse_trader.data.universe import BENCHMARK_SYMBOL, UniverseEntry, get_nifty200_universe
from nse_trader.data.yahoo_feed import (
    IntradayQuote,
    SyncSummary,
    fetch_intraday_quotes,
    sync_universe,
)
from nse_trader.engine.backtester import (
    BacktestConfig,
    BacktestResult,
    VaultLockedError,
    prepare_market_data,
    run_backtest,
)
from nse_trader.engine.report import format_bakeoff_markdown, write_bakeoff_report
from nse_trader.engine.stop_monitor import StopCheckOutcome, evaluate_position_stop
from nse_trader.notifications.discord import (
    COLOR_AMBER,
    COLOR_BLUE,
    COLOR_GREEN,
    COLOR_RED,
    resolve_discord_webhook,
    send_discord_embed,
)
from nse_trader.storage.db import (
    DEFAULT_DB_PATH,
    BacktestRunRecord,
    Database,
    PaperPositionStop,
    SymbolCoverage,
)
from nse_trader.strategies.protocol import (
    PrecomputedSignals,
    PrecomputedStrategy,
    get_strategy,
    list_strategies,
)


def _parse_iso_date(raw: str) -> date:
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"Invalid ISO date {raw!r}; expected YYYY-MM-DD") from exc


def format_coverage_report(
    summary: SyncSummary,
    coverage: dict[str, SymbolCoverage],
) -> str:
    """Format a human-readable sync and NIFTY 200 database coverage summary."""
    lines: list[str] = [
        "=== NSE Sync Summary ===",
        f"Requested symbols : {summary.total_requested}",
        f"Synced / updated  : {summary.symbols_synced}",
        f"Already up-to-date: {summary.symbols_up_to_date}",
        f"Skipped           : {summary.symbols_skipped}",
        f"Bars written      : {summary.total_bars_written:,}",
        f"Corrupt rows drop : {summary.total_dropped_rows}",
        "",
        "=== Database Coverage ===",
    ]

    bench = coverage.get(BENCHMARK_SYMBOL)
    if bench is not None:
        lines.append(
            f"Benchmark ({BENCHMARK_SYMBOL}): {bench.bar_count:,} bars "
            f"({bench.min_date.isoformat()} -> {bench.max_date.isoformat()})"
        )
    else:
        lines.append(f"Benchmark ({BENCHMARK_SYMBOL}): MISSING")

    equities = [cov for sym, cov in coverage.items() if sym != BENCHMARK_SYMBOL]
    if equities:
        counts = [c.bar_count for c in equities]
        earliest = min(c.min_date for c in equities)
        latest = max(c.max_date for c in equities)
        full_discovery = sum(
            1
            for c in equities
            if c.min_date <= date(2016, 1, 15) and c.max_date >= date(2023, 12, 20)
        )
        any_discovery = sum(1 for c in equities if c.min_date <= DISCOVERY_END)
        has_vault = sum(1 for c in equities if c.max_date >= VAULT_START)
        median_bars = int(statistics.median(counts))

        lines.extend(
            [
                f"Equities stored   : {len(equities)} symbols",
                f"Date span         : {earliest.isoformat()} -> {latest.isoformat()}",
                f"Bars / symbol     : min={min(counts):,}, median={median_bars:,}, "
                f"max={max(counts):,}",
                f"Full 2016-2023    : {full_discovery} symbols",
                f"Any Discovery     : {any_discovery} symbols (min_date <= 2023-12-31)",
                f"Has Vault (2024+) : {has_vault} symbols (max_date >= 2024-01-01)",
            ]
        )
    else:
        lines.append("Equities stored   : 0 symbols")

    if summary.skipped_details:
        lines.append("")
        lines.append(f"Skipped symbols ({len(summary.skipped_details)}):")
        for sym, reason in summary.skipped_details:
            lines.append(f"  - {sym}: {reason}")

    return "\n".join(lines)


def _cmd_sync(args: argparse.Namespace) -> int:
    entries: tuple[UniverseEntry, ...]
    if args.symbols:
        raw_syms = [s.strip() for s in str(args.symbols).split(",") if s.strip()]
        entries = tuple(
            UniverseEntry(
                symbol=s,
                market=MarketId.NSE_EQ,
                is_benchmark=(s == BENCHMARK_SYMBOL),
            )
            for s in raw_syms
        )
    else:
        entries = get_nifty200_universe(include_benchmark=True)

    effective_end: date = args.end if args.end is not None else date.today()
    rolling_days: int | None = args.rolling_days
    effective_start: date = args.start
    if rolling_days is not None:
        if rolling_days < 60:
            raise ValueError(f"--rolling-days must be >= 60, got {rolling_days!r}")
        effective_start = effective_end - timedelta(days=rolling_days)

    pruned_rows = 0
    with Database(Path(args.db)) as db:
        summary = sync_universe(
            db=db,
            entries=entries,
            start_date=effective_start,
            end_date=effective_end,
            full_refresh=bool(args.full),
            min_bars=int(args.min_bars),
            batch_size=int(args.batch_size),
        )
        if rolling_days is not None:
            prune_cutoff = effective_start - timedelta(days=30)
            pruned_rows = db.prune_bars_before(prune_cutoff)
        coverage = db.get_symbol_coverage()

    print(format_coverage_report(summary, coverage))
    if rolling_days is not None:
        print(f"Rolling window    : {rolling_days} days (pruned {pruned_rows:,} old rows)")
    return 0


def _load_market_frames(
    db: Database,
    load_start: date,
    load_end: date,
) -> tuple[dict[str, pd.DataFrame], pd.DataFrame]:
    all_frames = db.get_all_bars_dataframes(start_date=load_start, end_date=load_end)
    benchmark = all_frames.pop(
        BENCHMARK_SYMBOL,
        pd.DataFrame(
            columns=["open", "high", "low", "close", "volume"],
            index=pd.DatetimeIndex([], name="trade_date"),
            dtype="float64",
        ),
    )
    return all_frames, benchmark


def _parse_profiles(args: argparse.Namespace) -> list[tuple[float, int]]:
    if args.profiles:
        parsed: list[tuple[float, int]] = []
        for token in str(args.profiles).split(","):
            item = token.strip()
            if not item:
                continue
            parts = item.split(":")
            if len(parts) != 2:
                raise ValueError(f"Invalid profile {item!r}; expected CAPITAL:MAX_POSITIONS")
            parsed.append((float(parts[0]), int(parts[1])))
        if not parsed:
            raise ValueError("--profiles must specify at least one CAPITAL:MAX_POSITIONS pair")
        return parsed
    return [(float(args.capital), int(args.max_positions))]


def _parse_sizing_specs(
    raw: str | None,
    *,
    default_max_pos_pct: float,
    default_min_ticket_pct: float,
) -> list[tuple[SizingConfig, int | None]]:
    """Parse comma-separated sizing specs like ``equal_slot,rank_waterfall@5,atr_risk:1.5@5``."""
    if not raw:
        return [(SizingConfig(mode=SizingMode.EQUAL_SLOT), None)]

    specs: list[tuple[SizingConfig, int | None]] = []
    for token in raw.split(","):
        item = token.strip()
        if not item:
            continue
        max_pos_override: int | None = None
        if "@" in item:
            item, pos_str = item.split("@", 1)
            max_pos_override = int(pos_str.strip())

        param_str: str | None = None
        if ":" in item:
            mode_str, param_str = item.split(":", 1)
        else:
            mode_str = item

        mode = SizingMode(mode_str.strip())
        if mode in {SizingMode.EQUAL_SLOT, SizingMode.TIERED_WATERFALL}:
            cfg = SizingConfig(mode=mode)
        elif mode is SizingMode.RANK_WATERFALL:
            cap_pct = float(param_str) if param_str is not None else default_max_pos_pct
            cfg = SizingConfig(
                mode=mode,
                max_position_pct=cap_pct,
                min_ticket_pct=default_min_ticket_pct,
            )
        else:
            risk_pct = float(param_str) if param_str is not None else 1.5
            cfg = SizingConfig(
                mode=mode,
                max_position_pct=default_max_pos_pct,
                min_ticket_pct=default_min_ticket_pct,
                risk_per_trade_pct=risk_pct,
            )
        specs.append((cfg, max_pos_override))

    if not specs:
        raise ValueError("--sizing-modes must specify at least one sizing spec")
    return specs


def _cmd_backtest(args: argparse.Namespace) -> int:
    split = SplitMode(str(args.split))
    start_dt: date = (
        args.start
        if args.start is not None
        else (DISCOVERY_START if split is SplitMode.DISCOVERY else VAULT_START)
    )
    end_dt: date = (
        args.end
        if args.end is not None
        else (DISCOVERY_END if split is SplitMode.DISCOVERY else date.today())
    )
    unlock_vault = bool(args.unlock_vault)

    # Fail-closed vault check before loading any 2024+ data from SQLite.
    if (split is SplitMode.VAULT or end_dt >= VAULT_START) and not unlock_vault:
        raise VaultLockedError(
            "Out-of-sample Vault (2024-01-01 to present) is locked. "
            "Pass --unlock-vault only after explicitly approving Discovery results."
        )

    strategy_ids = [s.strip() for s in str(args.strategies).split(",") if s.strip()]
    if not strategy_ids:
        raise ValueError(f"No strategies specified. Available: {', '.join(list_strategies())}")

    profiles = _parse_profiles(args)
    sizing_specs = _parse_sizing_specs(
        args.sizing_modes,
        default_max_pos_pct=float(args.max_position_pct),
        default_min_ticket_pct=float(args.min_ticket_pct),
    )
    cost_cfg = CostConfig(dp_charge_sell_inr=float(args.dp_charge))
    warmup_start = start_dt - timedelta(days=400)

    results: list[BacktestResult] = []
    with Database(Path(args.db)) as db:
        market_data, benchmark = _load_market_frames(db, load_start=warmup_start, load_end=end_dt)
        if benchmark.empty or not market_data:
            raise RuntimeError(
                f"No market data found in {args.db} for {start_dt}..{end_dt}. Run `nse sync` first."
            )

        prepared = prepare_market_data(market_data, benchmark, end_dt)
        precomputed_cache: dict[str, PrecomputedSignals | None] = {}
        for strat_id in strategy_ids:
            strat_obj = get_strategy(strat_id)
            if isinstance(strat_obj, PrecomputedStrategy):
                precomputed_cache[strat_id] = strat_obj.precompute_signals(
                    prepared.truncated_frames,
                    prepared.truncated_benchmark,
                )
            else:
                precomputed_cache[strat_id] = None

        for capital, max_pos in profiles:
            for strat_id in strategy_ids:
                for sizing_cfg, max_pos_override in sizing_specs:
                    effective_max_pos = (
                        max_pos_override if max_pos_override is not None else max_pos
                    )
                    strategy = get_strategy(strat_id)
                    cfg = BacktestConfig(
                        starting_capital=capital,
                        max_positions=effective_max_pos,
                        split=split,
                        start_date=start_dt,
                        end_date=end_dt,
                        cost_config=cost_cfg,
                        sizing_config=sizing_cfg,
                        unlock_vault=unlock_vault,
                        notes=str(args.notes or ""),
                    )
                    res = run_backtest(
                        strategy=strategy,
                        market_data=market_data,
                        benchmark=benchmark,
                        config=cfg,
                        prepared=prepared,
                        precomputed=precomputed_cache.get(strat_id),
                    )
                    results.append(res)

                    now_iso = datetime.now(tz=UTC).replace(microsecond=0).isoformat()
                    db.save_backtest_run(
                        BacktestRunRecord(
                            run_id=uuid.uuid4().hex[:12],
                            strategy_id=res.strategy_id,
                            split=split,
                            start_date=res.start_date,
                            end_date=res.end_date,
                            starting_capital=res.starting_capital,
                            max_positions=cfg.max_positions,
                            cagr_pct=res.metrics.cagr_pct,
                            max_drawdown_pct=res.metrics.max_drawdown_pct,
                            sharpe=res.metrics.sharpe,
                            total_trades=res.metrics.total_trades,
                            win_rate_pct=res.metrics.win_rate_pct,
                            net_pnl=res.metrics.net_pnl,
                            benchmark_cagr_pct=res.benchmark_cagr_pct,
                            created_at=now_iso,
                        )
                    )

    span_label = f"{start_dt.year}-{end_dt.year}"
    title = (
        f"NSE Trader - Discovery Bake-Off ({span_label})"
        if split is SplitMode.DISCOVERY
        else f"NSE Trader - Locked Vault Out-of-Sample Report ({span_label})"
    )
    report_md = format_bakeoff_markdown(results, title=title)
    if args.report:
        out_path = write_bakeoff_report(results, Path(args.report), title=title)
        print(f"Wrote Markdown report to {out_path}")
    print(report_md)
    return 0


def _resolve_position_stop(
    broker: PaperBroker,
    symbol: str,
    fallback_strategy: str,
    fallback_price: float,
    as_of: date,
) -> PaperPositionStop:
    existing = broker.get_position_stop(symbol)
    if existing is not None:
        return existing

    # Graceful backfill for legacy open fills created before paper_position_stops existed.
    buy_fills = [f for f in broker.get_fills() if f.symbol == symbol and f.side is Side.BUY]
    if buy_fills:
        latest = buy_fills[-1]
        order = broker.get_tickets()
        matching = [t for t in order if t.idempotency_key == latest.idempotency_key]
        strat_id = matching[0].strategy_id if matching else fallback_strategy
        init_stop = matching[0].stop_price if matching else None
        return broker.ensure_position_stop(
            symbol=symbol,
            strategy_id=strat_id,
            entry_date=latest.fill_date,
            entry_price=latest.fill_price,
            initial_stop=init_stop,
        )

    return broker.ensure_position_stop(
        symbol=symbol,
        strategy_id=fallback_strategy,
        entry_date=as_of,
        entry_price=fallback_price,
        initial_stop=None,
    )


def _evaluate_positions_stops(
    *,
    broker: PaperBroker,
    positions: dict[str, int],
    observations: dict[str, tuple[date, float, float, float, float]],
    histories: dict[str, pd.DataFrame],
    fallback_strategy: str,
    dry_run: bool,
) -> tuple[list[StopCheckOutcome], list[OrderTicket]]:
    outcomes: list[StopCheckOutcome] = []
    stop_tickets: list[OrderTicket] = []

    for sym in sorted(positions):
        obs = observations.get(sym)
        if obs is None:
            continue
        obs_date, day_open, day_high, day_low, day_last = obs
        stop_rec = _resolve_position_stop(
            broker=broker,
            symbol=sym,
            fallback_strategy=fallback_strategy,
            fallback_price=day_last,
            as_of=obs_date,
        )
        strategy = get_strategy(stop_rec.strategy_id)
        hist = histories.get(sym, pd.DataFrame())
        outcome = evaluate_position_stop(
            stop_record=stop_rec,
            as_of=obs_date,
            day_open=day_open,
            day_high=day_high,
            day_low=day_low,
            day_last=day_last,
            symbol_history=hist,
            strategy=strategy,
        )
        outcomes.append(outcome)

        if outcome.stop_triggered and outcome.prev_stop is not None:
            exit_ref = (
                outcome.trigger_price if outcome.trigger_price is not None else outcome.day_last
            )
            ticket = broker.queue_stop_exit_ticket(
                strategy_id=stop_rec.strategy_id,
                trade_date=obs_date,
                symbol=sym,
                reference_price=exit_ref,
                active_stop=outcome.prev_stop,
                reason=outcome.trigger_reason,
                dry_run=dry_run,
            )
            if ticket is not None:
                stop_tickets.append(ticket)
        elif not dry_run and (outcome.stop_ratcheted or outcome.new_high > outcome.prev_high):
            broker.update_position_stop(
                sym,
                highest_price=outcome.new_high,
                active_stop=outcome.new_stop,
            )

    return outcomes, stop_tickets


def _cmd_scan(args: argparse.Namespace) -> int:
    strategy = get_strategy(str(args.strategy))
    dry_run = bool(args.dry_run)
    with Database(Path(args.db)) as db:
        as_of: date | None = args.as_of
        if as_of is None:
            as_of = db.get_latest_trade_date(BENCHMARK_SYMBOL)
        if as_of is None:
            raise RuntimeError(f"No synced benchmark data in {args.db}. Run `nse sync` first.")

        warmup_start = as_of - timedelta(days=400)
        market_data, benchmark = _load_market_frames(db, load_start=warmup_start, load_end=as_of)
        if benchmark.empty or not market_data:
            raise RuntimeError(f"No bars available up to {as_of.isoformat()} in {args.db}.")

        broker = PaperBroker(
            db=db,
            starting_capital=float(args.capital),
            drawdown_kill_switch_pct=float(args.kill_switch_pct),
        )
        expired_count = 0 if dry_run else broker.expire_stale_buy_tickets(as_of)
        positions = broker.get_positions()

        ref_prices = {
            sym: float(df["close"].iloc[-1])
            for sym, df in market_data.items()
            if not df.empty
        }

        daily_observations: dict[str, tuple[date, float, float, float, float]] = {}
        for sym in positions:
            df = market_data.get(sym)
            if df is None or df.empty:
                continue
            row = df.iloc[-1]
            bar_dt = pd.Timestamp(df.index[-1]).date()
            daily_observations[sym] = (
                bar_dt,
                float(row["open"]),
                float(row["high"]),
                float(row["low"]),
                float(row["close"]),
            )

        stop_outcomes, stop_tickets = _evaluate_positions_stops(
            broker=broker,
            positions=positions,
            observations=daily_observations,
            histories=market_data,
            fallback_strategy=strategy.strategy_id,
            dry_run=dry_run,
        )

        ks_status = broker.evaluate_kill_switch(ref_prices)
        signals = strategy.generate_signals(
            as_of=as_of,
            history=market_data,
            benchmark=benchmark,
            open_positions=frozenset(positions),
        )
        sizing_cfg = SizingConfig(
            mode=SizingMode(str(args.sizing_mode)),
            max_position_pct=float(args.max_position_pct),
            min_ticket_pct=float(args.min_ticket_pct),
            risk_per_trade_pct=float(args.risk_pct),
        )
        tickets = build_tickets_from_signals(
            signals=signals,
            reference_prices=ref_prices,
            max_positions=int(args.max_positions),
            broker=broker,
            sizing_cfg=sizing_cfg,
        )

        queued = tickets if dry_run else broker.queue_tickets(tickets)
        all_tickets = (*stop_tickets, *tickets)
        all_new_count = len(stop_tickets) + len(queued)

        bench_close = float(benchmark["close"].iloc[-1])
        bench_sma200 = (
            float(benchmark["close"].iloc[-200:].mean()) if len(benchmark) >= 200 else None
        )
        regime = (
            "BULLISH (^NSEI > 200-SMA)"
            if (bench_sma200 is not None and bench_close > bench_sma200)
            else "BEARISH / WARMUP (^NSEI <= 200-SMA)"
        )

    mode_tag = "DRY-RUN (not persisted)" if dry_run else "QUEUED IN SQLITE"
    ks_label = (
        f"TRIPPED ({ks_status.reason})"
        if ks_status.active
        else f"ARMED (DD {ks_status.drawdown_pct:.2f}% / {ks_status.limit_pct:.1f}% limit)"
    )
    print(f"=== Daily Post-Close Scan [{mode_tag}] ===")
    print(f"Strategy       : {strategy.strategy_id}")
    print(f"As-of close    : {as_of.isoformat()}")
    if bench_sma200 is not None:
        print(f"Market regime  : {regime} ({bench_close:,.2f} vs {bench_sma200:,.2f})")
    else:
        print(f"Market regime  : {regime}")
    print(f"Kill switch    : {ks_label}")
    if expired_count > 0:
        print(f"Stale expired  : {expired_count} prior-day pending BUY ticket(s)")
    print(f"Stops checked  : {len(stop_outcomes)} open position(s)")
    for out in stop_outcomes:
        if out.stop_triggered:
            print(f"  [STOP HIT] {out.symbol}: {out.trigger_reason}")
        elif out.stop_ratcheted and out.new_stop is not None:
            prev_s = f"{out.prev_stop:,.2f}" if out.prev_stop is not None else "none"
            print(f"  [TRAIL UP] {out.symbol}: stop {prev_s} -> {out.new_stop:,.2f}")
    print(f"Signals found  : {len(signals)}")
    print(f"Actionable     : {len(all_tickets)} ticket(s) ({all_new_count} new)")

    if all_tickets:
        print("")
        print(
            "| Side | Symbol | Qty | Ref Close | Init/Active Stop | Idempotency Key | Reason |"
        )
        print("|---|---|---:|---:|---:|---|---|")
        for t in all_tickets:
            stop_str = f"{t.stop_price:,.2f}" if t.stop_price is not None else "-"
            print(
                f"| {t.side.value} | {t.symbol} | {t.qty} | {t.reference_price:,.2f} "
                f"| {stop_str} | `{t.idempotency_key}` | {t.reason} |"
            )

    webhook = resolve_discord_webhook(getattr(args, "discord_webhook", None))
    if webhook is not None and not dry_run:
        with Database(Path(args.db)) as db:
            broker_after = PaperBroker(
                db=db,
                starting_capital=float(args.capital),
                drawdown_kill_switch_pct=float(args.kill_switch_pct),
            )
            starting_cap = broker_after.get_starting_capital()
            cash_after = broker_after.get_cash()
            pos_after = broker_after.get_positions()
            stops_after = broker_after.get_position_stops()
            holdings_val = sum(
                float(qty) * ref_prices.get(sym, 0.0) for sym, qty in pos_after.items()
            )
            total_eq = cash_after + holdings_val
            pnl = total_eq - starting_cap
            pnl_pct = (pnl / starting_cap * 100.0) if starting_cap > 0.0 else 0.0

        pos_lines_dc: list[str] = []
        for sym, qty in sorted(pos_after.items()):
            px = ref_prices.get(sym, 0.0)
            s_rec = stops_after.get(sym)
            if s_rec is not None and s_rec.active_stop is not None and px > 0.0:
                cush = ((px - s_rec.active_stop) / px) * 100.0
                pos_lines_dc.append(
                    f"`{sym}` x{qty} @ ₹{px:,.2f} (stop ₹{s_rec.active_stop:,.2f}, {cush:+.1f}%)"
                )
            else:
                pos_lines_dc.append(f"`{sym}` x{qty} @ ₹{px:,.2f}")

        ticket_lines_dc = [
            f"**{t.side.value}** `{t.symbol}` x{t.qty} @ ₹{t.reference_price:,.2f}"
            + (f" (stop ₹{t.stop_price:,.2f})" if t.stop_price is not None else "")
            for t in all_tickets
        ]
        color = (
            COLOR_RED
            if ks_status.active
            else (COLOR_GREEN if "BULLISH" in regime else COLOR_AMBER)
        )
        fields: list[tuple[str, str, bool]] = [
            ("Market Regime", regime, True),
            ("Total Equity", f"₹{total_eq:,.2f} ({pnl:+,.2f} / {pnl_pct:+.2f}%)", True),
            ("Kill Switch", ks_label, False),
            (
                f"Open Positions ({len(pos_after)})",
                "\n".join(pos_lines_dc) if pos_lines_dc else "(none)",
                False,
            ),
            (
                f"Actionable Tickets ({len(all_tickets)})",
                "\n".join(ticket_lines_dc) if ticket_lines_dc else "(no new signals)",
                False,
            ),
        ]
        sent = send_discord_embed(
            webhook,
            title=f"Daily NSE Scan · {strategy.strategy_id} ({as_of.isoformat()})",
            description=(
                f"Signals found: **{len(signals)}** · "
                f"Cash free: **₹{cash_after:,.2f}** · "
                f"Expired stale: **{expired_count}**"
            ),
            color=color,
            fields=fields,
        )
        print(f"Discord notify : {'sent' if sent else 'failed (see logs)'}")
    return 0


def _auto_fill_pending_tickets(
    *,
    broker: PaperBroker,
    quotes: dict[str, IntradayQuote],
) -> tuple[list[str], list[str]]:
    """Auto-fill next-day pending paper tickets at actual session open + slippage.

    Strictly enforces zero lookahead (``ticket.trade_date < quote.trade_date``),
    skips circuit-locked opens (``high <= low``), and cancels BUYs that gapped open
    at or below their protective stop or exceed remaining cash.
    """
    pending = broker.get_pending_tickets()
    if not pending:
        return [], []

    filled_events: list[str] = []
    skipped_events: list[str] = []
    # Execute SELLs before BUYs so proceeds free cash first (mirrors backtester.py).
    ordered = sorted(
        pending,
        key=lambda t: (0 if t.side is Side.SELL else 1, t.trade_date, t.symbol),
    )

    for ticket in ordered:
        quote = quotes.get(ticket.symbol)
        if quote is None:
            continue
        if quote.trade_date <= ticket.trade_date:
            # Never fill on the same signal close date (zero lookahead).
            continue

        if ticket.side is Side.BUY:
            if quote.high_price <= quote.low_price:
                skipped_events.append(
                    f"SKIP `{ticket.symbol}` BUY: circuit-locked open on {quote.trade_date}"
                )
                continue
            if ticket.stop_price is not None and quote.open_price <= ticket.stop_price:
                broker.cancel_ticket(ticket.idempotency_key)
                skipped_events.append(
                    f"CANCEL `{ticket.symbol}` BUY: gapped open ₹{quote.open_price:,.2f} "
                    f"<= stop ₹{ticket.stop_price:,.2f}"
                )
                continue

        fill_price = apply_slippage(
            quote.open_price,
            ticket.side,
            broker.cost_config.slippage_bps,
        )
        if ticket.side is Side.BUY:
            actual_charges = calculate_charges(
                side=Side.BUY,
                qty=ticket.qty,
                raw_price=fill_price,
                cfg=CostConfig(
                    brokerage_rate=broker.cost_config.brokerage_rate,
                    stt_rate=broker.cost_config.stt_rate,
                    exchange_txn_rate=broker.cost_config.exchange_txn_rate,
                    sebi_rate=broker.cost_config.sebi_rate,
                    stamp_duty_buy_rate=broker.cost_config.stamp_duty_buy_rate,
                    gst_rate=broker.cost_config.gst_rate,
                    dp_charge_sell_inr=broker.cost_config.dp_charge_sell_inr,
                    slippage_bps=0.0,
                ),
            )
            outlay = float(ticket.qty) * fill_price + actual_charges.explicit_charges
            if outlay > broker.get_cash() + 1e-9:
                broker.cancel_ticket(ticket.idempotency_key)
                skipped_events.append(
                    f"CANCEL `{ticket.symbol}` BUY: open gap-up outlay ₹{outlay:,.2f} "
                    f"> cash ₹{broker.get_cash():,.2f}"
                )
                continue

        broker.mark_filled(
            idempotency_key=ticket.idempotency_key,
            fill_date=quote.trade_date,
            fill_price=fill_price,
        )
        filled_events.append(
            f"AUTO-FILL **{ticket.side.value}** `{ticket.symbol}` x{ticket.qty} "
            f"@ ₹{fill_price:,.2f} (open ₹{quote.open_price:,.2f})"
        )

    return filled_events, skipped_events


def _cmd_watch(args: argparse.Namespace) -> int:
    """Fast 30-min market-hours monitor for auto-fills, stops, trailing stops, and kill switch."""
    dry_run = bool(args.dry_run)
    auto_fill = bool(getattr(args, "auto_fill", False))
    notify_always = bool(getattr(args, "notify_always", False))
    webhook = resolve_discord_webhook(getattr(args, "discord_webhook", None))

    auto_filled_events: list[str] = []
    auto_skipped_events: list[str] = []

    with Database(Path(args.db)) as db:
        broker = PaperBroker(
            db=db,
            starting_capital=float(args.capital),
            drawdown_kill_switch_pct=float(args.kill_switch_pct),
        )
        was_ks_active = broker.is_kill_switch_active()
        positions = broker.get_positions()
        pending = broker.get_pending_tickets() if auto_fill else ()
        target_symbols = sorted(set(positions) | {t.symbol for t in pending})

        if not target_symbols:
            ks_status = broker.evaluate_kill_switch({})
            print("=== Intraday Stop & Trailing-Stop Watch ===")
            print("Open positions : 0 (skipping network quote fetch)")
            print(
                f"Kill switch    : {'TRIPPED' if ks_status.active else 'ARMED'} "
                f"(DD {ks_status.drawdown_pct:.2f}% / {ks_status.limit_pct:.1f}% limit)"
            )
            if webhook is not None and notify_always and not dry_run:
                send_discord_embed(
                    webhook,
                    title="Intraday 30m Watch · Idle",
                    description="No open positions or pending tickets to monitor.",
                    color=COLOR_BLUE,
                    fields=[
                        (
                            "Kill Switch",
                            f"{'TRIPPED' if ks_status.active else 'ARMED'} "
                            f"(DD {ks_status.drawdown_pct:.2f}% / {ks_status.limit_pct:.1f}%)",
                            False,
                        )
                    ],
                )
            return 0

        quotes = fetch_intraday_quotes(target_symbols, interval=str(args.interval))

        if auto_fill and not dry_run and pending:
            auto_filled_events, auto_skipped_events = _auto_fill_pending_tickets(
                broker=broker,
                quotes=quotes,
            )
            positions = broker.get_positions()

        observations: dict[str, tuple[date, float, float, float, float]] = {}
        histories: dict[str, pd.DataFrame] = {}
        mark_prices: dict[str, float] = {}

        for sym in sorted(positions):
            quote = quotes.get(sym)
            if quote is not None:
                observations[sym] = (
                    quote.trade_date,
                    quote.open_price,
                    quote.high_price,
                    quote.low_price,
                    quote.last_price,
                )
                mark_prices[sym] = quote.last_price
                load_start = quote.trade_date - timedelta(days=120)
                histories[sym] = db.get_bars_dataframe(
                    sym, start_date=load_start, end_date=quote.trade_date
                )
            else:
                bars = db.get_daily_bars(sym)
                if bars:
                    mark_prices[sym] = bars[-1].close

        stop_outcomes, stop_tickets = _evaluate_positions_stops(
            broker=broker,
            positions=positions,
            observations=observations,
            histories=histories,
            fallback_strategy=str(args.strategy),
            dry_run=dry_run,
        )

        # In auto-fill mode, execute triggered protective stop SELL tickets immediately.
        if auto_fill and not dry_run and stop_tickets:
            for ticket in stop_tickets:
                exit_fill = apply_slippage(
                    ticket.reference_price,
                    Side.SELL,
                    broker.cost_config.slippage_bps,
                )
                broker.mark_filled(
                    idempotency_key=ticket.idempotency_key,
                    fill_date=ticket.trade_date,
                    fill_price=exit_fill,
                )
                auto_filled_events.append(
                    f"AUTO-STOP **SELL** `{ticket.symbol}` x{ticket.qty} "
                    f"@ ₹{exit_fill:,.2f} ({ticket.reason})"
                )
            positions = broker.get_positions()

        ks_status = broker.evaluate_kill_switch(mark_prices)
        ks_just_tripped = ks_status.active and not was_ks_active

    mode_tag = (
        "DRY-RUN"
        if dry_run
        else ("AUTO-PAPER" if auto_fill else "LIVE-PAPER")
    )
    ks_label = (
        f"TRIPPED ({ks_status.reason})"
        if ks_status.active
        else f"ARMED (DD {ks_status.drawdown_pct:.2f}% / {ks_status.limit_pct:.1f}% limit)"
    )
    print(f"=== Intraday Stop & Trailing-Stop Watch [{mode_tag}] ===")
    print(f"Checked symbols: {len(observations)}/{len(positions)} open position(s)")
    print(f"Kill switch    : {ks_label}")

    if auto_filled_events:
        print("\nAuto-Executed Fills:")
        for line in auto_filled_events:
            print(f"  - {line}")
    if auto_skipped_events:
        print("\nAuto-Fill Skips / Cancellations:")
        for line in auto_skipped_events:
            print(f"  - {line}")

    if stop_outcomes:
        print("")
        print("| Symbol | Date | Open | Low | Last | Active Stop | Status |")
        print("|---|---|---:|---:|---:|---:|---|")
        for out in stop_outcomes:
            stop_s = f"{out.new_stop:,.2f}" if out.new_stop is not None else "-"
            if out.stop_triggered:
                status_s = f"STOP HIT ({out.trigger_reason})"
            elif out.stop_ratcheted and out.new_stop is not None:
                prev_s = f"{out.prev_stop:,.2f}" if out.prev_stop is not None else "none"
                status_s = f"TRAIL UP ({prev_s} -> {out.new_stop:,.2f})"
            else:
                status_s = "OK"
            print(
                f"| {out.symbol} | {out.as_of.isoformat()} | {out.day_open:,.2f} "
                f"| {out.day_low:,.2f} | {out.day_last:,.2f} | {stop_s} | {status_s} |"
            )

    if stop_tickets and not auto_fill:
        print(f"\nQueued {len(stop_tickets)} protective SELL ticket(s):")
        for t in stop_tickets:
            print(
                f"  - [SELL] {t.symbol} x{t.qty} @ ref {t.reference_price:,.2f} "
                f"| key={t.idempotency_key}"
            )

    ratchet_events = [
        f"TRAIL UP `{out.symbol}`: stop ₹{out.prev_stop or 0.0:,.2f} -> ₹{out.new_stop:,.2f}"
        for out in stop_outcomes
        if out.stop_ratcheted and out.new_stop is not None
    ]
    stop_hit_events = [
        f"STOP HIT `{out.symbol}`: {out.trigger_reason}"
        for out in stop_outcomes
        if out.stop_triggered
    ]
    has_events = bool(
        auto_filled_events
        or auto_skipped_events
        or ratchet_events
        or stop_hit_events
        or ks_just_tripped
    )

    if webhook is not None and not dry_run and (has_events or notify_always):
        color = (
            COLOR_RED
            if (ks_just_tripped or stop_hit_events)
            else (COLOR_GREEN if (auto_filled_events or ratchet_events) else COLOR_BLUE)
        )
        alert_fields: list[tuple[str, str, bool]] = [
            ("Equity", f"₹{ks_status.current_equity:,.2f}", True),
            ("Kill Switch", ks_label, True),
        ]
        if auto_filled_events:
            alert_fields.append(("Auto-Executed Fills", "\n".join(auto_filled_events), False))
        if stop_hit_events and not auto_fill:
            alert_fields.append(("Stop-Loss Alerts", "\n".join(stop_hit_events), False))
        if ratchet_events:
            alert_fields.append(("Trailing Stops Raised", "\n".join(ratchet_events), False))
        if auto_skipped_events:
            alert_fields.append(("Skipped / Cancelled", "\n".join(auto_skipped_events), False))
        sent = send_discord_embed(
            webhook,
            title=f"Intraday Watch Alert [{mode_tag}]",
            description=f"Checked **{len(observations)}** open position(s).",
            color=color,
            fields=alert_fields,
        )
        print(f"Discord notify : {'sent' if sent else 'failed (see logs)'}")

    return 0


def _cmd_notify_test(args: argparse.Namespace) -> int:
    webhook = resolve_discord_webhook(getattr(args, "discord_webhook", None))
    if webhook is None:
        raise RuntimeError(
            "No Discord webhook configured. Pass --discord-webhook or set NSE_DISCORD_WEBHOOK_URL."
        )
    ok = send_discord_embed(
        webhook,
        title="nse-trader Discord Connected!",
        description=(
            "Your Oracle Cloud daily 3:45 PM scans and 30-min stop alerts will arrive here."
        ),
        color=COLOR_GREEN,
        fields=[
            ("Daily Scan", "Mon-Fri 3:45 PM IST", True),
            ("30m Watch", "Mon-Fri 9:30 AM - 3:30 PM IST", True),
        ],
    )
    if not ok:
        print("Discord test notification FAILED (check webhook URL / network).")
        return 1
    print("Discord test notification sent successfully!")
    return 0


def _cmd_paper_status(args: argparse.Namespace) -> int:
    with Database(Path(args.db)) as db:
        broker = PaperBroker(
            db=db,
            starting_capital=float(args.capital),
            drawdown_kill_switch_pct=float(args.kill_switch_pct),
        )
        starting = broker.get_starting_capital()
        cash = broker.get_cash()
        reserved = broker.get_reserved_buy_cash()
        positions = broker.get_positions()
        stops = broker.get_position_stops()
        pending = broker.get_pending_tickets()
        fills = broker.get_fills()

        mark_prices: dict[str, float] = {}
        holdings_val = 0.0
        pos_lines: list[str] = []
        for sym, qty in sorted(positions.items()):
            bars = db.get_daily_bars(sym)
            last_close = bars[-1].close if bars else 0.0
            if last_close > 0.0:
                mark_prices[sym] = last_close
            mkt_val = float(qty) * last_close
            holdings_val += mkt_val
            stop_rec = stops.get(sym)
            if stop_rec is not None and stop_rec.active_stop is not None and last_close > 0.0:
                cushion_pct = ((last_close - stop_rec.active_stop) / last_close) * 100.0
                stop_info = (
                    f" | entry={stop_rec.entry_price:,.2f}, "
                    f"stop={stop_rec.active_stop:,.2f} ({cushion_pct:+.1f}%)"
                )
            elif stop_rec is not None:
                stop_info = f" | entry={stop_rec.entry_price:,.2f}, stop=none"
            else:
                stop_info = ""
            pos_lines.append(
                f"  - {sym}: {qty} sh @ {last_close:,.2f} = INR {mkt_val:,.2f}{stop_info}"
            )

        ks_status = broker.evaluate_kill_switch(mark_prices)

    total_equity = cash + holdings_val
    pnl = total_equity - starting
    pnl_pct = (pnl / starting * 100.0) if starting > 0.0 else 0.0

    print("=== Paper Portfolio Status ===")
    print(f"Starting capital : INR {starting:,.2f}")
    print(f"Cash available   : INR {cash:,.2f} (reserved for pending buys: INR {reserved:,.2f})")
    print(f"Holdings MTM     : INR {holdings_val:,.2f} ({len(positions)} open position(s))")
    print(f"Total equity     : INR {total_equity:,.2f} ({pnl:+,.2f} / {pnl_pct:+.2f}%)")
    print(
        f"Peak / Drawdown  : INR {ks_status.peak_equity:,.2f} / "
        f"-{ks_status.drawdown_pct:.2f}% (kill switch at -{ks_status.limit_pct:.1f}%)"
    )
    if ks_status.active:
        print(f"Kill switch      : TRIPPED - {ks_status.reason}")
    else:
        print("Kill switch      : ARMED (new buys allowed)")

    if pos_lines:
        print("\nOpen Positions:")
        for line in pos_lines:
            print(line)

    print(f"\nPending Approval Tickets ({len(pending)}):")
    if pending:
        for t in pending:
            stop_s = f", stop={t.stop_price:,.2f}" if t.stop_price is not None else ""
            print(
                f"  - [{t.side.value}] {t.symbol} x{t.qty} @ ref {t.reference_price:,.2f}"
                f"{stop_s} | key={t.idempotency_key}"
            )
    else:
        print("  (none)")

    print(f"\nTotal Recorded Fills: {len(fills)}")
    return 0


def _cmd_paper_reset_kill_switch(args: argparse.Namespace) -> int:
    with Database(Path(args.db)) as db:
        broker = PaperBroker(
            db=db,
            starting_capital=float(args.capital),
            drawdown_kill_switch_pct=float(args.kill_switch_pct),
        )
        mark_prices: dict[str, float] = {}
        for sym in broker.get_positions():
            bars = db.get_daily_bars(sym)
            if bars:
                mark_prices[sym] = bars[-1].close
        status = broker.reset_kill_switch(mark_prices)

    print(
        f"Kill switch reset. Peak equity re-anchored to INR {status.peak_equity:,.2f} "
        f"(limit -{status.limit_pct:.1f}%)."
    )
    return 0


def _cmd_paper_approve(args: argparse.Namespace) -> int:
    fill_dt = args.fill_date if args.fill_date is not None else date.today()
    with Database(Path(args.db)) as db:
        broker = PaperBroker(db=db, starting_capital=float(args.capital))
        broker.mark_filled(
            idempotency_key=str(args.key),
            fill_date=fill_dt,
            fill_price=float(args.fill_price),
        )
        cash = broker.get_cash()
        positions = broker.get_positions()

    print(
        f"Filled {args.key} on {fill_dt.isoformat()} @ INR {float(args.fill_price):,.2f}. "
        f"Cash: INR {cash:,.2f} | Positions: {positions}"
    )
    return 0


def _cmd_paper_cancel(args: argparse.Namespace) -> int:
    with Database(Path(args.db)) as db:
        broker = PaperBroker(db=db, starting_capital=float(args.capital))
        broker.cancel_ticket(str(args.key))
    print(f"Cancelled ticket {args.key}.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="nse",
        description="nse-trader: NSE daily swing trading research, backtesting, and paper broker.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable INFO/WARNING logs during execution.",
    )
    subparsers = parser.add_subparsers(dest="command")

    # ------------------------------------------------------------------
    # nse sync
    # ------------------------------------------------------------------
    sync_parser = subparsers.add_parser(
        "sync",
        help="Download or incrementally update NIFTY 200 + ^NSEI daily bars into SQLite.",
    )
    sync_parser.add_argument(
        "--db",
        default=str(DEFAULT_DB_PATH),
        help=f"Path to SQLite database (default: {DEFAULT_DB_PATH}).",
    )
    sync_parser.add_argument(
        "--start",
        type=_parse_iso_date,
        default=DISCOVERY_START,
        help=f"Earliest sync date YYYY-MM-DD (default: {DISCOVERY_START.isoformat()}).",
    )
    sync_parser.add_argument(
        "--end",
        type=_parse_iso_date,
        default=None,
        help="Latest sync date YYYY-MM-DD (default: today).",
    )
    sync_parser.add_argument(
        "--full",
        action="store_true",
        help="Force full historical re-sync from --start instead of incremental update.",
    )
    sync_parser.add_argument(
        "--symbols",
        default=None,
        help="Optional comma-separated ticker subset (e.g. ^NSEI,RELIANCE.NS,TCS.NS).",
    )
    sync_parser.add_argument(
        "--min-bars",
        type=int,
        default=60,
        help="Minimum valid bars required for initial symbol ingestion (default: 60).",
    )
    sync_parser.add_argument(
        "--batch-size",
        type=int,
        default=25,
        help="Number of tickers downloaded per yfinance batch (default: 25).",
    )
    sync_parser.add_argument(
        "--rolling-days",
        type=int,
        default=None,
        help=(
            "Keep only a lean rolling calendar-day window (e.g. 450 for cloud VM) "
            "and prune older bars."
        ),
    )
    sync_parser.set_defaults(handler=_cmd_sync)

    # ------------------------------------------------------------------
    # nse backtest
    # ------------------------------------------------------------------
    bt_parser = subparsers.add_parser(
        "backtest",
        help="Run Discovery or (explicitly unlocked) Vault portfolio backtest bake-off.",
    )
    bt_parser.add_argument(
        "--db",
        default=str(DEFAULT_DB_PATH),
        help=f"Path to SQLite database (default: {DEFAULT_DB_PATH}).",
    )
    bt_parser.add_argument(
        "--strategies",
        default="hv_breakout,ema_crossover",
        help="Comma-separated strategy IDs (default: hv_breakout,ema_crossover).",
    )
    bt_parser.add_argument(
        "--capital",
        type=float,
        default=50_000.0,
        help="Starting capital in INR (default: 50000).",
    )
    bt_parser.add_argument(
        "--max-positions",
        type=int,
        default=3,
        help="Maximum concurrent positions (default: 3).",
    )
    bt_parser.add_argument(
        "--profiles",
        default=None,
        help="Optional comma-separated CAPITAL:MAX_POS pairs (e.g. 50000:3,25000:2).",
    )
    bt_parser.add_argument(
        "--sizing-modes",
        default=None,
        help=(
            "Comma-separated sizing specs, e.g. "
            "equal_slot,rank_waterfall@5,tiered_waterfall,atr_risk:1.5@5."
        ),
    )
    bt_parser.add_argument(
        "--max-position-pct",
        type=float,
        default=35.0,
        help="Single-stock cap %% of equity for waterfall/atr_risk modes (default: 35.0).",
    )
    bt_parser.add_argument(
        "--min-ticket-pct",
        type=float,
        default=10.0,
        help="Minimum ticket floor %% of equity for waterfall/atr_risk modes (default: 10.0).",
    )
    bt_parser.add_argument(
        "--dp-charge",
        type=float,
        default=0.0,
        help="Optional flat sell DP charge in INR (e.g. 15.93 for CDSL realism; default: 0.0).",
    )
    bt_parser.add_argument(
        "--split",
        choices=[SplitMode.DISCOVERY.value, SplitMode.VAULT.value],
        default=SplitMode.DISCOVERY.value,
        help="Evaluation split: discovery (2016-2023) or vault (2024+).",
    )
    bt_parser.add_argument(
        "--start",
        type=_parse_iso_date,
        default=None,
        help="Override start date YYYY-MM-DD.",
    )
    bt_parser.add_argument(
        "--end",
        type=_parse_iso_date,
        default=None,
        help="Override end date YYYY-MM-DD.",
    )
    bt_parser.add_argument(
        "--unlock-vault",
        action="store_true",
        help="Required to evaluate 2024+ out-of-sample vault (logs to RESEARCH_LEDGER.md).",
    )
    bt_parser.add_argument(
        "--report",
        default=None,
        help="Optional path to write Markdown report (e.g. reports/discovery_bakeoff.md).",
    )
    bt_parser.add_argument(
        "--notes",
        default="",
        help="Optional run note recorded in vault RESEARCH_LEDGER.md.",
    )
    bt_parser.set_defaults(handler=_cmd_backtest)

    # ------------------------------------------------------------------
    # nse scan
    # ------------------------------------------------------------------
    scan_parser = subparsers.add_parser(
        "scan",
        help="Run daily post-close signal scan and queue idempotent paper order tickets.",
    )
    scan_parser.add_argument(
        "--db",
        default=str(DEFAULT_DB_PATH),
        help=f"Path to SQLite database (default: {DEFAULT_DB_PATH}).",
    )
    scan_parser.add_argument(
        "--strategy",
        default="hv_breakout",
        help="Strategy ID to scan (default: hv_breakout).",
    )
    scan_parser.add_argument(
        "--capital",
        type=float,
        default=50_000.0,
        help="Starting paper capital if account is initialized now (default: 50000).",
    )
    scan_parser.add_argument(
        "--max-positions",
        type=int,
        default=3,
        help="Maximum concurrent positions (default: 3).",
    )
    scan_parser.add_argument(
        "--sizing-mode",
        choices=[m.value for m in SizingMode],
        default=SizingMode.EQUAL_SLOT.value,
        help="Position sizing mode (default: equal_slot).",
    )
    scan_parser.add_argument(
        "--max-position-pct",
        type=float,
        default=35.0,
        help="Single-stock cap %% of equity for waterfall/atr_risk modes (default: 35.0).",
    )
    scan_parser.add_argument(
        "--min-ticket-pct",
        type=float,
        default=10.0,
        help="Minimum ticket floor %% of equity for waterfall/atr_risk modes (default: 10.0).",
    )
    scan_parser.add_argument(
        "--risk-pct",
        type=float,
        default=1.5,
        help="Per-trade stop-loss risk %% of equity for atr_risk mode (default: 1.5).",
    )
    scan_parser.add_argument(
        "--as-of",
        type=_parse_iso_date,
        default=None,
        help="Optional scan close date YYYY-MM-DD (default: latest synced ^NSEI date).",
    )
    scan_parser.add_argument(
        "--kill-switch-pct",
        type=float,
        default=DEFAULT_DRAWDOWN_KILL_SWITCH_PCT,
        help=(
            f"Account drawdown kill switch limit %% "
            f"(default: {DEFAULT_DRAWDOWN_KILL_SWITCH_PCT})."
        ),
    )
    scan_parser.add_argument(
        "--discord-webhook",
        default=None,
        help="Optional Discord webhook URL (defaults to NSE_DISCORD_WEBHOOK_URL env var).",
    )
    scan_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print signals and tickets without persisting to paper_orders.",
    )
    scan_parser.set_defaults(handler=_cmd_scan)

    # ------------------------------------------------------------------
    # nse watch (lean 30-min intraday stop & trailing-stop monitor)
    # ------------------------------------------------------------------
    watch_parser = subparsers.add_parser(
        "watch",
        help="Check held positions intraday for auto-fills, stops, trailing ratchets, and KS.",
    )
    watch_parser.add_argument(
        "--db",
        default=str(DEFAULT_DB_PATH),
        help=f"Path to SQLite database (default: {DEFAULT_DB_PATH}).",
    )
    watch_parser.add_argument(
        "--strategy",
        default="hv_breakout",
        help="Fallback strategy ID if a legacy holding lacks stop metadata (default: hv_breakout).",
    )
    watch_parser.add_argument(
        "--capital",
        type=float,
        default=50_000.0,
        help="Starting paper capital if account is initialized now (default: 50000).",
    )
    watch_parser.add_argument(
        "--kill-switch-pct",
        type=float,
        default=DEFAULT_DRAWDOWN_KILL_SWITCH_PCT,
        help=(
            f"Account drawdown kill switch limit %% "
            f"(default: {DEFAULT_DRAWDOWN_KILL_SWITCH_PCT})."
        ),
    )
    watch_parser.add_argument(
        "--interval",
        default="5m",
        help="Yahoo intraday bar interval for held positions (default: 5m).",
    )
    watch_parser.add_argument(
        "--auto-fill",
        action="store_true",
        help="Autonomously fill next-day pending paper tickets and triggered stops.",
    )
    watch_parser.add_argument(
        "--discord-webhook",
        default=None,
        help="Optional Discord webhook URL (defaults to NSE_DISCORD_WEBHOOK_URL env var).",
    )
    watch_parser.add_argument(
        "--notify-always",
        action="store_true",
        help="Send a Discord status embed even when no fill/stop event occurred.",
    )
    watch_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Evaluate stops without persisting trailing updates or SELL tickets.",
    )
    watch_parser.set_defaults(handler=_cmd_watch)

    # ------------------------------------------------------------------
    # nse notify-test
    # ------------------------------------------------------------------
    notify_parser = subparsers.add_parser(
        "notify-test",
        help="Send a test Discord webhook notification.",
    )
    notify_parser.add_argument(
        "--discord-webhook",
        default=None,
        help="Optional Discord webhook URL (defaults to NSE_DISCORD_WEBHOOK_URL env var).",
    )
    notify_parser.set_defaults(handler=_cmd_notify_test)

    # ------------------------------------------------------------------
    # nse paper {status, approve, cancel, reset-kill-switch}
    # ------------------------------------------------------------------
    paper_parser = subparsers.add_parser(
        "paper",
        help="Inspect paper portfolio, pending tickets, and confirm or cancel fills.",
    )
    paper_sub = paper_parser.add_subparsers(dest="paper_command")

    p_status = paper_sub.add_parser(
        "status",
        help="Show paper cash, holdings, stops, and pending orders.",
    )
    p_status.add_argument("--db", default=str(DEFAULT_DB_PATH))
    p_status.add_argument("--capital", type=float, default=50_000.0)
    p_status.add_argument(
        "--kill-switch-pct",
        type=float,
        default=DEFAULT_DRAWDOWN_KILL_SWITCH_PCT,
    )
    p_status.set_defaults(handler=_cmd_paper_status)

    p_approve = paper_sub.add_parser("approve", help="Mark a pending ticket as FILLED.")
    p_approve.add_argument("--db", default=str(DEFAULT_DB_PATH))
    p_approve.add_argument("--capital", type=float, default=50_000.0)
    p_approve.add_argument("--key", required=True, help="Ticket idempotency_key.")
    p_approve.add_argument("--fill-price", type=float, required=True, help="Executed fill price.")
    p_approve.add_argument(
        "--fill-date",
        type=_parse_iso_date,
        default=None,
        help="Fill date YYYY-MM-DD (default: today).",
    )
    p_approve.set_defaults(handler=_cmd_paper_approve)

    p_cancel = paper_sub.add_parser("cancel", help="Cancel a pending order ticket.")
    p_cancel.add_argument("--db", default=str(DEFAULT_DB_PATH))
    p_cancel.add_argument("--capital", type=float, default=50_000.0)
    p_cancel.add_argument("--key", required=True, help="Ticket idempotency_key.")
    p_cancel.set_defaults(handler=_cmd_paper_cancel)

    p_reset_ks = paper_sub.add_parser(
        "reset-kill-switch",
        help="Disarm a tripped drawdown kill switch and re-anchor peak equity.",
    )
    p_reset_ks.add_argument("--db", default=str(DEFAULT_DB_PATH))
    p_reset_ks.add_argument("--capital", type=float, default=50_000.0)
    p_reset_ks.add_argument(
        "--kill-switch-pct",
        type=float,
        default=DEFAULT_DRAWDOWN_KILL_SWITCH_PCT,
    )
    p_reset_ks.set_defaults(handler=_cmd_paper_reset_kill_switch)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )
    handler = getattr(args, "handler", None)
    if handler is None:
        parser.print_help()
        return 0
    return int(handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
