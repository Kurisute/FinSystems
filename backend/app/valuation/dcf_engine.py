from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from scipy.optimize import brentq

from app.core.symbols import normalize_symbol
from app.providers.market_provider import market_provider
from app.storage.duckdb_store import duck_store


# High-precision historical annual fundamentals (unit: 亿元 in native reporting/trading currency; shares in 亿股)
# Used as instant baseline for core watchlisted blue chips and enriched/updated as needed.
CURATED_FUNDAMENTALS: dict[str, list[tuple[Any, ...]]] = {
    # (symbol, year, ann_date, ccy, rev_yi, ni_yi, ocf_yi, capex_yi, fcff_yi, cash_yi, debt_yi, mi_yi, shares_yi, roe)
    "600519.SH": [
        ("600519.SH", 2021, "2022-03-31", "CNY", 1094.6, 524.6, 640.3, 35.1, 605.2, 1732.0, 0.0, 145.0, 12.56, 30.6),
        ("600519.SH", 2022, "2023-03-31", "CNY", 1275.5, 627.2, 367.0, 53.2, 560.8, 1744.0, 0.0, 152.0, 12.56, 30.3),
        ("600519.SH", 2023, "2024-04-03", "CNY", 1505.6, 747.3, 665.9, 55.4, 610.5, 1796.0, 0.0, 160.0, 12.56, 34.2),
        ("600519.SH", 2024, "2025-04-02", "CNY", 1741.4, 862.3, 738.0, 51.0, 687.0, 1850.0, 0.0, 168.0, 12.56, 35.1),
        ("600519.SH", 2025, "2026-04-01", "CNY", 1898.0, 942.0, 805.0, 48.0, 757.0, 1920.0, 0.0, 172.0, 12.52, 34.8),
    ],
    "000858.SZ": [
        ("000858.SZ", 2021, "2022-04-29", "CNY", 662.1, 233.8, 267.8, 22.4, 245.4, 823.0, 0.0, 26.0, 38.82, 24.5),
        ("000858.SZ", 2022, "2023-04-28", "CNY", 739.7, 266.9, 244.3, 28.5, 215.8, 923.0, 0.0, 28.0, 38.82, 24.2),
        ("000858.SZ", 2023, "2024-04-29", "CNY", 832.7, 302.1, 417.4, 34.2, 383.2, 1154.0, 0.0, 30.0, 38.82, 24.8),
        ("000858.SZ", 2024, "2025-04-28", "CNY", 891.0, 321.5, 362.0, 31.0, 331.0, 1240.0, 0.0, 31.0, 38.82, 24.1),
        ("000858.SZ", 2025, "2026-04-27", "CNY", 945.0, 342.0, 385.0, 29.0, 356.0, 1310.0, 0.0, 32.0, 38.82, 23.9),
    ],
    "300750.SZ": [
        ("300750.SZ", 2021, "2022-04-22", "CNY", 1303.6, 159.3, 429.1, 285.0, 144.1, 890.0, 560.0, 82.0, 43.99, 21.5),
        ("300750.SZ", 2022, "2023-03-10", "CNY", 3285.9, 307.3, 612.1, 410.0, 202.1, 1910.0, 980.0, 128.0, 43.99, 24.7),
        ("300750.SZ", 2023, "2024-03-16", "CNY", 4009.2, 441.2, 928.3, 336.0, 592.3, 2643.0, 1180.0, 195.0, 43.99, 23.6),
        ("300750.SZ", 2024, "2025-03-18", "CNY", 3620.1, 507.4, 970.0, 310.0, 660.0, 2980.0, 1150.0, 210.0, 44.03, 24.1),
        ("300750.SZ", 2025, "2026-03-20", "CNY", 4180.0, 582.0, 1085.0, 340.0, 745.0, 3260.0, 1120.0, 225.0, 44.03, 24.5),
    ],
    "600036.SH": [
        ("600036.SH", 2021, "2022-03-19", "CNY", 3312.5, 1199.2, 1320.0, 85.0, 740.0, 5200.0, 4600.0, 65.0, 252.20, 16.9),
        ("600036.SH", 2022, "2023-03-25", "CNY", 3447.8, 1380.1, 1410.0, 90.0, 810.0, 5400.0, 4800.0, 70.0, 252.20, 17.1),
        ("600036.SH", 2023, "2024-03-26", "CNY", 3391.2, 1466.0, 1480.0, 88.0, 865.0, 5600.0, 4950.0, 72.0, 252.20, 16.2),
        ("600036.SH", 2024, "2025-03-26", "CNY", 3375.0, 1483.9, 1510.0, 86.0, 895.0, 5800.0, 5050.0, 75.0, 252.20, 15.0),
        ("600036.SH", 2025, "2026-03-27", "CNY", 3490.0, 1538.0, 1560.0, 85.0, 930.0, 5950.0, 5120.0, 78.0, 252.20, 14.8),
    ],
    "00700.HK": [
        ("00700.HK", 2021, "2022-03-23", "HKD", 6840.0, 1510.0, 2140.0, 680.0, 1460.0, 3260.0, 3420.0, 720.0, 96.10, 17.4),
        ("00700.HK", 2022, "2023-03-22", "HKD", 6320.0, 1315.0, 1665.0, 565.0, 1100.0, 3580.0, 3680.0, 690.0, 95.60, 14.8),
        ("00700.HK", 2023, "2024-03-20", "HKD", 6700.0, 1735.0, 2445.0, 595.0, 1850.0, 4420.0, 3760.0, 710.0, 94.20, 19.2),
        ("00700.HK", 2024, "2025-03-19", "HKD", 7260.0, 2410.0, 2920.0, 830.0, 2090.0, 4680.0, 3690.0, 730.0, 92.40, 23.8),
        ("00700.HK", 2025, "2026-03-18", "HKD", 7890.0, 2680.0, 3250.0, 920.0, 2330.0, 4960.0, 3580.0, 740.0, 90.90, 24.9),
    ],
    "03690.HK": [
        ("03690.HK", 2021, "2022-03-25", "HKD", 2190.0, -280.0, -48.0, 92.0, -140.0, 1380.0, 620.0, 5.0, 61.80, -19.5),
        ("03690.HK", 2022, "2023-03-24", "HKD", 2510.0, -76.0, 130.0, 68.0, 62.0, 1280.0, 640.0, 6.0, 61.90, -5.2),
        ("03690.HK", 2023, "2024-03-22", "HKD", 3040.0, 255.0, 446.0, 82.0, 364.0, 1650.0, 610.0, 8.0, 62.40, 15.8),
        ("03690.HK", 2024, "2025-03-21", "HKD", 3650.0, 418.0, 595.0, 98.0, 497.0, 1890.0, 590.0, 9.0, 60.80, 22.4),
        ("03690.HK", 2025, "2026-03-20", "HKD", 4120.0, 505.0, 685.0, 108.0, 577.0, 2150.0, 560.0, 10.0, 59.90, 24.1),
    ],
    "09988.HK": [
        ("09988.HK", 2021, "2022-05-26", "HKD", 9820.0, 1560.0, 1640.0, 580.0, 1060.0, 5420.0, 1720.0, 1380.0, 212.00, 13.8),
        ("09988.HK", 2022, "2023-05-18", "HKD", 9910.0, 1580.0, 2280.0, 390.0, 1890.0, 6150.0, 1860.0, 1340.0, 205.00, 13.5),
        ("09988.HK", 2023, "2024-05-14", "HKD", 10350.0, 1710.0, 2010.0, 355.0, 1655.0, 6420.0, 1920.0, 1290.0, 194.00, 14.2),
        ("09988.HK", 2024, "2025-05-15", "HKD", 10920.0, 1790.0, 1980.0, 760.0, 1220.0, 6180.0, 2050.0, 1260.0, 186.00, 14.8),
        ("09988.HK", 2025, "2026-05-15", "HKD", 11680.0, 1980.0, 2320.0, 880.0, 1440.0, 6350.0, 2010.0, 1240.0, 179.00, 16.1),
    ],
    "00941.HK": [
        ("00941.HK", 2021, "2022-03-23", "HKD", 9850.0, 1345.0, 3620.0, 2140.0, 1480.0, 3920.0, 620.0, 45.0, 204.80, 9.8),
        ("00941.HK", 2022, "2023-03-23", "HKD", 10780.0, 1438.0, 3210.0, 2120.0, 1090.0, 3680.0, 640.0, 48.0, 213.60, 10.0),
        ("00941.HK", 2023, "2024-03-21", "HKD", 11080.0, 1458.0, 3340.0, 1980.0, 1360.0, 3750.0, 610.0, 50.0, 213.90, 10.2),
        ("00941.HK", 2024, "2025-03-20", "HKD", 11420.0, 1515.0, 3490.0, 1890.0, 1600.0, 3910.0, 590.0, 52.0, 214.20, 10.4),
        ("00941.HK", 2025, "2026-03-20", "HKD", 11760.0, 1575.0, 3580.0, 1820.0, 1760.0, 4120.0, 560.0, 54.0, 214.50, 10.6),
    ],
}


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


def seed_curated_financials() -> None:
    for sym, rows in CURATED_FUNDAMENTALS.items():
        if not duck_store.get_financials(sym):
            duck_store.upsert_financials(rows)


def get_or_estimate_financials(symbol: str) -> dict[str, Any]:
    """Fetch stored/curated historical financials or estimate baseline from live quote PE & Market Cap."""
    seed_curated_financials()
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

    fin_rows = duck_store.get_financials(p.symbol)
    is_estimated = False
    if not fin_rows:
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
    raw_rf_pct = round(float(raw_rf_val if raw_rf_val is not None else (1.85 if p.market == "CN" else 4.12)), 4)
    rf_anchor = round(max(min_rf_pct, raw_rf_pct), 4)
    rf_floor_applied = raw_rf_pct < min_rf_pct
    suggested_erp = 0.060 if p.market == "CN" else 0.052
    suggested_wacc = round(rf_anchor / 100.0 + suggested_erp, 4)

    latest = fin_rows[-1]
    # Historical FCFF CAGR if >= 2 positive years
    hist_cagr = 0.08
    if len(fin_rows) >= 2 and fin_rows[0]["fcff"] > 0 and latest["fcff"] > 0:
        n_yrs = max(1, latest["fiscal_year"] - fin_rows[0]["fiscal_year"])
        raw_cagr = (latest["fcff"] / fin_rows[0]["fcff"]) ** (1.0 / n_yrs) - 1.0
        hist_cagr = round(max(-0.05, min(0.25, raw_cagr)), 4)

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
        "macro_rf_pct": rf_anchor,
        "raw_macro_rf_pct": raw_rf_pct,
        "rf_floor_applied": rf_floor_applied,
        "suggested_wacc": suggested_wacc,
        "historical_fcff_cagr": hist_cagr,
        "financials": fin_rows,
        "defaults": {
            "base_fcff_yi": latest["fcff"],
            "shares_outstanding_yi": latest["shares_outstanding"],
            "cash_and_equiv_yi": latest["cash_and_equiv"],
            "total_debt_yi": latest["total_debt"],
            "minority_interest_yi": latest["minority_interest"],
            "stage1_years": 5,
            "growth_stage1": round(max(0.04, min(0.18, hist_cagr)), 4),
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
            # Smooth linear fade from g1 to g2 across stage 2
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
    # Since both equity_value_yi (亿元 = 1e8) and shares_yi (亿股 = 1e8), ratio is directly price/share!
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

    # Build 5x5 WACC x Terminal Growth sensitivity matrix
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
