from __future__ import annotations

from datetime import date, timedelta
import math
from typing import Any
from fastapi.testclient import TestClient

from app.core.symbols import normalize_symbol
from app.main import app
from app.storage.duckdb_store import duck_store
from app.valuation.dcf_engine import DCFParams, run_dcf_valuation


def _ensure_seed_bars_for_ci(symbol: str, adjust: str = "qfq") -> None:
    """Seed deterministic daily bars if external quote servers are unreachable in overseas CI."""
    existing = duck_store.get_bars(symbol, period="day", adjust=adjust, limit=60)
    if len(existing) >= 40:
        return
    base_dt = date(2025, 1, 2)
    rows: list[tuple[Any, ...]] = []
    px = 1400.0 if symbol.startswith("600519") else 350.0
    for i in range(180):
        d_str = (base_dt + timedelta(days=i)).isoformat()
        wave = 1.0 + 0.08 * math.sin(i / 12.0)
        c = round(px * wave, 2)
        o = round(c * 0.995, 2)
        h = round(c * 1.012, 2)
        l = round(c * 0.988, 2)
        rows.append((symbol, "day", adjust, d_str, o, h, l, c, 2500000.0, c * 2500000.0, 0.5))
    duck_store.upsert_bars(rows)


def test_symbol_normalization() -> None:
    s1 = normalize_symbol("600519")
    assert s1.symbol == "600519.SH"
    assert s1.market == "CN"
    assert s1.currency == "CNY"

    s2 = normalize_symbol("700.HK")
    assert s2.symbol == "00700.HK"
    assert s2.market == "HK"
    assert s2.currency == "HKD"

    s3 = normalize_symbol("000858")
    assert s3.symbol == "000858.SZ"


def test_dcf_and_reverse_dcf_math() -> None:
    params = DCFParams(
        base_fcff_yi=757.0,
        shares_outstanding_yi=12.52,
        cash_and_equiv_yi=1920.0,
        total_debt_yi=0.0,
        minority_interest_yi=172.0,
        stage1_years=5,
        growth_stage1=0.10,
        stage2_years=5,
        growth_stage2=0.05,
        terminal_growth=0.025,
        wacc=0.08,
        margin_of_safety=0.25,
        current_price=1480.0,
    )
    res = run_dcf_valuation(params)
    assert res["intrinsic_value_per_share"] > 1000.0
    assert res["margin_of_safety_price"] == round(res["intrinsic_value_per_share"] * 0.75, 2)
    assert res["implied_reverse_dcf_growth"] is not None
    assert len(res["sensitivity"]["matrix"]) == 5
    assert len(res["sensitivity"]["matrix"][0]) == 5


def test_end_to_end_api_routes() -> None:
    _ensure_seed_bars_for_ci("600519.SH", "qfq")
    _ensure_seed_bars_for_ci("600519.SH", "hfq")
    _ensure_seed_bars_for_ci("00700.HK", "qfq")

    with TestClient(app) as client:
        # 1. Health & Watchlist (A + H shares)
        r_health = client.get("/api/health")
        assert r_health.status_code == 200

        r_wl = client.get("/api/market/watchlist")
        assert r_wl.status_code == 200
        items = r_wl.json()["items"]
        assert len(items) >= 6
        markets = {it["market"] for it in items}
        assert "CN" in markets and "HK" in markets

        # 2. K-lines (A-share & H-share)
        r_k_cn = client.get("/api/market/klines?symbol=600519.SH&period=day&adjust=qfq&count=60")
        assert r_k_cn.status_code == 200
        assert len(r_k_cn.json()["bars"]) >= 30

        r_k_hk = client.get("/api/market/klines?symbol=00700.HK&period=day&adjust=qfq&count=60")
        assert r_k_hk.status_code == 200
        assert len(r_k_hk.json()["bars"]) >= 30

        # 3. Macro overview & release calendar (recent + upcoming + SOFR/SHIBOR/2Y)
        r_macro = client.get("/api/macro/overview")
        assert r_macro.status_code == 200
        macro_data = r_macro.json()
        assert "US_FFR" in macro_data["latest"]
        assert "US_SOFR" in macro_data["latest"]
        assert "US_EFFR" in macro_data["latest"]
        assert "US_2Y" in macro_data["latest"]
        assert "CN_SHIBOR_ON" in macro_data["latest"]
        assert "CN_LPR_1Y" in macro_data["latest"]
        assert "CN_CPI_YOY" in macro_data["latest"]
        assert "CN_PPI_YOY" in macro_data["latest"]
        assert "us_sofr_effr_spread_bp" in macro_data["derived"]
        assert "us_10y_2y_spread_bp" in macro_data["derived"]
        cal = macro_data.get("calendar", [])
        assert len(cal) >= 10
        cal_statuses = {item["status"] for item in cal}
        assert "released" in cal_statuses and "upcoming" in cal_statuses

        # 4. Valuation fundamentals & DCF calculation (including >=2.0% risk-free rate floor)
        r_fund_cn = client.get("/api/valuation/fundamentals/600519.SH")
        assert r_fund_cn.status_code == 200
        assert r_fund_cn.json()["macro_rf_pct"] >= 2.0
        assert r_fund_cn.json()["suggested_wacc"] >= 0.08

        r_fund = client.get("/api/valuation/fundamentals/00700.HK")
        assert r_fund.status_code == 200
        defaults = r_fund.json()["defaults"]
        r_dcf = client.post(
            "/api/valuation/dcf",
            json={
                "symbol": "00700.HK",
                "name": "腾讯控股",
                **defaults,
                "current_price": r_fund.json()["current_price"] or 350.0,
                "save_snapshot": True,
                "sync_to_watchlist": True,
                "notes": "自动化测试估值快照",
            },
        )
        assert r_dcf.status_code == 200
        assert r_dcf.json()["valuation"]["intrinsic_value_per_share"] > 0
        snap_id = r_dcf.json()["snapshot"]["id"]

        r_snaps = client.get("/api/valuation/snapshots?symbol=00700.HK")
        assert r_snaps.status_code == 200
        assert any(s["id"] == snap_id for s in r_snaps.json()["snapshots"])

        r_del_snap = client.delete(f"/api/valuation/snapshots/{snap_id}")
        assert r_del_snap.status_code == 200
        assert r_del_snap.json()["deleted"] is True
        r_del_again = client.delete(f"/api/valuation/snapshots/{snap_id}")
        assert r_del_again.status_code == 404

        # 5. Quantitative Backtest (Builtin SMA strategy on A-share)
        r_strats = client.get("/api/backtest/strategies")
        assert r_strats.status_code == 200
        sma = r_strats.json()["strategies"][0]

        r_bt = client.post(
            "/api/backtest/run",
            json={
                "strategy_id": sma["id"],
                "strategy_name": sma["name"],
                "symbol": "600519.SH",
                "code": sma["code"],
                "params": sma["default_params"],
                "start_date": "2024-01-01",
                "end_date": "2026-12-01",
                "initial_cash": 1000000,
            },
        )
        assert r_bt.status_code == 200
        run_data = r_bt.json()["run"]
        assert run_data["metrics"]["trading_days"] > 100
        assert "T+1" in run_data["metrics"]["settlement_rule"]


def test_user_settings_channels_and_notifications(monkeypatch: Any) -> None:
    _ensure_seed_bars_for_ci("600519.SH", "qfq")
    from app.services.notification_service import notification_service
    from app.storage.sqlite_store import sqlite_store

    captured_webhooks: list[dict[str, Any]] = []

    class DummyResp:
        status_code = 200

        @staticmethod
        def json() -> dict[str, Any]:
            return {"code": 0, "msg": "ok"}

    class DummyClient:
        def __init__(self, **_kwargs: Any) -> None:
            pass

        def __enter__(self) -> "DummyClient":
            return self

        def __exit__(self, *args: Any) -> None:
            pass

        def post(self, url: str, json: dict[str, Any]) -> DummyResp:
            captured_webhooks.append({"url": url, "json": json})
            return DummyResp()

    monkeypatch.setattr("app.services.notification_service.httpx.Client", DummyClient)

    with TestClient(app) as client:
        # 1. Reset & read default settings
        r_reset = client.post("/api/settings/reset")
        assert r_reset.status_code == 200

        r_get = client.get("/api/settings")
        assert r_get.status_code == 200
        payload = r_get.json()
        assert payload["settings"]["ui"]["theme"] == "dark"
        assert len(payload["providers"]) >= 5

        # 2. Update UI theme, quote channel (offline), polling intervals & webhook config
        r_put = client.put(
            "/api/settings",
            json={
                "ui": {"theme": "light", "up_down_color": "intl", "compact_mode": True},
                "market": {"primary_provider": "offline", "request_timeout_sec": 5.0},
                "polling": {"quote_poll_interval_sec": 3, "background_refresh_interval_sec": 15},
                "notifications": {
                    "enabled": True,
                    "desktop_native_enabled": True,
                    "in_app_banner_enabled": True,
                    "webhook_enabled": True,
                    "webhook_provider": "feishu",
                    "webhook_url": "https://open.feishu.cn/open-apis/bot/v2/hook/mock-token",
                    "webhook_secret": "mock-secret-key",
                    "cooldown_minutes": 30,
                    "rules": {
                        "below_target_buy": True,
                        "reach_intrinsic_value": True,
                        "pct_change_alert": True,
                        "pct_change_threshold": 4.0,
                    },
                },
            },
        )
        assert r_put.status_code == 200
        updated = r_put.json()["settings"]
        assert updated["ui"]["theme"] == "light"
        assert updated["ui"]["up_down_color"] == "intl"
        assert updated["market"]["primary_provider"] == "offline"
        assert updated["polling"]["quote_poll_interval_sec"] == 3

        # 3. Probe offline channel
        r_probe = client.post("/api/settings/providers/probe", json={"provider": "offline"})
        assert r_probe.status_code == 200
        probe_res = r_probe.json()["results"][0]
        assert probe_res["status"] == "ok"
        assert probe_res["provider"] == "offline"

        # 4. Clear alerts & trigger test notification (verifies Feishu HMAC webhook + alert history)
        client.delete("/api/settings/alerts")
        r_test = client.post("/api/settings/notifications/test", json={})
        assert r_test.status_code == 200
        test_data = r_test.json()
        assert test_data["channels"]["in_app"] is True
        assert test_data["channels"]["desktop"] is True
        assert test_data["channels"]["webhook"]["ok"] is True
        assert len(captured_webhooks) == 1
        assert "sign" in captured_webhooks[0]["json"]

        # 5. Evaluate real-time watchlist rule & cooldown deduplication
        sample_items = [
            {
                "symbol": "600519.SH",
                "name": "贵州茅台",
                "target_buy_price": 1350.0,
                "intrinsic_value": 1680.0,
                "quote": {"price": 1320.0, "pct_chg": -4.5, "currency": "CNY"},
            }
        ]
        fired_first = notification_service.evaluate_watchlist_alerts(sample_items)
        assert len(fired_first) == 2  # below_target_buy + pct_change
        fired_second = notification_service.evaluate_watchlist_alerts(sample_items)
        assert len(fired_second) == 0  # suppressed by 30-min cooldown

        # 6. Alert history read & clear endpoints
        r_alerts = client.get("/api/settings/alerts")
        assert r_alerts.status_code == 200
        assert r_alerts.json()["unread_count"] >= 3

        r_read = client.post("/api/settings/alerts/read", json={})
        assert r_read.status_code == 200
        assert r_read.json()["unread_count"] == 0

        r_del = client.delete("/api/settings/alerts")
        assert r_del.status_code == 200

        # Restore defaults so local dev DB stays clean
        sqlite_store.reset_user_settings()


def test_custom_watchlist_groups_crud() -> None:
    with TestClient(app) as client:
        # 1. Initial seeded groups exist on /api/market/watchlist
        r_wl = client.get("/api/market/watchlist")
        assert r_wl.status_code == 200
        groups = r_wl.json()["groups"]
        assert len(groups) >= 4

        # 2. Create a custom empty group
        r_create = client.post("/api/market/groups", json={"name": "AI算力观察", "color": "purple"})
        assert r_create.status_code == 200
        assert any(g["name"] == "AI算力观察" for g in r_create.json()["groups"])

        # 3. Assign a stock to multiple groups simultaneously
        r_assign = client.put(
            "/api/market/watchlist/00700.HK/groups",
            json={"groups": ["港股科技", "AI算力观察"]},
        )
        assert r_assign.status_code == 200
        assert "AI算力观察" in r_assign.json()["item"]["groups"]
        assert "港股科技" in r_assign.json()["item"]["groups"]

        # 4. Rename the custom group and verify membership updates atomically
        r_rename = client.put(
            "/api/market/groups/AI算力观察",
            json={"new_name": "核心重仓池", "color": "emerald"},
        )
        assert r_rename.status_code == 200
        assert any(g["name"] == "核心重仓池" and g["stock_count"] == 1 for g in r_rename.json()["groups"])

        # 5. Delete the custom group safely without losing the stock from watchlist
        r_del_grp = client.delete("/api/market/groups/核心重仓池")
        assert r_del_grp.status_code == 200
        assert not any(g["name"] == "核心重仓池" for g in r_del_grp.json()["groups"])

        r_after = client.get("/api/market/watchlist")
        tencent = next(it for it in r_after.json()["items"] if it["symbol"] == "00700.HK")
        assert "港股科技" in tencent["groups"]
