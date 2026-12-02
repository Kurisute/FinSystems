from __future__ import annotations

import asyncio
from datetime import datetime, timezone, timedelta
from typing import Any

from apscheduler.triggers.interval import IntervalTrigger
from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

from app.providers.market_provider import PROVIDER_CATALOG, market_provider
from app.services.notification_service import notification_service
from app.storage.sqlite_store import sqlite_store

router = APIRouter(prefix="/api/settings", tags=["settings"])

VALID_PROVIDERS = {c["id"] for c in PROVIDER_CATALOG}
VALID_THEMES = {"dark", "light", "system"}
VALID_UP_DOWN = {"cn", "intl"}
VALID_WEBHOOK_PROVIDERS = {"feishu", "dingtalk", "wecom", "bark", "telegram", "custom"}


def is_cn_hk_trading_hours(now_dt: datetime | None = None) -> bool:
    """Check if current Beijing/HK time (UTC+8) falls within Mon-Fri 09:15 - 16:10."""
    tz_cn = timezone(timedelta(hours=8))
    dt = now_dt.astimezone(tz_cn) if now_dt else datetime.now(tz_cn)
    if dt.weekday() >= 5:
        return False
    hm = dt.hour * 60 + dt.minute
    return (9 * 60 + 15) <= hm <= (16 * 60 + 10)


def sanitize_settings_patch(raw: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}

    if isinstance(raw.get("ui"), dict):
        ui_in = raw["ui"]
        ui_out: dict[str, Any] = {}
        if "theme" in ui_in:
            t = str(ui_in["theme"]).lower()
            if t not in VALID_THEMES:
                raise HTTPException(status_code=400, detail=f"不支持的主题模式: {t}")
            ui_out["theme"] = t
        if "up_down_color" in ui_in:
            ud = str(ui_in["up_down_color"]).lower()
            if ud not in VALID_UP_DOWN:
                raise HTTPException(status_code=400, detail=f"不支持的涨跌配色: {ud}")
            ui_out["up_down_color"] = ud
        if "compact_mode" in ui_in:
            ui_out["compact_mode"] = bool(ui_in["compact_mode"])
        if ui_out:
            out["ui"] = ui_out

    if isinstance(raw.get("market"), dict):
        m_in = raw["market"]
        m_out: dict[str, Any] = {}
        if "primary_provider" in m_in:
            prov = str(m_in["primary_provider"]).lower()
            if prov not in VALID_PROVIDERS:
                raise HTTPException(status_code=400, detail=f"未知行情渠道: {prov}")
            m_out["primary_provider"] = prov
        if "auto_fallback" in m_in:
            m_out["auto_fallback"] = bool(m_in["auto_fallback"])
        if "request_timeout_sec" in m_in:
            m_out["request_timeout_sec"] = max(2.0, min(float(m_in["request_timeout_sec"]), 25.0))
        for str_key in ("tushare_token", "fred_api_key", "custom_http_proxy"):
            if str_key in m_in and m_in[str_key] is not None:
                m_out[str_key] = str(m_in[str_key]).strip()
        if m_out:
            out["market"] = m_out

    if isinstance(raw.get("polling"), dict):
        p_in = raw["polling"]
        p_out: dict[str, Any] = {}
        if "quote_poll_interval_sec" in p_in:
            p_out["quote_poll_interval_sec"] = max(2, min(int(p_in["quote_poll_interval_sec"]), 300))
        if "background_refresh_interval_sec" in p_in:
            p_out["background_refresh_interval_sec"] = max(
                5, min(int(p_in["background_refresh_interval_sec"]), 600)
            )
        if "only_trading_hours" in p_in:
            p_out["only_trading_hours"] = bool(p_in["only_trading_hours"])
        if p_out:
            out["polling"] = p_out

    if isinstance(raw.get("notifications"), dict):
        n_in = raw["notifications"]
        n_out: dict[str, Any] = {}
        for bool_k in (
            "enabled",
            "desktop_native_enabled",
            "in_app_banner_enabled",
            "sound_enabled",
            "webhook_enabled",
        ):
            if bool_k in n_in:
                n_out[bool_k] = bool(n_in[bool_k])
        if "webhook_provider" in n_in:
            wp = str(n_in["webhook_provider"]).lower()
            if wp not in VALID_WEBHOOK_PROVIDERS:
                raise HTTPException(status_code=400, detail=f"不支持的 Webhook 类型: {wp}")
            n_out["webhook_provider"] = wp
        for str_k in ("webhook_url", "webhook_secret"):
            if str_k in n_in and n_in[str_k] is not None:
                n_out[str_k] = str(n_in[str_k]).strip()
        if "cooldown_minutes" in n_in:
            n_out["cooldown_minutes"] = max(0, min(int(n_in["cooldown_minutes"]), 1440))
        if isinstance(n_in.get("rules"), dict):
            r_in = n_in["rules"]
            r_out: dict[str, Any] = {}
            for rb in ("below_target_buy", "reach_intrinsic_value", "pct_change_alert"):
                if rb in r_in:
                    r_out[rb] = bool(r_in[rb])
            if "pct_change_threshold" in r_in:
                r_out["pct_change_threshold"] = max(0.5, min(float(r_in["pct_change_threshold"]), 50.0))
            if r_out:
                n_out["rules"] = r_out
        if n_out:
            out["notifications"] = n_out

    return out


def _reschedule_bg_job_if_needed(request: Request, bg_seconds: int) -> None:
    scheduler = getattr(request.app.state, "scheduler", None)
    if scheduler and scheduler.running:
        try:
            scheduler.reschedule_job("quote_refresh", trigger=IntervalTrigger(seconds=bg_seconds))
        except Exception:
            pass


class ProbeRequest(BaseModel):
    provider: str = "all"


class TestNotificationRequest(BaseModel):
    notifications: dict[str, Any] | None = None


class MarkReadRequest(BaseModel):
    alert_id: str | None = None


@router.get("")
async def get_settings() -> dict[str, Any]:
    cfg, unread = await asyncio.gather(
        asyncio.to_thread(sqlite_store.get_user_settings),
        asyncio.to_thread(sqlite_store.count_unread_alerts),
    )
    return {
        "settings": cfg,
        "providers": PROVIDER_CATALOG,
        "active_provider": market_provider.last_active_provider,
        "in_trading_hours": is_cn_hk_trading_hours(),
        "unread_alert_count": unread,
    }


@router.put("")
async def update_settings(payload: dict[str, Any], request: Request) -> dict[str, Any]:
    clean_patch = sanitize_settings_patch(payload)
    updated = await asyncio.to_thread(sqlite_store.update_user_settings, clean_patch)

    bg_sec = int(updated.get("polling", {}).get("background_refresh_interval_sec", 30))
    _reschedule_bg_job_if_needed(request, bg_sec)

    notification_service.broadcast_event({"type": "settings_updated", "settings": updated})
    return {
        "settings": updated,
        "active_provider": market_provider.last_active_provider,
        "in_trading_hours": is_cn_hk_trading_hours(),
    }


@router.post("/reset")
async def reset_settings(request: Request) -> dict[str, Any]:
    fresh = await asyncio.to_thread(sqlite_store.reset_user_settings)
    bg_sec = int(fresh.get("polling", {}).get("background_refresh_interval_sec", 30))
    _reschedule_bg_job_if_needed(request, bg_sec)
    notification_service.broadcast_event({"type": "settings_updated", "settings": fresh})
    return {"settings": fresh}


@router.post("/providers/probe")
async def probe_providers(req: ProbeRequest) -> dict[str, Any]:
    target = req.provider.lower().strip()
    if target == "all":
        ids = [c["id"] for c in PROVIDER_CATALOG]
    elif target in VALID_PROVIDERS:
        ids = [target]
    else:
        raise HTTPException(status_code=400, detail=f"未知行情渠道: {target}")

    results = await asyncio.gather(*(asyncio.to_thread(market_provider.probe_channel, pid) for pid in ids))
    return {"results": list(results)}


@router.post("/notifications/test")
async def trigger_test_notification(req: TestNotificationRequest) -> dict[str, Any]:
    override = None
    if req.notifications:
        override = sanitize_settings_patch({"notifications": req.notifications}).get("notifications")
    res = await asyncio.to_thread(notification_service.send_test_notification, override)
    return res


@router.get("/alerts")
async def get_alert_history(
    limit: int = Query(40, ge=1, le=200),
    unread_only: bool = Query(False),
) -> dict[str, Any]:
    alerts, unread = await asyncio.gather(
        asyncio.to_thread(sqlite_store.list_alert_history, limit, unread_only),
        asyncio.to_thread(sqlite_store.count_unread_alerts),
    )
    return {"alerts": alerts, "unread_count": unread}


@router.post("/alerts/read")
async def mark_alerts_as_read(req: MarkReadRequest) -> dict[str, Any]:
    updated = await asyncio.to_thread(sqlite_store.mark_alerts_read, req.alert_id)
    unread = await asyncio.to_thread(sqlite_store.count_unread_alerts)
    return {"marked": updated, "unread_count": unread}


@router.delete("/alerts")
async def clear_alerts() -> dict[str, Any]:
    deleted = await asyncio.to_thread(sqlite_store.clear_alert_history)
    return {"cleared": deleted, "unread_count": 0}
