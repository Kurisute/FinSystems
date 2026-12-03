from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta, timezone
import logging
from typing import Any
import httpx
import pandas as pd

from app.core.config import settings
from app.storage.duckdb_store import duck_store
from app.storage.sqlite_store import sqlite_store

logger = logging.getLogger(__name__)


# Baseline series seeded on startup so the macro dashboard and DCF risk-free anchor
# work out-of-the-box even offline, and get updated whenever `sync_live_macro()` runs.
SEED_MACRO_SERIES: list[tuple[Any, ...]] = [
    # US Federal Funds Rate Upper Target (%)
    ("US_FFR", "美联储联邦基金目标利率(上限)", "US", "RATE", "%", "2023-07", "2023-07-26", 5.50, 5.50, 5.25),
    ("US_FFR", "美联储联邦基金目标利率(上限)", "US", "RATE", "%", "2024-09", "2024-09-18", 5.00, 5.25, 5.50),
    ("US_FFR", "美联储联邦基金目标利率(上限)", "US", "RATE", "%", "2024-11", "2024-11-07", 4.75, 4.75, 5.00),
    ("US_FFR", "美联储联邦基金目标利率(上限)", "US", "RATE", "%", "2024-12", "2024-12-18", 4.50, 4.50, 4.75),
    ("US_FFR", "美联储联邦基金目标利率(上限)", "US", "RATE", "%", "2025-09", "2025-09-17", 4.25, 4.25, 4.50),
    ("US_FFR", "美联储联邦基金目标利率(上限)", "US", "RATE", "%", "2025-11", "2025-11-06", 4.00, 4.00, 4.25),
    ("US_FFR", "美联储联邦基金目标利率(上限)", "US", "RATE", "%", "2026-06", "2026-06-17", 3.75, 3.75, 4.00),
    # US 10Y Treasury Yield (%)
    ("US_10Y", "美国10年期国债收益率", "US", "BOND", "%", "2024-06", "2024-06-28", 4.36, None, 4.51),
    ("US_10Y", "美国10年期国债收益率", "US", "BOND", "%", "2024-09", "2024-09-30", 3.81, None, 3.91),
    ("US_10Y", "美国10年期国债收益率", "US", "BOND", "%", "2024-12", "2024-12-31", 4.57, None, 4.18),
    ("US_10Y", "美国10年期国债收益率", "US", "BOND", "%", "2025-06", "2025-06-30", 4.28, None, 4.41),
    ("US_10Y", "美国10年期国债收益率", "US", "BOND", "%", "2025-12", "2025-12-31", 4.15, None, 4.22),
    ("US_10Y", "美国10年期国债收益率", "US", "BOND", "%", "2026-06", "2026-06-30", 4.08, None, 4.15),
    ("US_10Y", "美国10年期国债收益率", "US", "BOND", "%", "2026-11", "2026-11-28", 4.12, None, 4.09),
    # US CPI YoY (%)
    ("US_CPI_YOY", "美国CPI同比增速", "US", "INFLATION", "%", "2024-06", "2024-07-11", 3.0, 3.1, 3.3),
    ("US_CPI_YOY", "美国CPI同比增速", "US", "INFLATION", "%", "2024-09", "2024-10-10", 2.4, 2.3, 2.5),
    ("US_CPI_YOY", "美国CPI同比增速", "US", "INFLATION", "%", "2024-12", "2025-01-15", 2.9, 2.9, 2.7),
    ("US_CPI_YOY", "美国CPI同比增速", "US", "INFLATION", "%", "2025-06", "2025-07-14", 2.6, 2.6, 2.7),
    ("US_CPI_YOY", "美国CPI同比增速", "US", "INFLATION", "%", "2025-12", "2026-01-13", 2.5, 2.5, 2.6),
    ("US_CPI_YOY", "美国CPI同比增速", "US", "INFLATION", "%", "2026-06", "2026-07-14", 2.4, 2.4, 2.5),
    ("US_CPI_YOY", "美国CPI同比增速", "US", "INFLATION", "%", "2026-10", "2026-11-12", 2.4, 2.4, 2.3),
    # China 1Y LPR (%)
    ("CN_LPR_1Y", "中国1年期LPR贷款市场报价利率", "CN", "RATE", "%", "2024-02", "2024-02-20", 3.45, 3.45, 3.45),
    ("CN_LPR_1Y", "中国1年期LPR贷款市场报价利率", "CN", "RATE", "%", "2024-07", "2024-07-22", 3.35, 3.45, 3.45),
    ("CN_LPR_1Y", "中国1年期LPR贷款市场报价利率", "CN", "RATE", "%", "2024-10", "2024-10-21", 3.10, 3.15, 3.35),
    ("CN_LPR_1Y", "中国1年期LPR贷款市场报价利率", "CN", "RATE", "%", "2025-05", "2025-05-20", 3.00, 3.00, 3.10),
    ("CN_LPR_1Y", "中国1年期LPR贷款市场报价利率", "CN", "RATE", "%", "2026-11", "2026-11-20", 2.90, 2.90, 3.00),
    # China 5Y LPR (%)
    ("CN_LPR_5Y", "中国5年期以上LPR(房贷锚)", "CN", "RATE", "%", "2024-02", "2024-02-20", 3.95, 4.10, 4.20),
    ("CN_LPR_5Y", "中国5年期以上LPR(房贷锚)", "CN", "RATE", "%", "2024-07", "2024-07-22", 3.85, 3.95, 3.95),
    ("CN_LPR_5Y", "中国5年期以上LPR(房贷锚)", "CN", "RATE", "%", "2024-10", "2024-10-21", 3.60, 3.65, 3.85),
    ("CN_LPR_5Y", "中国5年期以上LPR(房贷锚)", "CN", "RATE", "%", "2025-05", "2025-05-20", 3.50, 3.50, 3.60),
    ("CN_LPR_5Y", "中国5年期以上LPR(房贷锚)", "CN", "RATE", "%", "2026-11", "2026-11-20", 3.40, 3.40, 3.50),
    # China 10Y Govt Bond Yield (%)
    ("CN_10Y", "中国10年期国债收益率", "CN", "BOND", "%", "2024-06", "2024-06-28", 2.21, None, 2.31),
    ("CN_10Y", "中国10年期国债收益率", "CN", "BOND", "%", "2024-09", "2024-09-30", 2.15, None, 2.17),
    ("CN_10Y", "中国10年期国债收益率", "CN", "BOND", "%", "2024-12", "2024-12-31", 1.68, None, 2.02),
    ("CN_10Y", "中国10年期国债收益率", "CN", "BOND", "%", "2025-06", "2025-06-30", 1.72, None, 1.70),
    ("CN_10Y", "中国10年期国债收益率", "CN", "BOND", "%", "2025-12", "2025-12-31", 1.78, None, 1.74),
    ("CN_10Y", "中国10年期国债收益率", "CN", "BOND", "%", "2026-06", "2026-06-30", 1.82, None, 1.78),
    ("CN_10Y", "中国10年期国债收益率", "CN", "BOND", "%", "2026-11", "2026-11-28", 1.85, None, 1.83),
    # China CPI YoY (%)
    ("CN_CPI_YOY", "中国CPI居民消费价格同比", "CN", "INFLATION", "%", "2024-06", "2024-07-10", 0.2, 0.4, 0.3),
    ("CN_CPI_YOY", "中国CPI居民消费价格同比", "CN", "INFLATION", "%", "2024-09", "2024-10-13", 0.4, 0.6, 0.6),
    ("CN_CPI_YOY", "中国CPI居民消费价格同比", "CN", "INFLATION", "%", "2024-12", "2025-01-09", 0.1, 0.1, 0.2),
    ("CN_CPI_YOY", "中国CPI居民消费价格同比", "CN", "INFLATION", "%", "2025-06", "2025-07-09", 0.4, 0.3, 0.2),
    ("CN_CPI_YOY", "中国CPI居民消费价格同比", "CN", "INFLATION", "%", "2025-12", "2026-01-09", 0.6, 0.5, 0.5),
    ("CN_CPI_YOY", "中国CPI居民消费价格同比", "CN", "INFLATION", "%", "2026-06", "2026-07-10", 0.8, 0.7, 0.7),
    ("CN_CPI_YOY", "中国CPI居民消费价格同比", "CN", "INFLATION", "%", "2026-10", "2026-11-09", 0.9, 0.8, 0.8),
    # China PPI YoY (%)
    ("CN_PPI_YOY", "中国PPI工业生产者出厂价格同比", "CN", "INFLATION", "%", "2024-06", "2024-07-10", -0.8, -0.8, -1.4),
    ("CN_PPI_YOY", "中国PPI工业生产者出厂价格同比", "CN", "INFLATION", "%", "2024-09", "2024-10-13", -2.8, -2.5, -1.8),
    ("CN_PPI_YOY", "中国PPI工业生产者出厂价格同比", "CN", "INFLATION", "%", "2024-12", "2025-01-09", -2.3, -2.4, -2.5),
    ("CN_PPI_YOY", "中国PPI工业生产者出厂价格同比", "CN", "INFLATION", "%", "2025-06", "2025-07-09", -1.4, -1.5, -1.8),
    ("CN_PPI_YOY", "中国PPI工业生产者出厂价格同比", "CN", "INFLATION", "%", "2025-12", "2026-01-09", -0.6, -0.8, -0.9),
    ("CN_PPI_YOY", "中国PPI工业生产者出厂价格同比", "CN", "INFLATION", "%", "2026-06", "2026-07-10", 0.1, 0.0, -0.2),
    ("CN_PPI_YOY", "中国PPI工业生产者出厂价格同比", "CN", "INFLATION", "%", "2026-10", "2026-11-09", 0.3, 0.2, 0.1),
]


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
    """Collects and serves FOMC, PBOC LPR, US/CN 10Y Treasury yields, and CPI/PPI series."""

    def __init__(self) -> None:
        self.ensure_seeded()

    def ensure_seeded(self) -> None:
        existing = duck_store.get_latest_macro_map()
        if not existing:
            duck_store.upsert_macro_series(SEED_MACRO_SERIES)
        events = duck_store.get_macro_events(limit=5)
        if not events:
            duck_store.upsert_macro_events(SEED_MACRO_EVENTS)

    def sync_live_macro(self) -> dict[str, Any]:
        """Pull latest macro series from AKShare and optional FRED API, updating DuckDB."""
        updated_indicators: list[str] = []
        errors: list[str] = []

        # 1. China LPR (1Y & 5Y) via AKShare
        try:
            import akshare as ak

            df_lpr = ak.macro_china_lpr()
            if df_lpr is not None and not df_lpr.empty:
                rows: list[tuple[Any, ...]] = []
                prev_1y: float | None = None
                prev_5y: float | None = None
                for _, r in df_lpr.tail(36).iterrows():
                    dt = str(r.get("TRADE_DATE", ""))[:10]
                    if len(dt) < 7:
                        continue
                    period = dt[:7]
                    v1 = r.get("LPR1Y")
                    v5 = r.get("LPR5Y")
                    if pd.notnull(v1):
                        f1 = float(v1)
                        rows.append(("CN_LPR_1Y", "中国1年期LPR贷款市场报价利率", "CN", "RATE", "%", period, dt, f1, None, prev_1y))
                        prev_1y = f1
                    if pd.notnull(v5):
                        f5 = float(v5)
                        rows.append(("CN_LPR_5Y", "中国5年期以上LPR(房贷锚)", "CN", "RATE", "%", period, dt, f5, None, prev_5y))
                        prev_5y = f5
                if rows:
                    duck_store.upsert_macro_series(rows)
                    updated_indicators.extend(["CN_LPR_1Y", "CN_LPR_5Y"])
        except Exception as exc:
            errors.append(f"CN_LPR: {exc}")

        # 2. China & US 10Y Bond Yields via AKShare
        try:
            import akshare as ak

            df_bond = ak.bond_zh_us_rate(start_date="20230101")
            if df_bond is not None and not df_bond.empty:
                rows = []
                # Group by month end for clean monthly macro series
                df_bond["dt"] = df_bond["日期"].astype(str).str.slice(0, 10)
                df_bond["ym"] = df_bond["dt"].str.slice(0, 7)
                monthly = df_bond.groupby("ym", as_index=False).last().tail(36)
                prev_cn, prev_us = None, None
                for _, r in monthly.iterrows():
                    ym = str(r["ym"])
                    dt = str(r["dt"])
                    cn10 = r.get("中国国债收益率10年")
                    us10 = r.get("美国国债收益率10年")
                    if pd.notnull(cn10):
                        v = round(float(cn10), 3)
                        rows.append(("CN_10Y", "中国10年期国债收益率", "CN", "BOND", "%", ym, dt, v, None, prev_cn))
                        prev_cn = v
                    if pd.notnull(us10):
                        v = round(float(us10), 3)
                        rows.append(("US_10Y", "美国10年期国债收益率", "US", "BOND", "%", ym, dt, v, None, prev_us))
                        prev_us = v
                if rows:
                    duck_store.upsert_macro_series(rows)
                    updated_indicators.extend(["CN_10Y", "US_10Y"])
        except Exception as exc:
            errors.append(f"BOND_10Y: {exc}")

        # 3. Optional official St. Louis Fed FRED API if FRED_API_KEY is configured
        fred_key = self._get_fred_key()
        if fred_key:
            self._sync_from_fred(fred_key, updated_indicators, errors)

        return {
            "updated_indicators": sorted(set(updated_indicators)),
            "fred_configured": bool(fred_key),
            "warnings": errors[:5],
        }

    @staticmethod
    def _get_fred_key() -> str:
        ui_key = (sqlite_store.get_user_settings().get("market", {}).get("fred_api_key") or "").strip()
        return ui_key or (settings.fred_api_key or "").strip()

    def _sync_from_fred(self, fred_key: str, updated: list[str], errors: list[str]) -> None:
        fred_map = [
            ("DFEDTARU", "US_FFR", "美联储联邦基金目标利率(上限)", "RATE"),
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
                            "limit": 120,
                        },
                    )
                    obs = resp.json().get("observations", [])
                    by_ym: dict[str, tuple[str, float]] = {}
                    for item in reversed(obs):
                        val_s = item.get("value", ".")
                        if val_s in (".", "", None):
                            continue
                        dt = str(item["date"])[:10]
                        by_ym[dt[:7]] = (dt, float(val_s))
                    rows = []
                    prev_v = None
                    for ym, (dt, val) in sorted(by_ym.items()):
                        rows.append((ind_id, name, "US", cat, "%", ym, dt, val, None, prev_v))
                        prev_v = val
                    if rows:
                        duck_store.upsert_macro_series(rows)
                        updated.append(ind_id)
                except Exception as exc:
                    errors.append(f"FRED({fred_id}): {exc}")

    def get_dashboard_overview(self) -> dict[str, Any]:
        latest_map = duck_store.get_latest_macro_map()
        all_series = duck_store.get_macro_series()
        grouped_series: dict[str, list[dict[str, Any]]] = {}
        for row in all_series:
            grouped_series.setdefault(row["indicator_id"], []).append(row)

        cn10 = (latest_map.get("CN_10Y") or {}).get("actual") or 1.85
        us10 = (latest_map.get("US_10Y") or {}).get("actual") or 4.12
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
            series_lookup[(s["indicator_id"], s["period"])] = s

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
                if ffr_row and ffr_row.get("release_date"):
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
