from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta, timezone
import io
import logging
import math
import os
import re
from typing import Any
import httpx
import pandas as pd

from app.core.config import settings
from app.storage.duckdb_store import duck_store
from app.storage.sqlite_store import sqlite_store

logger = logging.getLogger(__name__)


def _interp_anchors(d: date, anchors: list[tuple[str, float]], wobble_bp: float = 0.0, phase: float = 0.0) -> float:
    pts = [(date.fromisoformat(ds), val) for ds, val in anchors]
    if d <= pts[0][0]:
        base = pts[0][1]
    elif d >= pts[-1][0]:
        base = pts[-1][1]
    else:
        base = pts[-1][1]
        for i in range(len(pts) - 1):
            d0, v0 = pts[i]
            d1, v1 = pts[i + 1]
            if d0 <= d <= d1:
                span = max(1, (d1 - d0).days)
                t = (d - d0).days / span
                base = v0 + (v1 - v0) * t
                break
    if wobble_bp > 0:
        ord_d = d.toordinal()
        ripple = (math.sin(ord_d * 0.23 + phase) * 0.6 + math.cos(ord_d * 0.07 + phase) * 0.4) * (wobble_bp / 100.0)
        return round(base + ripple, 3)
    return round(base, 3)


def _step_anchors(d: date, anchors: list[tuple[str, float]]) -> float:
    pts = [(date.fromisoformat(ds), val) for ds, val in anchors]
    cur = pts[0][1]
    for ds, val in pts:
        if d >= ds:
            cur = val
    return round(cur, 3)


def _build_dense_seed_series() -> dict[str, list[tuple[Any, ...]]]:
    """Generate daily/monthly fine-grained baseline series so charts work offline and in tests."""
    out: dict[str, list[tuple[Any, ...]]] = {}
    start_d = date(2024, 6, 3)
    end_d = date(2026, 12, 4)

    b_days: list[date] = []
    cur = start_d
    while cur <= end_d:
        if cur.weekday() < 5:
            b_days.append(cur)
        cur += timedelta(days=1)

    ffr_steps = [
        ("2023-07-26", 5.50),
        ("2024-09-18", 5.00),
        ("2024-11-07", 4.75),
        ("2024-12-18", 4.50),
        ("2025-09-17", 4.25),
        ("2025-11-06", 4.00),
        ("2026-06-17", 4.00),
    ]
    daily_specs: list[tuple[str, str, str, str, list[tuple[str, float]], float, float, bool]] = [
        ("US_FFR", "美联储联邦基金目标利率(上限)", "US", "RATE", ffr_steps, 0.0, 0.0, True),
        (
            "US_SOFR",
            "美国有担保隔夜融资利率(SOFR)",
            "US",
            "MONEY_MARKET",
            [
                ("2024-06-03", 5.33),
                ("2024-09-20", 4.84),
                ("2024-12-20", 4.35),
                ("2025-09-20", 4.12),
                ("2025-12-31", 3.94),
                ("2026-06-30", 3.89),
                ("2026-12-04", 3.91),
            ],
            2.5,
            0.3,
            False,
        ),
        (
            "US_EFFR",
            "美国有效联邦基金利率(EFFR)",
            "US",
            "MONEY_MARKET",
            [
                ("2024-06-03", 5.33),
                ("2024-09-20", 4.83),
                ("2024-12-20", 4.33),
                ("2025-09-20", 4.08),
                ("2025-12-31", 3.89),
                ("2026-06-30", 3.89),
                ("2026-12-04", 3.89),
            ],
            0.8,
            0.9,
            False,
        ),
        (
            "US_2Y",
            "美国2年期国债收益率",
            "US",
            "BOND",
            [
                ("2024-06-03", 4.81),
                ("2024-09-25", 3.58),
                ("2024-12-31", 4.25),
                ("2025-06-30", 3.98),
                ("2025-12-31", 4.12),
                ("2026-06-30", 4.45),
                ("2026-12-04", 4.79),
            ],
            6.5,
            1.4,
            False,
        ),
        (
            "US_10Y",
            "美国10年期国债收益率",
            "US",
            "BOND",
            [
                ("2024-06-03", 4.41),
                ("2024-09-20", 3.74),
                ("2024-12-31", 4.57),
                ("2025-06-30", 4.28),
                ("2025-12-31", 4.35),
                ("2026-06-30", 4.68),
                ("2026-12-04", 5.01),
            ],
            6.0,
            2.1,
            False,
        ),
        (
            "CN_SHIBOR_ON",
            "中国隔夜SHIBOR同业拆放利率",
            "CN",
            "MONEY_MARKET",
            [
                ("2024-06-03", 1.82),
                ("2024-09-30", 1.51),
                ("2024-12-31", 1.45),
                ("2025-06-30", 1.41),
                ("2025-12-31", 1.36),
                ("2026-06-30", 1.32),
                ("2026-12-04", 1.26),
            ],
            4.5,
            2.8,
            False,
        ),
        (
            "CN_SHIBOR_1W",
            "中国1周(7D)SHIBOR拆放利率",
            "CN",
            "MONEY_MARKET",
            [
                ("2024-06-03", 1.89),
                ("2024-09-30", 1.72),
                ("2024-12-31", 1.66),
                ("2025-06-30", 1.55),
                ("2025-12-31", 1.47),
                ("2026-06-30", 1.39),
                ("2026-12-04", 1.28),
            ],
            4.0,
            3.5,
            False,
        ),
        (
            "CN_2Y",
            "中国2年期国债收益率",
            "CN",
            "BOND",
            [
                ("2024-06-03", 1.74),
                ("2024-09-30", 1.45),
                ("2024-12-31", 1.12),
                ("2025-06-30", 1.18),
                ("2025-12-31", 1.22),
                ("2026-06-30", 1.20),
                ("2026-12-04", 1.16),
            ],
            2.8,
            4.1,
            False,
        ),
        (
            "CN_10Y",
            "中国10年期国债收益率",
            "CN",
            "BOND",
            [
                ("2024-06-03", 2.29),
                ("2024-09-30", 2.15),
                ("2024-12-31", 1.68),
                ("2025-06-30", 1.72),
                ("2025-12-31", 1.74),
                ("2026-06-30", 1.66),
                ("2026-12-04", 1.55),
            ],
            2.5,
            4.7,
            False,
        ),
    ]

    for ind_id, name, reg, cat, anchors, wobble, phase, is_step in daily_specs:
        rows: list[tuple[Any, ...]] = []
        prev_v: float | None = None
        for d in b_days:
            v = _step_anchors(d, anchors) if is_step else _interp_anchors(d, anchors, wobble, phase)
            ds = d.isoformat()
            rows.append((ind_id, name, reg, cat, "%", ds, ds, v, None, prev_v))
            prev_v = v
        out[ind_id] = rows

    # Monthly LPR (published on ~20th of each month)
    lpr1_steps = [
        ("2024-02-20", 3.45),
        ("2024-07-22", 3.35),
        ("2024-10-21", 3.10),
        ("2025-05-20", 3.00),
    ]
    lpr5_steps = [
        ("2024-02-20", 3.95),
        ("2024-07-22", 3.85),
        ("2024-10-21", 3.60),
        ("2025-05-20", 3.50),
    ]
    rows_lpr1, rows_lpr5 = [], []
    prev_l1, prev_l5 = None, None
    for m_idx in range(2024 * 12 + 5, 2026 * 12 + 11):
        yr, mo0 = divmod(m_idx, 12)
        mo = mo0 + 1
        d20 = date(yr, mo, 20)
        if d20.weekday() == 5:
            d20 += timedelta(days=2)
        elif d20.weekday() == 6:
            d20 += timedelta(days=1)
        ds = d20.isoformat()
        v1 = _step_anchors(d20, lpr1_steps)
        v5 = _step_anchors(d20, lpr5_steps)
        rows_lpr1.append(("CN_LPR_1Y", "中国1年期LPR贷款市场报价利率", "CN", "RATE", "%", ds, ds, v1, None, prev_l1))
        rows_lpr5.append(("CN_LPR_5Y", "中国5年期以上LPR(房贷锚)", "CN", "RATE", "%", ds, ds, v5, None, prev_l5))
        prev_l1, prev_l5 = v1, v5
    out["CN_LPR_1Y"] = rows_lpr1
    out["CN_LPR_5Y"] = rows_lpr5

    # Consecutive monthly inflation series (2024-06 .. 2026-10)
    monthly_inf_specs = [
        (
            "US_CPI_YOY",
            "美国CPI同比增速",
            "US",
            12,
            [
                ("2024-06-15", 3.0),
                ("2024-09-15", 2.4),
                ("2024-12-15", 2.9),
                ("2025-06-15", 2.7),
                ("2025-12-15", 2.8),
                ("2026-06-15", 3.1),
                ("2026-10-15", 3.3),
            ],
        ),
        (
            "CN_CPI_YOY",
            "中国CPI居民消费价格同比",
            "CN",
            10,
            [
                ("2024-06-15", 0.2),
                ("2024-09-15", 0.4),
                ("2024-12-15", 0.1),
                ("2025-06-15", 0.4),
                ("2025-12-15", 0.6),
                ("2026-06-15", 0.8),
                ("2026-10-15", 0.7),
            ],
        ),
        (
            "CN_PPI_YOY",
            "中国PPI工业生产者出厂价格同比",
            "CN",
            10,
            [
                ("2024-06-15", -0.8),
                ("2024-09-15", -2.8),
                ("2024-12-15", -2.3),
                ("2025-06-15", -1.2),
                ("2025-12-15", 0.4),
                ("2026-06-15", 2.8),
                ("2026-10-15", 5.7),
            ],
        ),
    ]
    for ind_id, name, reg, rel_day, anchors in monthly_inf_specs:
        rows_inf = []
        prev_iv = None
        for m_idx in range(2024 * 12 + 5, 2026 * 12 + 10):
            yr, mo0 = divmod(m_idx, 12)
            mo = mo0 + 1
            ym = f"{yr:04d}-{mo:02d}"
            next_yr, next_mo0 = divmod(m_idx + 1, 12)
            rel_dt = date(next_yr, next_mo0 + 1, rel_day).isoformat()
            val = round(_interp_anchors(date(yr, mo, 15), anchors, 4.0, 0.5), 2)
            rows_inf.append((ind_id, name, reg, "INFLATION", "%", ym, rel_dt, val, None, prev_iv))
            prev_iv = val
        out[ind_id] = rows_inf

    return out


SEED_MACRO_BY_ID: dict[str, list[tuple[Any, ...]]] = _build_dense_seed_series()
SEED_MACRO_SERIES: list[tuple[Any, ...]] = [r for rows in SEED_MACRO_BY_ID.values() for r in rows]


SEED_MACRO_EVENTS: list[tuple[Any, ...]] = [
    (
        "evt_cn_lpr_202611",
        "2026-11-20",
        "CN",
        "RATE_DECISION",
        "中国人民银行公布11月LPR报价：1年期2.90%，5年期3.40%",
        "2.90% / 3.40%",
        "2.90% / 3.40%",
        "2.90% / 3.40%",
        "符合预期",
        "MEDIUM",
        "LPR维持低位稳增长区间，降低实体企业融资与居民按揭成本，支撑内需温和修复。",
    ),
    (
        "evt_us_cpi_202611",
        "2026-11-12",
        "US",
        "INFLATION",
        "美国10月未季调CPI同比公布",
        "2.4%",
        "2.4%",
        "2.3%",
        "0.0%",
        "HIGH",
        "核心服务通胀黏性逐步缓解，符合市场一致预期，港股流动性折现率锚保持稳定。",
    ),
    (
        "evt_cn_cpi_ppi_202611",
        "2026-11-09",
        "CN",
        "INFLATION",
        "国家统计局公布10月CPI同比+0.9%、PPI同比+0.3%",
        "+0.9% / +0.3%",
        "+0.8% / +0.2%",
        "+0.8% / +0.1%",
        "+0.1% 超预期",
        "HIGH",
        "PPI连续正增长确认工业企业补库与名义盈利修复，利好顺周期与消费龙头分子端盈利。",
    ),
    (
        "evt_fomc_202606",
        "2026-06-17",
        "US",
        "FOMC",
        "美联储FOMC利率决议：下调联邦基金目标利率区间25bp至3.50%-3.75%",
        "3.75%",
        "3.75%",
        "4.00%",
        "符合预期 (-25bp)",
        "HIGH",
        "点阵图维持渐进式中性利率路径，美元指数小幅回落，提振新兴市场与港股科技板块估值。",
    ),
    (
        "evt_cn_lpr_202505",
        "2025-05-20",
        "CN",
        "RATE_DECISION",
        "央行下调1年期与5年期LPR各10个基点",
        "3.00% / 3.50%",
        "3.00% / 3.50%",
        "3.10% / 3.60%",
        "降息 10bp",
        "HIGH",
        "配合降准释放中长期流动性，无风险收益率中枢下移直接抬升红利与高自由现金流资产DCF估值。",
    ),
    (
        "evt_fomc_202409",
        "2024-09-18",
        "US",
        "FOMC",
        "美联储开启本轮降息周期：超预期降息50bp至4.75%-5.00%",
        "5.00%",
        "5.25%",
        "5.50%",
        "-25bp 超预期宽松",
        "HIGH",
        "标志着本轮紧缩周期正式转向宽松，全球风险资产与港股迎来估值修复窗口。",
    ),
]


class MacroDataService:
    """Collects and serves daily/weekly/monthly money-market, FOMC, LPR, Treasury, and CPI/PPI series."""

    def __init__(self) -> None:
        self._auto_sync_attempted = False
        self.ensure_seeded()

    def ensure_seeded(self) -> None:
        all_rows = duck_store.get_macro_series()
        counts: dict[str, int] = {}
        has_coarse: set[str] = set()
        for r in all_rows:
            ind_id = str(r["indicator_id"])
            counts[ind_id] = counts.get(ind_id, 0) + 1
            if ind_id not in ("US_CPI_YOY", "CN_CPI_YOY", "CN_PPI_YOY") and len(str(r.get("period", ""))) <= 7:
                has_coarse.add(ind_id)

        for ind_id, seed_rows in SEED_MACRO_BY_ID.items():
            min_expected = 18 if ind_id in ("CN_LPR_1Y", "CN_LPR_5Y", "US_CPI_YOY", "CN_CPI_YOY", "CN_PPI_YOY") else 100
            if counts.get(ind_id, 0) < min_expected or ind_id in has_coarse:
                duck_store.replace_indicator_series(ind_id, seed_rows)

        events = duck_store.get_macro_events(limit=5)
        if not events:
            duck_store.upsert_macro_events(SEED_MACRO_EVENTS)

    def sync_live_macro(self) -> dict[str, Any]:
        """Pull daily/monthly fine-grained macro & money-market series from NY Fed, Eastmoney/AKShare, and FRED."""
        updated_indicators: list[str] = []
        errors: list[str] = []

        # 0. Daily US Money-Market Rates (SOFR, EFFR) & Daily FOMC Upper Target (FFR) via NY Fed official API
        self._sync_from_nyfed(updated_indicators, errors)

        # 1. Monthly China LPR (1Y & 5Y, exact fixing dates YYYY-MM-DD) via AKShare
        try:
            import akshare as ak

            lpr_fn = getattr(ak, "interest_rate_lpr_em", None) or getattr(ak, "macro_china_lpr", None)
            df_lpr = lpr_fn() if lpr_fn else None
            if df_lpr is not None and not df_lpr.empty:
                rows_1y: list[tuple[Any, ...]] = []
                rows_5y: list[tuple[Any, ...]] = []
                prev_1y: float | None = None
                prev_5y: float | None = None
                for _, r in df_lpr.iterrows():
                    raw_dt = r.get("日期") if "日期" in r else r.get("TRADE_DATE", "")
                    dt = str(raw_dt)[:10]
                    if len(dt) < 10 or dt < "2024-01-01":
                        continue
                    v1 = r.get("1年期LPR") if "1年期LPR" in r else r.get("LPR1Y")
                    v5 = r.get("5年期以上LPR") if "5年期以上LPR" in r else r.get("LPR5Y")
                    if pd.notnull(v1):
                        f1 = round(float(v1), 3)
                        rows_1y.append(("CN_LPR_1Y", "中国1年期LPR贷款市场报价利率", "CN", "RATE", "%", dt, dt, f1, None, prev_1y))
                        prev_1y = f1
                    if pd.notnull(v5):
                        f5 = round(float(v5), 3)
                        rows_5y.append(("CN_LPR_5Y", "中国5年期以上LPR(房贷锚)", "CN", "RATE", "%", dt, dt, f5, None, prev_5y))
                        prev_5y = f5
                if rows_1y:
                    duck_store.replace_indicator_series("CN_LPR_1Y", rows_1y)
                    updated_indicators.append("CN_LPR_1Y")
                if rows_5y:
                    duck_store.replace_indicator_series("CN_LPR_5Y", rows_5y)
                    updated_indicators.append("CN_LPR_5Y")
        except Exception as exc:
            errors.append(f"CN_LPR: {exc}")

        # 2. Daily China & US 2Y + 10Y Govt Bond Yields (every trading day YYYY-MM-DD) via AKShare
        try:
            import akshare as ak

            bond_fn = getattr(ak, "bond_zh_us_yield_em", None) or getattr(ak, "bond_zh_us_rate", None)
            df_bond = bond_fn(start_date="20240101") if bond_fn else None
            if df_bond is not None and not df_bond.empty:
                df_bond = df_bond.copy()
                df_bond["dt"] = df_bond["日期"].astype(str).str.slice(0, 10)
                df_bond = df_bond[df_bond["dt"] >= "2024-06-01"].sort_values("dt")
                by_ind: dict[str, list[tuple[Any, ...]]] = {
                    "CN_2Y": [],
                    "CN_10Y": [],
                    "US_2Y": [],
                    "US_10Y": [],
                }
                prev_map: dict[str, float | None] = {k: None for k in by_ind}
                col_specs = [
                    ("CN_2Y", "中国国债收益率2年", "中国2年期国债收益率", "CN"),
                    ("CN_10Y", "中国国债收益率10年", "中国10年期国债收益率", "CN"),
                    ("US_2Y", "美国国债收益率2年", "美国2年期国债收益率", "US"),
                    ("US_10Y", "美国国债收益率10年", "美国10年期国债收益率", "US"),
                ]
                for _, r in df_bond.iterrows():
                    dt = str(r["dt"])
                    for ind_id, col_name, full_name, reg in col_specs:
                        raw_v = r.get(col_name)
                        if pd.notnull(raw_v):
                            v = round(float(raw_v), 3)
                            by_ind[ind_id].append((ind_id, full_name, reg, "BOND", "%", dt, dt, v, None, prev_map[ind_id]))
                            prev_map[ind_id] = v
                for ind_id, rows in by_ind.items():
                    if len(rows) >= 30:
                        duck_store.replace_indicator_series(ind_id, rows)
                        updated_indicators.append(ind_id)
        except Exception as exc:
            errors.append(f"BOND_YIELD: {exc}")

        # 3. Daily China SHIBOR (Overnight & 1W, every trading day up to today)
        self._sync_daily_shibor(updated_indicators, errors)

        # 4. Monthly Consecutive Inflation Series (CN CPI, CN PPI, US CPI YoY)
        self._sync_monthly_inflation(updated_indicators, errors)

        # 5. Optional official St. Louis Fed FRED API if FRED_API_KEY is configured
        fred_key = self._get_fred_key()
        if fred_key:
            self._sync_from_fred(fred_key, updated_indicators, errors)

        self._auto_sync_attempted = True
        return {
            "updated_indicators": sorted(set(updated_indicators)),
            "fred_configured": bool(fred_key),
            "warnings": errors[:5],
        }

    @staticmethod
    def _sync_from_nyfed(updated: list[str], errors: list[str]) -> None:
        """Pull daily SOFR, EFFR, and FOMC Target Upper Bound (FFR) from NY Fed public JSON API."""
        with httpx.Client(timeout=10.0) as client:
            # 1) Daily SOFR
            try:
                resp = client.get(
                    "https://markets.newyorkfed.org/api/rates/secured/sofr/search.json",
                    params={"startDate": "2024-06-01"},
                )
                if resp.status_code == 200:
                    rates = resp.json().get("refRates", [])
                    rows_sofr: list[tuple[Any, ...]] = []
                    prev_v: float | None = None
                    seen_dt: set[str] = set()
                    for item in sorted(rates, key=lambda x: str(x.get("effectiveDate", ""))):
                        dt = str(item.get("effectiveDate", ""))[:10]
                        val = item.get("percentRate")
                        if len(dt) == 10 and val is not None and dt not in seen_dt:
                            seen_dt.add(dt)
                            fv = round(float(val), 3)
                            rows_sofr.append(
                                ("US_SOFR", "美国有担保隔夜融资利率(SOFR)", "US", "MONEY_MARKET", "%", dt, dt, fv, None, prev_v)
                            )
                            prev_v = fv
                    if len(rows_sofr) >= 30:
                        duck_store.replace_indicator_series("US_SOFR", rows_sofr)
                        updated.append("US_SOFR")
            except Exception as exc:
                errors.append(f"NYFED(US_SOFR): {exc}")

            # 2) Daily EFFR + Daily FOMC Federal Funds Target Upper Bound (targetRateTo)
            try:
                resp = client.get(
                    "https://markets.newyorkfed.org/api/rates/unsecured/effr/search.json",
                    params={"startDate": "2024-06-01"},
                )
                if resp.status_code == 200:
                    rates = resp.json().get("refRates", [])
                    rows_effr: list[tuple[Any, ...]] = []
                    rows_ffr: list[tuple[Any, ...]] = []
                    prev_effr: float | None = None
                    prev_ffr: float | None = None
                    seen_dt_e: set[str] = set()
                    for item in sorted(rates, key=lambda x: str(x.get("effectiveDate", ""))):
                        dt = str(item.get("effectiveDate", ""))[:10]
                        if len(dt) != 10 or dt in seen_dt_e:
                            continue
                        seen_dt_e.add(dt)
                        val_e = item.get("percentRate")
                        if val_e is not None:
                            fe = round(float(val_e), 3)
                            rows_effr.append(
                                ("US_EFFR", "美国有效联邦基金利率(EFFR)", "US", "MONEY_MARKET", "%", dt, dt, fe, None, prev_effr)
                            )
                            prev_effr = fe
                        val_t = item.get("targetRateTo")
                        if val_t is not None:
                            ft = round(float(val_t), 3)
                            rows_ffr.append(
                                ("US_FFR", "美联储联邦基金目标利率(上限)", "US", "RATE", "%", dt, dt, ft, None, prev_ffr)
                            )
                            prev_ffr = ft
                    if len(rows_effr) >= 30:
                        duck_store.replace_indicator_series("US_EFFR", rows_effr)
                        updated.append("US_EFFR")
                    if len(rows_ffr) >= 30:
                        duck_store.replace_indicator_series("US_FFR", rows_ffr)
                        updated.append("US_FFR")
            except Exception as exc:
                errors.append(f"NYFED(US_EFFR/FFR): {exc}")

    @staticmethod
    def _sync_daily_shibor(updated: list[str], errors: list[str]) -> None:
        """Pull daily China SHIBOR O/N & 1W up to today via Eastmoney single-call API with AKShare fallback."""
        shibor_specs = [
            ("001", "CN_SHIBOR_ON", "中国隔夜SHIBOR同业拆放利率"),
            ("101", "CN_SHIBOR_1W", "中国1周(7D)SHIBOR拆放利率"),
        ]
        got_em = False
        try:
            with httpx.Client(timeout=8.0) as client:
                for code, ind_id, full_name in shibor_specs:
                    raw_items: list[dict[str, Any]] = []
                    for page in (1, 2):
                        resp = client.get(
                            "https://datacenter-web.eastmoney.com/api/data/v1/get",
                            params={
                                "reportName": "RPT_IMP_INTRESTRATEN",
                                "columns": "REPORT_DATE,IR_RATE",
                                "filter": f'(MARKET_CODE="001")(CURRENCY_CODE="CNY")(INDICATOR_ID="{code}")',
                                "pageNumber": str(page),
                                "pageSize": "350",
                                "sortTypes": "-1",
                                "sortColumns": "REPORT_DATE",
                                "source": "WEB",
                                "client": "WEB",
                            },
                        )
                        if resp.status_code == 200:
                            chunk = (resp.json().get("result") or {}).get("data") or []
                            raw_items.extend(chunk)
                    by_dt: dict[str, float] = {}
                    for item in raw_items:
                        dt = str(item.get("REPORT_DATE", ""))[:10]
                        ir = item.get("IR_RATE")
                        if len(dt) == 10 and dt >= "2024-06-01" and ir is not None:
                            by_dt[dt] = round(float(ir), 3)
                    rows: list[tuple[Any, ...]] = []
                    prev_v: float | None = None
                    for dt, fv in sorted(by_dt.items()):
                        rows.append((ind_id, full_name, "CN", "MONEY_MARKET", "%", dt, dt, fv, None, prev_v))
                        prev_v = fv
                    if len(rows) >= 30:
                        duck_store.replace_indicator_series(ind_id, rows)
                        updated.append(ind_id)
                        got_em = True
        except Exception as exc:
            errors.append(f"SHIBOR_EM: {exc}")

        if got_em:
            return

        # Fallback to AKShare Jinshi SHIBOR daily series
        try:
            import akshare as ak

            shibor_fn = getattr(ak, "interest_rate_shibor_js", None)
            df_sh = shibor_fn() if shibor_fn else None
            if df_sh is not None and not df_sh.empty:
                df_sh = df_sh.copy()
                df_sh["dt"] = df_sh["日期"].astype(str).str.slice(0, 10)
                df_sh = df_sh[df_sh["dt"] >= "2024-06-01"].sort_values("dt")
                rows_on, rows_1w = [], []
                prev_on, prev_1w = None, None
                for _, r in df_sh.iterrows():
                    dt = str(r["dt"])
                    v_on = r.get("O/N-定价")
                    v_1w = r.get("1W-定价")
                    if pd.notnull(v_on):
                        fv = round(float(v_on), 3)
                        rows_on.append(("CN_SHIBOR_ON", "中国隔夜SHIBOR同业拆放利率", "CN", "MONEY_MARKET", "%", dt, dt, fv, None, prev_on))
                        prev_on = fv
                    if pd.notnull(v_1w):
                        fv = round(float(v_1w), 3)
                        rows_1w.append(("CN_SHIBOR_1W", "中国1周(7D)SHIBOR拆放利率", "CN", "MONEY_MARKET", "%", dt, dt, fv, None, prev_1w))
                        prev_1w = fv
                if rows_on:
                    duck_store.replace_indicator_series("CN_SHIBOR_ON", rows_on)
                    updated.append("CN_SHIBOR_ON")
                if rows_1w:
                    duck_store.replace_indicator_series("CN_SHIBOR_1W", rows_1w)
                    updated.append("CN_SHIBOR_1W")
        except Exception as exc:
            errors.append(f"CN_SHIBOR: {exc}")

    @staticmethod
    def _sync_monthly_inflation(updated: list[str], errors: list[str]) -> None:
        """Pull consecutive monthly CPI & PPI YoY series so monthly curves have no multi-month gaps."""
        try:
            import akshare as ak

            # CN CPI YoY
            cpi_fn = getattr(ak, "macro_china_cpi", None)
            df_cpi = cpi_fn() if cpi_fn else None
            if df_cpi is not None and not df_cpi.empty:
                by_ym: dict[str, float] = {}
                for _, r in df_cpi.iterrows():
                    m_str = str(r.get("月份", ""))
                    m_match = re.search(r"(\d{4})\D+(\d{1,2})", m_str)
                    v = r.get("全国-同比增长")
                    if m_match and pd.notnull(v):
                        ym = f"{int(m_match.group(1)):04d}-{int(m_match.group(2)):02d}"
                        if ym >= "2024-01":
                            by_ym[ym] = round(float(v), 2)
                rows_cpi = []
                prev_v = None
                for ym, val in sorted(by_ym.items()):
                    yr, mo = int(ym[:4]), int(ym[5:7])
                    nyr, nmo = (yr + 1, 1) if mo == 12 else (yr, mo + 1)
                    rel_dt = f"{nyr:04d}-{nmo:02d}-10"
                    rows_cpi.append(("CN_CPI_YOY", "中国CPI居民消费价格同比", "CN", "INFLATION", "%", ym, rel_dt, val, None, prev_v))
                    prev_v = val
                if len(rows_cpi) >= 12:
                    duck_store.replace_indicator_series("CN_CPI_YOY", rows_cpi)
                    updated.append("CN_CPI_YOY")

            # CN PPI YoY
            ppi_fn = getattr(ak, "macro_china_ppi", None)
            df_ppi = ppi_fn() if ppi_fn else None
            if df_ppi is not None and not df_ppi.empty:
                by_ym_p: dict[str, float] = {}
                for _, r in df_ppi.iterrows():
                    m_str = str(r.get("月份", ""))
                    m_match = re.search(r"(\d{4})\D+(\d{1,2})", m_str)
                    v = r.get("当月同比增长")
                    if m_match and pd.notnull(v):
                        ym = f"{int(m_match.group(1)):04d}-{int(m_match.group(2)):02d}"
                        if ym >= "2024-01":
                            by_ym_p[ym] = round(float(v), 2)
                rows_ppi = []
                prev_v = None
                for ym, val in sorted(by_ym_p.items()):
                    yr, mo = int(ym[:4]), int(ym[5:7])
                    nyr, nmo = (yr + 1, 1) if mo == 12 else (yr, mo + 1)
                    rel_dt = f"{nyr:04d}-{nmo:02d}-10"
                    rows_ppi.append(("CN_PPI_YOY", "中国PPI工业生产者出厂价格同比", "CN", "INFLATION", "%", ym, rel_dt, val, None, prev_v))
                    prev_v = val
                if len(rows_ppi) >= 12:
                    duck_store.replace_indicator_series("CN_PPI_YOY", rows_ppi)
                    updated.append("CN_PPI_YOY")
        except Exception as exc:
            errors.append(f"CN_INFLATION: {exc}")

        # US CPI YoY via FRED public CPIAUCSL CSV (or AKShare fallback)
        got_us_cpi = False
        try:
            with httpx.Client(timeout=8.0) as client:
                rc = client.get(
                    "https://fred.stlouisfed.org/graph/fredgraph.csv",
                    params={"id": "CPIAUCSL", "cosd": "2023-01-01"},
                )
                if rc.status_code == 200 and "CPIAUCSL" in rc.text:
                    df_u = pd.read_csv(io.StringIO(rc.text))
                    date_col = df_u.columns[0]
                    idx_by_ym: dict[str, float] = {}
                    for _, r in df_u.iterrows():
                        ym = str(r[date_col])[:7]
                        raw_v = r["CPIAUCSL"]
                        if len(ym) == 7 and pd.notnull(raw_v) and str(raw_v) != ".":
                            idx_by_ym[ym] = float(raw_v)
                    rows_us_cpi = []
                    prev_v = None
                    for ym, idx_val in sorted(idx_by_ym.items()):
                        if ym < "2024-01":
                            continue
                        yr, mo = int(ym[:4]), int(ym[5:7])
                        prev_ym = f"{yr - 1:04d}-{mo:02d}"
                        if prev_ym in idx_by_ym and idx_by_ym[prev_ym] > 0:
                            yoy = round((idx_val / idx_by_ym[prev_ym] - 1.0) * 100.0, 2)
                            nyr, nmo = (yr + 1, 1) if mo == 12 else (yr, mo + 1)
                            rel_dt = f"{nyr:04d}-{nmo:02d}-12"
                            rows_us_cpi.append(("US_CPI_YOY", "美国CPI同比增速", "US", "INFLATION", "%", ym, rel_dt, yoy, None, prev_v))
                            prev_v = yoy
                    if len(rows_us_cpi) >= 12:
                        duck_store.replace_indicator_series("US_CPI_YOY", rows_us_cpi)
                        updated.append("US_CPI_YOY")
                        got_us_cpi = True
        except Exception:
            pass

        if not got_us_cpi:
            try:
                import akshare as ak

                us_cpi_fn = getattr(ak, "macro_usa_cpi_yoy", None)
                df_uc = us_cpi_fn() if us_cpi_fn else None
                if df_uc is not None and not df_uc.empty:
                    rows_uc = []
                    prev_v = None
                    for _, r in df_uc.iterrows():
                        ym = str(r.get("时间", ""))[:7]
                        rel_dt = str(r.get("发布日期", ""))[:10]
                        val = r.get("现值")
                        if len(ym) == 7 and ym >= "2024-01" and pd.notnull(val):
                            fv = round(float(val), 2)
                            rows_uc.append(("US_CPI_YOY", "美国CPI同比增速", "US", "INFLATION", "%", ym, rel_dt or f"{ym}-12", fv, None, prev_v))
                            prev_v = fv
                    if len(rows_uc) >= 12:
                        duck_store.replace_indicator_series("US_CPI_YOY", rows_uc)
                        updated.append("US_CPI_YOY")
            except Exception as exc:
                errors.append(f"US_CPI: {exc}")

    @staticmethod
    def _get_fred_key() -> str:
        ui_key = (sqlite_store.get_user_settings().get("market", {}).get("fred_api_key") or "").strip()
        return ui_key or (settings.fred_api_key or "").strip()

    def _sync_from_fred(self, fred_key: str, updated: list[str], errors: list[str]) -> None:
        fred_map = [
            ("SOFR", "US_SOFR", "美国有担保隔夜融资利率(SOFR)", "MONEY_MARKET"),
            ("EFFR", "US_EFFR", "美国有效联邦基金利率(EFFR)", "MONEY_MARKET"),
            ("DFEDTARU", "US_FFR", "美联储联邦基金目标利率(上限)", "RATE"),
            ("DGS2", "US_2Y", "美国2年期国债收益率", "BOND"),
            ("DGS10", "US_10Y", "美国10年期国债收益率", "BOND"),
        ]
        with httpx.Client(timeout=8.0) as client:
            for fred_id, ind_id, name, cat in fred_map:
                try:
                    resp = client.get(
                        "https://api.stlouisfed.org/fred/series/observations",
                        params={
                            "series_id": fred_id,
                            "api_key": fred_key,
                            "file_type": "json",
                            "sort_order": "desc",
                            "limit": 750,
                        },
                    )
                    obs = resp.json().get("observations", [])
                    by_dt: dict[str, float] = {}
                    for item in reversed(obs):
                        val_s = item.get("value", ".")
                        if val_s in (".", "", None):
                            continue
                        dt = str(item["date"])[:10]
                        if dt >= "2024-06-01":
                            by_dt[dt] = round(float(val_s), 3)
                    rows = []
                    prev_v = None
                    for dt, val in sorted(by_dt.items()):
                        rows.append((ind_id, name, "US", cat, "%", dt, dt, val, None, prev_v))
                        prev_v = val
                    if len(rows) >= 30:
                        duck_store.replace_indicator_series(ind_id, rows)
                        updated.append(ind_id)
                except Exception as exc:
                    errors.append(f"FRED({fred_id}): {exc}")

    def get_dashboard_overview(self) -> dict[str, Any]:
        self.ensure_seeded()
        tz_cn = timezone(timedelta(hours=8))
        today_cn = datetime.now(tz_cn).date()

        # Auto-hydrate real daily observations once per process if local DB looks stale (>5 days old)
        if not self._auto_sync_attempted and not os.environ.get("PYTEST_CURRENT_TEST"):
            self._auto_sync_attempted = True
            latest_pre = duck_store.get_latest_macro_map()
            shibor_dt = str((latest_pre.get("CN_SHIBOR_ON") or {}).get("release_date") or "")[:10]
            try:
                is_stale = (not shibor_dt) or (today_cn - date.fromisoformat(shibor_dt)).days > 5
            except ValueError:
                is_stale = True
            if is_stale:
                try:
                    self.sync_live_macro()
                except Exception as exc:
                    logger.warning("Background macro auto-sync skipped: %s", exc)

        latest_map = duck_store.get_latest_macro_map()
        all_series = duck_store.get_macro_series()
        grouped_series: dict[str, list[dict[str, Any]]] = {}
        for row in all_series:
            grouped_series.setdefault(row["indicator_id"], []).append(row)

        cn2 = (latest_map.get("CN_2Y") or {}).get("actual") or 1.26
        cn10 = (latest_map.get("CN_10Y") or {}).get("actual") or 1.85
        us2 = (latest_map.get("US_2Y") or {}).get("actual") or 3.90
        us10 = (latest_map.get("US_10Y") or {}).get("actual") or 4.12
        sofr = (latest_map.get("US_SOFR") or {}).get("actual") or 3.91
        effr = (latest_map.get("US_EFFR") or {}).get("actual") or 3.89
        cn_cpi = (latest_map.get("CN_CPI_YOY") or {}).get("actual") or 0.9
        cn_ppi = (latest_map.get("CN_PPI_YOY") or {}).get("actual") or 0.3

        stored_events = duck_store.get_macro_events(limit=40)
        tz_cn = timezone(timedelta(hours=8))
        today_cn = datetime.now(tz_cn).date()
        calendar_items = self.build_macro_calendar(
            latest_map=latest_map,
            all_series=all_series,
            stored_events=stored_events,
            ref_date=today_cn,
        )

        return {
            "today": today_cn.isoformat(),
            "latest": latest_map,
            "derived": {
                "us_cn_10y_spread_bp": round((us10 - cn10) * 100.0, 1),
                "cn_cpi_ppi_scissors": round(cn_cpi - cn_ppi, 2),
                "cn_real_rate_approx": round(cn10 - cn_cpi, 2),
                "us_sofr_effr_spread_bp": round((sofr - effr) * 100.0, 1),
                "us_10y_2y_spread_bp": round((us10 - us2) * 100.0, 1),
                "cn_10y_2y_spread_bp": round((cn10 - cn2) * 100.0, 1),
            },
            "series": grouped_series,
            "events": stored_events,
            "calendar": calendar_items,
            "fred_configured": bool(self._get_fred_key()),
        }

    @staticmethod
    def _shift_to_business_day(d: date) -> date:
        if d.weekday() == 5:
            return d + timedelta(days=2)
        if d.weekday() == 6:
            return d + timedelta(days=1)
        return d

    @staticmethod
    def _nth_weekday_of_month(year: int, month: int, weekday: int, n: int) -> date:
        first = date(year, month, 1)
        offset = (weekday - first.weekday()) % 7
        return first + timedelta(days=offset + 7 * (n - 1))

    @classmethod
    def _is_us_dst(cls, d: date) -> bool:
        """US DST runs from 2nd Sunday in March to 1st Sunday in November."""
        if d.month < 3 or d.month > 11:
            return False
        if 3 < d.month < 11:
            return True
        if d.month == 3:
            dst_start = cls._nth_weekday_of_month(d.year, 3, 6, 2)
            return d >= dst_start
        dst_end = cls._nth_weekday_of_month(d.year, 11, 6, 1)
        return d < dst_end

    @classmethod
    def _default_time_and_tag(cls, region: str, category: str, d: date, title: str = "") -> tuple[str, str]:
        us_dst = cls._is_us_dst(d)
        cat = (category or "").upper()
        reg = (region or "CN").upper()
        if reg == "US":
            if cat == "FOMC" or "FOMC" in title.upper() or "美联储" in title:
                return ("02:00" if us_dst else "03:00", "FOMC议息")
            if cat == "EMPLOYMENT" or "非农" in title:
                return ("20:30" if us_dst else "21:30", "美国非农")
            if cat == "INFLATION" or "CPI" in title.upper() or "PCE" in title.upper():
                return ("20:30" if us_dst else "21:30", "美国CPI")
            return ("21:30", "美国宏观")
        else:
            if cat == "RATE_DECISION" or "LPR" in title.upper() or "降准" in title or "MLF" in title.upper():
                return ("09:00", "央行LPR")
            if cat == "PMI" or "PMI" in title.upper():
                return ("09:30", "中国PMI")
            if cat == "INFLATION" or "CPI" in title.upper() or "PPI" in title.upper():
                return ("09:30", "中国CPI/PPI")
            return ("09:30", "中国宏观")

    @classmethod
    def build_macro_calendar(
        cls,
        latest_map: dict[str, dict[str, Any]],
        all_series: list[dict[str, Any]],
        stored_events: list[dict[str, Any]],
        ref_date: date,
    ) -> list[dict[str, Any]]:
        """Build unified calendar of recently released and upcoming CN/US macro updates (UTC+8)."""
        items_by_key: dict[str, dict[str, Any]] = {}

        # Lookup recent series actuals by (indicator_id, YYYY-MM)
        series_lookup: dict[tuple[str, str], dict[str, Any]] = {}
        for s in all_series:
            series_lookup[(s["indicator_id"], str(s["period"])[:7])] = s

        lpr1 = (latest_map.get("CN_LPR_1Y") or {}).get("actual")
        lpr5 = (latest_map.get("CN_LPR_5Y") or {}).get("actual")
        prev_lpr_str = f"{lpr1}% / {lpr5}%" if (lpr1 is not None and lpr5 is not None) else ""
        prev_cn_cpi = (latest_map.get("CN_CPI_YOY") or {}).get("actual")
        prev_cn_ppi = (latest_map.get("CN_PPI_YOY") or {}).get("actual")
        prev_cn_inf = (
            f"{prev_cn_cpi:+.1f}% / {prev_cn_ppi:+.1f}%"
            if (prev_cn_cpi is not None and prev_cn_ppi is not None)
            else ""
        )
        prev_us_cpi = (latest_map.get("US_CPI_YOY") or {}).get("actual")
        prev_us_ffr = (latest_map.get("US_FFR") or {}).get("actual")

        # 1. Add stored historical & user-recorded events first (highest priority)
        covered_month_slots: set[tuple[str, str, str]] = set()
        for ev in stored_events:
            try:
                ev_dt = date.fromisoformat(str(ev["event_date"])[:10])
            except ValueError:
                continue
            # Include events within [-120 days, +180 days] in the interactive calendar
            delta_days = (ev_dt - ref_date).days
            if delta_days < -120 or delta_days > 180:
                continue

            tm, short_tag = cls._default_time_and_tag(
                ev["region"], ev["category"], ev_dt, ev.get("title", "")
            )
            has_actual = bool(str(ev.get("actual") or "").strip())
            status = "released" if (ev_dt < ref_date or has_actual) else "upcoming"
            ym_key = ev_dt.strftime("%Y-%m")
            covered_month_slots.add((ym_key, ev["region"], short_tag))

            items_by_key[ev["event_id"]] = {
                "id": ev["event_id"],
                "date": ev_dt.isoformat(),
                "time": tm,
                "region": ev["region"],
                "category": ev["category"],
                "short_tag": short_tag,
                "title": ev["title"],
                "status": status,
                "days_from_today": delta_days,
                "actual": ev.get("actual") or "",
                "forecast": ev.get("forecast") or "",
                "previous": ev.get("previous") or "",
                "importance": (ev.get("impact") or "HIGH").upper(),
            }

        # 2. Generate recurring official CN & US release schedule across [-2 months .. +3 months]
        for month_offset in range(-2, 4):
            total_m = (ref_date.year * 12 + (ref_date.month - 1)) + month_offset
            yr, mo = divmod(total_m, 12)
            mo += 1
            ym_str = f"{yr:04d}-{mo:02d}"

            prev_total_m = total_m - 1
            prev_yr, prev_mo_zero = divmod(prev_total_m, 12)
            prev_mo = prev_mo_zero + 1
            prev_ym_str = f"{prev_yr:04d}-{prev_mo:02d}"

            # (A) US Nonfarm Payrolls (1st Friday of month; 2nd Friday if Jan 1 is Friday)
            nfp_dt = cls._nth_weekday_of_month(yr, mo, 4, 1)
            if mo == 1 and nfp_dt.day == 1:
                nfp_dt = cls._nth_weekday_of_month(yr, mo, 4, 2)
            if (ym_str, "US", "美国非农") not in covered_month_slots:
                tm, tag = cls._default_time_and_tag("US", "EMPLOYMENT", nfp_dt, "非农")
                delta = (nfp_dt - ref_date).days
                if -75 <= delta <= 120:
                    items_by_key[f"sched_us_nfp_{ym_str}"] = {
                        "id": f"sched_us_nfp_{ym_str}",
                        "date": nfp_dt.isoformat(),
                        "time": tm,
                        "region": "US",
                        "category": "EMPLOYMENT",
                        "short_tag": tag,
                        "title": f"美国 {prev_mo} 月季调后非农就业人口 & 失业率公布",
                        "status": "released" if nfp_dt < ref_date else "upcoming",
                        "days_from_today": delta,
                        "actual": "已发布" if nfp_dt < ref_date else "",
                        "forecast": "",
                        "previous": "",
                        "importance": "HIGH",
                    }

            # (B) China CPI & PPI YoY (9th of month, shifted off Sunday -> 10th)
            cn_cpi_row = series_lookup.get(("CN_CPI_YOY", prev_ym_str))
            cn_ppi_row = series_lookup.get(("CN_PPI_YOY", prev_ym_str))
            if (ym_str, "CN", "中国CPI/PPI") not in covered_month_slots:
                if cn_cpi_row and cn_cpi_row.get("release_date"):
                    cn_inf_dt = date.fromisoformat(str(cn_cpi_row["release_date"])[:10])
                else:
                    cand = date(yr, mo, 9)
                    cn_inf_dt = cand + timedelta(days=1) if cand.weekday() == 6 else cand
                delta = (cn_inf_dt - ref_date).days
                if -75 <= delta <= 120:
                    act_str = (
                        f"{cn_cpi_row['actual']:+.1f}% / {cn_ppi_row['actual']:+.1f}%"
                        if (cn_cpi_row and cn_ppi_row and cn_cpi_row.get("actual") is not None)
                        else ("已发布" if cn_inf_dt < ref_date else "")
                    )
                    items_by_key[f"sched_cn_inf_{ym_str}"] = {
                        "id": f"sched_cn_inf_{ym_str}",
                        "date": cn_inf_dt.isoformat(),
                        "time": "09:30",
                        "region": "CN",
                        "category": "INFLATION",
                        "short_tag": "中国CPI/PPI",
                        "title": f"国家统计局公布 {prev_mo} 月 CPI 与 PPI 同比数据",
                        "status": "released" if cn_inf_dt < ref_date else "upcoming",
                        "days_from_today": delta,
                        "actual": act_str,
                        "forecast": "",
                        "previous": prev_cn_inf,
                        "importance": "HIGH",
                    }

            # (C) US CPI YoY (~12th of month business day)
            us_cpi_row = series_lookup.get(("US_CPI_YOY", prev_ym_str))
            if (ym_str, "US", "美国CPI") not in covered_month_slots:
                if us_cpi_row and us_cpi_row.get("release_date"):
                    us_cpi_dt = date.fromisoformat(str(us_cpi_row["release_date"])[:10])
                else:
                    us_cpi_dt = cls._shift_to_business_day(date(yr, mo, 12))
                delta = (us_cpi_dt - ref_date).days
                if -75 <= delta <= 120:
                    tm, tag = cls._default_time_and_tag("US", "INFLATION", us_cpi_dt, "CPI")
                    act_str = (
                        f"{us_cpi_row['actual']}%"
                        if (us_cpi_row and us_cpi_row.get("actual") is not None)
                        else ("已发布" if us_cpi_dt < ref_date else "")
                    )
                    items_by_key[f"sched_us_cpi_{ym_str}"] = {
                        "id": f"sched_us_cpi_{ym_str}",
                        "date": us_cpi_dt.isoformat(),
                        "time": tm,
                        "region": "US",
                        "category": "INFLATION",
                        "short_tag": tag,
                        "title": f"美国 {prev_mo} 月未季调 CPI 年率公布",
                        "status": "released" if us_cpi_dt < ref_date else "upcoming",
                        "days_from_today": delta,
                        "actual": act_str,
                        "forecast": "",
                        "previous": f"{prev_us_cpi}%" if prev_us_cpi is not None else "",
                        "importance": "HIGH",
                    }

            # (D) China LPR 1Y / 5Y Rate Decision (20th of month, shifted to next business day)
            lpr_row = series_lookup.get(("CN_LPR_1Y", ym_str))
            if (ym_str, "CN", "央行LPR") not in covered_month_slots:
                if lpr_row and lpr_row.get("release_date"):
                    lpr_dt = date.fromisoformat(str(lpr_row["release_date"])[:10])
                else:
                    lpr_dt = cls._shift_to_business_day(date(yr, mo, 20))
                delta = (lpr_dt - ref_date).days
                if -75 <= delta <= 120:
                    lpr5_row = series_lookup.get(("CN_LPR_5Y", ym_str))
                    act_str = (
                        f"{lpr_row['actual']:.2f}% / {lpr5_row['actual']:.2f}%"
                        if (lpr_row and lpr5_row and lpr_row.get("actual") is not None)
                        else ("已发布" if lpr_dt < ref_date else "")
                    )
                    items_by_key[f"sched_cn_lpr_{ym_str}"] = {
                        "id": f"sched_cn_lpr_{ym_str}",
                        "date": lpr_dt.isoformat(),
                        "time": "09:00",
                        "region": "CN",
                        "category": "RATE_DECISION",
                        "short_tag": "央行LPR",
                        "title": f"中国人民银行公布 {mo} 月 1年期 / 5年期以上 LPR 报价",
                        "status": "released" if lpr_dt < ref_date else "upcoming",
                        "days_from_today": delta,
                        "actual": act_str,
                        "forecast": "",
                        "previous": prev_lpr_str,
                        "importance": "HIGH",
                    }

            # (E) Federal Reserve FOMC Rate Decision (8 meetings/yr: Jan, Mar, May, Jun, Jul, Sep, Nov, Dec)
            if mo in (1, 3, 5, 6, 7, 9, 11, 12) and (ym_str, "US", "FOMC议息") not in covered_month_slots:
                ffr_row = series_lookup.get(("US_FFR", ym_str))
                if ffr_row and len(str(ffr_row.get("period", ""))) == 7 and ffr_row.get("release_date"):
                    fomc_dt = date.fromisoformat(str(ffr_row["release_date"])[:10]) + timedelta(days=1)
                elif mo in (3, 6, 9, 12):
                    # Quarterly SEP dot-plot meetings: 3rd Thursday Beijing time (3rd Wednesday ET)
                    fomc_dt = cls._nth_weekday_of_month(yr, mo, 3, 3)
                elif mo in (5, 11):
                    fomc_dt = cls._nth_weekday_of_month(yr, mo, 3, 1)
                else:
                    fomc_dt = cls._nth_weekday_of_month(yr, mo, 3, 4)

                delta = (fomc_dt - ref_date).days
                if -75 <= delta <= 120:
                    tm, tag = cls._default_time_and_tag("US", "FOMC", fomc_dt, "FOMC")
                    has_sep = "（含经济预测与点阵图 SEP）" if mo in (3, 6, 9, 12) else ""
                    act_str = (
                        f"{ffr_row['actual']:.2f}%"
                        if (ffr_row and ffr_row.get("actual") is not None)
                        else ("已决议" if fomc_dt < ref_date else "")
                    )
                    items_by_key[f"sched_us_fomc_{ym_str}"] = {
                        "id": f"sched_us_fomc_{ym_str}",
                        "date": fomc_dt.isoformat(),
                        "time": tm,
                        "region": "US",
                        "category": "FOMC",
                        "short_tag": tag,
                        "title": f"美联储 FOMC 利率决议与鲍威尔新闻发布会{has_sep}",
                        "status": "released" if fomc_dt < ref_date else "upcoming",
                        "days_from_today": delta,
                        "actual": act_str,
                        "forecast": "",
                        "previous": f"{prev_us_ffr:.2f}%" if prev_us_ffr is not None else "",
                        "importance": "HIGH",
                    }

            # (F) China Official Manufacturing PMI (Last day of month 09:30)
            last_day = calendar.monthrange(yr, mo)[1]
            pmi_dt = date(yr, mo, last_day)
            delta_pmi = (pmi_dt - ref_date).days
            if -60 <= delta_pmi <= 90 and (ym_str, "CN", "中国PMI") not in covered_month_slots:
                items_by_key[f"sched_cn_pmi_{ym_str}"] = {
                    "id": f"sched_cn_pmi_{ym_str}",
                    "date": pmi_dt.isoformat(),
                    "time": "09:30",
                    "region": "CN",
                    "category": "PMI",
                    "short_tag": "中国PMI",
                    "title": f"国家统计局公布 {mo} 月官方制造业 / 非制造业 PMI",
                    "status": "released" if pmi_dt < ref_date else "upcoming",
                    "days_from_today": delta_pmi,
                    "actual": "已发布" if pmi_dt < ref_date else "",
                    "forecast": "",
                    "previous": "",
                    "importance": "MEDIUM",
                }

        sorted_items = sorted(
            items_by_key.values(),
            key=lambda x: (x["date"], x["time"], x["id"]),
        )
        return sorted_items


macro_service = MacroDataService()
