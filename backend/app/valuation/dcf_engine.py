from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import json
import logging
import math
from typing import Any
import httpx
import pandas as pd
from scipy.optimize import brentq

from app.core.config import settings
from app.core.symbols import normalize_symbol
from app.providers.market_provider import market_provider
from app.storage.duckdb_store import duck_store

logger = logging.getLogger(__name__)

# 1-day TTL (86,400 seconds) for on-demand audited financial statement cache verification
FINANCIAL_CACHE_TTL_SECONDS = 86400


@dataclass
class DCFParams:
    base_fcff_yi: float            # Base annual Free Cash Flow to Firm (亿元)
    shares_outstanding_yi: float   # Total diluted shares (亿股)
    cash_and_equiv_yi: float = 0.0
    total_debt_yi: float = 0.0
    minority_interest_yi: float = 0.0
    stage1_years: int = 5
    growth_stage1: float = 0.10    # e.g. 0.10 for 10%
    stage2_years: int = 5
    growth_stage2: float = 0.06    # Transition stage target growth
    terminal_growth: float = 0.025 # Perpetual growth g
    wacc: float = 0.085            # Weighted Average Cost of Capital
    margin_of_safety: float = 0.25 # e.g. 25% discount for target buy price
    current_price: float = 0.0


def _num(val: Any, default: float = 0.0) -> float:
    try:
        if val is None or val == "" or val == "-" or (isinstance(val, float) and math.isnan(val)):
            return default
        if pd.isna(val):
            return default
        return float(val)
    except Exception:
        return default


def _fetch_hkd_to_cny_rate() -> float:
    """Fetch live HKD/CNY FX rate for converting RMB-reported H-share financials into HKD."""
    try:
        with httpx.Client(timeout=4.0) as client:
            resp = client.get("http://qt.gtimg.cn/q=whHKDCNY")
            txt = resp.content.decode("gbk", errors="ignore")
            parts = txt.split("~")
            if len(parts) > 3:
                rate = float(parts[3])
                if 0.75 < rate < 1.15:
                    return rate
    except Exception:
        pass
    return settings.hkd_to_cny_default


def _format_period_label(yyyymmdd: str) -> str:
    yr = yyyymmdd[:4]
    md = yyyymmdd[4:8]
    mapping = {"0331": "一季报", "0630": "半年报", "0930": "三季报", "1231": "年报"}
    return f"{yr}{mapping.get(md, md)}"


def _fetch_cn_audited_financials(
    symbol: str, code: str, tencent_code: str, fallback_shares_yi: float
) -> tuple[list[tuple[Any, ...]], str, str, dict[str, Any]]:
    """Pull real audited A-share annual financials (including accounting restatements) via AKShare."""
    import akshare as ak

    df_abs = ak.stock_financial_abstract(symbol=code)
    if df_abs is None or df_abs.empty:
        raise RuntimeError(f"AKShare 未返回 {symbol} 财务摘要数据")

    date_cols = sorted(
        [c for c in df_abs.columns if isinstance(c, str) and len(c) == 8 and c.isdigit()]
    )
    annual_cols = [c for c in date_cols if c.endswith("1231")][-5:]
    if not annual_cols:
        raise RuntimeError(f"{symbol} 无有效年度财报列")

    # Build lookup: metric_name -> {date_col: float}
    abs_map: dict[str, dict[str, float]] = {}
    for _, row in df_abs.iterrows():
        metric = str(row.get("指标", "")).strip()
        if not metric or metric in abs_map:
            continue
        abs_map[metric] = {c: _num(row.get(c), float("nan")) for c in date_cols}

    # Latest interim snapshot & TTM calculation (e.g., 2025FY + 2026Q3 - 2025Q3)
    latest_interim_text = ""
    diagnostics: dict[str, Any] = {}
    latest_col = date_cols[-1]
    latest_fy_col = annual_cols[-1]
    if latest_col > latest_fy_col:
        i_rev = abs_map.get("营业总收入", {}).get(latest_col, float("nan"))
        i_ni = abs_map.get("归母净利润", {}).get(latest_col, float("nan"))
        i_ocf = abs_map.get("经营现金流量净额", {}).get(latest_col, float("nan"))
        i_roe = abs_map.get("净资产收益率(ROE)", {}).get(latest_col, float("nan"))
        if not math.isnan(i_rev) and not math.isnan(i_ni):
            roe_part = f" · ROE {i_roe:.2f}%" if not math.isnan(i_roe) else ""
            ocf_part = f" · OCF {i_ocf / 1e8:.2f}亿" if not math.isnan(i_ocf) else ""
            latest_interim_text = (
                f"最新披露 {_format_period_label(latest_col)}: "
                f"营收 {i_rev / 1e8:.2f}亿 · 归母净利 {i_ni / 1e8:.2f}亿{ocf_part}{roe_part}"
            )
        prev_same_q = f"{int(latest_col[:4]) - 1}{latest_col[4:]}"
        fy_ni = abs_map.get("归母净利润", {}).get(latest_fy_col, float("nan"))
        pq_ni = abs_map.get("归母净利润", {}).get(prev_same_q, float("nan"))
        fy_ocf = abs_map.get("经营现金流量净额", {}).get(latest_fy_col, float("nan"))
        pq_ocf = abs_map.get("经营现金流量净额", {}).get(prev_same_q, float("nan"))
        if not any(math.isnan(v) for v in (fy_ni, i_ni, pq_ni)):
            diagnostics["ttm_period"] = _format_period_label(latest_col)
            diagnostics["ttm_net_income_yi"] = round((fy_ni + i_ni - pq_ni) / 1e8, 2)
        if not any(math.isnan(v) for v in (fy_ocf, i_ocf, pq_ocf)):
            diagnostics["ttm_ocf_yi"] = round((fy_ocf + i_ocf - pq_ocf) / 1e8, 2)

    # Pull Balance Sheet & Cash Flow Statement from Sina Finance for exact CapEx, Cash & Debt
    bs_by_dt: dict[str, pd.Series] = {}
    cf_by_dt: dict[str, pd.Series] = {}
    try:
        df_bs = ak.stock_financial_report_sina(symbol=tencent_code, indicator="资产负债表")
        if df_bs is not None and not df_bs.empty:
            for _, r in df_bs.iterrows():
                dt = str(r.get("报告日", "")).strip()[:8]
                if dt and dt not in bs_by_dt:
                    bs_by_dt[dt] = r
    except Exception as exc:
        logger.warning("Sina BS fetch skipped for %s: %s", symbol, exc)

    try:
        df_cf = ak.stock_financial_report_sina(symbol=tencent_code, indicator="现金流量表")
        if df_cf is not None and not df_cf.empty:
            for _, r in df_cf.iterrows():
                dt = str(r.get("报告日", "")).strip()[:8]
                if dt and dt not in cf_by_dt:
                    cf_by_dt[dt] = r
    except Exception as exc:
        logger.warning("Sina CF fetch skipped for %s: %s", symbol, exc)

    rows: list[tuple[Any, ...]] = []
    for col in annual_cols:
        yr = int(col[:4])
        ann_date = f"{yr + 1}-04-30"
        rev_yuan = _num(abs_map.get("营业总收入", {}).get(col))
        ni_yuan = _num(abs_map.get("归母净利润", {}).get(col))
        ocf_yuan = _num(abs_map.get("经营现金流量净额", {}).get(col))
        roe_val = _num(abs_map.get("净资产收益率(ROE)", {}).get(col))
        eps_diluted = _num(
            abs_map.get("摊薄每股收益_最新股数", {}).get(col),
            _num(abs_map.get("基本每股收益", {}).get(col)),
        )
        fcff_ps = _num(abs_map.get("每股企业自由现金流量", {}).get(col), float("nan"))

        bs_row = bs_by_dt.get(col)
        cf_row = cf_by_dt.get(col)

        capex_yuan = 0.0
        if cf_row is not None:
            if ocf_yuan == 0.0:
                ocf_yuan = _num(cf_row.get("经营活动产生的现金流量净额"))
            capex_yuan = _num(cf_row.get("购建固定资产、无形资产和其他长期资产所支付的现金"))

        cash_yuan = 0.0
        debt_yuan = 0.0
        mi_yuan = 0.0
        shares_yuan = 0.0
        is_financial_inst = False
        if bs_row is not None:
            # Commercial banks / insurers lack standard industrial `货币资金` or have `吸收存款`
            if pd.notna(bs_row.get("吸收存款及同业存放")) or pd.notna(bs_row.get("客户存款")):
                is_financial_inst = True
            cash_yuan = _num(bs_row.get("货币资金")) + _num(bs_row.get("交易性金融资产"))
            debt_yuan = (
                _num(bs_row.get("短期借款"))
                + _num(bs_row.get("一年内到期的非流动负债"))
                + _num(bs_row.get("长期借款"))
                + _num(bs_row.get("应付债券"))
            )
            mi_yuan = _num(bs_row.get("少数股东权益"))
            shares_yuan = _num(bs_row.get("实收资本(或股本)"))

        shares_yi = shares_yuan / 1e8 if shares_yuan > 0 else 0.0
        if shares_yi <= 0 and eps_diluted > 0 and ni_yuan > 0:
            shares_yi = (ni_yuan / eps_diluted) / 1e8
        if shares_yi <= 0:
            shares_yi = fallback_shares_yi

        rev_yi = round(rev_yuan / 1e8, 2)
        ni_yi = round(ni_yuan / 1e8, 2)
        ocf_yi = round(ocf_yuan / 1e8, 2)
        capex_yi = round(capex_yuan / 1e8, 2)

        if is_financial_inst:
            # Banks' OCF includes customer deposit/loan swings; use distributable earnings proxy
            fcff_yi = round(ni_yi * 0.60, 2)
        elif ocf_yi != 0.0 or capex_yi != 0.0:
            fcff_yi = round(ocf_yi - capex_yi, 2)
        elif not math.isnan(fcff_ps) and shares_yi > 0:
            fcff_yi = round(fcff_ps * shares_yi, 2)
        else:
            fcff_yi = round(ni_yi * 0.80, 2)

        rows.append(
            (
                symbol,
                yr,
                ann_date,
                "CNY",
                rev_yi,
                ni_yi,
                ocf_yi,
                capex_yi,
                fcff_yi,
                round(cash_yuan / 1e8, 2),
                round(debt_yuan / 1e8, 2),
                round(mi_yuan / 1e8, 2),
                round(shares_yi, 2),
                round(roe_val, 2),
            )
        )

    # Capture contract liabilities + other current liabilities surge on latest audited FY
    if len(annual_cols) >= 2:
        bs_curr = bs_by_dt.get(annual_cols[-1])
        bs_prev = bs_by_dt.get(annual_cols[-2])
        if bs_curr is not None and bs_prev is not None:
            def _sum_deferred(b: pd.Series) -> float:
                return (
                    _num(b.get("合同负债"))
                    + _num(b.get("预收款项"))
                    + _num(b.get("其他流动负债"))
                ) / 1e8

            curr_def = round(_sum_deferred(bs_curr), 2)
            prev_def = round(_sum_deferred(bs_prev), 2)
            diagnostics["deferred_liab_yi"] = curr_def
            diagnostics["deferred_liab_delta_yi"] = round(curr_def - prev_def, 2)

    return rows, "AKShare 经审计年报 (巨潮/新浪披露同步)", latest_interim_text, diagnostics


def _fetch_hk_audited_financials(
    symbol: str, code: str, fallback_shares_yi: float
) -> tuple[list[tuple[Any, ...]], str, str]:
    """Pull real audited H-share annual financials via AKShare and align currency to HKD."""
    import akshare as ak

    df_ind = ak.stock_financial_hk_analysis_indicator_em(symbol=code, indicator="年度")
    if df_ind is None or df_ind.empty:
        raise RuntimeError(f"AKShare 未返回港股 {symbol} 年度财务指标")

    df_cf = pd.DataFrame()
    df_bs = pd.DataFrame()
    try:
        df_cf = ak.stock_financial_hk_report_em(symbol=code, indicator="现金流量表", period="年度")
    except Exception as exc:
        logger.warning("HK CF report skipped for %s: %s", symbol, exc)
    try:
        df_bs = ak.stock_financial_hk_report_em(symbol=code, indicator="资产负债表", period="年度")
    except Exception as exc:
        logger.warning("HK BS report skipped for %s: %s", symbol, exc)

    def _group_hk_items(df: pd.DataFrame) -> dict[str, dict[str, float]]:
        out: dict[str, dict[str, float]] = {}
        if df is None or df.empty:
            return out
        for _, r in df.iterrows():
            dt = str(r.get("报告期", ""))[:10]
            item = str(r.get("项目名称", "")).strip()
            if dt and item:
                out.setdefault(dt, {})[item] = _num(r.get("金额"))
        return out

    cf_map = _group_hk_items(df_cf)
    bs_map = _group_hk_items(df_bs)

    hkd_to_cny = _fetch_hkd_to_cny_rate()
    cny_to_hkd = 1.0 / hkd_to_cny if hkd_to_cny > 0 else 1.081

    # Keep latest 5 annual rows sorted chronologically
    ind_records = df_ind.head(5).to_dict(orient="records")
    ind_records.reverse()

    rows: list[tuple[Any, ...]] = []
    report_ccy_label = "港元"
    for rec in ind_records:
        dt_str = str(rec.get("REPORT_DATE", ""))[:10]
        if len(dt_str) < 4 or not dt_str[:4].isdigit():
            continue
        yr = int(dt_str[:4])
        raw_ccy = str(rec.get("CURRENCY", "港元")).strip()
        report_ccy_label = raw_ccy

        if "人民币" in raw_ccy or "CNY" in raw_ccy.upper() or "RMB" in raw_ccy.upper():
            fx_to_hkd = cny_to_hkd
        elif "美元" in raw_ccy or "USD" in raw_ccy.upper():
            fx_to_hkd = 7.78
        else:
            fx_to_hkd = 1.0

        rev_raw = _num(rec.get("OPERATE_INCOME"))
        ni_raw = _num(rec.get("HOLDER_PROFIT"))
        roe_val = _num(rec.get("ROE_AVG"), _num(rec.get("ROE_YEARLY")))
        basic_eps_raw = _num(rec.get("BASIC_EPS"))

        cf_items = cf_map.get(dt_str, {})
        bs_items = bs_map.get(dt_str, {})

        ocf_raw = _num(cf_items.get("经营业务现金净额"), _num(cf_items.get("经营产生现金")))
        capex_raw = abs(_num(cf_items.get("购建固定资产"))) + abs(
            _num(cf_items.get("购建无形资产及其他资产"))
        )
        cash_raw = (
            _num(bs_items.get("现金及等价物"))
            + _num(bs_items.get("短期存款"))
            + _num(bs_items.get("银行结余及现金"))
        )
        debt_raw = (
            _num(bs_items.get("短期贷款"))
            + _num(bs_items.get("长期贷款"))
            + _num(bs_items.get("应付票据"))
            + _num(bs_items.get("应付票据(非流动)"))
            + _num(bs_items.get("银行贷款"))
        )
        mi_raw = _num(bs_items.get("少数股东权益"), _num(bs_items.get("非控股权益")))

        # Prefer market-cap implied ordinary HK share count for ADR/dual-class accuracy (e.g. 09988.HK),
        # otherwise derive from HOLDER_PROFIT / BASIC_EPS
        shares_yi = fallback_shares_yi
        if shares_yi <= 0 and basic_eps_raw > 0 and ni_raw > 0:
            shares_yi = (ni_raw / basic_eps_raw) / 1e8

        rev_hkd_yi = round((rev_raw * fx_to_hkd) / 1e8, 2)
        ni_hkd_yi = round((ni_raw * fx_to_hkd) / 1e8, 2)
        ocf_hkd_yi = round((ocf_raw * fx_to_hkd) / 1e8, 2)
        capex_hkd_yi = round((capex_raw * fx_to_hkd) / 1e8, 2)
        fcff_hkd_yi = (
            round(ocf_hkd_yi - capex_hkd_yi, 2)
            if (ocf_hkd_yi != 0.0 or capex_hkd_yi != 0.0)
            else round(ni_hkd_yi * 0.80, 2)
        )

        rows.append(
            (
                symbol,
                yr,
                f"{yr + 1}-03-31",
                "HKD",
                rev_hkd_yi,
                ni_hkd_yi,
                ocf_hkd_yi,
                capex_hkd_yi,
                fcff_hkd_yi,
                round((cash_raw * fx_to_hkd) / 1e8, 2),
                round((debt_raw * fx_to_hkd) / 1e8, 2),
                round((mi_raw * fx_to_hkd) / 1e8, 2),
                round(max(0.01, shares_yi), 2),
                round(roe_val, 2),
            )
        )

    if not rows:
        raise RuntimeError(f"港股 {symbol} 无有效年度财报记录")

    src_note = (
        f"AKShare 港股经审计年报 (原币{report_ccy_label}已按实时汇率折算港元)"
        if "港" not in report_ccy_label
        else "AKShare 港股经审计年报 (港交所披露)"
    )
    return rows, src_note, ""


def _is_financial_cache_fresh(meta: dict[str, Any] | None) -> bool:
    if not meta or not meta.get("synced_at"):
        return False
    synced_at = meta["synced_at"]
    if isinstance(synced_at, str):
        try:
            synced_at = datetime.fromisoformat(synced_at)
        except ValueError:
            return False
    now = datetime.now(synced_at.tzinfo) if getattr(synced_at, "tzinfo", None) else datetime.now()
    age_seconds = (now - synced_at).total_seconds()
    return 0 <= age_seconds < FINANCIAL_CACHE_TTL_SECONDS


def sync_live_financials(symbol: str, quote: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Force-sync audited financials from AKShare into DuckDB and update 1-day TTL metadata."""
    p = normalize_symbol(symbol)
    if quote is None:
        qs = market_provider.fetch_quotes([p.symbol])
        quote = qs[0] if qs else {}

    px = float(quote.get("price") or 0.0)
    mkt_cap_yi = float(quote.get("market_cap_yi") or 0.0)
    fallback_shares_yi = round(mkt_cap_yi / px, 4) if (px > 0 and mkt_cap_yi > 0) else 10.0

    if p.market == "CN":
        rows, src_label, interim_txt, diag = _fetch_cn_audited_financials(
            p.symbol, p.code, p.tencent_code, fallback_shares_yi
        )
    else:
        rows, src_label, interim_txt = _fetch_hk_audited_financials(
            p.symbol, p.code, fallback_shares_yi
        )
        diag = {}

    duck_store.replace_symbol_financials(
        symbol=p.symbol,
        rows=rows,
        data_source=src_label,
        report_currency=p.currency,
        latest_interim_text=interim_txt,
        diagnostics_json=json.dumps(diag, ensure_ascii=False),
    )
    return duck_store.get_financial_sync_meta(p.symbol)


def refresh_stale_watchlist_financials(symbols: list[str]) -> int:
    """Background helper: refresh any watchlisted stock whose financial cache is missing or >=1 day old."""
    refreshed = 0
    for sym in symbols:
        try:
            p = normalize_symbol(sym)
            meta = duck_store.get_financial_sync_meta(p.symbol)
            if not _is_financial_cache_fresh(meta):
                sync_live_financials(p.symbol)
                refreshed += 1
        except Exception as exc:
            logger.debug("Background financial TTL check skipped for %s: %s", sym, exc)
    return refreshed


def get_or_estimate_financials(symbol: str, force_refresh: bool = False) -> dict[str, Any]:
    """Fetch audited historical financials with 1-day on-demand TTL check & offline fallback."""
    p = normalize_symbol(symbol)
    quotes = market_provider.fetch_quotes([p.symbol])
    quote = quotes[0] if quotes else {
        "symbol": p.symbol,
        "name": p.symbol,
        "market": p.market,
        "currency": p.currency,
        "price": 100.0,
        "pe_ttm": 18.0,
        "market_cap_yi": 1000.0,
    }

    meta = duck_store.get_financial_sync_meta(p.symbol)
    sync_warning = ""

    # Enforce 1-day TTL check (or force_refresh / missing sync metadata from legacy static rows)
    if force_refresh or not _is_financial_cache_fresh(meta):
        try:
            meta = sync_live_financials(p.symbol, quote=quote)
        except Exception as exc:
            logger.warning("Live financial sync failed for %s: %s", p.symbol, exc)
            sync_warning = str(exc)
            # If never synced via real source before, clear any legacy static rows so we don't show fake numbers
            if meta is None:
                duck_store.replace_symbol_financials(p.symbol, [], "ESTIMATED_FALLBACK", p.currency, "")

    fin_rows = duck_store.get_financials(p.symbol)
    is_estimated = False
    if not fin_rows or (meta and meta.get("data_source") == "ESTIMATED_FALLBACK"):
        is_estimated = True
        px = float(quote.get("price") or 50.0)
        mkt_cap_yi = float(quote.get("market_cap_yi") or 500.0)
        pe = float(quote.get("pe_ttm") or 18.0)
        if pe <= 0:
            pe = 20.0
        shares_yi = round(mkt_cap_yi / px, 4) if px > 0 else 10.0
        est_ni_yi = round(mkt_cap_yi / pe, 2)
        est_fcff_yi = round(est_ni_yi * 0.85, 2)
        est_rev_yi = round(est_ni_yi * 6.5, 2)
        est_cash_yi = round(mkt_cap_yi * 0.12, 2)
        est_debt_yi = round(mkt_cap_yi * 0.08, 2)
        fin_rows = [
            {
                "symbol": p.symbol,
                "fiscal_year": 2023 + idx,
                "ann_date": f"{2024 + idx}-04-15",
                "currency": p.currency,
                "revenue": round(est_rev_yi * (0.92 ** (2 - idx)), 2),
                "net_income": round(est_ni_yi * (0.92 ** (2 - idx)), 2),
                "operating_cf": round(est_fcff_yi * 1.25 * (0.92 ** (2 - idx)), 2),
                "capex": round(est_fcff_yi * 0.25 * (0.92 ** (2 - idx)), 2),
                "fcff": round(est_fcff_yi * (0.92 ** (2 - idx)), 2),
                "cash_and_equiv": est_cash_yi,
                "total_debt": est_debt_yi,
                "minority_interest": 0.0,
                "shares_outstanding": shares_yi,
                "roe": 15.0,
            }
            for idx in range(3)
        ]

    # Macro risk-free rate anchor from Module 2 (enforcing a 2.0% floor for conservative valuation)
    min_rf_pct = 2.0
    macro_map = duck_store.get_latest_macro_map()
    raw_rf_val = (
        (macro_map.get("CN_10Y") or {}).get("actual")
        if p.market == "CN"
        else (macro_map.get("US_10Y") or {}).get("actual")
    )
    raw_rf_pct = round(
        float(raw_rf_val if raw_rf_val is not None else (1.85 if p.market == "CN" else 4.12)), 4
    )
    rf_anchor = round(max(min_rf_pct, raw_rf_pct), 4)
    rf_floor_applied = raw_rf_pct < min_rf_pct
    suggested_erp = 0.060 if p.market == "CN" else 0.052
    suggested_wacc = round(rf_anchor / 100.0 + suggested_erp, 4)

    latest = fin_rows[-1]
    hist_cagr = 0.06
    if len(fin_rows) >= 2 and fin_rows[0]["fcff"] > 0 and latest["fcff"] > 0:
        n_yrs = max(1, latest["fiscal_year"] - fin_rows[0]["fiscal_year"])
        raw_cagr = (latest["fcff"] / fin_rows[0]["fcff"]) ** (1.0 / n_yrs) - 1.0
        hist_cagr = round(max(-0.15, min(0.25, raw_cagr)), 4)

    synced_at_str = ""
    diag_data: dict[str, Any] = {}
    if meta:
        if meta.get("synced_at"):
            sa = meta["synced_at"]
            synced_at_str = sa.strftime("%Y-%m-%d %H:%M:%S") if hasattr(sa, "strftime") else str(sa)[:19]
        try:
            diag_data = json.loads(meta.get("diagnostics_json") or "{}")
        except Exception:
            diag_data = {}

    # Compute 3 institutional FCFF₀ baseline presets & Cash-vs-Accrual Divergence Alert
    latest_ni = float(latest["net_income"])
    latest_ocf = float(latest["operating_cf"])
    latest_capex = float(latest["capex"])
    latest_fcff_cash = float(latest["fcff"])

    # 1. Conservative Earnings-Calibrated FCFF₀ (strips out unearned contract liability / working capital spikes)
    if latest_ni > 0:
        conservative_fcff = (
            round(latest_ni - latest_capex, 2)
            if latest_capex < latest_ni * 0.65
            else round(latest_ni * 0.80, 2)
        )
    else:
        conservative_fcff = max(0.0, round(latest_fcff_cash, 2))

    # 2. Cross-Cycle / TTM Smoothed FCFF₀
    recent_3 = fin_rows[-3:]
    norm_samples: list[float] = []
    for r in recent_3:
        r_ni, r_fcff, r_capex = float(r["net_income"]), float(r["fcff"]), float(r["capex"])
        # Cap distorted single-year cash spikes at 1.25x audited net income during cycle averaging
        if r_ni > 0 and r_fcff > r_ni * 1.35:
            norm_samples.append(max(0.0, r_ni - r_capex if r_capex < r_ni * 0.65 else r_ni * 0.85))
        elif r_fcff > 0:
            norm_samples.append(r_fcff)
    ttm_ni = diag_data.get("ttm_net_income_yi")
    if isinstance(ttm_ni, (int, float)) and ttm_ni > 0:
        ttm_calibrated = max(0.0, round(float(ttm_ni) - latest_capex, 2))
        cycle_smoothed_fcff = (
            round((sum(norm_samples) / len(norm_samples) + ttm_calibrated) / 2.0, 2)
            if norm_samples
            else ttm_calibrated
        )
        cycle_label = f"跨周期+TTM平滑 ({diag_data.get('ttm_period', 'TTM')})"
    else:
        cycle_smoothed_fcff = (
            round(sum(norm_samples) / len(norm_samples), 2)
            if norm_samples
            else max(10.0, conservative_fcff)
        )
        cycle_label = f"近{len(recent_3)}年跨周期平滑均值"

    # 3. Direct Cash Flow Statement FCFF₀ (OCF - CapEx)
    positive_fcffs = [float(r["fcff"]) for r in recent_3 if float(r["fcff"]) > 0]
    direct_cash_fcff = (
        round(latest_fcff_cash, 2)
        if latest_fcff_cash > 0
        else (round(sum(positive_fcffs) / len(positive_fcffs), 2) if positive_fcffs else 10.0)
    )

    # Detect severe Cash vs Audited Net Income divergence (e.g. Wuliangye 2025 OCF/NI = 3.32x)
    ocf_ni_ratio = round(latest_ocf / latest_ni, 2) if latest_ni > 0 else None
    cash_accrual_alert: dict[str, Any] | None = None
    high_cash_distortion = bool(ocf_ni_ratio is not None and ocf_ni_ratio > 1.5)
    low_cash_distortion = bool(ocf_ni_ratio is not None and ocf_ni_ratio < 0.5)

    if not is_estimated and (high_cash_distortion or low_cash_distortion):
        parts_msg = [
            f"{latest['fiscal_year']}年报经营现金流 ({latest_ocf:.2f}亿) 与经审计归母净利 ({latest_ni:.2f}亿) 比值为 {ocf_ni_ratio:.2f}x，存在显著账实跨期背离。"
        ]
        def_liab = diag_data.get("deferred_liab_yi")
        def_delta = diag_data.get("deferred_liab_delta_yi")
        if isinstance(def_liab, (int, float)) and isinstance(def_delta, (int, float)) and abs(def_delta) > 10:
            sign_s = "+" if def_delta >= 0 else ""
            parts_msg.append(
                f"资产负债表【合同负债+其他流动负债】期末达 {def_liab:.2f}亿（同比 {sign_s}{def_delta:.2f}亿），反映收入确认调整或预收款跨期错配。"
            )
        ttm_ocf = diag_data.get("ttm_ocf_yi")
        if isinstance(ttm_ocf, (int, float)) and isinstance(ttm_ni, (int, float)):
            parts_msg.append(
                f"最新滚动12个月 (TTM) 经营现金流已变为 {ttm_ocf:.2f}亿（同期 TTM 归母净利 {ttm_ni:.2f}亿）。"
            )
        if high_cash_distortion:
            parts_msg.append("为防单年预收现金透支高估内在价值，已默认切换为【盈利保守口径】，你可在下方一键切换对比。")
        else:
            parts_msg.append("当期收现偏弱，建议结合【跨周期平滑口径】或核查应收与存货占用。")

        cash_accrual_alert = {
            "triggered": True,
            "direction": "OCF_MUCH_HIGHER" if high_cash_distortion else "OCF_MUCH_LOWER",
            "ocf_to_ni_ratio": ocf_ni_ratio,
            "message": "".join(parts_msg),
        }

    fcff_presets = [
        {
            "id": "earnings_conservative",
            "label": "盈利保守口径",
            "value_yi": conservative_fcff,
            "desc": "按【经审计归母净利 - CapEx】校准，剔除预收负债/票据一次性流入",
            "recommended": high_cash_distortion,
        },
        {
            "id": "cycle_smoothed",
            "label": cycle_label,
            "value_yi": cycle_smoothed_fcff,
            "desc": "结合近3年经校准现金流与最新季报 TTM 平滑跨年调表波动",
            "recommended": low_cash_distortion,
        },
        {
            "id": "cash_direct",
            "label": "当期收现口径 (OCF-CapEx)",
            "value_yi": direct_cash_fcff,
            "desc": "直接使用最新年报现金流量表净额减去资本开支原值",
            "recommended": not (high_cash_distortion or low_cash_distortion),
        },
    ]

    if high_cash_distortion:
        default_base_fcff = conservative_fcff
    elif low_cash_distortion:
        default_base_fcff = cycle_smoothed_fcff
    else:
        default_base_fcff = direct_cash_fcff

    return {
        "symbol": p.symbol,
        "name": quote.get("name", p.symbol),
        "market": p.market,
        "currency": p.currency,
        "current_price": quote.get("price", 0.0),
        "pe_ttm": quote.get("pe_ttm", 0.0),
        "pb": quote.get("pb", 0.0),
        "market_cap_yi": quote.get("market_cap_yi", 0.0),
        "is_estimated_baseline": is_estimated,
        "data_source": (
            "市值与PE近似估算 (离线兜底)"
            if is_estimated
            else (meta.get("data_source") if meta else "AKShare 经审计年报")
        ),
        "synced_at": synced_at_str,
        "cache_ttl_hours": 24,
        "latest_interim_text": (meta.get("latest_interim_text", "") if meta else ""),
        "sync_warning": sync_warning,
        "cash_accrual_alert": cash_accrual_alert,
        "fcff_presets": fcff_presets,
        "macro_rf_pct": rf_anchor,
        "raw_macro_rf_pct": raw_rf_pct,
        "rf_floor_applied": rf_floor_applied,
        "suggested_wacc": suggested_wacc,
        "historical_fcff_cagr": hist_cagr,
        "financials": fin_rows,
        "defaults": {
            "base_fcff_yi": default_base_fcff,
            "shares_outstanding_yi": max(0.01, float(latest["shares_outstanding"])),
            "cash_and_equiv_yi": float(latest["cash_and_equiv"]),
            "total_debt_yi": float(latest["total_debt"]),
            "minority_interest_yi": float(latest["minority_interest"]),
            "stage1_years": 5,
            "growth_stage1": round(max(0.03, min(0.18, hist_cagr)), 4),
            "stage2_years": 5,
            "growth_stage2": 0.05,
            "terminal_growth": 0.025,
            "wacc": suggested_wacc,
            "margin_of_safety": 0.25,
        },
    }


def _compute_core_dcf(
    base_fcff_yi: float,
    shares_yi: float,
    cash_yi: float,
    debt_yi: float,
    mi_yi: float,
    stage1_years: int,
    g1: float,
    stage2_years: int,
    g2: float,
    g_term: float,
    wacc: float,
) -> dict[str, Any]:
    if shares_yi <= 0:
        raise ValueError("总股本必须大于 0")
    effective_wacc = max(wacc, g_term + 0.005)

    projected: list[dict[str, Any]] = []
    fcf = base_fcff_yi
    pv_explicit = 0.0
    total_years = stage1_years + stage2_years

    for yr in range(1, total_years + 1):
        if yr <= stage1_years:
            g_yr = g1
            stage_label = "高速增长期"
        else:
            step = (yr - stage1_years) / max(1, stage2_years)
            g_yr = g1 + (g2 - g1) * step
            stage_label = "过渡成熟期"

        fcf = fcf * (1.0 + g_yr)
        df = (1.0 + effective_wacc) ** yr
        pv = fcf / df
        pv_explicit += pv
        projected.append(
            {
                "year_index": yr,
                "stage": stage_label,
                "growth_rate": round(g_yr, 4),
                "fcff_yi": round(fcf, 2),
                "discount_factor": round(1.0 / df, 4),
                "pv_yi": round(pv, 2),
            }
        )

    terminal_fcf = fcf * (1.0 + g_term)
    terminal_value = terminal_fcf / (effective_wacc - g_term)
    pv_terminal = terminal_value / ((1.0 + effective_wacc) ** total_years)

    enterprise_value_yi = pv_explicit + pv_terminal
    net_cash_yi = cash_yi - debt_yi - mi_yi
    equity_value_yi = enterprise_value_yi + net_cash_yi
    iv_per_share = equity_value_yi / shares_yi

    return {
        "enterprise_value_yi": round(enterprise_value_yi, 2),
        "pv_explicit_yi": round(pv_explicit, 2),
        "pv_terminal_yi": round(pv_terminal, 2),
        "terminal_value_weight_pct": round(
            (pv_terminal / enterprise_value_yi * 100.0) if enterprise_value_yi > 0 else 0.0, 1
        ),
        "net_cash_adjustment_yi": round(net_cash_yi, 2),
        "equity_value_yi": round(equity_value_yi, 2),
        "intrinsic_value_per_share": round(iv_per_share, 2),
        "projected_cash_flows": projected,
    }


def solve_reverse_dcf(params: DCFParams) -> float | None:
    """Solve for implied constant 10-year FCFF growth rate matching current market price."""
    if params.current_price <= 0 or params.base_fcff_yi <= 0:
        return None

    def objective(g_implied: float) -> float:
        res = _compute_core_dcf(
            base_fcff_yi=params.base_fcff_yi,
            shares_yi=params.shares_outstanding_yi,
            cash_yi=params.cash_and_equiv_yi,
            debt_yi=params.total_debt_yi,
            mi_yi=params.minority_interest_yi,
            stage1_years=params.stage1_years,
            g1=g_implied,
            stage2_years=params.stage2_years,
            g2=g_implied * 0.7,
            g_term=params.terminal_growth,
            wacc=params.wacc,
        )
        return float(res["intrinsic_value_per_share"]) - params.current_price

    try:
        low_b, high_b = -0.35, 0.65
        if objective(low_b) * objective(high_b) > 0:
            return None
        implied = brentq(objective, low_b, high_b, xtol=1e-4)
        return round(float(implied), 4)
    except Exception:
        return None


def run_dcf_valuation(params: DCFParams) -> dict[str, Any]:
    """Run full DCF valuation, Reverse-DCF implied growth, and 5x5 WACC x g sensitivity matrix."""
    core = _compute_core_dcf(
        base_fcff_yi=params.base_fcff_yi,
        shares_yi=params.shares_outstanding_yi,
        cash_yi=params.cash_and_equiv_yi,
        debt_yi=params.total_debt_yi,
        mi_yi=params.minority_interest_yi,
        stage1_years=params.stage1_years,
        g1=params.growth_stage1,
        stage2_years=params.stage2_years,
        g2=params.growth_stage2,
        g_term=params.terminal_growth,
        wacc=params.wacc,
    )

    iv = core["intrinsic_value_per_share"]
    mos_price = round(iv * (1.0 - params.margin_of_safety), 2)
    upside_pct = (
        round((iv - params.current_price) / params.current_price * 100.0, 2)
        if params.current_price > 0
        else 0.0
    )

    if params.current_price > 0:
        if params.current_price <= mos_price:
            verdict = "UNDERVALUED_STRONG"
            verdict_label = "显著低估（处于安全边际买点内）"
        elif params.current_price <= iv:
            verdict = "UNDERVALUED_MILD"
            verdict_label = "合理偏低（低于内在价值但未达安全边际折价）"
        elif params.current_price <= iv * 1.2:
            verdict = "FAIR_TO_HIGH"
            verdict_label = "估值略贵（溢价 0%~20%）"
        else:
            verdict = "OVERVALUED"
            verdict_label = "明显高估（透支未来增长预期）"
    else:
        verdict = "NEUTRAL"
        verdict_label = "已完成内在价值测算"

    wacc_axis = [round(max(0.04, params.wacc + delta), 4) for delta in (-0.01, -0.005, 0.0, 0.005, 0.01)]
    g_axis = [round(max(0.0, params.terminal_growth + delta), 4) for delta in (-0.01, -0.005, 0.0, 0.005, 0.01)]

    matrix: list[list[float]] = []
    for g_val in g_axis:
        row_vals: list[float] = []
        for w_val in wacc_axis:
            sub = _compute_core_dcf(
                base_fcff_yi=params.base_fcff_yi,
                shares_yi=params.shares_outstanding_yi,
                cash_yi=params.cash_and_equiv_yi,
                debt_yi=params.total_debt_yi,
                mi_yi=params.minority_interest_yi,
                stage1_years=params.stage1_years,
                g1=params.growth_stage1,
                stage2_years=params.stage2_years,
                g2=params.growth_stage2,
                g_term=min(g_val, w_val - 0.008),
                wacc=w_val,
            )
            row_vals.append(sub["intrinsic_value_per_share"])
        matrix.append(row_vals)

    implied_g = solve_reverse_dcf(params)

    return {
        **core,
        "margin_of_safety_price": mos_price,
        "current_price": params.current_price,
        "upside_pct": upside_pct,
        "implied_reverse_dcf_growth": implied_g,
        "verdict": verdict,
        "verdict_label": verdict_label,
        "sensitivity": {
            "wacc_axis": wacc_axis,
            "terminal_growth_axis": g_axis,
            "matrix": matrix,
        },
    }
