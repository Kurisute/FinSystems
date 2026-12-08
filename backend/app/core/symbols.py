from __future__ import annotations

from app.domains.shared.value_objects import SymbolId

# Compatibility alias for legacy callers importing `ParsedSymbol`
ParsedSymbol = SymbolId


def normalize_symbol(raw: str) -> SymbolId:
    """Normalize user input like '600519', 'sh600519', '700.HK', '00700.hk' into canonical SymbolId."""
    return SymbolId.parse(raw)


def default_lot_size(market: str, symbol: str = "") -> int:
    """Return standard lot size (100 for A-shares, common defaults for HK blue chips)."""
    if market == "CN":
        return 100
    if symbol:
        try:
            return SymbolId.parse(symbol).default_lot_size
        except ValueError:
            pass
    return 100


def price_limit_pct(symbol: str) -> float | None:
    """Return daily price limit percentage for A-shares, or None for HK stocks."""
    return SymbolId.parse(symbol).price_limit_pct
