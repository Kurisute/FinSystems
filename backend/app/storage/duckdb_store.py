from __future__ import annotations

from typing import Any

from app.core.config import settings
from app.infrastructure.db.duckdb_manager import DuckdbConnectionManager, duckdb_manager
from app.infrastructure.repositories.duckdb_repos import (
    DuckdbFundamentalRepository,
    DuckdbKlineRepository,
    DuckdbMacroRepository,
    DuckdbSecurityRepository,
    fundamental_repo,
    kline_repo,
    macro_repo,
    security_repo,
)


class DuckDBStore:
    """Compatibility Facade delegating to DDD DuckDB repositories without duplicate file locks."""

    def __init__(self, db_path: str | None = None) -> None:
        if db_path is None or str(db_path) == str(settings.duckdb_path):
            self._mgr = duckdb_manager
            self._sec_repo = security_repo
            self._kline_repo = kline_repo
            self._macro_repo = macro_repo
            self._fund_repo = fundamental_repo
        else:
            self._mgr = DuckdbConnectionManager(db_path)
            self._sec_repo = DuckdbSecurityRepository(self._mgr)
            self._kline_repo = DuckdbKlineRepository(self._mgr)
            self._macro_repo = DuckdbMacroRepository(self._mgr)
            self._fund_repo = DuckdbFundamentalRepository(self._mgr)
        self.db_path = self._mgr.db_path

    def upsert_security(
        self,
        symbol: str,
        name: str,
        market: str,
        currency: str,
        lot_size: int = 100,
        industry: str = "",
    ) -> None:
        self._sec_repo.upsert_raw(symbol, name, market, currency, lot_size, industry)

    def upsert_bars(self, rows: list[tuple[Any, ...]]) -> None:
        self._kline_repo.upsert_bars_raw(rows)

    def get_bars(
        self,
        symbol: str,
        period: str = "day",
        adjust: str = "qfq",
        start_date: str | None = None,
        end_date: str | None = None,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        return self._kline_repo.get_bars(symbol, period, adjust, start_date, end_date, limit)

    def upsert_macro_series(self, rows: list[tuple[Any, ...]]) -> None:
        self._macro_repo.upsert_macro_series(rows)

    def replace_indicator_series(self, indicator_id: str, rows: list[tuple[Any, ...]]) -> None:
        self._macro_repo.replace_indicator_series(indicator_id, rows)

    def get_macro_series(self, indicator_id: str | None = None, limit: int = 1000) -> list[dict[str, Any]]:
        return self._macro_repo.get_macro_series(indicator_id, limit)

    def get_latest_macro_map(self) -> dict[str, dict[str, Any]]:
        return self._macro_repo.get_latest_macro_map()

    def upsert_macro_events(self, rows: list[tuple[Any, ...]]) -> None:
        self._macro_repo.upsert_macro_events(rows)

    def get_macro_events(self, region: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        return self._macro_repo.get_macro_events(region, limit)

    def replace_symbol_financials(
        self,
        symbol: str,
        rows: list[tuple[Any, ...]],
        data_source: str,
        report_currency: str,
        latest_interim_text: str = "",
        diagnostics_json: str = "{}",
    ) -> None:
        self._fund_repo.replace_symbol_financials_raw(
            symbol, rows, data_source, report_currency, latest_interim_text, diagnostics_json
        )

    def get_financial_sync_meta(self, symbol: str) -> dict[str, Any] | None:
        return self._fund_repo.get_sync_meta_raw(symbol)

    def upsert_financials(self, rows: list[tuple[Any, ...]]) -> None:
        self._fund_repo.upsert_financials_raw(rows)

    def get_financials(self, symbol: str) -> list[dict[str, Any]]:
        return self._fund_repo.get_financials_raw(symbol)


duck_store = DuckDBStore()
