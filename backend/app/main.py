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
from app.api.market import build_enriched_watchlist, router as market_router, websocket_quotes_endpoint
from app.api.settings import is_cn_hk_trading_hours, router as settings_router
from app.api.valuation import router as valuation_router
from app.core.config import settings
from app.core.version import APP_VERSION
from app.providers.macro_provider import macro_service
from app.services.notification_service import notification_service
from app.storage.sqlite_store import sqlite_store
from app.valuation.dcf_engine import refresh_stale_watchlist_financials

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("finsystems")


def _refresh_watchlist_quotes_job() -> None:
    try:
        user_cfg = sqlite_store.get_user_settings()
        if user_cfg.get("polling", {}).get("only_trading_hours") and not is_cn_hk_trading_hours():
            return
        enriched = build_enriched_watchlist()
        notification_service.evaluate_watchlist_alerts(enriched)
    except Exception as exc:
        logger.debug("Scheduled quote refresh skipped: %s", exc)


def _daily_watchlist_financials_ttl_job() -> None:
    try:
        items = sqlite_store.list_watchlist()
        symbols = [it["symbol"] for it in items]
        refresh_stale_watchlist_financials(symbols)
    except Exception as exc:
        logger.debug("Scheduled financial TTL check skipped: %s", exc)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    macro_service.ensure_seeded()
    init_cfg = sqlite_store.get_user_settings()
    bg_sec = max(5, min(int(init_cfg.get("polling", {}).get("background_refresh_interval_sec", 30)), 600))

    scheduler = AsyncIOScheduler()
    scheduler.add_job(_refresh_watchlist_quotes_job, IntervalTrigger(seconds=bg_sec), id="quote_refresh")
    scheduler.add_job(
        _daily_watchlist_financials_ttl_job,
        IntervalTrigger(hours=12),
        id="financials_daily_ttl_check",
    )
    scheduler.start()
    _app.state.scheduler = scheduler
    logger.info("FinSystems backend initialized (DuckDB: %s)", settings.duckdb_path)
    try:
        yield
    finally:
        _app.state.scheduler = None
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
app.include_router(settings_router)
app.add_api_websocket_route("/ws/quotes", websocket_quotes_endpoint)


@app.get("/api/health")
async def health_check() -> dict[str, str]:
    return {"status": "ok", "app": settings.app_name, "version": APP_VERSION}
