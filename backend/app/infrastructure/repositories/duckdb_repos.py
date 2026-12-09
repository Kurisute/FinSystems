from __future__ import annotations

from datetime import datetime
import json
from typing import Any
import pandas as pd

from app.domains.fundamental.entities import (
    AnnualFinancialReport,
    CashAccrualDiagnostics,
    FinancialSyncMeta,
)
from app.domains.market.entities import OhlcvBar, Security
from app.domains.shared.value_objects import SymbolId
from app.infrastructure.db.duckdb_manager import DuckdbConnectionManager, duckdb_manager


class DuckdbSecurityRepository:
    """Repository for `Security` master metadata in DuckDB."""

    def __init__(self, manager: DuckdbConnectionManager | None = None) -> None:
        self._db = manager or duckdb_manager

    def save(self, security: Security) -> None:
        self.upsert_raw(
            symbol=security.symbol,
            name=security.name,
            market=security.market,
            currency=security.currency,
            lot_size=security.lot_size,
            industry=security.industry,
        )

    def upsert_raw(
        self,
        symbol: str,
        name: str,
        market: str,
        currency: str,
        lot_size: int = 100,
        industry: str = "",
    ) -> None:
        with self._db.lock:
            self._db.conn.execute(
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


class DuckdbKlineRepository:
    """Repository for `OhlcvBar` historical time-series in DuckDB."""

    def __init__(self, manager: DuckdbConnectionManager | None = None) -> None:
        self._db = manager or duckdb_manager

    def save_bars(self, symbol: SymbolId, period: str, adjust: str, bars: list[OhlcvBar]) -> None:
        if not bars:
            return
        rows = [
            (
                symbol.symbol,
                period,
                adjust,
                b.trade_date,
                b.open,
                b.high,
                b.low,
                b.close,
                b.volume,
                b.turnover,
                b.pct_chg,
            )
            for b in bars
        ]
        self.upsert_bars_raw(rows)

    def upsert_bars_raw(self, rows: list[tuple[Any, ...]]) -> None:
        if not rows:
            return
        with self._db.lock:
            self._db.conn.executemany(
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
        symbol: SymbolId | str,
        period: str = "day",
        adjust: str = "qfq",
        start_date: str | None = None,
        end_date: str | None = None,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        sym_str = symbol.symbol if isinstance(symbol, SymbolId) else symbol
        clauses = ["symbol = ?", "period = ?", "adjust = ?"]
        params: list[Any] = [sym_str, period, adjust]
        if start_date:
            clauses.append("trade_date >= ?")
            params.append(start_date)
        if end_date:
            clauses.append("trade_date <= ?")
            params.append(end_date)
        where_sql = " AND ".join(clauses)
        params.append(limit)

        with self._db.lock:
            df: pd.DataFrame = self._db.conn.execute(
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


class DuckdbMacroRepository:
    """Repository for macroeconomic indicator series and policy events in DuckDB."""

    def __init__(self, manager: DuckdbConnectionManager | None = None) -> None:
        self._db = manager or duckdb_manager

    def upsert_macro_series(self, rows: list[tuple[Any, ...]]) -> None:
        if not rows:
            return
        with self._db.lock:
            self._db.conn.executemany(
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

    def replace_indicator_series(self, indicator_id: str, rows: list[tuple[Any, ...]]) -> None:
        if not rows:
            return
        with self._db.lock:
            self._db.conn.execute(
                "DELETE FROM macro_series WHERE indicator_id = ?",
                [indicator_id],
            )
            self.upsert_macro_series(rows)

    def get_macro_series(self, indicator_id: str | None = None, limit: int = 1000) -> list[dict[str, Any]]:
        with self._db.lock:
            if indicator_id:
                df = self._db.conn.execute(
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
                df = self._db.conn.execute(
                    """
                    SELECT indicator_id, name, region, category, unit, period, release_date, actual, forecast, previous
                    FROM macro_series
                    ORDER BY indicator_id ASC, period ASC
                    """
                ).fetchdf()
        return df.where(pd.notnull(df), None).to_dict(orient="records")

    def get_latest_macro_map(self) -> dict[str, dict[str, Any]]:
        with self._db.lock:
            df = self._db.conn.execute(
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
        with self._db.lock:
            self._db.conn.executemany(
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
        with self._db.lock:
            if region and region != "ALL":
                df = self._db.conn.execute(
                    """
                    SELECT * FROM macro_events
                    WHERE region = ?
                    ORDER BY event_date DESC
                    LIMIT ?
                    """,
                    [region, limit],
                ).fetchdf()
            else:
                df = self._db.conn.execute(
                    """
                    SELECT * FROM macro_events
                    ORDER BY event_date DESC
                    LIMIT ?
                    """,
                    [limit],
                ).fetchdf()
        return df.where(pd.notnull(df), None).to_dict(orient="records")


class DuckdbFundamentalRepository:
    """Repository for `CorporateFundamentals` audited annual financial reports & 24h TTL metadata."""

    def __init__(self, manager: DuckdbConnectionManager | None = None) -> None:
        self._db = manager or duckdb_manager

    def get_reports(self, symbol: SymbolId) -> list[AnnualFinancialReport]:
        raw = self.get_financials_raw(symbol.symbol)
        return [
            AnnualFinancialReport(
                symbol=str(r["symbol"]),
                fiscal_year=int(r["fiscal_year"]),
                ann_date=str(r.get("ann_date") or ""),
                currency=str(r.get("currency") or symbol.currency),
                revenue=float(r.get("revenue") or 0.0),
                net_income=float(r.get("net_income") or 0.0),
                operating_cf=float(r.get("operating_cf") or 0.0),
                capex=float(r.get("capex") or 0.0),
                fcff=float(r.get("fcff") or 0.0),
                cash_and_equiv=float(r.get("cash_and_equiv") or 0.0),
                total_debt=float(r.get("total_debt") or 0.0),
                minority_interest=float(r.get("minority_interest") or 0.0),
                shares_outstanding=float(r.get("shares_outstanding") or 10.0),
                roe=float(r.get("roe") or 0.0),
            )
            for r in raw
        ]

    def get_sync_meta(self, symbol: SymbolId) -> FinancialSyncMeta | None:
        raw = self.get_sync_meta_raw(symbol.symbol)
        if not raw:
            return None
        try:
            diag_dict = json.loads(raw.get("diagnostics_json") or "{}")
        except Exception:
            diag_dict = {}
        sa = raw.get("synced_at")
        if isinstance(sa, str):
            try:
                sa = datetime.fromisoformat(sa)
            except ValueError:
                sa = None
        return FinancialSyncMeta(
            symbol=symbol.symbol,
            data_source=str(raw.get("data_source") or ""),
            report_currency=str(raw.get("report_currency") or symbol.currency),
            latest_interim_text=str(raw.get("latest_interim_text") or ""),
            diagnostics=CashAccrualDiagnostics.from_dict(diag_dict),
            synced_at=sa,
        )

    def save_synced_reports(
        self,
        symbol: SymbolId,
        reports: list[AnnualFinancialReport],
        data_source: str,
        latest_interim_text: str,
        diagnostics: CashAccrualDiagnostics,
    ) -> FinancialSyncMeta:
        rows = [
            (
                r.symbol,
                r.fiscal_year,
                r.ann_date,
                r.currency,
                r.revenue,
                r.net_income,
                r.operating_cf,
                r.capex,
                r.fcff,
                r.cash_and_equiv,
                r.total_debt,
                r.minority_interest,
                r.shares_outstanding,
                r.roe,
            )
            for r in reports
        ]
        self.replace_symbol_financials_raw(
            symbol=symbol.symbol,
            rows=rows,
            data_source=data_source,
            report_currency=symbol.currency,
            latest_interim_text=latest_interim_text,
            diagnostics_json=json.dumps(diagnostics.to_dict(), ensure_ascii=False),
        )
        meta = self.get_sync_meta(symbol)
        assert meta is not None
        return meta

    def replace_symbol_financials_raw(
        self,
        symbol: str,
        rows: list[tuple[Any, ...]],
        data_source: str,
        report_currency: str,
        latest_interim_text: str = "",
        diagnostics_json: str = "{}",
    ) -> None:
        with self._db.lock:
            self._db.conn.execute("DELETE FROM financial_annual WHERE symbol = ?", [symbol])
            if rows:
                self._db.conn.executemany(
                    """
                    INSERT INTO financial_annual (
                        symbol, fiscal_year, ann_date, currency, revenue, net_income,
                        operating_cf, capex, fcff, cash_and_equiv, total_debt,
                        minority_interest, shares_outstanding, roe
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    rows,
                )
            self._db.conn.execute(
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

    def get_sync_meta_raw(self, symbol: str) -> dict[str, Any] | None:
        with self._db.lock:
            row = self._db.conn.execute(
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

    def upsert_financials_raw(self, rows: list[tuple[Any, ...]]) -> None:
        if not rows:
            return
        with self._db.lock:
            self._db.conn.executemany(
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

    def get_financials_raw(self, symbol: str) -> list[dict[str, Any]]:
        with self._db.lock:
            df = self._db.conn.execute(
                """
                SELECT * FROM financial_annual
                WHERE symbol = ?
                ORDER BY fiscal_year ASC
                """,
                [symbol],
            ).fetchdf()
        return df.where(pd.notnull(df), None).to_dict(orient="records")


security_repo = DuckdbSecurityRepository()
kline_repo = DuckdbKlineRepository()
macro_repo = DuckdbMacroRepository()
fundamental_repo = DuckdbFundamentalRepository()
