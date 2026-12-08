from __future__ import annotations

import asyncio
from typing import Any
import uuid
from fastapi import APIRouter
from pydantic import BaseModel

from app.infrastructure.repositories.duckdb_repos import macro_repo
from app.providers.macro_provider import macro_service

router = APIRouter(prefix="/api/macro", tags=["macro"])


class MacroEventCreateRequest(BaseModel):
    event_date: str
    region: str = "CN"
    category: str = "POLICY"
    title: str
    actual: str = ""
    forecast: str = ""
    previous: str = ""
    surprise: str = ""
    impact: str = "HIGH"
    summary: str = ""


@router.get("/overview")
async def get_macro_overview() -> dict[str, Any]:
    return await asyncio.to_thread(macro_service.get_dashboard_overview)


@router.post("/sync")
async def sync_macro_data() -> dict[str, Any]:
    sync_res = await asyncio.to_thread(macro_service.sync_live_macro)
    overview = await asyncio.to_thread(macro_service.get_dashboard_overview)
    return {"sync": sync_res, "overview": overview}


@router.post("/events")
async def create_macro_event(req: MacroEventCreateRequest) -> dict[str, Any]:
    ev_id = f"evt_custom_{uuid.uuid4().hex[:8]}"
    row = (
        ev_id,
        req.event_date,
        req.region.upper(),
        req.category.upper(),
        req.title,
        req.actual,
        req.forecast,
        req.previous,
        req.surprise,
        req.impact.upper(),
        req.summary,
    )
    await asyncio.to_thread(macro_repo.upsert_macro_events, [row])
    events = await asyncio.to_thread(macro_repo.get_macro_events, None, 30)
    return {"event_id": ev_id, "events": events}
