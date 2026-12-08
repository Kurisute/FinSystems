from __future__ import annotations

import logging
import math
from typing import Any
import httpx
import pandas as pd

from app.core.config import settings
from app.domains.fundamental.entities import AnnualFinancialReport, CashAccrualDiagnostics
from app.domains.shared.value_objects import SymbolId

logger = logging.getLogger(__name__)


def _num(val: Any, default: float = 0.0) -> float:
    try:
        if val is None or val == "" or val == "-" or (isinstance(val, float) and math.isnan(val)):
            return default
        if pd.isna(val):
            return default
        return float(val)
    except Exception:
        return default


def _format_period_label(yyyymmdd: str) -> str:
    yr = yyyymmdd[:4]
    md = yyyymmdd[4:8]
    mapping = {"0331": "一季报", "0630": "半年报", "0930": "三季报", "1231": "年报"}
    return f"{yr}{mapping.get(md, md)}"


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


class AkshareAuditedReportGateway:
    """Anti-Corruption Layer (ACL) Gateway: Pulls and normalizes audited A/H-share financials via AKShare."""

    def fetch_audited_annual_reports(
        self, symbol: SymbolId, fallback_shares_yi: float
    ) -> tuple[list[AnnualFinancialReport], str, str, CashAccrualDiagnostics]:
        if symbol.market == "CN":
            return self._fetch_cn(symbol, fallback_shares_yi)
        return self._fetch_hk(symbol, fallback_shares_yi)

    def _fetch_cn(
        self, symbol: SymbolId, fallback_shares_yi: float
    ) -> tuple[list[AnnualFinancialReport], str, str, CashAccrualDiagnostics]:
        import akshare as ak

        df_abs = ak.stock_financial_abstract(symbol=symbol.code)
        if df_abs is None or df_abs.empty:
            raise RuntimeError(f"AKShare 未返回 {symbol.symbol} 财务摘要数据")

        date_cols = sorted(
            [c for c in df_abs.columns if isinstance(c, str) and len(c) == 8 and c.isdigit()]
        )
        annual_cols = [c for c in date_cols if c.endswith("1231")][-5:]
        if not annual_cols:
            raise RuntimeError(f"{symbol.symbol} 无有效年度财报列")

        abs_map: dict[str, dict[str, float]] = {}
        for _, row in df_abs.iterrows():
            metric = str(row.get("指标", "")).strip()
            if not metric or metric in abs_map:
                continue
            abs_map[metric] = {c: _num(row.get(c), float("nan")) for c in date_cols}

        latest_interim_text = ""
        diag_dict: dict[str, Any] = {}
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
                diag_dict["ttm_period"] = _format_period_label(latest_col)
                diag_dict["ttm_net_income_yi"] = round((fy_ni + i_ni - pq_ni) / 1e8, 2)
            if not any(math.isnan(v) for v in (fy_ocf, i_ocf, pq_ocf)):
                diag_dict["ttm_ocf_yi"] = round((fy_ocf + i_ocf - pq_ocf) / 1e8, 2)

        bs_by_dt: dict[str, pd.Series] = {}
        cf_by_dt: dict[str, pd.Series] = {}
        try:
            df_bs = ak.stock_financial_report_sina(symbol=symbol.tencent_code, indicator="资产负债表")
            if df_bs is not None and not df_bs.empty:
                for _, r in df_bs.iterrows():
                    dt = str(r.get("报告日", "")).strip()[:8]
                    if dt and dt not in bs_by_dt:
                        bs_by_dt[dt] = r
        except Exception as exc:
            logger.warning("Sina BS fetch skipped for %s: %s", symbol.symbol, exc)

        try:
            df_cf = ak.stock_financial_report_sina(symbol=symbol.tencent_code, indicator="现金流量表")
            if df_cf is not None and not df_cf.empty:
                for _, r in df_cf.iterrows():
                    dt = str(r.get("报告日", "")).strip()[:8]
                    if dt and dt not in cf_by_dt:
                        cf_by_dt[dt] = r
        except Exception as exc:
            logger.warning("Sina CF fetch skipped for %s: %s", symbol.symbol, exc)

        reports: list[AnnualFinancialReport] = []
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
                fcff_yi = round(ni_yi * 0.60, 2)
            elif ocf_yi != 0.0 or capex_yi != 0.0:
                fcff_yi = round(ocf_yi - capex_yi, 2)
            elif not math.isnan(fcff_ps) and shares_yi > 0:
                fcff_yi = round(fcff_ps * shares_yi, 2)
            else:
                fcff_yi = round(ni_yi * 0.80, 2)

            reports.append(
                AnnualFinancialReport(
                    symbol=symbol.symbol,
                    fiscal_year=yr,
                    ann_date=ann_date,
                    currency="CNY",
                    revenue=rev_yi,
                    net_income=ni_yi,
                    operating_cf=ocf_yi,
                    capex=capex_yi,
                    fcff=fcff_yi,
                    cash_and_equiv=round(cash_yuan / 1e8, 2),
                    total_debt=round(debt_yuan / 1e8, 2),
                    minority_interest=round(mi_yuan / 1e8, 2),
                    shares_outstanding=round(shares_yi, 2),
                    roe=round(roe_val, 2),
                )
            )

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
                diag_dict["deferred_liab_yi"] = curr_def
                diag_dict["deferred_liab_delta_yi"] = round(curr_def - prev_def, 2)

        return (
            reports,
            "AKShare 经审计年报 (巨潮/新浪披露同步)",
            latest_interim_text,
            CashAccrualDiagnostics.from_dict(diag_dict),
        )

    def _fetch_hk(
        self, symbol: SymbolId, fallback_shares_yi: float
    ) -> tuple[list[AnnualFinancialReport], str, str, CashAccrualDiagnostics]:
        import akshare as ak

        df_ind = ak.stock_financial_hk_analysis_indicator_em(symbol=symbol.code, indicator="年度")
        if df_ind is None or df_ind.empty:
            raise RuntimeError(f"AKShare 未返回港股 {symbol.symbol} 年度财务指标")

        df_cf = pd.DataFrame()
        df_bs = pd.DataFrame()
        try:
            df_cf = ak.stock_financial_hk_report_em(symbol=symbol.code, indicator="现金流量表", period="年度")
        except Exception as exc:
            logger.warning("HK CF report skipped for %s: %s", symbol.symbol, exc)
        try:
            df_bs = ak.stock_financial_hk_report_em(symbol=symbol.code, indicator="资产负债表", period="年度")
        except Exception as exc:
            logger.warning("HK BS report skipped for %s: %s", symbol.symbol, exc)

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

        ind_records = df_ind.head(5).to_dict(orient="records")
        ind_records.reverse()

        reports: list[AnnualFinancialReport] = []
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

            reports.append(
                AnnualFinancialReport(
                    symbol=symbol.symbol,
                    fiscal_year=yr,
                    ann_date=f"{yr + 1}-03-31",
                    currency="HKD",
                    revenue=rev_hkd_yi,
                    net_income=ni_hkd_yi,
                    operating_cf=ocf_hkd_yi,
                    capex=capex_hkd_yi,
                    fcff=fcff_hkd_yi,
                    cash_and_equiv=round((cash_raw * fx_to_hkd) / 1e8, 2),
                    total_debt=round((debt_raw * fx_to_hkd) / 1e8, 2),
                    minority_interest=round((mi_raw * fx_to_hkd) / 1e8, 2),
                    shares_outstanding=round(max(0.01, shares_yi), 2),
                    roe=round(roe_val, 2),
                )
            )

        if not reports:
            raise RuntimeError(f"港股 {symbol.symbol} 无有效年度财报记录")

        src_note = (
            f"AKShare 港股经审计年报 (原币{report_ccy_label}已按实时汇率折算港元)"
            if "港" not in report_ccy_label
            else "AKShare 港股经审计年报 (港交所披露)"
        )
        return reports, src_note, "", CashAccrualDiagnostics()


akshare_fundamental_gateway = AkshareAuditedReportGateway()
