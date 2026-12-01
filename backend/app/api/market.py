from __future__ import annotations

import asyncio
from typing import Any
import httpx
from fastapi import APIRouter, HTTPException, Query, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

from app.core.config import settings
from app.core.symbols import normalize_symbol
from app.providers.market_provider import _safe_float, market_provider
from app.storage.duckdb_store import duck_store
from app.storage.sqlite_store import sqlite_store

router = APIRouter(prefix="/api/market", tags=["market"])


class WatchlistUpsertRequest(BaseModel):
    symbol: str
    name: str | None = None
    group_name: str = "默认自选"
    target_buy_price: float | None = None
    intrinsic_value: float | None = None
    notes: str | None = None


MAJOR_INDICES = [
    ("sh000001", "000001.SH", "上证指数", "CN"),
    ("sz399001", "399001.SZ", "深证成指", "CN"),
    ("sh000300", "000300.SH", "沪深300", "CN"),
    ("hkHSI", "HSI.HK", "恒生指数", "HK"),
    ("hkHSTECH", "HSTECH.HK", "恒生科技", "HK"),
]


def fetch_major_indices() -> list[dict[str, Any]]:
    q_str = ",".join(item[0] for item in MAJOR_INDICES)
    out: list[dict[str, Any]] = []
    try:
        with httpx.Client(timeout=5.0) as client:
            resp = client.get(f"http://qt.gtimg.cn/q={q_str}")
            text = resp.content.decode("gbk", errors="ignore")
        by_code: dict[str, list[str]] = {}
        for line in text.strip().splitlines():
            if "=" not in line or "~" not in line:
                continue
            lhs, rhs = line.split("=", 1)
            by_code[lhs.strip().removeprefix("v_")] = rhs.strip().strip('";').split("~")

        for tcode, canonical, label, mkt in MAJOR_INDICES:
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
    except Exception:
        pass
    return out


def build_enriched_watchlist() -> list[dict[str, Any]]:
    items = sqlite_store.list_watchlist()
    symbols = [it["symbol"] for it in items]
    quotes = market_provider.fetch_quotes(symbols)
    quote_map = {q["symbol"]: q for q in quotes}

    enriched: list[dict[str, Any]] = []
    for it in items:
        q = quote_map.get(it["symbol"], {})
        px = float(q.get("price") or 0.0)
        target_buy = it.get("target_buy_price")
        iv = it.get("intrinsic_value")

        below_buy_target = bool(px > 0 and target_buy and px <= float(target_buy))
        upside_pct = round(((float(iv) - px) / px * 100.0), 2) if (px > 0 and iv) else None

        enriched.append(
            {
                **it,
                "quote": q,
                "below_target_buy": below_buy_target,
                "upside_to_iv_pct": upside_pct,
            }
        )
    return enriched


@router.get("/indices")
async def get_indices() -> dict[str, Any]:
    data = await asyncio.to_thread(fetch_major_indices)
    return {"indices": data}


@router.get("/watchlist")
async def get_watchlist() -> dict[str, Any]:
    items, indices = await asyncio.gather(
        asyncio.to_thread(build_enriched_watchlist),
        asyncio.to_thread(fetch_major_indices),
    )
    return {"items": items, "indices": indices}


@router.post("/watchlist")
async def add_or_update_watchlist(req: WatchlistUpsertRequest) -> dict[str, Any]:
    try:
        p = normalize_symbol(req.symbol)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    quotes = await asyncio.to_thread(market_provider.fetch_quotes, [p.symbol])
    live_name = quotes[0]["name"] if quotes else (req.name or p.symbol)
    saved = await asyncio.to_thread(
        sqlite_store.upsert_watchlist_item,
        symbol=p.symbol,
        name=req.name or live_name,
        market=p.market,
        group_name=req.group_name,
        target_buy_price=req.target_buy_price,
        intrinsic_value=req.intrinsic_value,
        notes=req.notes,
    )
    return {"item": saved, "quote": quotes[0] if quotes else None}


@router.delete("/watchlist/{symbol}")
async def delete_watchlist(symbol: str) -> dict[str, Any]:
    p = normalize_symbol(symbol)
    removed = await asyncio.to_thread(sqlite_store.remove_watchlist_item, p.symbol)
    return {"removed": removed, "symbol": p.symbol}


@router.get("/quotes")
async def get_quotes(symbols: str = Query(..., description="Comma-separated symbols")) -> dict[str, Any]:
    raw_list = [s.strip() for s in symbols.split(",") if s.strip()]
    quotes = await asyncio.to_thread(market_provider.fetch_quotes, raw_list)
    return {"quotes": quotes}


@router.get("/search")
async def search_stocks(q: str = Query(..., min_length=1)) -> dict[str, Any]:
    results = await asyncio.to_thread(market_provider.search_securities, q)
    return {"results": results}


@router.get("/klines")
async def get_klines(
    symbol: str = Query(...),
    period: str = Query("day", pattern="^(day|week|month)$"),
    adjust: str = Query("qfq", pattern="^(qfq|hfq|none)$"),
    count: int = Query(300, ge=20, le=1500),
) -> dict[str, Any]:
    try:
        p = normalize_symbol(symbol)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    bars, quotes, events = await asyncio.gather(
        asyncio.to_thread(market_provider.fetch_klines, p.symbol, period, adjust, count),
        asyncio.to_thread(market_provider.fetch_quotes, [p.symbol]),
        asyncio.to_thread(duck_store.get_macro_events, None, 30),
    )

    bar_dates = {b["trade_date"] for b in bars}
    min_date = bars[0]["trade_date"] if bars else "9999-99-99"
    max_date = bars[-1]["trade_date"] if bars else "0000-00-00"
    sorted_dates = [b["trade_date"] for b in bars]

    # Align macro policy events onto nearest trading bar on/after event_date for chart markers
    markers: list[dict[str, Any]] = []
    for ev in events:
        ev_dt = ev["event_date"]
        if not (min_date <= ev_dt <= max_date):
            continue
        matched_dt = ev_dt if ev_dt in bar_dates else next((d for d in sorted_dates if d >= ev_dt), None)
        if matched_dt:
            markers.append(
                {
                    "trade_date": matched_dt,
                    "event_date": ev_dt,
                    "region": ev["region"],
                    "category": ev["category"],
                    "title": ev["title"],
                    "surprise": ev["surprise"],
                }
            )

    return {
        "symbol": p.symbol,
        "market": p.market,
        "currency": p.currency,
        "period": period,
        "adjust": adjust,
        "quote": quotes[0] if quotes else None,
        "bars": bars,
        "macro_markers": markers,
    }


async def websocket_quotes_endpoint(websocket: WebSocket) -> None:
    await websocket.accept()
    try:
        while True:
            items, indices = await asyncio.gather(
                asyncio.to_thread(build_enriched_watchlist),
                asyncio.to_thread(fetch_major_indices),
            )
            await websocket.send_json({"type": "snapshot", "items": items, "indices": indices})
            await asyncio.sleep(settings.quote_poll_interval_sec)
    except WebSocketDisconnect:
        return
    except Exception:
        return
