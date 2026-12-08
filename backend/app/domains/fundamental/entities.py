from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any

from app.domains.shared.value_objects import SymbolId

DEFAULT_FINANCIAL_TTL_SECONDS = 86400  # 1 day (24h)


@dataclass(frozen=True)
class AnnualFinancialReport:
    """Entity / Value Object: Standardized audited annual financial summary (units: 亿元 / 亿股)."""

    symbol: str
    fiscal_year: int
    ann_date: str
    currency: str
    revenue: float
    net_income: float
    operating_cf: float
    capex: float
    fcff: float
    cash_and_equiv: float
    total_debt: float
    minority_interest: float
    shares_outstanding: float
    roe: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class CashAccrualDiagnostics:
    """Value Object: TTM rolling figures and balance-sheet deferred revenue diagnostics."""

    ttm_period: str = ""
    ttm_net_income_yi: float | None = None
    ttm_ocf_yi: float | None = None
    deferred_liab_yi: float | None = None
    deferred_liab_delta_yi: float | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CashAccrualDiagnostics":
        return cls(
            ttm_period=str(data.get("ttm_period") or ""),
            ttm_net_income_yi=data.get("ttm_net_income_yi"),
            ttm_ocf_yi=data.get("ttm_ocf_yi"),
            deferred_liab_yi=data.get("deferred_liab_yi"),
            deferred_liab_delta_yi=data.get("deferred_liab_delta_yi"),
        )

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in asdict(self).items() if v not in (None, "")}


@dataclass(frozen=True)
class FinancialSyncMeta:
    """Value Object: Provenance and 24h TTL cache state of a security's audited financials."""

    symbol: str
    data_source: str
    report_currency: str
    latest_interim_text: str = ""
    diagnostics: CashAccrualDiagnostics = field(default_factory=CashAccrualDiagnostics)
    synced_at: datetime | None = None

    def is_ttl_fresh(self, ttl_seconds: int = DEFAULT_FINANCIAL_TTL_SECONDS) -> bool:
        if not self.synced_at or self.data_source == "ESTIMATED_FALLBACK":
            return False
        now = datetime.now(self.synced_at.tzinfo) if getattr(self.synced_at, "tzinfo", None) else datetime.now()
        age = (now - self.synced_at).total_seconds()
        return 0 <= age < ttl_seconds

    @property
    def synced_at_str(self) -> str:
        if not self.synced_at:
            return ""
        return self.synced_at.strftime("%Y-%m-%d %H:%M:%S")


@dataclass
class CorporateFundamentals:
    """Aggregate Root: Audited multi-year financial statements and quality diagnostics for a Security."""

    symbol_id: SymbolId
    reports: list[AnnualFinancialReport]
    sync_meta: FinancialSyncMeta | None = None
    is_estimated_baseline: bool = False

    def historical_fcff_cagr(self) -> float:
        if len(self.reports) >= 2 and self.reports[0].fcff > 0 and self.reports[-1].fcff > 0:
            n_yrs = max(1, self.reports[-1].fiscal_year - self.reports[0].fiscal_year)
            raw_cagr = (self.reports[-1].fcff / self.reports[0].fcff) ** (1.0 / n_yrs) - 1.0
            return round(max(-0.15, min(0.25, raw_cagr)), 4)
        return 0.06

    def evaluate_fcff_baselines_and_alert(self) -> tuple[float, list[dict[str, Any]], dict[str, Any] | None]:
        """Pure domain rule: Compute 3 FCFF₀ presets and detect Cash-vs-Accrual accounting divergence."""
        latest = self.reports[-1]
        diag = self.sync_meta.diagnostics if self.sync_meta else CashAccrualDiagnostics()

        latest_ni = float(latest.net_income)
        latest_ocf = float(latest.operating_cf)
        latest_capex = float(latest.capex)
        latest_fcff_cash = float(latest.fcff)

        if latest_ni > 0:
            if latest_capex < latest_ni * 0.65:
                conservative_fcff = round(latest_ni - latest_capex, 2)
                cons_formula = f"净利 {latest_ni:.1f} - CapEx {latest_capex:.1f}"
            else:
                conservative_fcff = round(latest_ni * 0.80, 2)
                cons_formula = f"净利 {latest_ni:.1f} × 80% (高资本开支保护)"
        else:
            conservative_fcff = max(0.0, round(latest_fcff_cash, 2))
            cons_formula = f"现金流兜底 max(0, {latest_fcff_cash:.1f})"

        recent_3 = self.reports[-3:]
        norm_samples: list[float] = []
        for r in recent_3:
            if r.net_income > 0 and r.fcff > r.net_income * 1.35:
                norm_samples.append(
                    max(0.0, r.net_income - r.capex if r.capex < r.net_income * 0.65 else r.net_income * 0.85)
                )
            elif r.fcff > 0:
                norm_samples.append(r.fcff)

        ttm_ni = diag.ttm_net_income_yi
        if isinstance(ttm_ni, (int, float)) and ttm_ni > 0:
            ttm_calibrated = max(0.0, round(float(ttm_ni) - latest_capex, 2))
            cycle_smoothed_fcff = (
                round((sum(norm_samples) / len(norm_samples) + ttm_calibrated) / 2.0, 2)
                if norm_samples
                else ttm_calibrated
            )
            cycle_label = f"跨周期+TTM平滑 ({diag.ttm_period or 'TTM'})"
        else:
            cycle_smoothed_fcff = (
                round(sum(norm_samples) / len(norm_samples), 2)
                if norm_samples
                else max(10.0, conservative_fcff)
            )
            cycle_label = f"近{len(recent_3)}年跨周期平滑均值"

        positive_fcffs = [float(r.fcff) for r in recent_3 if r.fcff > 0]
        direct_cash_fcff = (
            round(latest_fcff_cash, 2)
            if latest_fcff_cash > 0
            else (round(sum(positive_fcffs) / len(positive_fcffs), 2) if positive_fcffs else 10.0)
        )

        ocf_ni_ratio = round(latest_ocf / latest_ni, 2) if latest_ni > 0 else None
        high_cash_distortion = bool(ocf_ni_ratio is not None and ocf_ni_ratio > 1.5)
        low_cash_distortion = bool(ocf_ni_ratio is not None and ocf_ni_ratio < 0.5)

        cash_accrual_alert: dict[str, Any] | None = None
        if not self.is_estimated_baseline and (high_cash_distortion or low_cash_distortion):
            parts_msg = [
                f"{latest.fiscal_year}年报经营现金流 ({latest_ocf:.2f}亿) 与经审计归母净利 ({latest_ni:.2f}亿) 比值为 {ocf_ni_ratio:.2f}x，存在显著账实跨期背离。"
            ]
            if (
                diag.deferred_liab_yi is not None
                and diag.deferred_liab_delta_yi is not None
                and abs(diag.deferred_liab_delta_yi) > 10
            ):
                sign_s = "+" if diag.deferred_liab_delta_yi >= 0 else ""
                parts_msg.append(
                    f"资产负债表【合同负债+其他流动负债】期末达 {diag.deferred_liab_yi:.2f}亿（同比 {sign_s}{diag.deferred_liab_delta_yi:.2f}亿），反映收入确认调整或预收款跨期错配。"
                )
            if diag.ttm_ocf_yi is not None and ttm_ni is not None:
                parts_msg.append(
                    f"最新滚动12个月 (TTM) 经营现金流已变为 {diag.ttm_ocf_yi:.2f}亿（同期 TTM 归母净利 {ttm_ni:.2f}亿）。"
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

        cycle_formula = (
            f"近{len(recent_3)}年均值与TTM({diag.ttm_period or '滚动'})折中"
            if isinstance(ttm_ni, (int, float)) and ttm_ni > 0
            else f"近{len(recent_3)}年经校准现金流均值"
        )
        cash_formula = (
            f"OCF {latest_ocf:.1f} - CapEx {latest_capex:.1f}"
            if latest_fcff_cash > 0
            else f"近年正现金流均值 ({len(positive_fcffs)}期)"
        )

        presets = [
            {
                "id": "earnings_conservative",
                "label": "盈利保守口径",
                "value_yi": conservative_fcff,
                "formula": cons_formula,
                "desc": "按【经审计归母净利 - CapEx】校准，剔除预收负债/票据一次性流入",
                "recommended": high_cash_distortion,
            },
            {
                "id": "cycle_smoothed",
                "label": cycle_label,
                "value_yi": cycle_smoothed_fcff,
                "formula": cycle_formula,
                "desc": "结合近3年经校准现金流与最新季报 TTM 平滑跨年调表波动",
                "recommended": low_cash_distortion,
            },
            {
                "id": "cash_direct",
                "label": "当期收现口径 (OCF-CapEx)",
                "value_yi": direct_cash_fcff,
                "formula": cash_formula,
                "desc": "直接使用最新年报现金流量表净额减去资本开支原值",
                "recommended": not (high_cash_distortion or low_cash_distortion),
            },
        ]

        if high_cash_distortion:
            default_fcff = conservative_fcff
        elif low_cash_distortion:
            default_fcff = cycle_smoothed_fcff
        else:
            default_fcff = direct_cash_fcff

        return default_fcff, presets, cash_accrual_alert
