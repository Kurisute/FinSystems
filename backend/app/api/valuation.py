from __future__ import annotations

import asyncio
from typing import Any
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.core.symbols import normalize_symbol
from app.storage.sqlite_store import sqlite_store
from app.valuation.dcf_engine import DCFParams, get_or_estimate_financials, run_dcf_valuation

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
    notes: str = ""


@router.get("/fundamentals/{symbol}")
async def get_fundamentals(
    symbol: str,
    refresh: bool = Query(False, description="Force refresh audited financials from AKShare"),
) -> dict[str, Any]:
    try:
        p = normalize_symbol(symbol)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return await asyncio.to_thread(get_or_estimate_financials, p.symbol, refresh)


@router.post("/fundamentals/{symbol}/sync")
async def sync_fundamentals_endpoint(symbol: str) -> dict[str, Any]:
    try:
        p = normalize_symbol(symbol)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return await asyncio.to_thread(get_or_estimate_financials, p.symbol, True)


@router.post("/dcf")
async def calculate_dcf(req: DCFCalculateRequest) -> dict[str, Any]:
    try:
        p = normalize_symbol(req.symbol)
        params = DCFParams(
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
        result = await asyncio.to_thread(run_dcf_valuation, params)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    saved_snapshot = None
    if req.save_snapshot:
        saved_snapshot = await asyncio.to_thread(
            sqlite_store.save_valuation_snapshot,
            symbol=p.symbol,
            name=req.name or p.symbol,
            model_type="TWO_STAGE_FCFF",
            params=req.model_dump(exclude={"save_snapshot", "sync_to_watchlist", "notes"}),
            result={
                "intrinsic_value_per_share": result["intrinsic_value_per_share"],
                "margin_of_safety_price": result["margin_of_safety_price"],
                "current_price": result["current_price"],
                "upside_pct": result["upside_pct"],
                "implied_reverse_dcf_growth": result["implied_reverse_dcf_growth"],
                "verdict_label": result["verdict_label"],
            },
            notes=req.notes,
            sync_to_watchlist=req.sync_to_watchlist,
        )

    return {"symbol": p.symbol, "valuation": result, "snapshot": saved_snapshot}


@router.get("/snapshots")
async def list_snapshots(symbol: str | None = Query(None), limit: int = Query(50, ge=1, le=200)) -> dict[str, Any]:
    norm_sym = normalize_symbol(symbol).symbol if symbol else None
    items = await asyncio.to_thread(sqlite_store.list_valuation_snapshots, norm_sym, limit)
    return {"snapshots": items}


@router.delete("/snapshots/{snap_id}")
async def delete_snapshot_endpoint(snap_id: str) -> dict[str, Any]:
    deleted = await asyncio.to_thread(sqlite_store.delete_valuation_snapshot, snap_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="指定的估值快照不存在或已被删除")
    return {"deleted": True, "id": snap_id}


@router.delete("/snapshots")
async def clear_snapshots_endpoint(symbol: str | None = Query(None)) -> dict[str, Any]:
    try:
        norm_sym = normalize_symbol(symbol).symbol if symbol else None
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    removed_count = await asyncio.to_thread(sqlite_store.clear_valuation_snapshots, norm_sym)
    return {"deleted_count": removed_count, "symbol": norm_sym}
