from __future__ import annotations

from typing import Any, Protocol

from app.domains.market.entities import OhlcvBar, Security
from app.domains.shared.value_objects import SymbolId


class SecurityRepository(Protocol):
    def save(self, security: Security) -> None: ...


class KlineRepository(Protocol):
    def save_bars(self, symbol: SymbolId, period: str, adjust: str, bars: list[OhlcvBar]) -> None: ...
    def get_bars(
        self,
        symbol: SymbolId,
        period: str = "day",
        adjust: str = "qfq",
        start_date: str | None = None,
        end_date: str | None = None,
        limit: int = 500,
    ) -> list[dict[str, Any]]: ...


class MarketQuoteGateway(Protocol):
    @property
    def last_active_provider(self) -> str: ...
    def fetch_quotes(self, symbols: list[str]) -> list[dict[str, Any]]: ...
    def fetch_major_indices(self) -> list[dict[str, Any]]: ...
    def search_securities(self, query: str) -> list[dict[str, Any]]: ...
    def fetch_klines(
        self,
        symbol: str,
        period: str = "day",
        adjust: str = "qfq",
        count: int = 360,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> list[dict[str, Any]]: ...
