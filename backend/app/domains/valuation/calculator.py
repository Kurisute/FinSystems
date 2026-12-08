from __future__ import annotations

from typing import Any
from scipy.optimize import brentq

from app.domains.valuation.entities import DCFAssumptions


class DCFValuationCalculator:
    """Pure Domain Service: Evaluates Two-Stage FCFF DCF, Reverse DCF, and 5x5 Sensitivity Grid."""

    @staticmethod
    def compute_core_dcf(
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
        min_wacc = g_term + 0.005
        wacc_clamped = wacc < min_wacc - 1e-9
        effective_wacc = max(wacc, min_wacc)

        projected: list[dict[str, Any]] = []
        fcf = base_fcff_yi
        pv_explicit = 0.0
        total_years = max(1, stage1_years + stage2_years)

        for yr in range(1, total_years + 1):
            if yr <= stage1_years:
                g_yr = g1
                stage_label = "高速增长期"
                fade_step: str | None = None
            else:
                step_idx = yr - stage1_years
                step = step_idx / max(1, stage2_years)
                g_yr = g1 + (g2 - g1) * step
                stage_label = "过渡成熟期"
                fade_step = f"{step_idx}/{stage2_years}"

            fcf = fcf * (1.0 + g_yr)
            df = (1.0 + effective_wacc) ** yr
            pv = fcf / df
            pv_explicit += pv
            projected.append(
                {
                    "year_index": yr,
                    "stage": stage_label,
                    "fade_step": fade_step,
                    "growth_rate": round(g_yr, 4),
                    "fcff_yi": round(fcf, 2),
                    "discount_factor": round(1.0 / df, 4),
                    "pv_yi": round(pv, 2),
                }
            )

        terminal_fcf = fcf * (1.0 + g_term)
        terminal_value = terminal_fcf / (effective_wacc - g_term)
        terminal_df = 1.0 / ((1.0 + effective_wacc) ** total_years)
        pv_terminal = terminal_value * terminal_df

        enterprise_value_yi = pv_explicit + pv_terminal
        for row in projected:
            row["ev_weight_pct"] = round(
                (row["pv_yi"] / enterprise_value_yi * 100.0) if enterprise_value_yi > 0 else 0.0, 2
            )

        net_cash_yi = cash_yi - debt_yi - mi_yi
        equity_value_yi = enterprise_value_yi + net_cash_yi
        iv_per_share = equity_value_yi / shares_yi

        return {
            "effective_wacc": round(effective_wacc, 4),
            "wacc_clamped": wacc_clamped,
            "explicit_years": total_years,
            "final_explicit_fcff_yi": round(fcf, 2),
            "fcff_expansion_multiple": round(fcf / base_fcff_yi, 2) if abs(base_fcff_yi) > 1e-6 else 0.0,
            "terminal_fcf_yi": round(terminal_fcf, 2),
            "terminal_value_yi": round(terminal_value, 2),
            "terminal_discount_factor": round(terminal_df, 4),
            "implied_exit_multiple": round(terminal_value / fcf, 2) if abs(fcf) > 1e-6 else 0.0,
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

    @classmethod
    def solve_reverse_dcf(cls, assumptions: DCFAssumptions) -> float | None:
        if assumptions.current_price <= 0 or assumptions.base_fcff_yi <= 0:
            return None

        def objective(g_implied: float) -> float:
            res = cls.compute_core_dcf(
                base_fcff_yi=assumptions.base_fcff_yi,
                shares_yi=assumptions.shares_outstanding_yi,
                cash_yi=assumptions.cash_and_equiv_yi,
                debt_yi=assumptions.total_debt_yi,
                mi_yi=assumptions.minority_interest_yi,
                stage1_years=assumptions.stage1_years,
                g1=g_implied,
                stage2_years=assumptions.stage2_years,
                g2=g_implied * 0.7,
                g_term=assumptions.terminal_growth,
                wacc=assumptions.wacc,
            )
            return float(res["intrinsic_value_per_share"]) - assumptions.current_price

        try:
            low_b, high_b = -0.35, 0.65
            if objective(low_b) * objective(high_b) > 0:
                return None
            implied = brentq(objective, low_b, high_b, xtol=1e-4)
            return round(float(implied), 4)
        except Exception:
            return None

    @classmethod
    def evaluate(cls, assumptions: DCFAssumptions) -> dict[str, Any]:
        core = cls.compute_core_dcf(
            base_fcff_yi=assumptions.base_fcff_yi,
            shares_yi=assumptions.shares_outstanding_yi,
            cash_yi=assumptions.cash_and_equiv_yi,
            debt_yi=assumptions.total_debt_yi,
            mi_yi=assumptions.minority_interest_yi,
            stage1_years=assumptions.stage1_years,
            g1=assumptions.growth_stage1,
            stage2_years=assumptions.stage2_years,
            g2=assumptions.growth_stage2,
            g_term=assumptions.terminal_growth,
            wacc=assumptions.wacc,
        )

        iv = core["intrinsic_value_per_share"]
        mos_price = round(iv * (1.0 - assumptions.margin_of_safety), 2)
        upside_pct = (
            round((iv - assumptions.current_price) / assumptions.current_price * 100.0, 2)
            if assumptions.current_price > 0
            else 0.0
        )

        if assumptions.current_price > 0:
            if assumptions.current_price <= mos_price:
                verdict = "UNDERVALUED_STRONG"
                verdict_label = "显著低估（处于安全边际买点内）"
            elif assumptions.current_price <= iv:
                verdict = "UNDERVALUED_MILD"
                verdict_label = "合理偏低（低于内在价值但未达安全边际折价）"
            elif assumptions.current_price <= iv * 1.2:
                verdict = "FAIR_TO_HIGH"
                verdict_label = "估值略贵（溢价 0%~20%）"
            else:
                verdict = "OVERVALUED"
                verdict_label = "明显高估（透支未来增长预期）"
        else:
            verdict = "NEUTRAL"
            verdict_label = "已完成内在价值测算"

        wacc_axis = [round(max(0.04, assumptions.wacc + d), 4) for d in (-0.01, -0.005, 0.0, 0.005, 0.01)]
        g_axis = [round(max(0.0, assumptions.terminal_growth + d), 4) for d in (-0.01, -0.005, 0.0, 0.005, 0.01)]

        matrix: list[list[float]] = []
        for g_val in g_axis:
            row_vals: list[float] = []
            for w_val in wacc_axis:
                sub = cls.compute_core_dcf(
                    base_fcff_yi=assumptions.base_fcff_yi,
                    shares_yi=assumptions.shares_outstanding_yi,
                    cash_yi=assumptions.cash_and_equiv_yi,
                    debt_yi=assumptions.total_debt_yi,
                    mi_yi=assumptions.minority_interest_yi,
                    stage1_years=assumptions.stage1_years,
                    g1=assumptions.growth_stage1,
                    stage2_years=assumptions.stage2_years,
                    g2=assumptions.growth_stage2,
                    g_term=min(g_val, w_val - 0.008),
                    wacc=w_val,
                )
                row_vals.append(sub["intrinsic_value_per_share"])
            matrix.append(row_vals)

        def _delta_iv(**overrides: Any) -> float:
            kw: dict[str, Any] = {
                "base_fcff_yi": assumptions.base_fcff_yi,
                "shares_yi": assumptions.shares_outstanding_yi,
                "cash_yi": assumptions.cash_and_equiv_yi,
                "debt_yi": assumptions.total_debt_yi,
                "mi_yi": assumptions.minority_interest_yi,
                "stage1_years": assumptions.stage1_years,
                "g1": assumptions.growth_stage1,
                "stage2_years": assumptions.stage2_years,
                "g2": assumptions.growth_stage2,
                "g_term": assumptions.terminal_growth,
                "wacc": assumptions.wacc,
            }
            kw.update(overrides)
            bumped = cls.compute_core_dcf(**kw)["intrinsic_value_per_share"]
            return round(float(bumped) - float(iv), 2)

        parameter_impacts = {
            "fcff_plus_10pct_iv_delta": _delta_iv(base_fcff_yi=assumptions.base_fcff_yi * 1.10),
            "g1_plus_1pct_iv_delta": _delta_iv(g1=assumptions.growth_stage1 + 0.01),
            "g2_plus_1pct_iv_delta": _delta_iv(g2=assumptions.growth_stage2 + 0.01),
            "wacc_plus_50bp_iv_delta": _delta_iv(wacc=assumptions.wacc + 0.005),
            "g_term_plus_50bp_iv_delta": _delta_iv(g_term=assumptions.terminal_growth + 0.005),
        }

        return {
            **core,
            "margin_of_safety_price": mos_price,
            "current_price": assumptions.current_price,
            "upside_pct": upside_pct,
            "implied_reverse_dcf_growth": cls.solve_reverse_dcf(assumptions),
            "verdict": verdict,
            "verdict_label": verdict_label,
            "parameter_impacts": parameter_impacts,
            "sensitivity": {
                "wacc_axis": wacc_axis,
                "terminal_growth_axis": g_axis,
                "matrix": matrix,
            },
        }
