from __future__ import annotations

import threading
from typing import Any
import duckdb
import pandas as pd

from app.core.config import settings


class DuckDBStore:
    """Thread-safe DuckDB storage for OHLCV time-series, macro series, and financials."""

    def __init__(self, db_path: str | None = None) -> None:
        self.db_path = str(db_path or settings.duckdb_path)
        self._lock = threading.RLock()
        self._conn = duckdb.connect(self.db_path)
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.execute(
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
            # Ensure forward-compatible column migration if table already existed
            self._conn.execute(
                "ALTER TABLE financial_sync_meta ADD COLUMN IF NOT EXISTS diagnostics_json VARCHAR DEFAULT '{}'"
            )

    def upsert_security(
        self,
        symbol: str,
        name: str,
        market: str,
        currency: str,
        lot_size: int = 100,
        industry: str = "",
    ) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO securities (symbol, name, market, currency, lot_size, industry, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, now())
                ON CONFLICT (symbol) DO UPDATE SET
                    name = EXCLUDED.name,
                    market = EXCLUDED.market,
                    currency = EXCLUDED.currency,
                    lot_size = EXCLUDED.lot_size,
                    industry = CASE WHEN EXCLUDED.industry != '' THEN EXCLUDED.industry ELSE securities.industry END,
                    updated_at = EXCLUDED.updated_at
                """,
                [symbol, name, market, currency, lot_size, industry],
            )

    def upsert_bars(self, rows: list[tuple[Any, ...]]) -> None:
        if not rows:
            return
        with self._lock:
            self._conn.executemany(
                """
                INSERT INTO ohlcv_bars (
                    symbol, period, adjust, trade_date, open, high, low, close, volume, turnover, pct_chg
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (symbol, period, adjust, trade_date) DO UPDATE SET
                    open = EXCLUDED.open,
                    high = EXCLUDED.high,
                    low = EXCLUDED.low,
                    close = EXCLUDED.close,
                    volume = EXCLUDED.volume,
                    turnover = EXCLUDED.turnover,
                    pct_chg = EXCLUDED.pct_chg
                """,
                rows,
            )

    def get_bars(
        self,
        symbol: str,
        period: str = "day",
        adjust: str = "qfq",
        start_date: str | None = None,
        end_date: str | None = None,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        clauses = ["symbol = ?", "period = ?", "adjust = ?"]
        params: list[Any] = [symbol, period, adjust]
        if start_date:
            clauses.append("trade_date >= ?")
            params.append(start_date)
        if end_date:
            clauses.append("trade_date <= ?")
            params.append(end_date)
        where_sql = " AND ".join(clauses)
        params.append(limit)

        with self._lock:
            df: pd.DataFrame = self._conn.execute(
                f"""
                SELECT * FROM (
                    SELECT trade_date, open, high, low, close, volume, turnover, pct_chg
                    FROM ohlcv_bars
                    WHERE {where_sql}
                    ORDER BY trade_date DESC
                    LIMIT ?
                ) sub
                ORDER BY trade_date ASC
                """,
                params,
            ).fetchdf()
        return df.to_dict(orient="records")

    def upsert_macro_series(self, rows: list[tuple[Any, ...]]) -> None:
        if not rows:
            return
        with self._lock:
            self._conn.executemany(
                """
                INSERT INTO macro_series (
                    indicator_id, name, region, category, unit, period, release_date, actual, forecast, previous
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (indicator_id, period) DO UPDATE SET
                    name = EXCLUDED.name,
                    release_date = EXCLUDED.release_date,
                    actual = EXCLUDED.actual,
                    forecast = EXCLUDED.forecast,
                    previous = EXCLUDED.previous
                """,
                rows,
            )

    def get_macro_series(self, indicator_id: str | None = None, limit: int = 120) -> list[dict[str, Any]]:
        with self._lock:
            if indicator_id:
                df = self._conn.execute(
                    """
                    SELECT * FROM (
                        SELECT indicator_id, name, region, category, unit, period, release_date, actual, forecast, previous
                        FROM macro_series
                        WHERE indicator_id = ?
                        ORDER BY period DESC
                        LIMIT ?
                    ) sub
                    ORDER BY period ASC
                    """,
                    [indicator_id, limit],
                ).fetchdf()
            else:
                df = self._conn.execute(
                    """
                    SELECT indicator_id, name, region, category, unit, period, release_date, actual, forecast, previous
                    FROM macro_series
                    ORDER BY indicator_id ASC, period ASC
                    """
                ).fetchdf()
        # Replace NaN with None for clean JSON serialization
        return df.where(pd.notnull(df), None).to_dict(orient="records")

    def get_latest_macro_map(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            df = self._conn.execute(
                """
                SELECT indicator_id, name, region, category, unit, period, release_date, actual, forecast, previous
                FROM (
                    SELECT *, ROW_NUMBER() OVER (PARTITION BY indicator_id ORDER BY period DESC) AS rn
                    FROM macro_series
                ) t
                WHERE rn = 1
                """
            ).fetchdf()
        records = df.where(pd.notnull(df), None).to_dict(orient="records")
        return {r["indicator_id"]: r for r in records}

    def upsert_macro_events(self, rows: list[tuple[Any, ...]]) -> None:
        if not rows:
            return
        with self._lock:
            self._conn.executemany(
                """
                INSERT INTO macro_events (
                    event_id, event_date, region, category, title, actual, forecast, previous, surprise, impact, summary
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (event_id) DO UPDATE SET
                    event_date = EXCLUDED.event_date,
                    title = EXCLUDED.title,
                    actual = EXCLUDED.actual,
                    forecast = EXCLUDED.forecast,
                    previous = EXCLUDED.previous,
                    surprise = EXCLUDED.surprise,
                    impact = EXCLUDED.impact,
                    summary = EXCLUDED.summary
                """,
                rows,
            )

    def get_macro_events(self, region: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            if region and region != "ALL":
                df = self._conn.execute(
                    """
                    SELECT * FROM macro_events
                    WHERE region = ?
                    ORDER BY event_date DESC
                    LIMIT ?
                    """,
                    [region, limit],
                ).fetchdf()
            else:
                df = self._conn.execute(
                    """
                    SELECT * FROM macro_events
                    ORDER BY event_date DESC
                    LIMIT ?
                    """,
                    [limit],
                ).fetchdf()
        return df.where(pd.notnull(df), None).to_dict(orient="records")

    def replace_symbol_financials(
        self,
        symbol: str,
        rows: list[tuple[Any, ...]],
        data_source: str,
        report_currency: str,
        latest_interim_text: str = "",
        diagnostics_json: str = "{}",
    ) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM financial_annual WHERE symbol = ?", [symbol])
            if rows:
                self._conn.executemany(
                    """
                    INSERT INTO financial_annual (
                        symbol, fiscal_year, ann_date, currency, revenue, net_income,
                        operating_cf, capex, fcff, cash_and_equiv, total_debt,
                        minority_interest, shares_outstanding, roe
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    rows,
                )
            self._conn.execute(
                """
                INSERT INTO financial_sync_meta (
                    symbol, data_source, report_currency, latest_interim_text, diagnostics_json, synced_at
                ) VALUES (?, ?, ?, ?, ?, now())
                ON CONFLICT (symbol) DO UPDATE SET
                    data_source = EXCLUDED.data_source,
                    report_currency = EXCLUDED.report_currency,
                    latest_interim_text = EXCLUDED.latest_interim_text,
                    diagnostics_json = EXCLUDED.diagnostics_json,
                    synced_at = EXCLUDED.synced_at
                """,
                [symbol, data_source, report_currency, latest_interim_text, diagnostics_json],
            )

    def get_financial_sync_meta(self, symbol: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT symbol, data_source, report_currency, latest_interim_text, diagnostics_json, synced_at
                FROM financial_sync_meta
                WHERE symbol = ?
                """,
                [symbol],
            ).fetchone()
        if not row:
            return None
        return {
            "symbol": row[0],
            "data_source": row[1],
            "report_currency": row[2],
            "latest_interim_text": row[3] or "",
            "diagnostics_json": row[4] or "{}",
            "synced_at": row[5],
        }

    def upsert_financials(self, rows: list[tuple[Any, ...]]) -> None:
        if not rows:
            return
        with self._lock:
            self._conn.executemany(
                """
                INSERT INTO financial_annual (
                    symbol, fiscal_year, ann_date, currency, revenue, net_income,
                    operating_cf, capex, fcff, cash_and_equiv, total_debt,
                    minority_interest, shares_outstanding, roe
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (symbol, fiscal_year) DO UPDATE SET
                    ann_date = EXCLUDED.ann_date,
                    currency = EXCLUDED.currency,
                    revenue = EXCLUDED.revenue,
                    net_income = EXCLUDED.net_income,
                    operating_cf = EXCLUDED.operating_cf,
                    capex = EXCLUDED.capex,
                    fcff = EXCLUDED.fcff,
                    cash_and_equiv = EXCLUDED.cash_and_equiv,
                    total_debt = EXCLUDED.total_debt,
                    minority_interest = EXCLUDED.minority_interest,
                    shares_outstanding = EXCLUDED.shares_outstanding,
                    roe = EXCLUDED.roe
                """,
                rows,
            )

    def get_financials(self, symbol: str) -> list[dict[str, Any]]:
        with self._lock:
            df = self._conn.execute(
                """
                SELECT * FROM financial_annual
                WHERE symbol = ?
                ORDER BY fiscal_year ASC
                """,
                [symbol],
            ).fetchdf()
        return df.where(pd.notnull(df), None).to_dict(orient="records")


duck_store = DuckDBStore()
