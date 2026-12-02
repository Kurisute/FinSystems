from __future__ import annotations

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

        return {
            "latest": latest_map,
            "derived": {
                "us_cn_10y_spread_bp": round((us10 - cn10) * 100.0, 1),
                "cn_cpi_ppi_scissors": round(cn_cpi - cn_ppi, 2),
                "cn_real_rate_approx": round(cn10 - cn_cpi, 2),
            },
            "series": grouped_series,
            "events": duck_store.get_macro_events(limit=30),
            "fred_configured": bool(self._get_fred_key()),
        }


macro_service = MacroDataService()
