from __future__ import annotations

import asyncio
import time
from typing import Any
from fastapi import APIRouter, HTTPException, Query, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

from app.api.settings import is_cn_hk_trading_hours
from app.application.terminal_service import terminal_service
from app.core.config import settings
from app.infrastructure.repositories.workspace_repo import preferences_repo
from app.providers.market_provider import market_provider
from app.services.notification_service import notification_service

router = APIRouter(prefix="/api/market", tags=["market"])


class WatchlistUpsertRequest(BaseModel):
    symbol: str
    name: str | None = None
    group_name: str = "默认自选"
    groups: list[str] | None = None
    notes: str | None = None


class WatchlistItemGroupsUpdateRequest(BaseModel):
    groups: list[str]


class WatchlistGroupCreateRequest(BaseModel):
    name: str
    color: str | None = None


class WatchlistGroupUpdateRequest(BaseModel):
    new_name: str | None = None
    color: str | None = None
    member_symbols: list[str] | None = None


class WatchlistGroupReorderRequest(BaseModel):
    names: list[str]


def fetch_major_indices() -> list[dict[str, Any]]:
    return terminal_service.fetch_major_indices()


def build_enriched_watchlist() -> list[dict[str, Any]]:
    return terminal_service.build_enriched_watchlist()


@router.get("/indices")
async def get_indices() -> dict[str, Any]:
    data = await asyncio.to_thread(terminal_service.fetch_major_indices)
    return {"indices": data}


@router.get("/watchlist")
async def get_watchlist() -> dict[str, Any]:
    items, indices, groups = await asyncio.gather(
        asyncio.to_thread(terminal_service.build_enriched_watchlist),
        asyncio.to_thread(terminal_service.fetch_major_indices),
        asyncio.to_thread(terminal_service.list_groups),
    )
    return {"items": items, "indices": indices, "groups": groups}


@router.post("/watchlist")
async def add_or_update_watchlist(req: WatchlistUpsertRequest) -> dict[str, Any]:
    try:
        return await asyncio.to_thread(
            terminal_service.upsert_watchlist_stock,
            raw_symbol=req.symbol,
            name=req.name,
            group_name=req.group_name,
            groups=req.groups,
            notes=req.notes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.put("/watchlist/{symbol}/groups")
async def update_stock_groups(symbol: str, req: WatchlistItemGroupsUpdateRequest) -> dict[str, Any]:
    try:
        return await asyncio.to_thread(terminal_service.update_stock_groups, symbol, req.groups)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/groups")
async def get_watchlist_groups() -> dict[str, Any]:
    groups = await asyncio.to_thread(terminal_service.list_groups)
    return {"groups": groups}


@router.post("/groups")
async def create_watchlist_group(req: WatchlistGroupCreateRequest) -> dict[str, Any]:
    try:
        return await asyncio.to_thread(terminal_service.create_group, req.name, req.color)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.put("/groups/reorder")
async def reorder_watchlist_groups(req: WatchlistGroupReorderRequest) -> dict[str, Any]:
    groups = await asyncio.to_thread(terminal_service.reorder_groups, req.names)
    return {"groups": groups}


@router.put("/groups/{group_name}")
async def edit_watchlist_group(group_name: str, req: WatchlistGroupUpdateRequest) -> dict[str, Any]:
    try:
        groups = await asyncio.to_thread(
            terminal_service.update_group,
            group_name,
            req.new_name,
            req.color,
            req.member_symbols,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"groups": groups}


@router.delete("/groups/{group_name}")
async def remove_watchlist_group(group_name: str) -> dict[str, Any]:
    groups = await asyncio.to_thread(terminal_service.delete_group, group_name)
    return {"groups": groups}


@router.delete("/watchlist/{symbol}")
async def delete_watchlist(symbol: str) -> dict[str, Any]:
    try:
        return await asyncio.to_thread(terminal_service.remove_watchlist_stock, symbol)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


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
        return await asyncio.to_thread(
            terminal_service.get_kline_view, symbol, period, adjust, count
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


async def websocket_quotes_endpoint(websocket: WebSocket) -> None:
    await websocket.accept()
    loop = asyncio.get_running_loop()
    event_queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=32)
    notification_service.register_ws_queue(loop, event_queue)
    try:
        while True:
            items, indices, groups = await asyncio.gather(
                asyncio.to_thread(terminal_service.build_enriched_watchlist),
                asyncio.to_thread(terminal_service.fetch_major_indices),
                asyncio.to_thread(terminal_service.list_groups),
            )
            await asyncio.to_thread(notification_service.evaluate_watchlist_alerts, items)

            user_cfg = preferences_repo.get_settings()
            polling_cfg = user_cfg.get("polling", {})
            base_sec = max(
                2,
                min(int(polling_cfg.get("quote_poll_interval_sec") or settings.quote_poll_interval_sec), 300),
            )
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
                    "groups": groups,
                    "active_provider": market_provider.last_active_provider,
                    "poll_interval_sec": effective_sec,
                    "in_trading_hours": in_trading,
                }
            )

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
                if evt.get("type") in ("settings_updated", "valuation_anchor_changed"):
                    # Wake up immediately so updated settings or promoted/cleared valuation anchor refreshes live UI
                    break
    except WebSocketDisconnect:
        return
    except Exception:
        return
    finally:
        notification_service.unregister_ws_queue(loop, event_queue)
