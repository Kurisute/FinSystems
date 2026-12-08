from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from app.domains.shared.value_objects import SymbolId


@dataclass(frozen=True)
class MarketRuleProfile:
    """Value Object: Encapsulates A-share (T+1, price limits, stamp duty) vs H-share (T+0, lot size) trading rules."""

    market: str
    currency: str
    t_plus_one: bool
    lot_size: int
    price_limit_pct: float | None
    default_commission_rate: float

    @classmethod
    def for_symbol(cls, sym: SymbolId) -> "MarketRuleProfile":
        is_cn = sym.market == "CN"
        return cls(
            market=sym.market,
            currency=sym.currency,
            t_plus_one=is_cn,
            lot_size=sym.default_lot_size,
            price_limit_pct=sym.price_limit_pct,
            default_commission_rate=0.00025 if is_cn else 0.0003,
        )

    @property
    def settlement_label(self) -> str:
        return "T+1 (A股交收)" if self.t_plus_one else "T+0 (港股交收)"

    def calculate_fee(self, side: str, notional: float, commission_rate: float | None = None) -> float:
        if notional <= 0:
            return 0.0
        rate = commission_rate if commission_rate is not None else self.default_commission_rate
        if self.market == "CN":
            comm = max(5.0, notional * rate)
            stamp = notional * 0.0005 if side == "SELL" else 0.0
            transfer = notional * 0.00001
            return round(comm + stamp + transfer, 2)
        comm = max(15.0, notional * rate)
        stamp = notional * 0.0010
        levy = notional * 0.000085
        return round(comm + stamp + levy, 2)


@dataclass
class StrategyDefinition:
    """Aggregate Root: User-authored or built-in Python quantitative trading strategy."""

    id: str
    name: str
    description: str
    code: str
    default_params: dict[str, Any]
    is_builtin: bool
    updated_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class BacktestSession:
    """Aggregate Root: Immutable record of a quantitative backtest execution and its results."""

    id: str
    strategy_id: str | None
    strategy_name: str
    symbol: str
    start_date: str
    end_date: str
    initial_cash: float
    params: dict[str, Any]
    metrics: dict[str, Any]
    equity_curve: list[dict[str, Any]]
    trades: list[dict[str, Any]]
    created_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
