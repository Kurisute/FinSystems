from __future__ import annotations

from typing import Protocol

from app.domains.fundamental.entities import (
    AnnualFinancialReport,
    CashAccrualDiagnostics,
    FinancialSyncMeta,
)
from app.domains.shared.value_objects import SymbolId


class FundamentalRepository(Protocol):
    def get_reports(self, symbol: SymbolId) -> list[AnnualFinancialReport]: ...
    def get_sync_meta(self, symbol: SymbolId) -> FinancialSyncMeta | None: ...
    def save_synced_reports(
        self,
        symbol: SymbolId,
        reports: list[AnnualFinancialReport],
        data_source: str,
        latest_interim_text: str,
        diagnostics: CashAccrualDiagnostics,
    ) -> FinancialSyncMeta: ...


class AuditedReportGateway(Protocol):
    def fetch_audited_annual_reports(
        self, symbol: SymbolId, fallback_shares_yi: float
    ) -> tuple[list[AnnualFinancialReport], str, str, CashAccrualDiagnostics]: ...
