from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

MarketCode = Literal["CN", "HK"]
CurrencyCode = Literal["CNY", "HKD"]

_HK_DEFAULT_LOTS: dict[str, int] = {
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


@dataclass(frozen=True)
class SymbolId:
    """Shared Kernel Value Object: Canonical immutable security identifier across all bounded contexts."""

    symbol: str        # e.g. '600519.SH', '000858.SZ', '00700.HK'
    code: str          # e.g. '600519', '000858', '00700'
    exchange: str      # 'SH' | 'SZ' | 'BJ' | 'HK'
    market: MarketCode
    currency: CurrencyCode
    tencent_code: str  # e.g. 'sh600519', 'sz000858', 'hk00700'

    @classmethod
    def parse(cls, raw: str) -> "SymbolId":
        s = raw.strip().upper()
        if not s:
            raise ValueError("Empty symbol")

        if s.startswith(("SH", "SZ", "BJ")) and s[2:].isdigit():
            exch = s[:2]
            code = s[2:].zfill(6)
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
            if len(s) < 6 and not s.startswith(("60", "68", "30", "002")):
                exch = "HK"
                code = s.zfill(5)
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

        market: MarketCode = "HK" if exch == "HK" else "CN"
        currency: CurrencyCode = "HKD" if market == "HK" else "CNY"
        return cls(
            symbol=f"{code}.{exch}",
            code=code,
            exchange=exch,
            market=market,
            currency=currency,
            tencent_code=f"{exch.lower()}{code}",
        )

    @property
    def default_lot_size(self) -> int:
        if self.market == "CN":
            return 100
        return _HK_DEFAULT_LOTS.get(self.symbol, 100)

    @property
    def price_limit_pct(self) -> float | None:
        if self.market == "HK":
            return None
        if self.code.startswith(("688", "300", "301")):
            return 0.20
        if self.exchange == "BJ":
            return 0.30
        return 0.10


@dataclass(frozen=True)
class DateRange:
    start_date: str
    end_date: str

    def __post_init__(self) -> None:
        if self.start_date > self.end_date:
            raise ValueError(f"起始日期 ({self.start_date}) 不能晚于结束日期 ({self.end_date})")
