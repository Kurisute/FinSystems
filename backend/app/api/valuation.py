from __future__ import annotations

import asyncio
from typing import Any
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.application.valuation_service import valuation_service
from app.domains.valuation.entities import DCFAssumptions

router = APIRouter(prefix="/api/valuation", tags=["valuation"])


class DCFCalculateRequest(BaseModel):
    symbol: str
    name: str | None = None
    base_fcff_yi: float
    shares_outstanding_yi: float = Field(..., gt=0)
    cash_and_equiv_yi: float = 0.0
    total_debt_yi: float = 0.0
    minority_interest_yi: float = 0.0
    stage1_years: int = Field(5, ge=1, le=15)
    growth_stage1: float = Field(0.10, ge=-0.5, le=1.0)
    stage2_years: int = Field(5, ge=0, le=15)
    growth_stage2: float = Field(0.05, ge=-0.5, le=0.8)
    terminal_growth: float = Field(0.025, ge=-0.02, le=0.06)
    wacc: float = Field(0.085, gt=0.02, le=0.25)
    margin_of_safety: float = Field(0.25, ge=0.0, le=0.7)
    current_price: float = 0.0
    save_snapshot: bool = False
    sync_to_watchlist: bool = True
    pin_as_anchor: bool | None = None
    notes: str = ""


@router.get("/fundamentals/{symbol}")
async def get_fundamentals(
    symbol: str,
    refresh: bool = Query(False, description="Force refresh audited financials from AKShare"),
) -> dict[str, Any]:
    try:
        return await asyncio.to_thread(
            valuation_service.get_fundamentals_for_valuation, symbol, refresh
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/fundamentals/{symbol}/sync")
async def sync_fundamentals_endpoint(symbol: str) -> dict[str, Any]:
    try:
        return await asyncio.to_thread(
            valuation_service.get_fundamentals_for_valuation, symbol, True
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/dcf")
async def calculate_dcf(req: DCFCalculateRequest) -> dict[str, Any]:
    assumptions = DCFAssumptions(
        base_fcff_yi=req.base_fcff_yi,
        shares_outstanding_yi=req.shares_outstanding_yi,
        cash_and_equiv_yi=req.cash_and_equiv_yi,
        total_debt_yi=req.total_debt_yi,
        minority_interest_yi=req.minority_interest_yi,
        stage1_years=req.stage1_years,
        growth_stage1=req.growth_stage1,
        stage2_years=req.stage2_years,
        growth_stage2=req.growth_stage2,
        terminal_growth=req.terminal_growth,
        wacc=req.wacc,
        margin_of_safety=req.margin_of_safety,
        current_price=req.current_price,
    )
    should_pin = req.pin_as_anchor if req.pin_as_anchor is not None else req.sync_to_watchlist
    raw_params = req.model_dump(
        exclude={"save_snapshot", "sync_to_watchlist", "pin_as_anchor", "notes"}
    )
    try:
        return await asyncio.to_thread(
            valuation_service.evaluate_dcf,
            raw_symbol=req.symbol,
            name=req.name,
            assumptions=assumptions,
            save_snapshot=req.save_snapshot,
            pin_as_anchor=should_pin,
            notes=req.notes,
            raw_params_payload=raw_params,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/snapshots")
async def list_snapshots(
    symbol: str | None = Query(None), limit: int = Query(50, ge=1, le=200)
) -> dict[str, Any]:
    try:
        items = await asyncio.to_thread(valuation_service.list_snapshots, symbol, limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"snapshots": items}


@router.put("/snapshots/{snap_id}/anchor")
async def pin_snapshot_anchor_endpoint(snap_id: str) -> dict[str, Any]:
    pinned = await asyncio.to_thread(valuation_service.pin_snapshot_as_anchor, snap_id)
    if pinned is None:
        raise HTTPException(status_code=404, detail="指定的估值快照不存在")
    return {"snapshot": pinned}


@router.delete("/snapshots/{snap_id}")
async def delete_snapshot_endpoint(snap_id: str) -> dict[str, Any]:
    res = await asyncio.to_thread(valuation_service.delete_snapshot, snap_id)
    if not res["deleted"]:
        raise HTTPException(status_code=404, detail="指定的估值快照不存在或已被删除")
    return res


@router.delete("/snapshots")
async def clear_snapshots_endpoint(symbol: str | None = Query(None)) -> dict[str, Any]:
    try:
        return await asyncio.to_thread(valuation_service.clear_snapshots, symbol)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
