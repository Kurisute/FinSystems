from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ParsedSymbol:
    symbol: str      # Canonical: 600519.SH, 000001.SZ, 00700.HK
    code: str        # Raw digits: 600519, 000001, 00700
    exchange: str    # SH, SZ, BJ, HK
    market: str      # CN or HK
    currency: str    # CNY or HKD
    tencent_code: str  # sh600519, sz000001, hk00700


def normalize_symbol(raw: str) -> ParsedSymbol:
    """Normalize user input like '600519', 'sh600519', '700.HK', '00700.hk' into canonical symbol."""
    s = raw.strip().upper()
    if not s:
        raise ValueError("Empty symbol")

    if s.startswith(("SH", "SZ", "BJ")) and s[2:].isdigit():
        exch = s[:2]
        code = s[2:]
    elif s.startswith("HK") and s[2:].isdigit():
        exch = "HK"
        code = s[2:].zfill(5)
    elif "." in s:
        left, right = s.split(".", 1)
        if right in ("SH", "SS"):
            exch = "SH"
            code = left.zfill(6)
        elif right == "SZ":
            exch = "SZ"
            code = left.zfill(6)
        elif right == "BJ":
            exch = "BJ"
            code = left.zfill(6)
        elif right == "HK":
            exch = "HK"
            code = left.zfill(5)
        else:
            raise ValueError(f"Unsupported exchange suffix in {raw}")
    elif s.isdigit():
        if len(s) <= 5 and (len(s) < 6 and not s.startswith(("60", "68", "30", "002"))):
            # Treat 1-5 digit codes like 700, 00700, 09988, 03690 as HK unless 6 digits
            if len(s) <= 5:
                exch = "HK"
                code = s.zfill(5)
            else:
                exch = "SZ"
                code = s
        else:
            code = s.zfill(6)
            if code.startswith(("6", "9", "5")):
                exch = "SH"
            elif code.startswith(("4", "8")):
                exch = "BJ"
            else:
                exch = "SZ"
    else:
        raise ValueError(f"Cannot parse stock symbol: {raw}")

    market = "HK" if exch == "HK" else "CN"
    currency = "HKD" if market == "HK" else "CNY"
    canonical = f"{code}.{exch}"
    tencent_code = f"{exch.lower()}{code}"
    return ParsedSymbol(
        symbol=canonical,
        code=code,
        exchange=exch,
        market=market,
        currency=currency,
        tencent_code=tencent_code,
    )


def default_lot_size(market: str, symbol: str = "") -> int:
    """Return standard lot size (100 for A-shares, common defaults for HK blue chips)."""
    if market == "CN":
        return 100
    hk_lots = {
        "00700.HK": 100,
        "03690.HK": 100,
        "09988.HK": 100,
        "09618.HK": 50,
        "01810.HK": 200,
        "00941.HK": 500,
        "00005.HK": 400,
        "01211.HK": 500,
        "00883.HK": 1000,
    }
    return hk_lots.get(symbol, 100)


def price_limit_pct(symbol: str) -> float | None:
    """Return daily price limit percentage for A-shares, or None for HK stocks."""
    parsed = normalize_symbol(symbol)
    if parsed.market == "HK":
        return None
    if parsed.code.startswith(("688", "300", "301")):
        return 0.20
    if parsed.exchange == "BJ":
        return 0.30
    return 0.10
