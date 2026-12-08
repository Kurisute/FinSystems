from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from app.domains.shared.value_objects import SymbolId


@dataclass
class Security:
    """Aggregate Root: Master metadata of a tradable A-share or H-share security."""

    symbol_id: SymbolId
    name: str
    lot_size: int = 100
    industry: str = ""

    @property
    def symbol(self) -> str:
        return self.symbol_id.symbol

    @property
    def market(self) -> str:
        return self.symbol_id.market

    @property
    def currency(self) -> str:
        return self.symbol_id.currency


@dataclass(frozen=True)
class QuoteSnapshot:
    """Value Object: Point-in-time Level-1 market quote for a Security."""

    symbol: str
    name: str
    market: str
    currency: str
    price: float
    prev_close: float
    open: float
    high: float
    low: float
    change: float
    pct_chg: float
    volume: float
    turnover: float
    turnover_rate: float = 0.0
    bid1: float = 0.0
    ask1: float = 0.0
    pe_ttm: float = 0.0
    pb: float = 0.0
    market_cap_yi: float = 0.0
    lot_size: int = 100
    updated_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class OhlcvBar:
    """Value Object: Historical OHLCV candlestick bar."""

    trade_date: str
    open: float
    high: float
    low: float
    close: float
    volume: float
    turnover: float
    pct_chg: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
