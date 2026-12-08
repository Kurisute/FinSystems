from __future__ import annotations

from datetime import datetime
import sqlite3
import threading

from app.core.config import settings


class SqliteConnectionManager:
    """Manages SQLite connections, thread safety, and idempotent DDD schema migrations."""

    def __init__(self, db_path: str | None = None) -> None:
        self.db_path = str(db_path or settings.sqlite_path)
        self.lock = threading.RLock()
        self._init_schema_and_migrate()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema_and_migrate(self) -> None:
        with self.lock, self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS watchlist (
                    symbol TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    market TEXT NOT NULL,
                    group_name TEXT DEFAULT '默认自选',
                    groups_json TEXT DEFAULT '[]',
                    notes TEXT DEFAULT '',
                    sort_order INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS watchlist_groups (
                    name TEXT PRIMARY KEY,
                    color TEXT DEFAULT 'indigo',
                    sort_order INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS strategies (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    code TEXT NOT NULL,
                    default_params_json TEXT DEFAULT '{}',
                    is_builtin INTEGER DEFAULT 0,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS backtest_runs (
                    id TEXT PRIMARY KEY,
                    strategy_id TEXT,
                    strategy_name TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    start_date TEXT NOT NULL,
                    end_date TEXT NOT NULL,
                    initial_cash REAL NOT NULL,
                    params_json TEXT DEFAULT '{}',
                    metrics_json TEXT NOT NULL,
                    equity_curve_json TEXT NOT NULL,
                    trades_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS valuation_snapshots (
                    id TEXT PRIMARY KEY,
                    symbol TEXT NOT NULL,
                    name TEXT NOT NULL,
                    model_type TEXT NOT NULL,
                    params_json TEXT NOT NULL,
                    result_json TEXT NOT NULL,
                    notes TEXT DEFAULT '',
                    is_active_anchor INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS user_settings (
                    key TEXT PRIMARY KEY,
                    value_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS alert_history (
                    id TEXT PRIMARY KEY,
                    symbol TEXT NOT NULL,
                    name TEXT NOT NULL,
                    rule_type TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    title TEXT NOT NULL,
                    message TEXT NOT NULL,
                    price REAL,
                    threshold_value REAL,
                    channels_json TEXT DEFAULT '[]',
                    is_read INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL
                );
                """
            )

            wl_cols = {r["name"] for r in conn.execute("PRAGMA table_info(watchlist)").fetchall()}
            if "groups_json" not in wl_cols:
                conn.execute("ALTER TABLE watchlist ADD COLUMN groups_json TEXT DEFAULT '[]'")

            val_cols = {
                r["name"] for r in conn.execute("PRAGMA table_info(valuation_snapshots)").fetchall()
            }
            if "is_active_anchor" not in val_cols:
                conn.execute(
                    "ALTER TABLE valuation_snapshots ADD COLUMN is_active_anchor INTEGER DEFAULT 0"
                )

            # One-time DDD migration: promote latest snapshot per symbol to active anchor
            # and neutralize legacy redundant watchlist target columns.
            mig_done = conn.execute(
                "SELECT 1 FROM user_settings WHERE key = 'ddd_migration_v1'"
            ).fetchone()
            if not mig_done:
                syms = [
                    r["symbol"]
                    for r in conn.execute("SELECT DISTINCT symbol FROM valuation_snapshots").fetchall()
                ]
                for sym in syms:
                    has_active = conn.execute(
                        "SELECT 1 FROM valuation_snapshots WHERE symbol = ? AND is_active_anchor = 1",
                        (sym,),
                    ).fetchone()
                    if not has_active:
                        latest = conn.execute(
                            """
                            SELECT id FROM valuation_snapshots
                            WHERE symbol = ?
                            ORDER BY created_at DESC, rowid DESC
                            LIMIT 1
                            """,
                            (sym,),
                        ).fetchone()
                        if latest:
                            conn.execute(
                                "UPDATE valuation_snapshots SET is_active_anchor = 1 WHERE id = ?",
                                (latest["id"],),
                            )
                if "target_buy_price" in wl_cols:
                    conn.execute(
                        "UPDATE watchlist SET target_buy_price = NULL, intrinsic_value = NULL"
                    )
                conn.execute(
                    "INSERT INTO user_settings (key, value_json, updated_at) VALUES ('ddd_migration_v1', '{\"applied\":true}', ?)",
                    (datetime.now().isoformat(timespec="seconds"),),
                )


sqlite_manager = SqliteConnectionManager()
