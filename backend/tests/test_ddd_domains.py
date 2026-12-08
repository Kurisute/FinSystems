from __future__ import annotations

from dataclasses import fields
import pytest
from fastapi.testclient import TestClient

from app.domains.fundamental.entities import (
    AnnualFinancialReport,
    CashAccrualDiagnostics,
    CorporateFundamentals,
    FinancialSyncMeta,
)
from app.domains.macro.entities import RiskFreeRatePolicy
from app.domains.quant.entities import MarketRuleProfile
from app.domains.quant.matcher import BacktestMatcherEngine
from app.domains.shared.events import ValuationAnchorChanged, event_bus
from app.domains.shared.value_objects import DateRange, SymbolId
from app.domains.workspace.entities import WatchlistEntry
from app.main import app
from tests.test_finsystems import _ensure_seed_bars_for_ci


def test_shared_kernel_and_pure_domain_policies() -> None:
    # 1. SymbolId & DateRange value objects
    cn = SymbolId.parse("sh688981")
    assert cn.symbol == "688981.SH"
    assert cn.market == "CN"
    assert cn.price_limit_pct == 0.20

    hk = SymbolId.parse("941")
    assert hk.symbol == "00941.HK"
    assert hk.market == "HK"
    assert hk.default_lot_size == 500
    assert hk.price_limit_pct is None

    with pytest.raises(ValueError):
        DateRange(start_date="2026-06-01", end_date="2025-01-01")

    # 2. Macro RiskFreeRatePolicy >= 2.0% conservative floor
    anchor_cn = RiskFreeRatePolicy.resolve_for_market("CN", {"CN_10Y": {"actual": 1.68}})
    assert anchor_cn.raw_rf_pct == 1.68
    assert anchor_cn.effective_rf_pct == 2.0
    assert anchor_cn.floor_applied is True
    assert anchor_cn.suggested_wacc == 0.08

    anchor_hk = RiskFreeRatePolicy.resolve_for_market("HK", {"US_10Y": {"actual": 4.25}})
    assert anchor_hk.effective_rf_pct == 4.25
    assert anchor_hk.floor_applied is False

    # 3. CorporateFundamentals Cash-vs-Accrual divergence rule (e.g. OCF >> Net Income)
    reports = [
        AnnualFinancialReport(
            symbol="000858.SZ",
            fiscal_year=2024,
            ann_date="2025-04-30",
            currency="CNY",
            revenue=891.0,
            net_income=318.0,
            operating_cf=339.0,
            capex=25.0,
            fcff=314.0,
            cash_and_equiv=1200.0,
            total_debt=0.0,
            minority_interest=12.0,
            shares_outstanding=38.82,
            roe=23.5,
        ),
        AnnualFinancialReport(
            symbol="000858.SZ",
            fiscal_year=2025,
            ann_date="2026-04-30",
            currency="CNY",
            revenue=830.0,
            net_income=255.0,
            operating_cf=847.0,
            capex=20.0,
            fcff=827.0,
            cash_and_equiv=1450.0,
            total_debt=0.0,
            minority_interest=13.0,
            shares_outstanding=38.82,
            roe=19.2,
        ),
    ]
    fund = CorporateFundamentals(
        symbol_id=SymbolId.parse("000858.SZ"),
        reports=reports,
        sync_meta=FinancialSyncMeta(
            symbol="000858.SZ",
            data_source="AKShare 经审计年报",
            report_currency="CNY",
            diagnostics=CashAccrualDiagnostics(
                ttm_period="2026三季报",
                ttm_net_income_yi=240.0,
                ttm_ocf_yi=195.0,
                deferred_liab_yi=185.0,
                deferred_liab_delta_yi=62.0,
            ),
        ),
        is_estimated_baseline=False,
    )
    default_fcff, presets, alert = fund.evaluate_fcff_baselines_and_alert()
    assert alert is not None
    assert alert["triggered"] is True
    assert alert["direction"] == "OCF_MUCH_HIGHER"
    # Conservative earnings-calibrated preset (255 - 20 = 235) must be recommended instead of distorted 827!
    assert default_fcff == 235.0
    rec_preset = next(p for p in presets if p["recommended"])
    assert rec_preset["id"] == "earnings_conservative"
    assert "formula" in rec_preset and "255.0" in rec_preset["formula"]

    # 4. White-box DCF audit fields, custom explicit stage durations & clamping transparency
    from app.domains.valuation.calculator import DCFValuationCalculator
    from app.domains.valuation.entities import DCFAssumptions

    dcf_res = DCFValuationCalculator.evaluate(
        DCFAssumptions(
            base_fcff_yi=800.0,
            shares_outstanding_yi=12.5,
            cash_and_equiv_yi=1900.0,
            total_debt_yi=100.0,
            minority_interest_yi=170.0,
            stage1_years=6,
            growth_stage1=0.10,
            stage2_years=4,
            growth_stage2=0.04,
            terminal_growth=0.03,
            wacc=0.032,  # <= g_term + 0.5% -> triggers effective_wacc=0.035 clamp
            margin_of_safety=0.25,
            current_price=1500.0,
        )
    )
    assert dcf_res["explicit_years"] == 10
    assert len(dcf_res["projected_cash_flows"]) == 10
    assert dcf_res["projected_cash_flows"][5]["fade_step"] is None  # Y6 is still stage 1
    assert dcf_res["projected_cash_flows"][6]["fade_step"] == "1/4"  # Y7 starts linear fade
    assert dcf_res["wacc_clamped"] is True
    assert dcf_res["effective_wacc"] == 0.035
    assert dcf_res["terminal_value_yi"] > dcf_res["pv_terminal_yi"]
    assert dcf_res["implied_exit_multiple"] > 0
    assert dcf_res["parameter_impacts"]["fcff_plus_10pct_iv_delta"] > 0
    assert dcf_res["parameter_impacts"]["wacc_plus_50bp_iv_delta"] < 0


def test_quant_domain_t1_vs_t0_settlement_isolation() -> None:
    intraday_flip_code = """class FlipStrategy(Strategy):
    def on_bar(self, bar):
        if len(self._bars_seen) == 2:
            self.buy(200, reason="Day2建仓")
        elif len(self._bars_seen) == 3:
            # Signal both additional BUY and full SELL on same bar
            self.buy(200, reason="加仓")
            self.sell(400, reason="试图同日全部卖出")
"""
    bars = [
        {
            "trade_date": f"2025-03-{i + 1:02d}",
            "open": 100.0 + i,
            "high": 102.0 + i,
            "low": 99.0 + i,
            "close": 101.0 + i,
            "volume": 1_000_000.0,
        }
        for i in range(20)
    ]

    cn_sym = SymbolId.parse("600519.SH")
    hk_sym = SymbolId.parse("00700.HK")
    assert MarketRuleProfile.for_symbol(cn_sym).t_plus_one is True
    assert MarketRuleProfile.for_symbol(hk_sym).t_plus_one is False

    res_cn = BacktestMatcherEngine.execute(cn_sym, bars, intraday_flip_code, initial_cash=500_000.0)
    res_hk = BacktestMatcherEngine.execute(hk_sym, bars, intraday_flip_code, initial_cash=500_000.0)

    # On CN (T+1), the 200 shares bought on bar 4's open are locked that day, so SELL can only sell the 200 prior shares
    cn_sells = [t for t in res_cn["trades"] if t["side"] == "SELL"]
    hk_sells = [t for t in res_hk["trades"] if t["side"] == "SELL"]
    assert cn_sells[0]["shares"] == 200
    # On HK (T+0), shares bought at open can be sold immediately on the same day (400 shares)
    assert hk_sells[0]["shares"] == 400


def test_watchlist_decoupling_and_valuation_anchor_promotion_lifecycle() -> None:
    # 1. Verify WatchlistEntry domain entity has ZERO valuation fields
    wl_field_names = {f.name for f in fields(WatchlistEntry)}
    assert "intrinsic_value" not in wl_field_names
    assert "target_buy_price" not in wl_field_names

    test_sym = "601088.SH"
    _ensure_seed_bars_for_ci(test_sym, "qfq")

    observed_events: list[ValuationAnchorChanged] = []
    event_bus.subscribe(ValuationAnchorChanged, lambda ev: observed_events.append(ev))

    with TestClient(app) as client:
        # Ensure clean slate for 601088.SH
        client.delete(f"/api/valuation/snapshots?symbol={test_sym}")
        client.delete(f"/api/market/watchlist/{test_sym}")

        try:
            # 2. Adding stock to Watchlist yields NO valuation lines until Valuation domain creates an anchor
            r_add = client.post(
                "/api/market/watchlist",
                json={"symbol": test_sym, "name": "中国神华", "group_name": "金融高股息"},
            )
            assert r_add.status_code == 200
            assert r_add.json()["item"]["intrinsic_value"] is None
            assert r_add.json()["item"]["target_buy_price"] is None

            r_k0 = client.get(f"/api/market/klines?symbol={test_sym}&period=day&adjust=qfq&count=60")
            assert r_k0.status_code == 200
            assert r_k0.json()["active_valuation"] is None

            base_payload = {
                "symbol": test_sym,
                "name": "中国神华",
                "shares_outstanding_yi": 198.69,
                "cash_and_equiv_yi": 1600.0,
                "total_debt_yi": 450.0,
                "minority_interest_yi": 650.0,
                "stage1_years": 5,
                "growth_stage1": 0.05,
                "stage2_years": 5,
                "growth_stage2": 0.03,
                "terminal_growth": 0.02,
                "wacc": 0.085,
                "margin_of_safety": 0.25,
                "current_price": 38.0,
                "save_snapshot": True,
            }

            # 3. Save Snapshot A as active anchor (base_fcff_yi = 500)
            r_a = client.post(
                "/api/valuation/dcf",
                json={**base_payload, "base_fcff_yi": 500.0, "sync_to_watchlist": True, "notes": "保守锚点A"},
            )
            assert r_a.status_code == 200
            snap_a = r_a.json()["snapshot"]
            assert snap_a["is_active_anchor"] is True
            iv_a = snap_a["result"]["intrinsic_value_per_share"]
            buy_a = snap_a["result"]["margin_of_safety_price"]

            # Watchlist & K-line immediately reflect Snapshot A
            wl_item_a = next(
                it for it in client.get("/api/market/watchlist").json()["items"] if it["symbol"] == test_sym
            )
            assert wl_item_a["intrinsic_value"] == iv_a
            assert wl_item_a["target_buy_price"] == buy_a
            assert wl_item_a["active_valuation_id"] == snap_a["id"]

            k_a = client.get(f"/api/market/klines?symbol={test_sym}&period=day&adjust=qfq&count=60").json()
            assert k_a["active_valuation"]["id"] == snap_a["id"]
            assert k_a["active_valuation"]["target_buy_price"] == buy_a

            # 4. Save Snapshot B as new active anchor (base_fcff_yi = 650) -> overrides A without deleting A
            r_b = client.post(
                "/api/valuation/dcf",
                json={**base_payload, "base_fcff_yi": 650.0, "sync_to_watchlist": True, "notes": "基准锚点B"},
            )
            assert r_b.status_code == 200
            snap_b = r_b.json()["snapshot"]
            assert snap_b["is_active_anchor"] is True
            iv_b = snap_b["result"]["intrinsic_value_per_share"]
            buy_b = snap_b["result"]["margin_of_safety_price"]
            assert iv_b > iv_a

            # Verify single-active-anchor invariant: B is active, A is archived (is_active_anchor=False)
            snaps_ab = client.get(f"/api/valuation/snapshots?symbol={test_sym}").json()["snapshots"]
            assert len(snaps_ab) == 2
            active_ids = [s["id"] for s in snaps_ab if s["is_active_anchor"]]
            assert active_ids == [snap_b["id"]]

            # 5. Save Snapshot C with sync_to_watchlist=False (archive-only, does NOT replace B)
            r_c = client.post(
                "/api/valuation/dcf",
                json={**base_payload, "base_fcff_yi": 800.0, "sync_to_watchlist": False, "notes": "乐观推演C"},
            )
            snap_c = r_c.json()["snapshot"]
            assert snap_c["is_active_anchor"] is False
            wl_still_b = next(
                it for it in client.get("/api/market/watchlist").json()["items"] if it["symbol"] == test_sym
            )
            assert wl_still_b["active_valuation_id"] == snap_b["id"]
            assert wl_still_b["target_buy_price"] == buy_b

            # 6. Manual anchor switch: Pin A -> verify -> Pin B back -> Delete C (non-anchor)
            r_pin_a = client.put(f"/api/valuation/snapshots/{snap_a['id']}/anchor")
            assert r_pin_a.status_code == 200
            assert r_pin_a.json()["snapshot"]["is_active_anchor"] is True

            r_pin_b = client.put(f"/api/valuation/snapshots/{snap_b['id']}/anchor")
            assert r_pin_b.status_code == 200
            client.delete(f"/api/valuation/snapshots/{snap_c['id']}")

            # 7. Delete active anchor Snapshot B -> MUST AUTOMATICALLY PROMOTE remaining latest Snapshot A!
            r_del_b = client.delete(f"/api/valuation/snapshots/{snap_b['id']}")
            assert r_del_b.status_code == 200
            del_b_data = r_del_b.json()
            assert del_b_data["promoted_anchor"] is not None
            assert del_b_data["promoted_anchor"]["id"] == snap_a["id"]
            assert del_b_data["promoted_anchor"]["is_active_anchor"] is True

            wl_promoted_a = next(
                it for it in client.get("/api/market/watchlist").json()["items"] if it["symbol"] == test_sym
            )
            assert wl_promoted_a["active_valuation_id"] == snap_a["id"]
            assert wl_promoted_a["intrinsic_value"] == iv_a
            assert wl_promoted_a["target_buy_price"] == buy_a

            k_promoted_a = client.get(
                f"/api/market/klines?symbol={test_sym}&period=day&adjust=qfq&count=60"
            ).json()
            assert k_promoted_a["active_valuation"]["id"] == snap_a["id"]
            assert k_promoted_a["active_valuation"]["intrinsic_value"] == iv_a

            # 8. Delete last remaining Snapshot A -> K-line & Watchlist valuation targets MUST vanish immediately!
            r_del_a = client.delete(f"/api/valuation/snapshots/{snap_a['id']}")
            assert r_del_a.status_code == 200
            assert r_del_a.json()["promoted_anchor"] is None

            wl_cleared = next(
                it for it in client.get("/api/market/watchlist").json()["items"] if it["symbol"] == test_sym
            )
            assert wl_cleared["active_valuation_id"] is None
            assert wl_cleared["intrinsic_value"] is None
            assert wl_cleared["target_buy_price"] is None
            assert wl_cleared["below_target_buy"] is False

            k_cleared = client.get(
                f"/api/market/klines?symbol={test_sym}&period=day&adjust=qfq&count=60"
            ).json()
            assert k_cleared["active_valuation"] is None

            # Verify domain events were emitted for anchor changes
            sym_events = [e for e in observed_events if e.symbol == test_sym]
            assert len(sym_events) >= 4
            assert sym_events[-1].active_snapshot_id is None
        finally:
            client.delete(f"/api/valuation/snapshots?symbol={test_sym}")
            client.delete(f"/api/market/watchlist/{test_sym}")
