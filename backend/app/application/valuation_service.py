from __future__ import annotations

import logging
from typing import Any

from app.domains.fundamental.entities import (
    AnnualFinancialReport,
    CashAccrualDiagnostics,
    CorporateFundamentals,
    FinancialSyncMeta,
)
from app.domains.macro.entities import RiskFreeRatePolicy
from app.domains.shared.value_objects import SymbolId
from app.domains.valuation.calculator import DCFValuationCalculator
from app.domains.valuation.entities import DCFAssumptions
from app.infrastructure.gateways.akshare_fundamental_gateway import akshare_fundamental_gateway
from app.infrastructure.repositories.duckdb_repos import fundamental_repo, macro_repo
from app.infrastructure.repositories.valuation_repo import valuation_repo
from app.providers.market_provider import market_provider

logger = logging.getLogger(__name__)


class ValuationApplicationService:
    """Application Use-Case Service orchestrating Fundamental, Macro, Market, and Valuation domains."""

    def sync_live_fundamentals(
        self, raw_symbol: str, quote: dict[str, Any] | None = None
    ) -> FinancialSyncMeta:
        sym = SymbolId.parse(raw_symbol)
        if quote is None:
            qs = market_provider.fetch_quotes([sym.symbol])
            quote = qs[0] if qs else {}

        px = float(quote.get("price") or 0.0)
        mkt_cap_yi = float(quote.get("market_cap_yi") or 0.0)
        fallback_shares_yi = round(mkt_cap_yi / px, 4) if (px > 0 and mkt_cap_yi > 0) else 10.0

        reports, src_label, interim_txt, diag = (
            akshare_fundamental_gateway.fetch_audited_annual_reports(sym, fallback_shares_yi)
        )
        return fundamental_repo.save_synced_reports(
            symbol=sym,
            reports=reports,
            data_source=src_label,
            latest_interim_text=interim_txt,
            diagnostics=diag,
        )

    def refresh_stale_watchlist_financials(self, symbols: list[str]) -> int:
        refreshed = 0
        for raw in symbols:
            try:
                sym = SymbolId.parse(raw)
                meta = fundamental_repo.get_sync_meta(sym)
                if meta is None or not meta.is_ttl_fresh():
                    self.sync_live_fundamentals(sym.symbol)
                    refreshed += 1
            except Exception as exc:
                logger.debug("Background financial TTL check skipped for %s: %s", raw, exc)
        return refreshed

    @staticmethod
    def _build_offline_estimated_reports(
        sym: SymbolId, quote: dict[str, Any]
    ) -> list[AnnualFinancialReport]:
        px = float(quote.get("price") or 50.0)
        mkt_cap_yi = float(quote.get("market_cap_yi") or 500.0)
        pe = float(quote.get("pe_ttm") or 18.0)
        if pe <= 0:
            pe = 20.0
        shares_yi = round(mkt_cap_yi / px, 4) if px > 0 else 10.0
        est_ni_yi = round(mkt_cap_yi / pe, 2)
        est_fcff_yi = round(est_ni_yi * 0.85, 2)
        est_rev_yi = round(est_ni_yi * 6.5, 2)
        est_cash_yi = round(mkt_cap_yi * 0.12, 2)
        est_debt_yi = round(mkt_cap_yi * 0.08, 2)

        return [
            AnnualFinancialReport(
                symbol=sym.symbol,
                fiscal_year=2023 + idx,
                ann_date=f"{2024 + idx}-04-15",
                currency=sym.currency,
                revenue=round(est_rev_yi * (0.92 ** (2 - idx)), 2),
                net_income=round(est_ni_yi * (0.92 ** (2 - idx)), 2),
                operating_cf=round(est_fcff_yi * 1.25 * (0.92 ** (2 - idx)), 2),
                capex=round(est_fcff_yi * 0.25 * (0.92 ** (2 - idx)), 2),
                fcff=round(est_fcff_yi * (0.92 ** (2 - idx)), 2),
                cash_and_equiv=est_cash_yi,
                total_debt=est_debt_yi,
                minority_interest=0.0,
                shares_outstanding=shares_yi,
                roe=15.0,
            )
            for idx in range(3)
        ]

    def get_fundamentals_for_valuation(
        self, raw_symbol: str, force_refresh: bool = False
    ) -> dict[str, Any]:
        sym = SymbolId.parse(raw_symbol)
        quotes = market_provider.fetch_quotes([sym.symbol])
        quote = quotes[0] if quotes else {
            "symbol": sym.symbol,
            "name": sym.symbol,
            "market": sym.market,
            "currency": sym.currency,
            "price": 100.0,
            "pe_ttm": 18.0,
            "market_cap_yi": 1000.0,
        }

        meta = fundamental_repo.get_sync_meta(sym)
        sync_warning = ""

        if force_refresh or meta is None or not meta.is_ttl_fresh():
            try:
                meta = self.sync_live_fundamentals(sym.symbol, quote=quote)
            except Exception as exc:
                logger.warning("Live financial sync failed for %s: %s", sym.symbol, exc)
                sync_warning = str(exc)
                if meta is None:
                    meta = fundamental_repo.save_synced_reports(
                        symbol=sym,
                        reports=[],
                        data_source="ESTIMATED_FALLBACK",
                        latest_interim_text="",
                        diagnostics=CashAccrualDiagnostics(),
                    )

        reports = fundamental_repo.get_reports(sym)
        is_estimated = False
        if not reports or (meta and meta.data_source == "ESTIMATED_FALLBACK"):
            is_estimated = True
            reports = self._build_offline_estimated_reports(sym, quote)

        fundamentals = CorporateFundamentals(
            symbol_id=sym,
            reports=reports,
            sync_meta=meta,
            is_estimated_baseline=is_estimated,
        )

        # Cross-domain Policy: Macro Risk-Free Rate Anchor (>=2.0% floor)
        rf_anchor = RiskFreeRatePolicy.resolve_for_market(
            sym.market, macro_repo.get_latest_macro_map()
        )

        hist_cagr = fundamentals.historical_fcff_cagr()
        default_base_fcff, fcff_presets, cash_accrual_alert = (
            fundamentals.evaluate_fcff_baselines_and_alert()
        )
        latest = reports[-1]
        active_anchor = valuation_repo.get_active_anchor(sym.symbol)

        return {
            "symbol": sym.symbol,
            "name": quote.get("name", sym.symbol),
            "market": sym.market,
            "currency": sym.currency,
            "current_price": quote.get("price", 0.0),
            "pe_ttm": quote.get("pe_ttm", 0.0),
            "pb": quote.get("pb", 0.0),
            "market_cap_yi": quote.get("market_cap_yi", 0.0),
            "is_estimated_baseline": is_estimated,
            "data_source": (
                "市值与PE近似估算 (离线兜底)"
                if is_estimated
                else (meta.data_source if meta else "AKShare 经审计年报")
            ),
            "synced_at": meta.synced_at_str if meta else "",
            "cache_ttl_hours": 24,
            "latest_interim_text": meta.latest_interim_text if meta else "",
            "sync_warning": sync_warning,
            "cash_accrual_alert": cash_accrual_alert,
            "fcff_presets": fcff_presets,
            "macro_rf_pct": rf_anchor.effective_rf_pct,
            "raw_macro_rf_pct": rf_anchor.raw_rf_pct,
            "rf_floor_applied": rf_anchor.floor_applied,
            "equity_risk_premium_pct": round(rf_anchor.equity_risk_premium * 100.0, 2),
            "suggested_wacc": rf_anchor.suggested_wacc,
            "historical_fcff_cagr": hist_cagr,
            "financials": [r.to_dict() for r in reports],
            "active_anchor": active_anchor.to_dict() if active_anchor else None,
            "defaults": {
                "base_fcff_yi": default_base_fcff,
                "shares_outstanding_yi": max(0.01, float(latest.shares_outstanding)),
                "cash_and_equiv_yi": float(latest.cash_and_equiv),
                "total_debt_yi": float(latest.total_debt),
                "minority_interest_yi": float(latest.minority_interest),
                "stage1_years": 5,
                "growth_stage1": round(max(0.03, min(0.18, hist_cagr)), 4),
                "stage2_years": 5,
                "growth_stage2": 0.05,
                "terminal_growth": 0.025,
                "wacc": rf_anchor.suggested_wacc,
                "margin_of_safety": 0.25,
            },
        }

    def evaluate_dcf(
        self,
        raw_symbol: str,
        name: str | None,
        assumptions: DCFAssumptions,
        save_snapshot: bool = False,
        pin_as_anchor: bool = True,
        notes: str = "",
        raw_params_payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        sym = SymbolId.parse(raw_symbol)
        result = DCFValuationCalculator.evaluate(assumptions)

        saved_snapshot: dict[str, Any] | None = None
        if save_snapshot:
            rec = valuation_repo.save(
                symbol=sym.symbol,
                name=name or sym.symbol,
                model_type="TWO_STAGE_FCFF",
                params=raw_params_payload or assumptions.to_dict(),
                result={
                    "intrinsic_value_per_share": result["intrinsic_value_per_share"],
                    "margin_of_safety_price": result["margin_of_safety_price"],
                    "current_price": result["current_price"],
                    "upside_pct": result["upside_pct"],
                    "implied_reverse_dcf_growth": result["implied_reverse_dcf_growth"],
                    "verdict_label": result["verdict_label"],
                },
                notes=notes,
                pin_as_anchor=pin_as_anchor,
            )
            saved_snapshot = rec.to_dict()

        return {"symbol": sym.symbol, "valuation": result, "snapshot": saved_snapshot}

    def list_snapshots(self, raw_symbol: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        norm_sym = SymbolId.parse(raw_symbol).symbol if raw_symbol else None
        return [r.to_dict() for r in valuation_repo.list_records(norm_sym, limit)]

    def pin_snapshot_as_anchor(self, snap_id: str) -> dict[str, Any] | None:
        rec = valuation_repo.set_active_anchor(snap_id)
        return rec.to_dict() if rec else None

    def delete_snapshot(self, snap_id: str) -> dict[str, Any]:
        deleted, affected_symbol, promoted = valuation_repo.delete_record(snap_id)
        return {
            "deleted": deleted,
            "id": snap_id,
            "symbol": affected_symbol,
            "promoted_anchor": promoted.to_dict() if promoted else None,
        }

    def clear_snapshots(self, raw_symbol: str | None = None) -> dict[str, Any]:
        norm_sym = SymbolId.parse(raw_symbol).symbol if raw_symbol else None
        removed_count = valuation_repo.clear_records(norm_sym)
        return {"deleted_count": removed_count, "symbol": norm_sym}


valuation_service = ValuationApplicationService()
