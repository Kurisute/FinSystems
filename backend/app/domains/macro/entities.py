from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class RiskFreeRateAnchor:
    """Value Object: Risk-free rate anchor and suggested WACC output by Macro policy."""

    market: str
    effective_rf_pct: float
    raw_rf_pct: float
    floor_applied: bool
    equity_risk_premium: float
    suggested_wacc: float


class RiskFreeRatePolicy:
    """Domain Policy: Provides conservative risk-free rate anchor (with >=2.0% floor) for Valuation."""

    MIN_RF_FLOOR_PCT = 2.0

    @classmethod
    def resolve_for_market(cls, market: str, latest_macro_map: dict[str, dict[str, Any]]) -> RiskFreeRateAnchor:
        is_cn = market == "CN"
        raw_val = (
            (latest_macro_map.get("CN_10Y") or {}).get("actual")
            if is_cn
            else (latest_macro_map.get("US_10Y") or {}).get("actual")
        )
        fallback = 1.85 if is_cn else 4.12
        raw_rf_pct = round(float(raw_val if raw_val is not None else fallback), 4)
        effective_rf = round(max(cls.MIN_RF_FLOOR_PCT, raw_rf_pct), 4)
        erp = 0.060 if is_cn else 0.052
        wacc = round(effective_rf / 100.0 + erp, 4)
        return RiskFreeRateAnchor(
            market=market,
            effective_rf_pct=effective_rf,
            raw_rf_pct=raw_rf_pct,
            floor_applied=raw_rf_pct < cls.MIN_RF_FLOOR_PCT,
            equity_risk_premium=erp,
            suggested_wacc=wacc,
        )
