from __future__ import annotations

import threading
import duckdb

from app.core.config import settings


class DuckdbConnectionManager:
    """Thread-safe DuckDB connection manager and time-series / fundamental DDL initializer."""

    def __init__(self, db_path: str | None = None) -> None:
        self.db_path = str(db_path or settings.duckdb_path)
        self.lock = threading.RLock()
        self.conn = duckdb.connect(self.db_path)
        self._init_schema()

    def _init_schema(self) -> None:
        with self.lock:
            self.conn.execute(
                """
                CREATE TABLE IF NOT EXISTS securities (
                    symbol VARCHAR PRIMARY KEY,
                    name VARCHAR,
                    market VARCHAR,
                    currency VARCHAR,
                    lot_size INTEGER DEFAULT 100,
                    industry VARCHAR DEFAULT '',
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS ohlcv_bars (
                    symbol VARCHAR,
                    period VARCHAR,
                    adjust VARCHAR,
                    trade_date VARCHAR,
                    open DOUBLE,
                    high DOUBLE,
                    low DOUBLE,
                    close DOUBLE,
                    volume DOUBLE,
                    turnover DOUBLE,
                    pct_chg DOUBLE,
                    PRIMARY KEY (symbol, period, adjust, trade_date)
                );

                CREATE TABLE IF NOT EXISTS macro_series (
                    indicator_id VARCHAR,
                    name VARCHAR,
                    region VARCHAR,
                    category VARCHAR,
                    unit VARCHAR,
                    period VARCHAR,
                    release_date VARCHAR,
                    actual DOUBLE,
                    forecast DOUBLE,
                    previous DOUBLE,
                    PRIMARY KEY (indicator_id, period)
                );

                CREATE TABLE IF NOT EXISTS macro_events (
                    event_id VARCHAR PRIMARY KEY,
                    event_date VARCHAR,
                    region VARCHAR,
                    category VARCHAR,
                    title VARCHAR,
                    actual VARCHAR,
                    forecast VARCHAR,
                    previous VARCHAR,
                    surprise VARCHAR,
                    impact VARCHAR,
                    summary VARCHAR
                );

                CREATE TABLE IF NOT EXISTS financial_annual (
                    symbol VARCHAR,
                    fiscal_year INTEGER,
                    ann_date VARCHAR,
                    currency VARCHAR,
                    revenue DOUBLE,
                    net_income DOUBLE,
                    operating_cf DOUBLE,
                    capex DOUBLE,
                    fcff DOUBLE,
                    cash_and_equiv DOUBLE,
                    total_debt DOUBLE,
                    minority_interest DOUBLE,
                    shares_outstanding DOUBLE,
                    roe DOUBLE,
                    PRIMARY KEY (symbol, fiscal_year)
                );

                CREATE TABLE IF NOT EXISTS financial_sync_meta (
                    symbol VARCHAR PRIMARY KEY,
                    data_source VARCHAR,
                    report_currency VARCHAR,
                    latest_interim_text VARCHAR DEFAULT '',
                    diagnostics_json VARCHAR DEFAULT '{}',
                    synced_at TIMESTAMP
                );
                """
            )
            self.conn.execute(
                "ALTER TABLE financial_sync_meta ADD COLUMN IF NOT EXISTS diagnostics_json VARCHAR DEFAULT '{}'"
            )


duckdb_manager = DuckdbConnectionManager()
