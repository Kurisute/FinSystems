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

        # 3. Macro overview
        r_macro = client.get("/api/macro/overview")
        assert r_macro.status_code == 200
        macro_data = r_macro.json()
        assert "US_FFR" in macro_data["latest"]
        assert "CN_LPR_1Y" in macro_data["latest"]
        assert "CN_CPI_YOY" in macro_data["latest"]
        assert "CN_PPI_YOY" in macro_data["latest"]

        # 4. Valuation fundamentals & DCF calculation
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
