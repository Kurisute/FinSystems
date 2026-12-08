from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class DCFAssumptions:
    """Value Object: Parameter set for Two-Stage Free Cash Flow to Firm (FCFF) valuation."""

    base_fcff_yi: float
    shares_outstanding_yi: float
    cash_and_equiv_yi: float = 0.0
    total_debt_yi: float = 0.0
    minority_interest_yi: float = 0.0
    stage1_years: int = 5
    growth_stage1: float = 0.10
    stage2_years: int = 5
    growth_stage2: float = 0.06
    terminal_growth: float = 0.025
    wacc: float = 0.085
    margin_of_safety: float = 0.25
    current_price: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ValuationRecord:
    """Aggregate Root: An archived valuation snapshot for a Security.

    Controls whether this valuation acts as the single active K-line / Watchlist
    buy-target anchor (`is_active_anchor`) for its `symbol`.
    """

    id: str
    symbol: str
    name: str
    model_type: str
    params: dict[str, Any]
    result: dict[str, Any]
    notes: str = ""
    is_active_anchor: bool = False
    created_at: str = ""

    @property
    def intrinsic_value_per_share(self) -> float | None:
        val = self.result.get("intrinsic_value_per_share")
        return float(val) if val is not None else None

    @property
    def margin_of_safety_price(self) -> float | None:
        val = self.result.get("margin_of_safety_price")
        return float(val) if val is not None else None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "symbol": self.symbol,
            "name": self.name,
            "model_type": self.model_type,
            "params": self.params,
            "result": self.result,
            "notes": self.notes,
            "is_active_anchor": self.is_active_anchor,
            "created_at": self.created_at,
        }
