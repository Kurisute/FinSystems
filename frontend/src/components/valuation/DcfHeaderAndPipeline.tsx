"use client";

import React from "react";
import {
  AlertTriangle,
  ArrowRight,
  ChevronDown,
  ChevronUp,
  Info,
  RefreshCw,
  ShieldCheck,
} from "lucide-react";
import { DCFInputs, DCFResult, formatMoney } from "@/lib/api";
import { AuditTabId, FundamentalsResponse, PipelineStepId } from "./types";

interface DcfHeaderAndPipelineProps {
  meta: FundamentalsResponse;
  inputs: DCFInputs;
  result: DCFResult | null;
  showFullFinancials: boolean;
  onToggleFinancials: () => void;
  syncingReport: boolean;
  loading: boolean;
  onSyncReport: () => void;
  activeStep: PipelineStepId;
  onSelectStep: (step: PipelineStepId, targetTab?: AuditTabId) => void;
}

export default function DcfHeaderAndPipeline({
  meta,
  inputs,
  result,
  showFullFinancials,
  onToggleFinancials,
  syncingReport,
  loading,
  onSyncReport,
  activeStep,
  onSelectStep,
}: DcfHeaderAndPipelineProps) {
  const latestReport =
    meta.financials.length > 0 ? meta.financials[meta.financials.length - 1] : null;
  const totalYears = Math.max(1, inputs.stage1_years + inputs.stage2_years);
  const effWacc = result?.effective_wacc ?? Math.max(inputs.wacc, inputs.terminal_growth + 0.005);
  const explicitWeight = result ? Math.max(0, 100 - result.terminal_value_weight_pct) : 0;

  const activePreset = meta.fcff_presets?.find(
    (p) => Math.abs(p.value_yi - inputs.base_fcff_yi) < 0.05
  );

  const pipelineSteps: Array<{
    id: PipelineStepId;
    title: string;
    valueText: string;
    formulaText: string;
    subBadge?: string;
    targetTab: AuditTabId;
  }> = [
    {
      id: 1,
      title: "① 基准现金流起点 (FCFF₀)",
      valueText: `${formatMoney(inputs.base_fcff_yi, 2)} 亿`,
      formulaText: activePreset
        ? `${activePreset.label}${activePreset.formula ? ` · ${activePreset.formula}` : ""}`
        : "自定义自由现金流基准",
      subBadge: "估值地基",
      targetTab: "yearly",
    },
    {
      id: 2,
      title: `② 显性期现值 (PV 1~${totalYears}年)`,
      valueText: result ? `${formatMoney(result.pv_explicit_yi, 1)} 亿` : "--",
      formulaText:
        inputs.stage2_years > 0
          ? `前${inputs.stage1_years}年 ${(inputs.growth_stage1 * 100).toFixed(1)}% → 后${inputs.stage2_years}年退坡至 ${(inputs.growth_stage2 * 100).toFixed(1)}%`
          : `显性 ${inputs.stage1_years} 年增速 ${(inputs.growth_stage1 * 100).toFixed(1)}% 逐年折现`,
      subBadge: result ? `占EV ${explicitWeight.toFixed(1)}%` : undefined,
      targetTab: "yearly",
    },
    {
      id: 3,
      title: "③ 永续终值现值 (PV_TV)",
      valueText: result ? `${formatMoney(result.pv_terminal_yi, 1)} 亿` : "--",
      formulaText:
        result?.terminal_value_yi !== undefined && result?.terminal_discount_factor !== undefined
          ? `TV_${totalYears}(${formatMoney(result.terminal_value_yi, 0)}亿) × 折现 ${result.terminal_discount_factor.toFixed(4)}`
          : `WACC ${(effWacc * 100).toFixed(2)}% · 永续g ${(inputs.terminal_growth * 100).toFixed(2)}%`,
      subBadge: result ? `占EV ${result.terminal_value_weight_pct.toFixed(1)}%` : undefined,
      targetTab: "yearly",
    },
    {
      id: 4,
      title: "④ 股东权益总价值 (Equity)",
      valueText: result ? `${formatMoney(result.equity_value_yi, 1)} 亿` : "--",
      formulaText: result
        ? `EV(${formatMoney(result.enterprise_value_yi, 0)}) ${result.net_cash_adjustment_yi >= 0 ? "+" : ""}${formatMoney(result.net_cash_adjustment_yi, 0)} 净现金调整`
        : "EV + 现金 - 有息债 - 少数股东",
      subBadge: `对比市值 ${formatMoney(meta.market_cap_yi, 0)}亿`,
      targetTab: "bridge",
    },
    {
      id: 5,
      title: "⑤ 每股价值 → 安全买点",
      valueText: result
        ? `${formatMoney(result.intrinsic_value_per_share)} → ${formatMoney(result.margin_of_safety_price)}`
        : "--",
      formulaText: `÷ ${formatMoney(inputs.shares_outstanding_yi, 2)}亿股 × ${((1 - inputs.margin_of_safety) * 100).toFixed(0)}%折价`,
      subBadge: meta.currency,
      targetTab: "bridge",
    },
  ];

  return (
    <div className="space-y-3.5">
      {/* Collapsible Audited Financials Summary Strip (Collapsed by default) */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3.5">
        <div className="flex flex-wrap items-center justify-between gap-2.5">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-sm font-semibold text-white">
              {meta.name} ({meta.symbol})
            </h3>
            <span className="rounded bg-slate-800 px-2 py-0.5 font-mono text-[11px] text-slate-300">
              现价: <strong className="text-white">{formatMoney(meta.current_price)}</strong>{" "}
              {meta.currency} · PE(TTM): {meta.pe_ttm || "--"}
            </span>
            {meta.is_estimated_baseline ? (
              <span className="inline-flex items-center gap-1 rounded bg-amber-500/15 px-2 py-0.5 text-[11px] text-amber-300">
                <Info className="h-3 w-3" /> 实时市值与PE估算初值
              </span>
            ) : (
              <span className="inline-flex items-center gap-1 rounded bg-emerald-500/15 px-2 py-0.5 text-[11px] text-emerald-300">
                <ShieldCheck className="h-3 w-3" />
                {meta.data_source || "AKShare 经审计年报"}
                {meta.synced_at ? ` · ${meta.synced_at.slice(0, 10)}` : ""}
              </span>
            )}
            {meta.latest_interim_text && (
              <span className="rounded bg-indigo-500/15 px-2 py-0.5 text-[11px] text-indigo-300">
                {meta.latest_interim_text}
              </span>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={onSyncReport}
              disabled={syncingReport || loading}
              className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-500/40 bg-indigo-500/15 px-2.5 py-1 text-xs font-medium text-indigo-300 transition hover:bg-indigo-500/25 disabled:opacity-50"
              title="立即向巨潮/新浪/东财财报源拉取最新经审计及重述调整后的报表并刷新24h缓存"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${syncingReport ? "animate-spin" : ""}`} />
              {syncingReport ? "拉取审计财报中..." : "同步审计财报"}
            </button>
            <button
              type="button"
              onClick={onToggleFinancials}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-950/80 px-2.5 py-1 text-xs font-medium text-slate-200 transition hover:border-indigo-500/50 hover:text-white"
            >
              {showFullFinancials ? (
                <>
                  收起历年财报全表 ({meta.financials.length}年)
                  <ChevronUp className="h-3.5 w-3.5 text-slate-400" />
                </>
              ) : (
                <>
                  展开历年财报全表 ({meta.financials.length}年)
                  <ChevronDown className="h-3.5 w-3.5 text-slate-400" />
                </>
              )}
            </button>
          </div>
        </div>

        {/* Compact Key Metrics Summary Line */}
        {latestReport && (
          <div className="mt-2.5 flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-slate-800/80 pt-2 font-mono text-xs text-slate-400">
            <span>
              最新财年 <strong className="text-slate-200">{latestReport.fiscal_year}</strong>（亿
              {meta.currency === "HKD" ? "港元" : "元"}）：
            </span>
            <span>
              营收 <strong className="text-slate-200">{formatMoney(latestReport.revenue, 1)}</strong>
            </span>
            <span>
              归母净利{" "}
              <strong className="text-slate-200">{formatMoney(latestReport.net_income, 1)}</strong>
            </span>
            <span>
              OCF{" "}
              <strong className="text-slate-200">{formatMoney(latestReport.operating_cf, 1)}</strong>
            </span>
            <span>
              CapEx <strong className="text-slate-200">{formatMoney(latestReport.capex, 1)}</strong>
            </span>
            <span>
              审计FCFF{" "}
              <strong className="text-indigo-300">{formatMoney(latestReport.fcff, 1)}</strong>
            </span>
            <span>
              历史FCFF复合增速{" "}
              <strong className="text-emerald-300">
                {(meta.historical_fcff_cagr * 100).toFixed(1)}%
              </strong>
            </span>
            <span>
              无风险利率锚 <strong className="text-indigo-300">{meta.macro_rf_pct}%</strong>
              {meta.rf_floor_applied && meta.raw_macro_rf_pct !== undefined && (
                <span className="ml-1 text-[11px] text-amber-300">
                  (保底≥2%, 实盘10Y国债 {meta.raw_macro_rf_pct}%)
                </span>
              )}
            </span>
          </div>
        )}

        {/* Cash-vs-Accrual Divergence Alert (Always surfaced even when table is collapsed) */}
        {meta.cash_accrual_alert?.triggered && (
          <div className="mt-2.5 flex items-start gap-2 rounded-lg border border-amber-500/40 bg-amber-950/25 px-3 py-2 text-xs text-amber-200">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
            <div className="leading-relaxed">
              <span className="font-semibold text-amber-300">收现与审计净利背离预警：</span>
              {meta.cash_accrual_alert.message}
            </div>
          </div>
        )}

        {/* Expandable Multi-Year Audited Financials Full Table */}
        {showFullFinancials && (
          <div className="mt-3 overflow-x-auto border-t border-slate-800 pt-3">
            <table className="w-full text-left font-mono text-xs tabular-nums">
              <thead>
                <tr className="border-b border-slate-800 text-slate-400">
                  <th className="py-2 pr-3">财年</th>
                  <th className="py-2 px-2.5">营业收入(亿)</th>
                  <th className="py-2 px-2.5">归母净利(亿)</th>
                  <th className="py-2 px-2.5">经营现金流OCF</th>
                  <th className="py-2 px-2.5">资本开支CapEx</th>
                  <th className="py-2 px-2.5 text-indigo-300">自由现金流FCFF</th>
                  <th className="py-2 px-2.5">FCFF同比</th>
                  <th className="py-2 px-2.5">净现比(OCF/净利)</th>
                  <th className="py-2 px-2.5">账面现金</th>
                  <th className="py-2 px-2.5">有息负债</th>
                  <th className="py-2 px-2.5">少数股东权益</th>
                  <th className="py-2 px-2.5">总股本(亿股)</th>
                  <th className="py-2 pl-2.5">ROE(%)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {meta.financials.map((fy, idx) => {
                  const prev = idx > 0 ? meta.financials[idx - 1] : null;
                  const fcffYoy =
                    prev && prev.fcff > 0 ? ((fy.fcff - prev.fcff) / prev.fcff) * 100 : null;
                  const ocfNi = fy.net_income > 0 ? fy.operating_cf / fy.net_income : null;
                  return (
                    <tr key={fy.fiscal_year} className="hover:bg-slate-800/30">
                      <td className="py-2 pr-3 font-semibold text-slate-200">{fy.fiscal_year}</td>
                      <td className="py-2 px-2.5">{formatMoney(fy.revenue, 1)}</td>
                      <td className="py-2 px-2.5">{formatMoney(fy.net_income, 1)}</td>
                      <td className="py-2 px-2.5">{formatMoney(fy.operating_cf, 1)}</td>
                      <td className="py-2 px-2.5">{formatMoney(fy.capex, 1)}</td>
                      <td className="py-2 px-2.5 font-semibold text-indigo-300">
                        {formatMoney(fy.fcff, 1)}
                      </td>
                      <td className="py-2 px-2.5 text-slate-300">
                        {fcffYoy !== null
                          ? `${fcffYoy >= 0 ? "+" : ""}${fcffYoy.toFixed(1)}%`
                          : "--"}
                      </td>
                      <td
                        className={`py-2 px-2.5 ${
                          ocfNi !== null && (ocfNi > 1.5 || ocfNi < 0.5)
                            ? "font-semibold text-amber-300"
                            : "text-slate-300"
                        }`}
                      >
                        {ocfNi !== null ? `${ocfNi.toFixed(2)}x` : "--"}
                      </td>
                      <td className="py-2 px-2.5">{formatMoney(fy.cash_and_equiv, 1)}</td>
                      <td className="py-2 px-2.5">{formatMoney(fy.total_debt, 1)}</td>
                      <td className="py-2 px-2.5">{formatMoney(fy.minority_interest, 1)}</td>
                      <td className="py-2 px-2.5">{formatMoney(fy.shares_outstanding, 2)}</td>
                      <td className="py-2 pl-2.5">{fy.roe.toFixed(1)}%</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* 5-Step Visual DCF Formula Pipeline Bar */}
      <div className="grid grid-cols-1 gap-2.5 md:grid-cols-5">
        {pipelineSteps.map((st, idx) => {
          const isActive = activeStep === st.id;
          return (
            <button
              key={st.id}
              type="button"
              onClick={() => onSelectStep(st.id, st.targetTab)}
              className={`group relative flex flex-col justify-between rounded-xl border p-3 text-left transition ${
                isActive
                  ? "border-indigo-500 bg-indigo-950/30 ring-1 ring-indigo-500/60"
                  : "border-slate-800 bg-slate-900/75 hover:border-indigo-500/40"
              }`}
            >
              <div className="flex w-full items-center justify-between gap-1">
                <span
                  className={`text-[11px] font-semibold ${
                    isActive ? "text-indigo-300" : "text-slate-300"
                  }`}
                >
                  {st.title}
                </span>
                {st.subBadge && (
                  <span className="shrink-0 rounded bg-slate-800/90 px-1.5 py-0.5 font-mono text-[10px] text-slate-300">
                    {st.subBadge}
                  </span>
                )}
              </div>

              <div className="mt-1.5 flex items-baseline justify-between gap-1">
                <span className="font-mono text-sm font-bold text-white tabular-nums">
                  {st.valueText}
                </span>
                {idx < pipelineSteps.length - 1 && (
                  <ArrowRight className="hidden h-3.5 w-3.5 shrink-0 text-slate-600 transition group-hover:text-indigo-400 md:block" />
                )}
              </div>

              <div className="mt-1 truncate font-mono text-[11px] text-slate-400" title={st.formulaText}>
                {st.formulaText}
              </div>
            </button>
          );
        })}
      </div>
    </div>
  );
}
