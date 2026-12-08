from __future__ import annotations

from typing import Any

from app.application.valuation_service import valuation_service
from app.domains.fundamental.entities import DEFAULT_FINANCIAL_TTL_SECONDS
from app.domains.valuation.calculator import DCFValuationCalculator
from app.domains.valuation.entities import DCFAssumptions

FINANCIAL_CACHE_TTL_SECONDS = DEFAULT_FINANCIAL_TTL_SECONDS

# Compatibility alias for legacy callers importing `DCFParams`
DCFParams = DCFAssumptions


def run_dcf_valuation(params: DCFAssumptions) -> dict[str, Any]:
    """Run full DCF valuation, Reverse-DCF implied growth, and 5x5 WACC x g sensitivity matrix."""
    return DCFValuationCalculator.evaluate(params)


def solve_reverse_dcf(params: DCFAssumptions) -> float | None:
    """Solve for implied constant 10-year FCFF growth rate matching current market price."""
    return DCFValuationCalculator.solve_reverse_dcf(params)


def get_or_estimate_financials(symbol: str, force_refresh: bool = False) -> dict[str, Any]:
    """Fetch audited historical financials with 1-day on-demand TTL check & offline fallback."""
    return valuation_service.get_fundamentals_for_valuation(symbol, force_refresh=force_refresh)


def sync_live_financials(symbol: str, quote: dict[str, Any] | None = None) -> dict[str, Any]:
    """Force-sync audited financials from AKShare into DuckDB and update 1-day TTL metadata."""
    meta = valuation_service.sync_live_fundamentals(symbol, quote=quote)
    return {
        "symbol": meta.symbol,
        "data_source": meta.data_source,
        "report_currency": meta.report_currency,
        "latest_interim_text": meta.latest_interim_text,
        "synced_at": meta.synced_at,
    }


def refresh_stale_watchlist_financials(symbols: list[str]) -> int:
    """Background helper: refresh any watchlisted stock whose financial cache is missing or >=1 day old."""
    return valuation_service.refresh_stale_watchlist_financials(symbols)
