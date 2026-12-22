"""SQLite schema and repository — the sole permitted sqlite3.connect site."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from types import TracebackType

import pandas as pd

from nse_trader.core.types import DailyBar, MarketId, OrderTicket, Side, SplitMode

DEFAULT_DB_PATH = Path("data") / "nse_trader.db"

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS daily_bars (
    symbol TEXT NOT NULL,
    market TEXT NOT NULL,
    trade_date TEXT NOT NULL,
    open REAL NOT NULL,
    high REAL NOT NULL,
    low REAL NOT NULL,
    close REAL NOT NULL,
    volume REAL NOT NULL,
    PRIMARY KEY (symbol, trade_date)
);

CREATE INDEX IF NOT EXISTS idx_daily_bars_trade_date
    ON daily_bars (trade_date);

CREATE TABLE IF NOT EXISTS backtest_runs (
    run_id TEXT PRIMARY KEY,
    strategy_id TEXT NOT NULL,
    split TEXT NOT NULL,
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    starting_capital REAL NOT NULL,
    max_positions INTEGER NOT NULL,
    cagr_pct REAL NOT NULL,
    max_drawdown_pct REAL NOT NULL,
    sharpe REAL NOT NULL,
    total_trades INTEGER NOT NULL,
    win_rate_pct REAL NOT NULL,
    net_pnl REAL NOT NULL,
    benchmark_cagr_pct REAL NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS paper_account (
    account_id TEXT PRIMARY KEY,
    starting_capital REAL NOT NULL,
    cash REAL NOT NULL,
    peak_equity REAL NOT NULL DEFAULT 0.0,
    kill_switch_active INTEGER NOT NULL DEFAULT 0,
    kill_switch_reason TEXT NOT NULL DEFAULT '',
    kill_switch_triggered_at TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS paper_orders (
    idempotency_key TEXT PRIMARY KEY,
    strategy_id TEXT NOT NULL,
    trade_date TEXT NOT NULL,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL,
    qty INTEGER NOT NULL,
    reference_price REAL NOT NULL,
    stop_price REAL,
    status TEXT NOT NULL,
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS paper_fills (
    fill_id INTEGER PRIMARY KEY AUTOINCREMENT,
    idempotency_key TEXT UNIQUE NOT NULL,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL,
    fill_date TEXT NOT NULL,
    fill_price REAL NOT NULL,
    qty INTEGER NOT NULL,
    total_charges REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS paper_position_stops (
    symbol TEXT PRIMARY KEY,
    strategy_id TEXT NOT NULL,
    entry_date TEXT NOT NULL,
    entry_price REAL NOT NULL,
    highest_price REAL NOT NULL,
    initial_stop REAL,
    active_stop REAL,
    updated_at TEXT NOT NULL
);
"""


@dataclass(frozen=True, slots=True)
class SymbolCoverage:
    symbol: str
    market: MarketId
    min_date: date
    max_date: date
    bar_count: int


@dataclass(frozen=True, slots=True)
class BacktestRunRecord:
    run_id: str
    strategy_id: str
    split: SplitMode
    start_date: date
    end_date: date
    starting_capital: float
    max_positions: int
    cagr_pct: float
    max_drawdown_pct: float
    sharpe: float
    total_trades: int
    win_rate_pct: float
    net_pnl: float
    benchmark_cagr_pct: float
    created_at: str


@dataclass(frozen=True, slots=True)
class PaperFillRecord:
    fill_id: int
    idempotency_key: str
    symbol: str
    side: Side
    fill_date: date
    fill_price: float
    qty: int
    total_charges: float


@dataclass(frozen=True, slots=True)
class PaperAccountState:
    account_id: str
    starting_capital: float
    cash: float
    peak_equity: float
    kill_switch_active: bool
    kill_switch_reason: str
    kill_switch_triggered_at: str | None


@dataclass(frozen=True, slots=True)
class PaperPositionStop:
    symbol: str
    strategy_id: str
    entry_date: date
    entry_price: float
    highest_price: float
    initial_stop: float | None
    active_stop: float | None
    updated_at: str


def _utc_now_iso() -> str:
    return datetime.now(tz=UTC).replace(microsecond=0).isoformat()


class Database:
    """SQLite repository owning all persistence for bars, backtests, and paper trading."""

    def __init__(self, db_path: Path | str = DEFAULT_DB_PATH) -> None:
        self._path = Path(db_path)
        if str(self._path) != ":memory:":
            self._path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self._path))
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON;")
        if str(self._path) != ":memory:":
            self._conn.execute("PRAGMA journal_mode = WAL;")
        self._conn.executescript(_SCHEMA_SQL)
        self._migrate_schema()
        self._conn.commit()

    def _migrate_schema(self) -> None:
        """Idempotently add new columns to existing SQLite DBs without losing data."""
        existing_cols = {
            str(row["name"])
            for row in self._conn.execute("PRAGMA table_info(paper_account)").fetchall()
        }
        migrations: tuple[tuple[str, str], ...] = (
            ("peak_equity", "REAL NOT NULL DEFAULT 0.0"),
            ("kill_switch_active", "INTEGER NOT NULL DEFAULT 0"),
            ("kill_switch_reason", "TEXT NOT NULL DEFAULT ''"),
            ("kill_switch_triggered_at", "TEXT"),
        )
        for col_name, col_def in migrations:
            if col_name not in existing_cols:
                self._conn.execute(f"ALTER TABLE paper_account ADD COLUMN {col_name} {col_def}")
        self._conn.execute(
            """
            UPDATE paper_account
            SET peak_equity = CASE
                WHEN cash > starting_capital THEN cash
                ELSE starting_capital
            END
            WHERE peak_equity IS NULL OR peak_equity <= 0.0
            """
        )

    @property
    def path(self) -> Path:
        return self._path

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> Database:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        self.close()

    # ------------------------------------------------------------------
    # Daily OHLCV Bars
    # ------------------------------------------------------------------
    def upsert_daily_bars(self, bars: Sequence[DailyBar]) -> int:
        """Insert or update daily OHLCV bars idempotently. Returns count written."""
        if not bars:
            return 0
        rows = [
            (
                bar.symbol,
                bar.market.value,
                bar.trade_date.isoformat(),
                bar.open,
                bar.high,
                bar.low,
                bar.close,
                bar.volume,
            )
            for bar in bars
        ]
        with self._conn:
            self._conn.executemany(
                """
                INSERT INTO daily_bars (
                    symbol, market, trade_date, open, high, low, close, volume
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(symbol, trade_date) DO UPDATE SET
                    market = excluded.market,
                    open = excluded.open,
                    high = excluded.high,
                    low = excluded.low,
                    close = excluded.close,
                    volume = excluded.volume
                """,
                rows,
            )
        return len(rows)

    def get_daily_bars(
        self,
        symbol: str,
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> tuple[DailyBar, ...]:
        """Fetch ordered daily bars for a symbol within optional inclusive date bounds."""
        clauses = ["symbol = ?"]
        params: list[object] = [symbol]
        if start_date is not None:
            clauses.append("trade_date >= ?")
            params.append(start_date.isoformat())
        if end_date is not None:
            clauses.append("trade_date <= ?")
            params.append(end_date.isoformat())

        where_sql = " AND ".join(clauses)
        cursor = self._conn.execute(
            f"""
            SELECT symbol, market, trade_date, open, high, low, close, volume
            FROM daily_bars
            WHERE {where_sql}
            ORDER BY trade_date ASC
            """,
            params,
        )
        return tuple(
            DailyBar(
                symbol=str(row["symbol"]),
                market=MarketId(str(row["market"])),
                trade_date=date.fromisoformat(str(row["trade_date"])),
                open=float(row["open"]),
                high=float(row["high"]),
                low=float(row["low"]),
                close=float(row["close"]),
                volume=float(row["volume"]),
            )
            for row in cursor.fetchall()
        )

    def get_bars_dataframe(
        self,
        symbol: str,
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> pd.DataFrame:
        """Return OHLCV bars for ``symbol`` as a DataFrame indexed by ``pd.DatetimeIndex``."""
        bars = self.get_daily_bars(symbol, start_date=start_date, end_date=end_date)
        if not bars:
            empty = pd.DataFrame(
                columns=["open", "high", "low", "close", "volume"],
                index=pd.DatetimeIndex([], name="trade_date"),
                dtype="float64",
            )
            return empty
        idx = pd.DatetimeIndex([pd.Timestamp(b.trade_date) for b in bars], name="trade_date")
        return pd.DataFrame(
            {
                "open": [b.open for b in bars],
                "high": [b.high for b in bars],
                "low": [b.low for b in bars],
                "close": [b.close for b in bars],
                "volume": [b.volume for b in bars],
            },
            index=idx,
            dtype="float64",
        )

    def get_all_bars_dataframes(
        self,
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> dict[str, pd.DataFrame]:
        """Bulk-load OHLCV DataFrames for all symbols in one ordered SQLite scan."""
        clauses: list[str] = []
        params: list[object] = []
        if start_date is not None:
            clauses.append("trade_date >= ?")
            params.append(start_date.isoformat())
        if end_date is not None:
            clauses.append("trade_date <= ?")
            params.append(end_date.isoformat())

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        cursor = self._conn.cursor()
        cursor.row_factory = None
        cursor.execute(
            f"""
            SELECT symbol, trade_date, open, high, low, close, volume
            FROM daily_bars
            {where_sql}
            ORDER BY symbol ASC, trade_date ASC
            """,
            params,
        )

        grouped_dates: dict[str, list[str]] = {}
        grouped_o: dict[str, list[float]] = {}
        grouped_h: dict[str, list[float]] = {}
        grouped_l: dict[str, list[float]] = {}
        grouped_c: dict[str, list[float]] = {}
        grouped_v: dict[str, list[float]] = {}

        cur_sym: str | None = None
        d_list: list[str] = []
        o_list: list[float] = []
        h_list: list[float] = []
        l_list: list[float] = []
        c_list: list[float] = []
        v_list: list[float] = []

        for sym_raw, dt_raw, op, hi, lo, cl, vol in cursor:
            sym = str(sym_raw)
            if sym != cur_sym:
                cur_sym = sym
                d_list = grouped_dates.setdefault(sym, [])
                o_list = grouped_o.setdefault(sym, [])
                h_list = grouped_h.setdefault(sym, [])
                l_list = grouped_l.setdefault(sym, [])
                c_list = grouped_c.setdefault(sym, [])
                v_list = grouped_v.setdefault(sym, [])
            d_list.append(str(dt_raw))
            o_list.append(float(op))
            h_list.append(float(hi))
            l_list.append(float(lo))
            c_list.append(float(cl))
            v_list.append(float(vol))

        frames: dict[str, pd.DataFrame] = {}
        for sym, dt_list in grouped_dates.items():
            idx = pd.DatetimeIndex(
                pd.to_datetime(dt_list, format="%Y-%m-%d").astype("datetime64[s]"),
                name="trade_date",
            )
            frames[sym] = pd.DataFrame(
                {
                    "open": grouped_o[sym],
                    "high": grouped_h[sym],
                    "low": grouped_l[sym],
                    "close": grouped_c[sym],
                    "volume": grouped_v[sym],
                },
                index=idx,
                dtype="float64",
            )
        return frames

    def get_latest_trade_date(self, symbol: str) -> date | None:
        row = self._conn.execute(
            "SELECT MAX(trade_date) AS max_dt FROM daily_bars WHERE symbol = ?",
            (symbol,),
        ).fetchone()
        if row is None or row["max_dt"] is None:
            return None
        return date.fromisoformat(str(row["max_dt"]))

    def get_symbol_coverage(self) -> dict[str, SymbolCoverage]:
        """Return date span and bar count per symbol stored in ``daily_bars``."""
        rows = self._conn.execute(
            """
            SELECT
                symbol,
                MAX(market) AS market,
                MIN(trade_date) AS min_dt,
                MAX(trade_date) AS max_dt,
                COUNT(*) AS cnt
            FROM daily_bars
            GROUP BY symbol
            ORDER BY symbol ASC
            """
        ).fetchall()
        coverage: dict[str, SymbolCoverage] = {}
        for row in rows:
            sym = str(row["symbol"])
            coverage[sym] = SymbolCoverage(
                symbol=sym,
                market=MarketId(str(row["market"])),
                min_date=date.fromisoformat(str(row["min_dt"])),
                max_date=date.fromisoformat(str(row["max_dt"])),
                bar_count=int(row["cnt"]),
            )
        return coverage

    def list_symbols(self) -> tuple[str, ...]:
        rows = self._conn.execute(
            "SELECT DISTINCT symbol FROM daily_bars ORDER BY symbol ASC"
        ).fetchall()
        return tuple(str(row["symbol"]) for row in rows)

    def prune_bars_before(self, cutoff_date: date) -> int:
        """Delete daily bars strictly older than ``cutoff_date`` to keep cloud DBs lean."""
        with self._conn:
            cursor = self._conn.execute(
                "DELETE FROM daily_bars WHERE trade_date < ?",
                (cutoff_date.isoformat(),),
            )
            return int(cursor.rowcount)

    # ------------------------------------------------------------------
    # Backtest Runs
    # ------------------------------------------------------------------
    def save_backtest_run(self, record: BacktestRunRecord) -> None:
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO backtest_runs (
                    run_id, strategy_id, split, start_date, end_date,
                    starting_capital, max_positions, cagr_pct, max_drawdown_pct,
                    sharpe, total_trades, win_rate_pct, net_pnl,
                    benchmark_cagr_pct, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id) DO UPDATE SET
                    strategy_id = excluded.strategy_id,
                    split = excluded.split,
                    start_date = excluded.start_date,
                    end_date = excluded.end_date,
                    starting_capital = excluded.starting_capital,
                    max_positions = excluded.max_positions,
                    cagr_pct = excluded.cagr_pct,
                    max_drawdown_pct = excluded.max_drawdown_pct,
                    sharpe = excluded.sharpe,
                    total_trades = excluded.total_trades,
                    win_rate_pct = excluded.win_rate_pct,
                    net_pnl = excluded.net_pnl,
                    benchmark_cagr_pct = excluded.benchmark_cagr_pct,
                    created_at = excluded.created_at
                """,
                (
                    record.run_id,
                    record.strategy_id,
                    record.split.value,
                    record.start_date.isoformat(),
                    record.end_date.isoformat(),
                    record.starting_capital,
                    record.max_positions,
                    record.cagr_pct,
                    record.max_drawdown_pct,
                    record.sharpe,
                    record.total_trades,
                    record.win_rate_pct,
                    record.net_pnl,
                    record.benchmark_cagr_pct,
                    record.created_at,
                ),
            )

    def list_backtest_runs(self) -> tuple[BacktestRunRecord, ...]:
        rows = self._conn.execute(
            "SELECT * FROM backtest_runs ORDER BY created_at DESC, run_id ASC"
        ).fetchall()
        return tuple(
            BacktestRunRecord(
                run_id=str(row["run_id"]),
                strategy_id=str(row["strategy_id"]),
                split=SplitMode(str(row["split"])),
                start_date=date.fromisoformat(str(row["start_date"])),
                end_date=date.fromisoformat(str(row["end_date"])),
                starting_capital=float(row["starting_capital"]),
                max_positions=int(row["max_positions"]),
                cagr_pct=float(row["cagr_pct"]),
                max_drawdown_pct=float(row["max_drawdown_pct"]),
                sharpe=float(row["sharpe"]),
                total_trades=int(row["total_trades"]),
                win_rate_pct=float(row["win_rate_pct"]),
                net_pnl=float(row["net_pnl"]),
                benchmark_cagr_pct=float(row["benchmark_cagr_pct"]),
                created_at=str(row["created_at"]),
            )
            for row in rows
        )

    # ------------------------------------------------------------------
    # Paper Account, Orders & Fills
    # ------------------------------------------------------------------
    def init_paper_account(self, account_id: str, starting_capital: float) -> float:
        """Create the paper account if absent and return its current cash balance."""
        if starting_capital <= 0.0:
            raise ValueError(f"starting_capital must be > 0, got {starting_capital!r}")
        now = _utc_now_iso()
        with self._conn:
            self._conn.execute(
                """
                INSERT OR IGNORE INTO paper_account (
                    account_id, starting_capital, cash, peak_equity,
                    kill_switch_active, kill_switch_reason, kill_switch_triggered_at, updated_at
                )
                VALUES (?, ?, ?, ?, 0, '', NULL, ?)
                """,
                (account_id, starting_capital, starting_capital, starting_capital, now),
            )
        acct = self.get_paper_account(account_id)
        if acct is None:
            raise RuntimeError(f"Failed to initialize paper account {account_id!r}")
        return acct[1]

    def get_paper_account(self, account_id: str) -> tuple[float, float] | None:
        row = self._conn.execute(
            "SELECT starting_capital, cash FROM paper_account WHERE account_id = ?",
            (account_id,),
        ).fetchone()
        if row is None:
            return None
        return (float(row["starting_capital"]), float(row["cash"]))

    def get_paper_account_state(self, account_id: str) -> PaperAccountState | None:
        row = self._conn.execute(
            """
            SELECT account_id, starting_capital, cash, peak_equity,
                   kill_switch_active, kill_switch_reason, kill_switch_triggered_at
            FROM paper_account
            WHERE account_id = ?
            """,
            (account_id,),
        ).fetchone()
        if row is None:
            return None
        triggered_raw = row["kill_switch_triggered_at"]
        return PaperAccountState(
            account_id=str(row["account_id"]),
            starting_capital=float(row["starting_capital"]),
            cash=float(row["cash"]),
            peak_equity=float(row["peak_equity"]),
            kill_switch_active=bool(int(row["kill_switch_active"])),
            kill_switch_reason=str(row["kill_switch_reason"]),
            kill_switch_triggered_at=str(triggered_raw) if triggered_raw is not None else None,
        )

    def update_paper_risk_state(
        self,
        account_id: str,
        *,
        peak_equity: float,
        kill_switch_active: bool,
        kill_switch_reason: str,
        kill_switch_triggered_at: str | None,
    ) -> None:
        now = _utc_now_iso()
        with self._conn:
            cursor = self._conn.execute(
                """
                UPDATE paper_account
                SET peak_equity = ?,
                    kill_switch_active = ?,
                    kill_switch_reason = ?,
                    kill_switch_triggered_at = ?,
                    updated_at = ?
                WHERE account_id = ?
                """,
                (
                    peak_equity,
                    1 if kill_switch_active else 0,
                    kill_switch_reason,
                    kill_switch_triggered_at,
                    now,
                    account_id,
                ),
            )
            if cursor.rowcount == 0:
                raise KeyError(f"Paper account {account_id!r} does not exist")

    def update_paper_cash(self, account_id: str, cash: float) -> None:
        now = _utc_now_iso()
        with self._conn:
            cursor = self._conn.execute(
                "UPDATE paper_account SET cash = ?, updated_at = ? WHERE account_id = ?",
                (cash, now, account_id),
            )
            if cursor.rowcount == 0:
                raise KeyError(f"Paper account {account_id!r} does not exist")

    def insert_paper_orders(self, tickets: Sequence[OrderTicket]) -> tuple[OrderTicket, ...]:
        """Insert order tickets idempotently by idempotency_key. Returns newly inserted tickets."""
        if not tickets:
            return ()
        now = _utc_now_iso()
        inserted: list[OrderTicket] = []
        with self._conn:
            for ticket in tickets:
                cursor = self._conn.execute(
                    """
                    INSERT OR IGNORE INTO paper_orders (
                        idempotency_key, strategy_id, trade_date, symbol, side,
                        qty, reference_price, stop_price, status, reason, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        ticket.idempotency_key,
                        ticket.strategy_id,
                        ticket.trade_date.isoformat(),
                        ticket.symbol,
                        ticket.side.value,
                        ticket.qty,
                        ticket.reference_price,
                        ticket.stop_price,
                        ticket.status,
                        ticket.reason,
                        now,
                    ),
                )
                if cursor.rowcount == 1:
                    inserted.append(ticket)
        return tuple(inserted)

    def get_paper_order(self, idempotency_key: str) -> OrderTicket | None:
        row = self._conn.execute(
            "SELECT * FROM paper_orders WHERE idempotency_key = ?",
            (idempotency_key,),
        ).fetchone()
        if row is None:
            return None
        return self._row_to_order_ticket(row)

    def get_paper_orders(self, status: str | None = None) -> tuple[OrderTicket, ...]:
        if status is None:
            rows = self._conn.execute(
                "SELECT * FROM paper_orders ORDER BY trade_date ASC, idempotency_key ASC"
            ).fetchall()
        else:
            rows = self._conn.execute(
                """
                SELECT * FROM paper_orders
                WHERE status = ?
                ORDER BY trade_date ASC, idempotency_key ASC
                """,
                (status,),
            ).fetchall()
        return tuple(self._row_to_order_ticket(row) for row in rows)

    def update_paper_order_status(self, idempotency_key: str, status: str) -> None:
        with self._conn:
            cursor = self._conn.execute(
                "UPDATE paper_orders SET status = ? WHERE idempotency_key = ?",
                (status, idempotency_key),
            )
            if cursor.rowcount == 0:
                raise KeyError(f"Paper order {idempotency_key!r} does not exist")

    def expire_stale_pending_buy_orders(self, as_of: date) -> int:
        """Mark PENDING_APPROVAL BUY tickets strictly older than ``as_of`` as EXPIRED."""
        with self._conn:
            cursor = self._conn.execute(
                """
                UPDATE paper_orders
                SET status = 'EXPIRED'
                WHERE status = 'PENDING_APPROVAL'
                  AND side = 'BUY'
                  AND trade_date < ?
                """,
                (as_of.isoformat(),),
            )
            return int(cursor.rowcount)

    def record_paper_fill(
        self,
        idempotency_key: str,
        symbol: str,
        side: Side,
        fill_date: date,
        fill_price: float,
        qty: int,
        total_charges: float,
    ) -> PaperFillRecord:
        """Atomically record a fill and mark its order ticket FILLED."""
        if qty <= 0:
            raise ValueError(f"qty must be > 0, got {qty!r}")
        if fill_price <= 0.0:
            raise ValueError(f"fill_price must be > 0, got {fill_price!r}")
        with self._conn:
            cursor = self._conn.execute(
                """
                INSERT INTO paper_fills (
                    idempotency_key, symbol, side, fill_date, fill_price, qty, total_charges
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    idempotency_key,
                    symbol,
                    side.value,
                    fill_date.isoformat(),
                    fill_price,
                    qty,
                    total_charges,
                ),
            )
            self._conn.execute(
                "UPDATE paper_orders SET status = 'FILLED' WHERE idempotency_key = ?",
                (idempotency_key,),
            )
            fill_id = int(cursor.lastrowid or 0)
        return PaperFillRecord(
            fill_id=fill_id,
            idempotency_key=idempotency_key,
            symbol=symbol,
            side=side,
            fill_date=fill_date,
            fill_price=fill_price,
            qty=qty,
            total_charges=total_charges,
        )

    def get_paper_fills(self) -> tuple[PaperFillRecord, ...]:
        rows = self._conn.execute(
            "SELECT * FROM paper_fills ORDER BY fill_date ASC, fill_id ASC"
        ).fetchall()
        return tuple(
            PaperFillRecord(
                fill_id=int(row["fill_id"]),
                idempotency_key=str(row["idempotency_key"]),
                symbol=str(row["symbol"]),
                side=Side(str(row["side"])),
                fill_date=date.fromisoformat(str(row["fill_date"])),
                fill_price=float(row["fill_price"]),
                qty=int(row["qty"]),
                total_charges=float(row["total_charges"]),
            )
            for row in rows
        )

    def get_paper_positions(self) -> dict[str, int]:
        """Compute current net whole-share positions from recorded paper fills."""
        rows = self._conn.execute(
            """
            SELECT
                symbol,
                SUM(CASE WHEN side = 'BUY' THEN qty ELSE -qty END) AS net_qty
            FROM paper_fills
            GROUP BY symbol
            HAVING net_qty != 0
            ORDER BY symbol ASC
            """
        ).fetchall()
        return {str(row["symbol"]): int(row["net_qty"]) for row in rows}

    def upsert_paper_position_stop(self, record: PaperPositionStop) -> None:
        """Insert or update tracked initial/trailing stop state for an open paper position."""
        now = record.updated_at or _utc_now_iso()
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO paper_position_stops (
                    symbol, strategy_id, entry_date, entry_price,
                    highest_price, initial_stop, active_stop, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(symbol) DO UPDATE SET
                    strategy_id = excluded.strategy_id,
                    entry_date = excluded.entry_date,
                    entry_price = excluded.entry_price,
                    highest_price = excluded.highest_price,
                    initial_stop = excluded.initial_stop,
                    active_stop = excluded.active_stop,
                    updated_at = excluded.updated_at
                """,
                (
                    record.symbol,
                    record.strategy_id,
                    record.entry_date.isoformat(),
                    record.entry_price,
                    record.highest_price,
                    record.initial_stop,
                    record.active_stop,
                    now,
                ),
            )

    def get_paper_position_stop(self, symbol: str) -> PaperPositionStop | None:
        row = self._conn.execute(
            "SELECT * FROM paper_position_stops WHERE symbol = ?",
            (symbol,),
        ).fetchone()
        if row is None:
            return None
        return self._row_to_position_stop(row)

    def list_paper_position_stops(self) -> tuple[PaperPositionStop, ...]:
        rows = self._conn.execute(
            "SELECT * FROM paper_position_stops ORDER BY symbol ASC"
        ).fetchall()
        return tuple(self._row_to_position_stop(row) for row in rows)

    def delete_paper_position_stop(self, symbol: str) -> None:
        with self._conn:
            self._conn.execute("DELETE FROM paper_position_stops WHERE symbol = ?", (symbol,))

    @staticmethod
    def _row_to_position_stop(row: sqlite3.Row) -> PaperPositionStop:
        init_raw = row["initial_stop"]
        active_raw = row["active_stop"]
        return PaperPositionStop(
            symbol=str(row["symbol"]),
            strategy_id=str(row["strategy_id"]),
            entry_date=date.fromisoformat(str(row["entry_date"])),
            entry_price=float(row["entry_price"]),
            highest_price=float(row["highest_price"]),
            initial_stop=float(init_raw) if init_raw is not None else None,
            active_stop=float(active_raw) if active_raw is not None else None,
            updated_at=str(row["updated_at"]),
        )

    @staticmethod
    def _row_to_order_ticket(row: sqlite3.Row) -> OrderTicket:
        stop_raw = row["stop_price"]
        return OrderTicket(
            idempotency_key=str(row["idempotency_key"]),
            strategy_id=str(row["strategy_id"]),
            trade_date=date.fromisoformat(str(row["trade_date"])),
            symbol=str(row["symbol"]),
            side=Side(str(row["side"])),
            qty=int(row["qty"]),
            reference_price=float(row["reference_price"]),
            stop_price=float(stop_raw) if stop_raw is not None else None,
            status=str(row["status"]),
            reason=str(row["reason"]),
        )
