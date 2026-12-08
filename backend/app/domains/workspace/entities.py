from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


@dataclass
class WatchlistEntry:
    """Aggregate Root: Pure user watchlist attention relationship.

    Decoupled from Valuation: holds NO `intrinsic_value` or `target_buy_price` fields.
    """

    symbol: str
    name: str
    market: str
    group_name: str
    groups: list[str]
    notes: str = ""
    sort_order: int = 0
    created_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class WatchlistGroup:
    """Entity: Custom user-defined watchlist category tag."""

    name: str
    color: str = "indigo"
    sort_order: int = 0
    stock_count: int = 0
    created_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class AlertRecord:
    """Entity: Dispatched price/valuation notification log entry."""

    id: str
    symbol: str
    name: str
    rule_type: str
    severity: str
    title: str
    message: str
    price: float | None
    threshold_value: float | None
    channels: list[str]
    is_read: bool
    created_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
