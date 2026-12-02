from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import logging
import threading
import time
import urllib.parse
from datetime import datetime
from typing import Any

import httpx

from app.storage.sqlite_store import sqlite_store

logger = logging.getLogger(__name__)


class NotificationService:
    """Evaluates real-time watchlist rules and dispatches alerts to In-App, Desktop, and Webhooks."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._ws_queues: set[tuple[asyncio.AbstractEventLoop, asyncio.Queue[dict[str, Any]]]] = set()

    def register_ws_queue(
        self, loop: asyncio.AbstractEventLoop, queue: asyncio.Queue[dict[str, Any]]
    ) -> None:
        with self._lock:
            self._ws_queues.add((loop, queue))

    def unregister_ws_queue(
        self, loop: asyncio.AbstractEventLoop, queue: asyncio.Queue[dict[str, Any]]
    ) -> None:
        with self._lock:
            self._ws_queues.discard((loop, queue))

    def broadcast_event(self, payload: dict[str, Any]) -> None:
        with self._lock:
            targets = list(self._ws_queues)
        for loop, q in targets:
            try:
                loop.call_soon_threadsafe(self._safe_put, q, payload)
            except Exception:
                pass

    @staticmethod
    def _safe_put(q: asyncio.Queue[dict[str, Any]], payload: dict[str, Any]) -> None:
        if q.full():
            try:
                q.get_nowait()
            except asyncio.QueueEmpty:
                pass
        try:
            q.put_nowait(payload)
        except asyncio.QueueFull:
            pass

    def evaluate_watchlist_alerts(self, enriched_items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        user_cfg = sqlite_store.get_user_settings()
        notif_cfg = user_cfg.get("notifications", {})
        if not notif_cfg.get("enabled", True):
            return []

        rules = notif_cfg.get("rules", {})
        cooldown_min = int(notif_cfg.get("cooldown_minutes", 30))
        proxy_url = (user_cfg.get("market", {}).get("custom_http_proxy") or "").strip() or None

        triggered: list[dict[str, Any]] = []

        for item in enriched_items:
            sym = item.get("symbol", "")
            name = item.get("name") or sym
            quote = item.get("quote") or {}
            px = float(quote.get("price") or 0.0)
            pct_chg = float(quote.get("pct_chg") or 0.0)
            ccy = quote.get("currency") or ("HKD" if sym.endswith(".HK") else "CNY")
            if px <= 0:
                continue

            candidates: list[tuple[str, str, str, str, float]] = []

            target_buy = item.get("target_buy_price")
            if rules.get("below_target_buy", True) and target_buy and px <= float(target_buy):
                candidates.append(
                    (
                        "below_target_buy",
                        "opportunity",
                        f"安全边际买点触发 · {name} ({sym})",
                        f"现价 {px:.2f} {ccy} 已跌入设定安全边际买点 ({float(target_buy):.2f} {ccy})，建议关注基本面击球区。",
                        float(target_buy),
                    )
                )

            iv = item.get("intrinsic_value")
            if rules.get("reach_intrinsic_value", True) and iv and px >= float(iv):
                candidates.append(
                    (
                        "reach_intrinsic_value",
                        "warning",
                        f"触及 DCF 内在价值 · {name} ({sym})",
                        f"现价 {px:.2f} {ccy} 已达到/突破设定每股内在价值 ({float(iv):.2f} {ccy})，可评估兑现或重估假设。",
                        float(iv),
                    )
                )

            pct_thresh = float(rules.get("pct_change_threshold") or 5.0)
            if rules.get("pct_change_alert", True) and pct_thresh > 0 and abs(pct_chg) >= pct_thresh:
                direction = "大幅拉升" if pct_chg > 0 else "快速回调"
                candidates.append(
                    (
                        "pct_change",
                        "info" if pct_chg > 0 else "warning",
                        f"盘中异动 ({pct_chg:+.2f}%) · {name} ({sym})",
                        f"{name} 当日{direction} {pct_chg:+.2f}%，最新成交价 {px:.2f} {ccy}（阈值 ±{pct_thresh:.1f}%）。",
                        pct_thresh,
                    )
                )

            for rule_type, severity, title, msg, threshold_val in candidates:
                if sqlite_store.has_recent_alert(sym, rule_type, cooldown_min):
                    continue

                channels = self._active_channel_names(notif_cfg)
                webhook_res = None
                if notif_cfg.get("webhook_enabled") and (notif_cfg.get("webhook_url") or "").strip():
                    webhook_res = self.dispatch_webhook(
                        notif_cfg=notif_cfg,
                        title=title,
                        message=msg,
                        symbol=sym,
                        price=px,
                        rule_type=rule_type,
                        proxy_url=proxy_url,
                    )
                    if not webhook_res.get("ok") and "webhook" in channels:
                        channels.remove("webhook")

                saved = sqlite_store.insert_alert_record(
                    symbol=sym,
                    name=name,
                    rule_type=rule_type,
                    severity=severity,
                    title=title,
                    message=msg,
                    price=px,
                    threshold_value=threshold_val,
                    channels=channels,
                )
                triggered.append(saved)

        if triggered:
            self.broadcast_event({"type": "alerts", "alerts": triggered})

        return triggered

    @staticmethod
    def _active_channel_names(notif_cfg: dict[str, Any]) -> list[str]:
        ch: list[str] = []
        if notif_cfg.get("in_app_banner_enabled", True):
            ch.append("in_app")
        if notif_cfg.get("desktop_native_enabled", True):
            ch.append("desktop")
        if notif_cfg.get("webhook_enabled") and (notif_cfg.get("webhook_url") or "").strip():
            ch.append("webhook")
        return ch

    def send_test_notification(
        self, override_notifications: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        user_cfg = sqlite_store.get_user_settings()
        notif_cfg = dict(user_cfg.get("notifications", {}))
        if override_notifications:
            notif_cfg.update(override_notifications)

        proxy_url = (user_cfg.get("market", {}).get("custom_http_proxy") or "").strip() or None
        title = "FinSystems 消息提醒通道测试"
        now_hm = datetime.now().strftime("%H:%M:%S")
        message = f"[{now_hm}] 贵州茅台 (600519.SH) 模拟买点提醒：当前测试价 1345.00 CNY ≤ 安全边际买点 1350.00 CNY。"

        channels = self._active_channel_names(notif_cfg)
        webhook_report: dict[str, Any] = {
            "attempted": False,
            "ok": False,
            "status_code": None,
            "detail": "未启用或未填写 Webhook 地址",
        }

        webhook_url = (notif_cfg.get("webhook_url") or "").strip()
        if notif_cfg.get("webhook_enabled") and webhook_url:
            webhook_report = {
                "attempted": True,
                **self.dispatch_webhook(
                    notif_cfg=notif_cfg,
                    title=title,
                    message=message,
                    symbol="600519.SH",
                    price=1345.0,
                    rule_type="test",
                    proxy_url=proxy_url,
                ),
            }

        alert = sqlite_store.insert_alert_record(
            symbol="600519.SH",
            name="贵州茅台",
            rule_type="test",
            severity="opportunity",
            title=title,
            message=message,
            price=1345.0,
            threshold_value=1350.0,
            channels=channels,
        )

        self.broadcast_event({"type": "alerts", "alerts": [alert], "is_test": True})

        return {
            "alert": alert,
            "channels": {
                "in_app": bool(notif_cfg.get("in_app_banner_enabled", True)),
                "desktop": bool(notif_cfg.get("desktop_native_enabled", True)),
                "sound": bool(notif_cfg.get("sound_enabled", True)),
                "webhook": webhook_report,
            },
        }

    def dispatch_webhook(
        self,
        notif_cfg: dict[str, Any],
        title: str,
        message: str,
        symbol: str,
        price: float | None,
        rule_type: str,
        proxy_url: str | None = None,
    ) -> dict[str, Any]:
        raw_url = (notif_cfg.get("webhook_url") or "").strip()
        if not raw_url:
            return {"ok": False, "status_code": None, "detail": "Webhook URL 为空"}
        if not raw_url.startswith(("http://", "https://")):
            return {"ok": False, "status_code": None, "detail": "Webhook URL 必须以 http:// 或 https:// 开头"}

        provider = (notif_cfg.get("webhook_provider") or "custom").lower()
        secret = (notif_cfg.get("webhook_secret") or "").strip()
        ts_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        url = raw_url
        headers: dict[str, str] = {"Content-Type": "application/json; charset=utf-8"}
        body: dict[str, Any]

        try:
            if provider == "feishu":
                body = {
                    "msg_type": "post",
                    "content": {
                        "post": {
                            "zh_cn": {
                                "title": f"🔔 {title}",
                                "content": [
                                    [{"tag": "text", "text": f"{message}\n时间: {ts_str} | 来源: FinSystems"}],
                                ],
                            }
                        }
                    },
                }
                if secret:
                    ts = str(int(time.time()))
                    string_to_sign = f"{ts}\n{secret}"
                    hmac_code = hmac.new(
                        string_to_sign.encode("utf-8"), digestmod=hashlib.sha256
                    ).digest()
                    body["timestamp"] = ts
                    body["sign"] = base64.b64encode(hmac_code).decode("utf-8")

            elif provider == "dingtalk":
                if secret:
                    ts_ms = str(round(time.time() * 1000))
                    str_to_sign = f"{ts_ms}\n{secret}"
                    hmac_code = hmac.new(
                        secret.encode("utf-8"),
                        str_to_sign.encode("utf-8"),
                        digestmod=hashlib.sha256,
                    ).digest()
                    sign = urllib.parse.quote_plus(base64.b64encode(hmac_code))
                    sep = "&" if "?" in url else "?"
                    url = f"{url}{sep}timestamp={ts_ms}&sign={sign}"
                body = {
                    "msgtype": "markdown",
                    "markdown": {
                        "title": title,
                        "text": f"### 🔔 {title}\n\n> {message}\n\n- **标的**: `{symbol}`\n- **时间**: {ts_str}",
                    },
                }

            elif provider == "wecom":
                body = {
                    "msgtype": "markdown",
                    "markdown": {
                        "content": (
                            f"**🔔 {title}**\n"
                            f"> {message}\n"
                            f"标的: `{symbol}` | 时间: `{ts_str}`"
                        )
                    },
                }

            elif provider == "bark":
                body = {
                    "title": title,
                    "body": message,
                    "group": "FinSystems",
                }
                if secret:
                    body["device_key"] = secret

            elif provider == "telegram":
                body = {
                    "text": f"🔔 *{title}*\n{message}\n`{symbol}` · {ts_str}",
                    "parse_mode": "Markdown",
                }
                if secret:
                    body["chat_id"] = secret

            else:
                # Generic Custom Webhook JSON
                if secret:
                    headers["Authorization"] = (
                        secret if secret.lower().startswith("bearer ") else f"Bearer {secret}"
                    )
                body = {
                    "app": "FinSystems",
                    "event": "market_alert",
                    "rule_type": rule_type,
                    "symbol": symbol,
                    "price": price,
                    "title": title,
                    "message": message,
                    "timestamp": ts_str,
                }

            client_kwargs: dict[str, Any] = {"timeout": 8.0, "headers": headers}
            if proxy_url:
                client_kwargs["proxy"] = proxy_url

            with httpx.Client(**client_kwargs) as client:
                resp = client.post(url, json=body)
                ok = 200 <= resp.status_code < 300
                # Check Feishu/DingTalk/WeCom logical errcode if JSON returned
                detail = f"HTTP {resp.status_code}"
                try:
                    rj = resp.json()
                    if isinstance(rj, dict):
                        code = rj.get("code", rj.get("errcode"))
                        if code not in (None, 0):
                            ok = False
                            detail = f"API 错误 ({code}): {rj.get('msg') or rj.get('errmsg') or resp.text[:120]}"
                except Exception:
                    pass
                return {"ok": ok, "status_code": resp.status_code, "detail": detail}
        except Exception as exc:
            logger.warning("Webhook delivery failed (%s): %s", provider, exc)
            return {"ok": False, "status_code": None, "detail": str(exc)}


notification_service = NotificationService()
