from __future__ import annotations

from contextlib import asynccontextmanager
import logging
from typing import AsyncIterator

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.backtest import router as backtest_router
from app.api.macro import router as macro_router
from app.api.market import router as market_router, websocket_quotes_endpoint
from app.api.valuation import router as valuation_router
from app.core.config import settings
from app.core.version import APP_VERSION
from app.providers.macro_provider import macro_service
from app.providers.market_provider import market_provider
from app.storage.sqlite_store import sqlite_store
from app.valuation.dcf_engine import seed_curated_financials

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("finsystems")


def _refresh_watchlist_quotes_job() -> None:
    try:
        items = sqlite_store.list_watchlist()
        symbols = [it["symbol"] for it in items]
        market_provider.fetch_quotes(symbols)
    except Exception as exc:
        logger.debug("Scheduled quote refresh skipped: %s", exc)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    macro_service.ensure_seeded()
    seed_curated_financials()
    scheduler = AsyncIOScheduler()
    scheduler.add_job(_refresh_watchlist_quotes_job, IntervalTrigger(seconds=30), id="quote_refresh")
    scheduler.start()
    logger.info("FinSystems backend initialized (DuckDB: %s)", settings.duckdb_path)
    try:
        yield
    finally:
        scheduler.shutdown(wait=False)


app = FastAPI(
    title="FinSystems Personal Financial Analysis API",
    version=APP_VERSION,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(market_router)
app.include_router(macro_router)
app.include_router(valuation_router)
app.include_router(backtest_router)
app.add_api_websocket_route("/ws/quotes", websocket_quotes_endpoint)


@app.get("/api/health")
async def health_check() -> dict[str, str]:
    return {"status": "ok", "app": settings.app_name, "version": APP_VERSION}
