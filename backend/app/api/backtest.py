from __future__ import annotations

import asyncio
from typing import Any
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.backtest.engine import run_backtest
from app.storage.sqlite_store import sqlite_store

router = APIRouter(prefix="/api/backtest", tags=["backtest"])


class StrategySaveRequest(BaseModel):
    id: str | None = None
    name: str
    description: str = ""
    code: str
    default_params: dict[str, Any] = Field(default_factory=dict)


class BacktestRunRequest(BaseModel):
    strategy_id: str | None = None
    strategy_name: str = "自定义策略"
    symbol: str = "600519.SH"
    code: str
    params: dict[str, Any] = Field(default_factory=dict)
    start_date: str = "2023-01-01"
    end_date: str = "2026-12-31"
    initial_cash: float = Field(1_000_000.0, gt=1000)
    commission_rate: float | None = None
    slippage_bps: float = Field(5.0, ge=0.0, le=100.0)
    adjust: str = "hfq"


@router.get("/strategies")
async def get_strategies() -> dict[str, Any]:
    items = await asyncio.to_thread(sqlite_store.list_strategies)
    return {"strategies": items}


@router.post("/strategies")
async def save_strategy_endpoint(req: StrategySaveRequest) -> dict[str, Any]:
    saved = await asyncio.to_thread(
        sqlite_store.save_strategy,
        name=req.name,
        code=req.code,
        description=req.description,
        default_params=req.default_params,
        strategy_id=req.id,
    )
    return {"strategy": saved}


@router.delete("/strategies/{strategy_id}")
async def delete_strategy_endpoint(strategy_id: str) -> dict[str, Any]:
    deleted = await asyncio.to_thread(sqlite_store.delete_strategy, strategy_id)
    if not deleted:
        raise HTTPException(status_code=400, detail="内置模板策略不可删除，或指定策略不存在")
    return {"deleted": True, "id": strategy_id}


@router.post("/run")
async def execute_backtest(req: BacktestRunRequest) -> dict[str, Any]:
    try:
        res = await asyncio.to_thread(
            run_backtest,
            symbol=req.symbol,
            code=req.code,
            params=req.params,
            start_date=req.start_date,
            end_date=req.end_date,
            initial_cash=req.initial_cash,
            commission_rate=req.commission_rate,
            slippage_bps=req.slippage_bps,
            adjust=req.adjust,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"策略运行错误: {exc}") from exc

    saved_run = await asyncio.to_thread(
        sqlite_store.save_backtest_run,
        strategy_id=req.strategy_id,
        strategy_name=req.strategy_name,
        symbol=res["symbol"],
        start_date=req.start_date,
        end_date=req.end_date,
        initial_cash=req.initial_cash,
        params=req.params,
        metrics=res["metrics"],
        equity_curve=res["equity_curve"],
        trades=res["trades"],
    )
    return {"run": saved_run}


@router.get("/runs")
async def get_recent_runs() -> dict[str, Any]:
    runs = await asyncio.to_thread(sqlite_store.list_backtest_runs, 20)
    return {"runs": runs}
