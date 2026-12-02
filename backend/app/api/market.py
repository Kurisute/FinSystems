from __future__ import annotations

import asyncio
import time
from typing import Any
from fastapi import APIRouter, HTTPException, Query, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

from app.api.settings import is_cn_hk_trading_hours
from app.core.config import settings
from app.core.symbols import normalize_symbol
from app.providers.market_provider import market_provider
from app.services.notification_service import notification_service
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


def fetch_major_indices() -> list[dict[str, Any]]:
    return market_provider.fetch_major_indices()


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
    loop = asyncio.get_running_loop()
    event_queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=32)
    notification_service.register_ws_queue(loop, event_queue)
    try:
        while True:
            items, indices = await asyncio.gather(
                asyncio.to_thread(build_enriched_watchlist),
                asyncio.to_thread(fetch_major_indices),
            )
            await asyncio.to_thread(notification_service.evaluate_watchlist_alerts, items)

            user_cfg = sqlite_store.get_user_settings()
            polling_cfg = user_cfg.get("polling", {})
            base_sec = max(2, min(int(polling_cfg.get("quote_poll_interval_sec") or settings.quote_poll_interval_sec), 300))
            in_trading = is_cn_hk_trading_hours()
            effective_sec = (
                max(base_sec, 60)
                if (polling_cfg.get("only_trading_hours") and not in_trading)
                else base_sec
            )

            await websocket.send_json(
                {
                    "type": "snapshot",
                    "items": items,
                    "indices": indices,
                    "active_provider": market_provider.last_active_provider,
                    "poll_interval_sec": effective_sec,
                    "in_trading_hours": in_trading,
                }
            )

            # Drain any pending broadcast events and wait up to effective_sec for next poll
            deadline = time.monotonic() + effective_sec
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                try:
                    evt = await asyncio.wait_for(event_queue.get(), timeout=remaining)
                except asyncio.TimeoutError:
                    break
                await websocket.send_json(evt)
                if evt.get("type") == "settings_updated":
                    # Wake up immediately so new provider / polling interval takes effect right away
                    break
    except WebSocketDisconnect:
        return
    except Exception:
        return
    finally:
        notification_service.unregister_ws_queue(loop, event_queue)
