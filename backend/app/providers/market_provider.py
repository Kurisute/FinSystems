from __future__ import annotations

import logging
import time
from datetime import datetime
from typing import Any, Protocol

import httpx

from app.core.symbols import ParsedSymbol, default_lot_size, normalize_symbol
from app.storage.duckdb_store import duck_store
from app.storage.sqlite_store import sqlite_store

logger = logging.getLogger(__name__)


PROVIDER_CATALOG: list[dict[str, Any]] = [
    {
        "id": "tencent",
        "name": "腾讯财经极速源 (gtimg)",
        "badge": "默认推荐 · 极低延迟",
        "description": "支持沪深北 A 股与港股实时五档/盘口快照、智能拼音搜索与前/后复权 K 线，无需 Token，响应通常 <120ms。",
        "supports_realtime": True,
        "supports_hk": True,
        "requires_token": False,
    },
    {
        "id": "eastmoney",
        "name": "东方财富行情源 (Eastmoney)",
        "badge": "字段丰富 · 复权精准",
        "description": "直连东方财富 push2 / push2his 行情网关，提供高精度 PE/PB/换手率/总市值与历史复权日周月 K 线。",
        "supports_realtime": True,
        "supports_hk": True,
        "requires_token": False,
    },
    {
        "id": "sina",
        "name": "新浪财经实时源 (Sina Finance)",
        "badge": "老牌稳定 · 异构容灾",
        "description": "经典 hq.sinajs 实时行情通道，适合在单一运营商网络抖动时作为主源或异构热备。",
        "supports_realtime": True,
        "supports_hk": True,
        "requires_token": False,
    },
    {
        "id": "akshare",
        "name": "AKShare / Tushare 投研聚合源",
        "badge": "投研接口 · 可挂 Token",
        "description": "基于开源 AKShare 与可选 Tushare Pro Token 拉取标准化历史量价序列，适合深度回测与多源交叉校验。",
        "supports_realtime": True,
        "supports_hk": True,
        "requires_token": False,
    },
    {
        "id": "offline",
        "name": "本地 DuckDB 离线缓存模式",
        "badge": "零外网请求 · 隐私离线",
        "description": "完全不发起任何外部网络请求，仅从本地 DuckDB 历史库读取已归档 K 线与快照，适合无网环境或纯粹离线回测。",
        "supports_realtime": False,
        "supports_hk": True,
        "requires_token": False,
    },
]


MAJOR_INDICES = [
    ("sh000001", "1.000001", "sh000001", "000001.SH", "上证指数", "CN"),
    ("sz399001", "0.399001", "sz399001", "399001.SZ", "深证成指", "CN"),
    ("sh000300", "1.000300", "sh000300", "000300.SH", "沪深300", "CN"),
    ("hkHSI", "100.HSI", "rt_hkHSI", "HSI.HK", "恒生指数", "HK"),
    ("hkHSTECH", "124.HSTECH", "rt_hkHSTECH", "HSTECH.HK", "恒生科技", "HK"),
]


class MarketDataProvider(Protocol):
    """Abstract interface so data sources remain pluggable."""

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
    """Multi-channel A-share + H-share market router driven by user settings (Tencent / Eastmoney / Sina / AKShare / Offline)."""

    TENCENT_QUOTE_URL = "http://qt.gtimg.cn/q="
    TENCENT_SEARCH_URL = "https://smartbox.gtimg.cn/s3/"
    TENCENT_KLINE_URL = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
    TENCENT_HK_KLINE_URL = "https://web.ifzq.gtimg.cn/appstock/app/hkfqkline/get"

    EASTMONEY_QUOTE_URL = "https://push2.eastmoney.com/api/qt/ulist.np/get"
    EASTMONEY_KLINE_URL = "https://push2his.eastmoney.com/api/qt/stock/kline/get"

    SINA_QUOTE_URL = "https://hq.sinajs.cn/list="

    def __init__(self) -> None:
        self._ua = (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
        )
        self.last_active_provider: str = "tencent"

    def _market_cfg(self) -> dict[str, Any]:
        return sqlite_store.get_user_settings().get("market", {})

    def _make_client(self, timeout_override: float | None = None, referer: str = "https://gu.qq.com/") -> httpx.Client:
        cfg = self._market_cfg()
        timeout = float(timeout_override or cfg.get("request_timeout_sec") or 6.0)
        timeout = max(2.0, min(timeout, 25.0))
        proxy = (cfg.get("custom_http_proxy") or "").strip() or None
        kwargs: dict[str, Any] = {
            "timeout": timeout,
            "headers": {"User-Agent": self._ua, "Referer": referer},
        }
        if proxy:
            kwargs["proxy"] = proxy
        return httpx.Client(**kwargs)

    def _provider_chain(self, primary_override: str | None = None) -> list[str]:
        cfg = self._market_cfg()
        primary = (primary_override or cfg.get("primary_provider") or "tencent").lower()
        if primary == "offline":
            return ["offline"]
        auto_fb = bool(cfg.get("auto_fallback", True)) if primary_override is None else False
        if not auto_fb:
            return [primary]
        chain = [primary]
        for cand in ("tencent", "eastmoney", "sina"):
            if cand not in chain:
                chain.append(cand)
        return chain

    @staticmethod
    def _parse_symbols(symbols: list[str]) -> list[ParsedSymbol]:
        parsed_list: list[ParsedSymbol] = []
        seen: set[str] = set()
        for raw in symbols:
            try:
                p = normalize_symbol(raw)
                if p.symbol not in seen:
                    seen.add(p.symbol)
                    parsed_list.append(p)
            except ValueError:
                continue
        return parsed_list

    # -------------------------------------------------------------------------
    # Public Multi-Channel Entrypoints
    # -------------------------------------------------------------------------
    def fetch_quotes(
        self, symbols: list[str], provider_override: str | None = None
    ) -> list[dict[str, Any]]:
        parsed_list = self._parse_symbols(symbols)
        if not parsed_list:
            return []

        chain = self._provider_chain(provider_override)
        if chain == ["offline"]:
            self.last_active_provider = "offline"
            return self._fallback_quotes_from_db(parsed_list)

        for provider in chain:
            try:
                if provider == "tencent":
                    res = self._fetch_quotes_tencent(parsed_list)
                elif provider == "eastmoney":
                    res = self._fetch_quotes_eastmoney(parsed_list)
                elif provider == "sina":
                    res = self._fetch_quotes_sina(parsed_list)
                elif provider == "akshare":
                    # AKShare uses Eastmoney real-time push gateway under the hood; query targeted symbols fast
                    res = self._fetch_quotes_eastmoney(parsed_list) or self._fetch_quotes_tencent(parsed_list)
                else:
                    res = self._fetch_quotes_tencent(parsed_list)

                if res:
                    self.last_active_provider = provider
                    return res
            except Exception as exc:
                logger.warning("Quote provider '%s' failed: %s", provider, exc)

        if provider_override is not None:
            return []

        self.last_active_provider = "offline_fallback"
        return self._fallback_quotes_from_db(parsed_list)

    def fetch_major_indices(self) -> list[dict[str, Any]]:
        chain = self._provider_chain()
        if chain == ["offline"]:
            return []

        for provider in chain:
            try:
                if provider in ("eastmoney", "akshare"):
                    res = self._fetch_indices_eastmoney()
                elif provider == "sina":
                    res = self._fetch_indices_sina()
                else:
                    res = self._fetch_indices_tencent()
                if res:
                    return res
            except Exception as exc:
                logger.debug("Index provider '%s' failed: %s", provider, exc)
        return []

    def probe_channel(self, provider_id: str) -> dict[str, Any]:
        meta = next((c for c in PROVIDER_CATALOG if c["id"] == provider_id), None)
        label = meta["name"] if meta else provider_id
        t0 = time.perf_counter()

        if provider_id == "offline":
            bars = duck_store.get_bars("600519.SH", period="day", adjust="qfq", limit=2)
            ms = round((time.perf_counter() - t0) * 1000.0, 1)
            return {
                "provider": "offline",
                "name": label,
                "status": "ok",
                "latency_ms": ms,
                "sample_price": bars[-1]["close"] if bars else None,
                "detail": f"本地 DuckDB 就绪（缓存样本 K 线 {len(bars)} 条）",
            }

        test_parsed = self._parse_symbols(["600519.SH", "00700.HK"])
        try:
            if provider_id == "tencent":
                quotes = self._fetch_quotes_tencent(test_parsed)
            elif provider_id == "eastmoney":
                quotes = self._fetch_quotes_eastmoney(test_parsed)
            elif provider_id == "sina":
                quotes = self._fetch_quotes_sina(test_parsed)
            elif provider_id == "akshare":
                quotes = self._fetch_quotes_eastmoney(test_parsed)
            else:
                return {
                    "provider": provider_id,
                    "name": label,
                    "status": "error",
                    "latency_ms": None,
                    "sample_price": None,
                    "detail": f"未知渠道: {provider_id}",
                }

            ms = round((time.perf_counter() - t0) * 1000.0, 1)
            if quotes:
                sample = quotes[0]
                return {
                    "provider": provider_id,
                    "name": label,
                    "status": "ok",
                    "latency_ms": ms,
                    "sample_price": sample["price"],
                    "detail": f"成功拉取 {len(quotes)} 只 A/H 样本（{sample['name']} {sample['price']}）",
                }
            return {
                "provider": provider_id,
                "name": label,
                "status": "error",
                "latency_ms": ms,
                "sample_price": None,
                "detail": "接口返回空数据或被网络拦截",
            }
        except Exception as exc:
            ms = round((time.perf_counter() - t0) * 1000.0, 1)
            return {
                "provider": provider_id,
                "name": label,
                "status": "error",
                "latency_ms": ms,
                "sample_price": None,
                "detail": str(exc),
            }

    # -------------------------------------------------------------------------
    # Provider Implementations: Quotes & Indices
    # -------------------------------------------------------------------------
    def _fetch_quotes_tencent(self, parsed_list: list[ParsedSymbol]) -> list[dict[str, Any]]:
        q_codes = ",".join(p.tencent_code for p in parsed_list)
        with self._make_client(referer="https://gu.qq.com/") as client:
            resp = client.get(f"{self.TENCENT_QUOTE_URL}{q_codes}")
            text = resp.content.decode("gbk", errors="ignore")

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
        results: list[dict[str, Any]] = []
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

            if p.market == "CN":
                volume_shares = raw_vol * 100.0
                turnover_ccy = raw_turnover * 10000.0
            else:
                volume_shares = raw_vol
                turnover_ccy = raw_turnover

            results.append(
                self._finalize_quote(
                    p=p,
                    name=name,
                    price=price,
                    prev_close=prev_close,
                    open_px=open_px,
                    high=high,
                    low=low,
                    chg=chg,
                    pct_chg=pct_chg,
                    volume_shares=volume_shares,
                    turnover_ccy=turnover_ccy,
                    turnover_rate=turnover_rate,
                    bid1=bid1,
                    ask1=ask1,
                    pe_ttm=pe_ttm,
                    pb=pb,
                    market_cap_yi=market_cap_yi,
                    now_str=now_str,
                )
            )
        return results

    @staticmethod
    def _eastmoney_secid(p: ParsedSymbol) -> str:
        if p.exchange == "HK":
            return f"116.{p.code}"
        if p.exchange == "SH":
            return f"1.{p.code}"
        return f"0.{p.code}"

    def _fetch_quotes_eastmoney(self, parsed_list: list[ParsedSymbol]) -> list[dict[str, Any]]:
        secid_map = {self._eastmoney_secid(p): p for p in parsed_list}
        params = {
            "fltt": "2",
            "invt": "2",
            "fields": "f2,f3,f4,f5,f6,f8,f9,f12,f13,f14,f15,f16,f17,f18,f20,f23",
            "secids": ",".join(secid_map.keys()),
        }
        with self._make_client(referer="https://quote.eastmoney.com/") as client:
            resp = client.get(self.EASTMONEY_QUOTE_URL, params=params)
            diff = (resp.json().get("data") or {}).get("diff") or []

        by_secid: dict[str, dict[str, Any]] = {}
        for row in diff:
            if not isinstance(row, dict):
                continue
            secid = f"{row.get('f13')}.{row.get('f12')}"
            by_secid[secid] = row

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        results: list[dict[str, Any]] = []
        for secid, p in secid_map.items():
            row = by_secid.get(secid)
            if not row:
                continue
            price = _safe_float(row.get("f2"))
            prev_close = _safe_float(row.get("f18"))
            if price <= 0 and prev_close > 0:
                price = prev_close
            raw_vol = _safe_float(row.get("f5"))
            volume_shares = raw_vol * 100.0 if p.market == "CN" else raw_vol
            turnover_ccy = _safe_float(row.get("f6"))
            mcap_raw = _safe_float(row.get("f20"))
            market_cap_yi = round(mcap_raw / 1e8, 2) if mcap_raw > 0 else 0.0

            results.append(
                self._finalize_quote(
                    p=p,
                    name=str(row.get("f14") or p.symbol).strip(),
                    price=price,
                    prev_close=prev_close,
                    open_px=_safe_float(row.get("f17"), prev_close),
                    high=_safe_float(row.get("f15"), price),
                    low=_safe_float(row.get("f16"), price),
                    chg=_safe_float(row.get("f4")),
                    pct_chg=_safe_float(row.get("f3")),
                    volume_shares=volume_shares,
                    turnover_ccy=turnover_ccy,
                    turnover_rate=_safe_float(row.get("f8")),
                    bid1=price,
                    ask1=price,
                    pe_ttm=_safe_float(row.get("f9")),
                    pb=_safe_float(row.get("f23")),
                    market_cap_yi=market_cap_yi,
                    now_str=now_str,
                )
            )
        return results

    def _fetch_quotes_sina(self, parsed_list: list[ParsedSymbol]) -> list[dict[str, Any]]:
        code_map: dict[str, ParsedSymbol] = {}
        for p in parsed_list:
            scode = f"rt_hk{p.code}" if p.market == "HK" else f"{p.exchange.lower()}{p.code}"
            code_map[scode] = p

        with self._make_client(referer="https://finance.sina.com.cn/") as client:
            resp = client.get(f"{self.SINA_QUOTE_URL}{','.join(code_map.keys())}")
            text = resp.content.decode("gbk", errors="ignore")

        by_scode: dict[str, list[str]] = {}
        for line in text.strip().splitlines():
            if "=" not in line or '"' not in line:
                continue
            lhs, rhs = line.split("=", 1)
            scode = lhs.strip().rsplit("hq_str_", 1)[-1]
            inner = rhs.split('"', 1)[1].rsplit('"', 1)[0]
            if inner:
                by_scode[scode] = inner.split(",")

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        results: list[dict[str, Any]] = []
        for scode, p in code_map.items():
            f = by_scode.get(scode)
            if not f or len(f) < 10:
                continue
            if p.market == "HK":
                name = (f[1] or f[0] or p.symbol).strip()
                open_px = _safe_float(f[2])
                prev_close = _safe_float(f[3])
                high = _safe_float(f[4])
                low = _safe_float(f[5])
                price = _safe_float(f[6], prev_close)
                chg = _safe_float(f[7], round(price - prev_close, 4))
                pct_chg = _safe_float(f[8])
                bid1 = _safe_float(f[9], price)
                ask1 = _safe_float(f[10], price)
                turnover_ccy = _safe_float(f[11]) if len(f) > 11 else 0.0
                volume_shares = _safe_float(f[12]) if len(f) > 12 else 0.0
            else:
                name = (f[0] or p.symbol).strip()
                open_px = _safe_float(f[1])
                prev_close = _safe_float(f[2])
                price = _safe_float(f[3], prev_close)
                high = _safe_float(f[4])
                low = _safe_float(f[5])
                bid1 = _safe_float(f[6], price)
                ask1 = _safe_float(f[7], price)
                volume_shares = _safe_float(f[8])
                turnover_ccy = _safe_float(f[9])
                chg = round(price - prev_close, 4) if prev_close > 0 else 0.0
                pct_chg = round((chg / prev_close) * 100.0, 2) if prev_close > 0 else 0.0

            results.append(
                self._finalize_quote(
                    p=p,
                    name=name,
                    price=price,
                    prev_close=prev_close,
                    open_px=open_px,
                    high=high,
                    low=low,
                    chg=chg,
                    pct_chg=pct_chg,
                    volume_shares=volume_shares,
                    turnover_ccy=turnover_ccy,
                    turnover_rate=0.0,
                    bid1=bid1,
                    ask1=ask1,
                    pe_ttm=0.0,
                    pb=0.0,
                    market_cap_yi=0.0,
                    now_str=now_str,
                )
            )
        return results

    def _finalize_quote(
        self,
        p: ParsedSymbol,
        name: str,
        price: float,
        prev_close: float,
        open_px: float,
        high: float,
        low: float,
        chg: float,
        pct_chg: float,
        volume_shares: float,
        turnover_ccy: float,
        turnover_rate: float,
        bid1: float,
        ask1: float,
        pe_ttm: float,
        pb: float,
        market_cap_yi: float,
        now_str: str,
    ) -> dict[str, Any]:
        lot_size = default_lot_size(p.market, p.symbol)
        duck_store.upsert_security(
            symbol=p.symbol,
            name=name,
            market=p.market,
            currency=p.currency,
            lot_size=lot_size,
        )
        return {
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

    def _fetch_indices_tencent(self) -> list[dict[str, Any]]:
        q_str = ",".join(item[0] for item in MAJOR_INDICES)
        out: list[dict[str, Any]] = []
        with self._make_client(referer="https://gu.qq.com/") as client:
            resp = client.get(f"{self.TENCENT_QUOTE_URL}{q_str}")
            text = resp.content.decode("gbk", errors="ignore")
        by_code: dict[str, list[str]] = {}
        for line in text.strip().splitlines():
            if "=" not in line or "~" not in line:
                continue
            lhs, rhs = line.split("=", 1)
            by_code[lhs.strip().removeprefix("v_")] = rhs.strip().strip('";').split("~")

        for tcode, _em, _sina, canonical, label, mkt in MAJOR_INDICES:
            parts = by_code.get(tcode)
            if not parts or len(parts) < 35:
                continue
            out.append(
                {
                    "symbol": canonical,
                    "name": label,
                    "market": mkt,
                    "price": _safe_float(parts[3]),
                    "change": _safe_float(parts[31]),
                    "pct_chg": _safe_float(parts[32]),
                    "high": _safe_float(parts[33]),
                    "low": _safe_float(parts[34]),
                }
            )
        return out

    def _fetch_indices_eastmoney(self) -> list[dict[str, Any]]:
        secids = ",".join(item[1] for item in MAJOR_INDICES)
        with self._make_client(referer="https://quote.eastmoney.com/") as client:
            resp = client.get(
                self.EASTMONEY_QUOTE_URL,
                params={"fltt": "2", "invt": "2", "fields": "f2,f3,f4,f12,f13,f15,f16", "secids": secids},
            )
            diff = (resp.json().get("data") or {}).get("diff") or []
        by_secid = {f"{r.get('f13')}.{r.get('f12')}": r for r in diff if isinstance(r, dict)}
        out: list[dict[str, Any]] = []
        for _tcode, em_secid, _sina, canonical, label, mkt in MAJOR_INDICES:
            row = by_secid.get(em_secid)
            if not row:
                continue
            out.append(
                {
                    "symbol": canonical,
                    "name": label,
                    "market": mkt,
                    "price": _safe_float(row.get("f2")),
                    "change": _safe_float(row.get("f4")),
                    "pct_chg": _safe_float(row.get("f3")),
                    "high": _safe_float(row.get("f15")),
                    "low": _safe_float(row.get("f16")),
                }
            )
        return out

    def _fetch_indices_sina(self) -> list[dict[str, Any]]:
        scodes = ",".join(item[2] for item in MAJOR_INDICES)
        with self._make_client(referer="https://finance.sina.com.cn/") as client:
            resp = client.get(f"{self.SINA_QUOTE_URL}{scodes}")
            text = resp.content.decode("gbk", errors="ignore")
        by_scode: dict[str, list[str]] = {}
        for line in text.strip().splitlines():
            if "=" not in line or '"' not in line:
                continue
            lhs, rhs = line.split("=", 1)
            scode = lhs.strip().rsplit("hq_str_", 1)[-1]
            inner = rhs.split('"', 1)[1].rsplit('"', 1)[0]
            if inner:
                by_scode[scode] = inner.split(",")

        out: list[dict[str, Any]] = []
        for _tc, _em, scode, canonical, label, mkt in MAJOR_INDICES:
            f = by_scode.get(scode)
            if not f or len(f) < 9:
                continue
            if mkt == "HK":
                px = _safe_float(f[6])
                chg = _safe_float(f[7])
                pct = _safe_float(f[8])
                high = _safe_float(f[4], px)
                low = _safe_float(f[5], px)
            else:
                prev = _safe_float(f[2])
                px = _safe_float(f[3], prev)
                high = _safe_float(f[4], px)
                low = _safe_float(f[5], px)
                chg = round(px - prev, 2) if prev > 0 else 0.0
                pct = round((chg / prev) * 100.0, 2) if prev > 0 else 0.0
            out.append(
                {
                    "symbol": canonical,
                    "name": label,
                    "market": mkt,
                    "price": px,
                    "change": chg,
                    "pct_chg": pct,
                    "high": high,
                    "low": low,
                }
            )
        return out

    def _fallback_quotes_from_db(self, parsed_list: list[ParsedSymbol]) -> list[dict[str, Any]]:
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

    # -------------------------------------------------------------------------
    # Security Search & Historical K-lines
    # -------------------------------------------------------------------------
    def search_securities(self, query: str) -> list[dict[str, Any]]:
        q = query.strip()
        if not q:
            return []
        cfg = self._market_cfg()
        if cfg.get("primary_provider") == "offline":
            try:
                p = normalize_symbol(q)
                return [
                    {
                        "symbol": p.symbol,
                        "name": p.symbol,
                        "market": p.market,
                        "currency": p.currency,
                        "type": "OFFLINE",
                    }
                ]
            except ValueError:
                return []

        matches: list[dict[str, Any]] = []
        try:
            with self._make_client(timeout_override=5.0, referer="https://gu.qq.com/") as client:
                resp = client.get(self.TENCENT_SEARCH_URL, params={"v": "2", "q": q, "t": "all"})
                raw_txt = resp.text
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

        cfg = self._market_cfg()
        primary = (cfg.get("primary_provider") or "tencent").lower()
        auto_fb = bool(cfg.get("auto_fallback", True))

        if primary != "offline":
            raw_bars: list[list[Any]] = []
            kline_chain = [primary]
            if auto_fb:
                for cand in ("tencent", "eastmoney", "akshare"):
                    if cand not in kline_chain:
                        kline_chain.append(cand)

            for provider in kline_chain:
                if provider == "eastmoney":
                    raw_bars = self._fetch_klines_eastmoney(p, period_norm, adjust_norm, count)
                elif provider == "akshare":
                    raw_bars = self._fetch_klines_tushare_or_akshare(p, period_norm, adjust_norm)
                else:
                    raw_bars = self._fetch_klines_tencent(p, period_norm, adjust_norm, count, start_date, end_date)
                if raw_bars:
                    break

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
                    vol = _safe_float(item[5])
                    turnover = _safe_float(item[6]) if len(item) > 6 and _safe_float(item[6]) > 0 else vol * c
                    pct = (
                        _safe_float(item[7])
                        if len(item) > 7 and item[7] is not None
                        else (round(((c - prev_close) / prev_close * 100.0), 3) if prev_close else 0.0)
                    )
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

    def _fetch_klines_tencent(
        self,
        p: ParsedSymbol,
        period_norm: str,
        adjust_norm: str,
        count: int,
        start_date: str | None,
        end_date: str | None,
    ) -> list[list[Any]]:
        fq_param = "" if adjust_norm == "none" else adjust_norm
        start_s = start_date or ""
        end_s = end_date or ""
        param_str = f"{p.tencent_code},{period_norm},{start_s},{end_s},{count},{fq_param}"
        url = self.TENCENT_HK_KLINE_URL if (p.market == "HK" and fq_param) else self.TENCENT_KLINE_URL

        raw_bars: list[list[Any]] = []
        try:
            with self._make_client(timeout_override=8.0, referer="https://gu.qq.com/") as client:
                resp = client.get(url, params={"param": param_str})
                data = resp.json().get("data", {})
                stock_node = data.get(p.tencent_code, {}) if isinstance(data, dict) else {}
                for candidate_key in (f"{fq_param}{period_norm}", period_norm, f"qfq{period_norm}"):
                    if candidate_key in stock_node and stock_node[candidate_key]:
                        raw_bars = stock_node[candidate_key]
                        break
                if not raw_bars and p.market == "HK":
                    resp2 = client.get(
                        self.TENCENT_KLINE_URL,
                        params={"param": f"{p.tencent_code},{period_norm},{start_s},{end_s},{count},"},
                    )
                    d2 = resp2.json().get("data", {}).get(p.tencent_code, {})
                    raw_bars = d2.get(period_norm, [])
        except Exception as exc:
            logger.warning("Tencent kline fetch failed for %s: %s", p.symbol, exc)
            return []

        normalized: list[list[Any]] = []
        for item in raw_bars:
            if len(item) < 6:
                continue
            v_raw = _safe_float(item[5])
            vol = v_raw * 100.0 if p.market == "CN" else v_raw
            turnover = _safe_float(item[8]) * 10000.0 if len(item) > 8 and p.market == "CN" else vol * _safe_float(item[2])
            normalized.append([item[0], item[1], item[2], item[3], item[4], vol, turnover, None])
        return normalized

    def _fetch_klines_eastmoney(
        self, p: ParsedSymbol, period_norm: str, adjust_norm: str, count: int
    ) -> list[list[Any]]:
        klt = {"day": "101", "week": "102", "month": "103"}.get(period_norm, "101")
        fqt = {"qfq": "1", "hfq": "2", "none": "0"}.get(adjust_norm, "1")
        params = {
            "secid": self._eastmoney_secid(p),
            "klt": klt,
            "fqt": fqt,
            "lmt": str(count),
            "end": "20500101",
            "fields1": "f1,f2,f3,f4,f5,f6",
            "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59",
        }
        try:
            with self._make_client(timeout_override=8.0, referer="https://quote.eastmoney.com/") as client:
                resp = client.get(self.EASTMONEY_KLINE_URL, params=params)
                klines = ((resp.json().get("data") or {}).get("klines")) or []
            out: list[list[Any]] = []
            for line in klines:
                parts = str(line).split(",")
                if len(parts) < 9:
                    continue
                vol_raw = _safe_float(parts[5])
                vol = vol_raw * 100.0 if p.market == "CN" else vol_raw
                turnover = _safe_float(parts[6])
                pct = _safe_float(parts[8])
                out.append([parts[0], parts[1], parts[2], parts[3], parts[4], vol, turnover, pct])
            return out
        except Exception as exc:
            logger.warning("Eastmoney kline fetch failed for %s: %s", p.symbol, exc)
            return []

    def _fetch_klines_tushare_or_akshare(
        self, p: ParsedSymbol, period: str, adjust: str
    ) -> list[list[Any]]:
        cfg = self._market_cfg()
        ts_token = (cfg.get("tushare_token") or "").strip()
        if ts_token and period == "day" and adjust == "none" and p.market == "CN":
            try:
                with self._make_client(timeout_override=8.0) as client:
                    resp = client.post(
                        "https://api.tushare.pro",
                        json={
                            "api_name": "daily",
                            "token": ts_token,
                            "params": {"ts_code": p.symbol},
                            "fields": "trade_date,open,high,low,close,vol,amount,pct_chg",
                        },
                    )
                    data = resp.json().get("data") or {}
                    items = data.get("items") or []
                    if items:
                        out = []
                        for r in reversed(items[:500]):
                            td = f"{r[0][:4]}-{r[0][4:6]}-{r[0][6:8]}"
                            out.append([td, r[1], r[4], r[2], r[3], _safe_float(r[5]) * 100.0, _safe_float(r[6]) * 1000.0, r[7]])
                        return out
            except Exception as exc:
                logger.warning("Tushare daily fetch failed for %s: %s", p.symbol, exc)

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
                vol_raw = float(row.get("成交量", 0.0))
                vol = vol_raw * 100.0 if p.market == "CN" else vol_raw
                bars.append(
                    [
                        str(row.get("日期", "")),
                        float(row.get("开盘", 0.0)),
                        float(row.get("收盘", 0.0)),
                        float(row.get("最高", 0.0)),
                        float(row.get("最低", 0.0)),
                        vol,
                        float(row.get("成交额", 0.0)),
                        None,
                    ]
                )
            return bars
        except Exception as exc:
            logger.warning("AKShare kline fallback failed for %s: %s", p.symbol, exc)
            return []


market_provider = FreeCompositeMarketProvider()
