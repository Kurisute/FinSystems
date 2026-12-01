from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Protocol
import httpx

from app.core.symbols import default_lot_size, normalize_symbol
from app.storage.duckdb_store import duck_store

logger = logging.getLogger(__name__)


class MarketDataProvider(Protocol):
    """Abstract interface so data sources (Free / Futu / Longbridge / Tushare) remain pluggable."""

    def fetch_quotes(self, symbols: list[str]) -> list[dict[str, Any]]: ...
    def search_securities(self, query: str) -> list[dict[str, Any]]: ...
    def fetch_klines(
        self, symbol: str, period: str = "day", adjust: str = "qfq", count: int = 320
    ) -> list[dict[str, Any]]: ...


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        if val in ("", None, "-"):
            return default
        return float(val)
    except (TypeError, ValueError):
        return default


class FreeCompositeMarketProvider:
    """Zero-cost A-share + H-share provider backed by Tencent real-time feed + AKShare fallback."""

    QUOTE_URL = "http://qt.gtimg.cn/q="
    SEARCH_URL = "https://smartbox.gtimg.cn/s3/"
    KLINE_URL = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
    HK_KLINE_URL = "https://web.ifzq.gtimg.cn/appstock/app/hkfqkline/get"

    def __init__(self) -> None:
        self._headers = {
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
            ),
            "Referer": "https://gu.qq.com/",
        }

    def fetch_quotes(self, symbols: list[str]) -> list[dict[str, Any]]:
        if not symbols:
            return []
        parsed_list = []
        seen = set()
        for raw in symbols:
            try:
                p = normalize_symbol(raw)
                if p.symbol not in seen:
                    seen.add(p.symbol)
                    parsed_list.append(p)
            except ValueError:
                continue

        if not parsed_list:
            return []

        q_codes = ",".join(p.tencent_code for p in parsed_list)
        results: list[dict[str, Any]] = []
        try:
            with httpx.Client(timeout=6.0, headers=self._headers) as client:
                resp = client.get(f"{self.QUOTE_URL}{q_codes}")
                text = resp.content.decode("gbk", errors="ignore")
        except Exception as exc:
            logger.warning("Live quote fetch failed, using cached fallback: %s", exc)
            return self._fallback_quotes_from_db(parsed_list)

        by_tcode: dict[str, list[str]] = {}
        for line in text.strip().splitlines():
            if "=" not in line or "~" not in line:
                continue
            lhs, rhs = line.split("=", 1)
            tcode = lhs.strip().removeprefix("v_")
            parts = rhs.strip().strip('";').split("~")
            if len(parts) > 35:
                by_tcode[tcode] = parts

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        for p in parsed_list:
            parts = by_tcode.get(p.tencent_code)
            if not parts:
                continue

            name = parts[1].strip() or p.symbol
            price = _safe_float(parts[3])
            prev_close = _safe_float(parts[4])
            open_px = _safe_float(parts[5])
            raw_vol = _safe_float(parts[6])
            bid1 = _safe_float(parts[9])
            ask1 = _safe_float(parts[19])
            chg = _safe_float(parts[31])
            pct_chg = _safe_float(parts[32])
            high = _safe_float(parts[33])
            low = _safe_float(parts[34])
            raw_turnover = _safe_float(parts[37])
            turnover_rate = _safe_float(parts[38]) if p.market == "CN" else 0.0
            pe_ttm = _safe_float(parts[39])
            pb = _safe_float(parts[46]) if len(parts) > 46 else 0.0
            market_cap_yi = _safe_float(parts[45]) if len(parts) > 45 else 0.0

            # Unit normalization:
            # CN volume is in lots (100 shares) and turnover is in 10k CNY (万元).
            # HK volume is in shares and turnover is in HKD.
            if p.market == "CN":
                volume_shares = raw_vol * 100.0
                turnover_ccy = raw_turnover * 10000.0
            else:
                volume_shares = raw_vol
                turnover_ccy = raw_turnover

            lot_size = default_lot_size(p.market, p.symbol)
            duck_store.upsert_security(
                symbol=p.symbol,
                name=name,
                market=p.market,
                currency=p.currency,
                lot_size=lot_size,
            )

            results.append(
                {
                    "symbol": p.symbol,
                    "name": name,
                    "market": p.market,
                    "currency": p.currency,
                    "price": price,
                    "prev_close": prev_close,
                    "open": open_px,
                    "high": high,
                    "low": low,
                    "change": chg,
                    "pct_chg": pct_chg,
                    "volume": volume_shares,
                    "turnover": turnover_ccy,
                    "turnover_rate": turnover_rate,
                    "bid1": bid1,
                    "ask1": ask1,
                    "pe_ttm": pe_ttm,
                    "pb": pb,
                    "market_cap_yi": market_cap_yi,
                    "lot_size": lot_size,
                    "updated_at": now_str,
                }
            )

        return results

    def _fallback_quotes_from_db(self, parsed_list: list[Any]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        for p in parsed_list:
            bars = duck_store.get_bars(p.symbol, period="day", adjust="qfq", limit=2)
            if not bars:
                continue
            last = bars[-1]
            prev = bars[-2]["close"] if len(bars) > 1 else last["open"]
            chg = round(last["close"] - prev, 4)
            pct = round((chg / prev * 100.0) if prev else 0.0, 2)
            out.append(
                {
                    "symbol": p.symbol,
                    "name": p.symbol,
                    "market": p.market,
                    "currency": p.currency,
                    "price": last["close"],
                    "prev_close": prev,
                    "open": last["open"],
                    "high": last["high"],
                    "low": last["low"],
                    "change": chg,
                    "pct_chg": pct,
                    "volume": last["volume"],
                    "turnover": last["turnover"],
                    "turnover_rate": 0.0,
                    "bid1": last["close"],
                    "ask1": last["close"],
                    "pe_ttm": 0.0,
                    "pb": 0.0,
                    "market_cap_yi": 0.0,
                    "lot_size": default_lot_size(p.market, p.symbol),
                    "updated_at": now_str,
                }
            )
        return out

    def search_securities(self, query: str) -> list[dict[str, Any]]:
        q = query.strip()
        if not q:
            return []
        matches: list[dict[str, Any]] = []
        try:
            with httpx.Client(timeout=5.0, headers=self._headers) as client:
                resp = client.get(self.SEARCH_URL, params={"v": "2", "q": q, "t": "all"})
                raw_txt = resp.text
            # Format: v_hint="sh~600519~贵州茅台~gzmt~GP-A^hk~00700~腾讯控股~txkg~GP-HK"
            if '"' in raw_txt:
                payload = raw_txt.split('"', 1)[1].rsplit('"', 1)[0]
                payload = payload.encode("utf-8").decode("unicode_escape", errors="ignore")
            else:
                payload = ""
            # Handle unicode escape safely if smartbox returns \uXXXX
            raw_inner = raw_txt.split('"', 1)[1].rsplit('"', 1)[0] if '"' in raw_txt else ""
            if "\\u" in raw_inner:
                payload = raw_inner.encode("latin1", errors="ignore").decode("unicode_escape", errors="ignore")
            else:
                payload = raw_inner

            for item in payload.split("^"):
                fields = item.split("~")
                if len(fields) < 5:
                    continue
                mkt_prefix, code, name, _pinyin, sec_type = (
                    fields[0].lower(),
                    fields[1],
                    fields[2],
                    fields[3],
                    fields[4].upper(),
                )
                if mkt_prefix not in ("sh", "sz", "bj", "hk"):
                    continue
                if not (sec_type.startswith("GP") or sec_type in ("ETF", "LOF", "HK")):
                    continue
                try:
                    p = normalize_symbol(f"{mkt_prefix}{code}")
                except ValueError:
                    continue
                matches.append(
                    {
                        "symbol": p.symbol,
                        "name": name,
                        "market": p.market,
                        "currency": p.currency,
                        "type": sec_type,
                    }
                )
                if len(matches) >= 12:
                    break
        except Exception as exc:
            logger.warning("Security search error for %s: %s", q, exc)

        if not matches:
            try:
                p = normalize_symbol(q)
                quotes = self.fetch_quotes([p.symbol])
                if quotes:
                    matches.append(
                        {
                            "symbol": quotes[0]["symbol"],
                            "name": quotes[0]["name"],
                            "market": quotes[0]["market"],
                            "currency": quotes[0]["currency"],
                            "type": "EQUITY",
                        }
                    )
            except ValueError:
                pass
        return matches

    def fetch_klines(
        self,
        symbol: str,
        period: str = "day",
        adjust: str = "qfq",
        count: int = 360,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> list[dict[str, Any]]:
        p = normalize_symbol(symbol)
        period_norm = period if period in ("day", "week", "month") else "day"
        adjust_norm = adjust if adjust in ("qfq", "hfq", "none") else "qfq"
        fq_param = "" if adjust_norm == "none" else adjust_norm

        start_s = start_date or ""
        end_s = end_date or ""
        param_str = f"{p.tencent_code},{period_norm},{start_s},{end_s},{count},{fq_param}"
        url = self.HK_KLINE_URL if (p.market == "HK" and fq_param) else self.KLINE_URL

        raw_bars: list[list[Any]] = []
        try:
            with httpx.Client(timeout=8.0, headers=self._headers) as client:
                resp = client.get(url, params={"param": param_str})
                data = resp.json().get("data", {})
                stock_node = data.get(p.tencent_code, {}) if isinstance(data, dict) else {}
                for candidate_key in (f"{fq_param}{period_norm}", period_norm, f"qfq{period_norm}"):
                    if candidate_key in stock_node and stock_node[candidate_key]:
                        raw_bars = stock_node[candidate_key]
                        break
                if not raw_bars and p.market == "HK":
                    # Fallback to standard fqkline endpoint
                    resp2 = client.get(
                        self.KLINE_URL,
                        params={"param": f"{p.tencent_code},{period_norm},{start_s},{end_s},{count},"},
                    )
                    d2 = resp2.json().get("data", {}).get(p.tencent_code, {})
                    raw_bars = d2.get(period_norm, [])
        except Exception as exc:
            logger.warning("Primary kline fetch failed for %s (%s), trying AKShare/cache: %s", p.symbol, exc, url)

        if not raw_bars:
            raw_bars = self._fetch_klines_akshare_fallback(p, period_norm, adjust_norm)

        if raw_bars:
            rows_to_upsert: list[tuple[Any, ...]] = []
            prev_close: float | None = None
            for item in raw_bars:
                if len(item) < 6:
                    continue
                t_date = str(item[0])[:10]
                o = _safe_float(item[1])
                c = _safe_float(item[2])
                h = _safe_float(item[3])
                l = _safe_float(item[4])
                v_raw = _safe_float(item[5])
                vol = v_raw * 100.0 if p.market == "CN" else v_raw
                turnover = _safe_float(item[8]) * 10000.0 if len(item) > 8 and p.market == "CN" else vol * c
                pct = round(((c - prev_close) / prev_close * 100.0), 3) if prev_close else 0.0
                prev_close = c
                rows_to_upsert.append((p.symbol, period_norm, adjust_norm, t_date, o, h, l, c, vol, turnover, pct))
            duck_store.upsert_bars(rows_to_upsert)

        return duck_store.get_bars(
            symbol=p.symbol,
            period=period_norm,
            adjust=adjust_norm,
            start_date=start_date,
            end_date=end_date,
            limit=count,
        )

    def _fetch_klines_akshare_fallback(
        self, p: Any, period: str, adjust: str
    ) -> list[list[Any]]:
        try:
            import akshare as ak

            ak_period = {"day": "daily", "week": "weekly", "month": "monthly"}.get(period, "daily")
            ak_adj = "" if adjust == "none" else adjust
            if p.market == "CN":
                df = ak.stock_zh_a_hist(symbol=p.code, period=ak_period, adjust=ak_adj)
            else:
                df = ak.stock_hk_hist(symbol=p.code, period=ak_period, adjust=ak_adj)
            if df is None or df.empty:
                return []
            bars: list[list[Any]] = []
            for _, row in df.tail(500).iterrows():
                bars.append(
                    [
                        str(row.get("日期", "")),
                        float(row.get("开盘", 0.0)),
                        float(row.get("收盘", 0.0)),
                        float(row.get("最高", 0.0)),
                        float(row.get("最低", 0.0)),
                        float(row.get("成交量", 0.0)),
                    ]
                )
            return bars
        except Exception as exc:
            logger.warning("AKShare kline fallback failed for %s: %s", p.symbol, exc)
            return []


market_provider = FreeCompositeMarketProvider()
