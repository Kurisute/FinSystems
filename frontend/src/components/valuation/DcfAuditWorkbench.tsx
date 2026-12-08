"use client";

import React, { useState } from "react";
import { AlertTriangle, CheckCircle2, ShieldAlert } from "lucide-react";
import { DCFInputs, DCFResult, formatMoney } from "@/lib/api";
import { AuditTabId, FundamentalsResponse, PipelineStepId } from "./types";

interface DcfAuditWorkbenchProps {
  meta: FundamentalsResponse;
  inputs: DCFInputs;
  result: DCFResult;
  activeTab: AuditTabId;
  onSelectTab: (tab: AuditTabId) => void;
  onApplyWaccAndGrowth: (wacc: number, terminalGrowth: number) => void;
  onFocusStep: (step: PipelineStepId) => void;
}

type CheckLevel = "PASS" | "WARN" | "ALERT";

interface SanityCheckCard {
  id: string;
  title: string;
  metric: string;
  level: CheckLevel;
  desc: string;
  targetTab: AuditTabId;
  targetStep: PipelineStepId;
}

export default function DcfAuditWorkbench({
  meta,
  inputs,
  result,
  activeTab,
  onSelectTab,
  onApplyWaccAndGrowth,
  onFocusStep,
}: DcfAuditWorkbenchProps) {
  const [matrixShowUpside, setMatrixShowUpside] = useState(false);

  const latestReport =
    meta.financials.length > 0 ? meta.financials[meta.financials.length - 1] : null;
  const latestNi = latestReport?.net_income ?? 0;
  const totalYears =
    result.explicit_years ?? Math.max(1, inputs.stage1_years + inputs.stage2_years);
  const effWacc = result.effective_wacc ?? Math.max(inputs.wacc, inputs.terminal_growth + 0.005);
  const finalFcff =
    result.final_explicit_fcff_yi ??
    (result.projected_cash_flows.length > 0
      ? result.projected_cash_flows[result.projected_cash_flows.length - 1].fcff_yi
      : inputs.base_fcff_yi);
  const expansionMult =
    result.fcff_expansion_multiple ??
    (inputs.base_fcff_yi > 0 ? finalFcff / inputs.base_fcff_yi : 0);
  const termFcfNext = result.terminal_fcf_yi ?? finalFcff * (1 + inputs.terminal_growth);
  const tvUndiscounted =
    result.terminal_value_yi ?? termFcfNext / Math.max(0.005, effWacc - inputs.terminal_growth);
  const termDf = result.terminal_discount_factor ?? 1 / Math.pow(1 + effWacc, totalYears);
  const exitMultiple =
    result.implied_exit_multiple ?? (finalFcff > 0 ? tvUndiscounted / finalFcff : 0);
  const explicitWeight = Math.max(0, 100 - result.terminal_value_weight_pct);

  // Visual price coordinate ruler percentages
  const maxRulerVal =
    Math.max(
      result.current_price || 0,
      result.intrinsic_value_per_share || 0,
      result.margin_of_safety_price || 0,
      1
    ) * 1.15;
  const rulerPct = (v: number) => Math.min(96, Math.max(3, (v / maxRulerVal) * 100));

  // Build 5 automatic intermediate sanity checkpoints
  const fcffToNi = latestNi > 0 ? inputs.base_fcff_yi / latestNi : null;
  const revG = result.implied_reverse_dcf_growth;

  const sanityChecks: SanityCheckCard[] = [
    {
      id: "fcff_quality",
      title: "Check 1 · 起点净现比",
      metric:
        fcffToNi !== null
          ? `FCFF₀ / 归母净利 = ${fcffToNi.toFixed(2)}x`
          : `FCFF₀ = ${formatMoney(inputs.base_fcff_yi, 1)} 亿`,
      level:
        fcffToNi === null
          ? "PASS"
          : fcffToNi >= 0.6 && fcffToNi <= 1.35
          ? "PASS"
          : "WARN",
      desc:
        fcffToNi !== null && (fcffToNi < 0.6 || fcffToNi > 1.35)
          ? "偏离 0.6x~1.35x 常规区间，建议核对预收款跨期或资本开支波动"
          : "现金流起点与经审计归母净利匹配健康",
      targetTab: "yearly",
      targetStep: 1,
    },
    {
      id: "terminal_scale",
      title: `Check 2 · ${totalYears}年终局体量`,
      metric: `Y${totalYears} FCFF = ${formatMoney(finalFcff, 1)}亿 (${expansionMult.toFixed(2)}x)`,
      level: expansionMult <= 3.5 ? "PASS" : expansionMult <= 5.5 ? "WARN" : "ALERT",
      desc:
        expansionMult <= 3.5
          ? `${totalYears}年后自由现金流扩张为基准年 ${expansionMult.toFixed(2)} 倍，体量温和可验证`
          : `假设 ${totalYears} 年后现金流扩张 ${expansionMult.toFixed(2)} 倍，请核验行业空间上限`,
      targetTab: "yearly",
      targetStep: 2,
    },
    {
      id: "tv_weight",
      title: "Check 3 · 永续终值依赖度",
      metric: `PV(终值) / EV = ${result.terminal_value_weight_pct.toFixed(1)}%`,
      level:
        result.terminal_value_weight_pct <= 72
          ? "PASS"
          : result.terminal_value_weight_pct <= 82
          ? "WARN"
          : "ALERT",
      desc:
        result.terminal_value_weight_pct <= 72
          ? `显性期贡献 ${explicitWeight.toFixed(1)}% 价值，近端现金流支撑扎实`
          : "超七成企业价值建立在远期永续假设上，建议适当加大安全边际",
      targetTab: "yearly",
      targetStep: 3,
    },
    {
      id: "exit_multiple",
      title: "Check 4 · 隐含终值退出倍数",
      metric: `TV_${totalYears} / FCFF_${totalYears} = ${exitMultiple.toFixed(1)}x`,
      level: result.wacc_clamped
        ? "ALERT"
        : exitMultiple <= 25
        ? "PASS"
        : "WARN",
      desc: result.wacc_clamped
        ? `已触发 WACC≥g+0.5% 分母保护 (按 ${(effWacc * 100).toFixed(2)}% 计)`
        : `相当于假设第 ${totalYears} 年末按 ${exitMultiple.toFixed(1)} 倍 P/FCF 估值倍数永续退出`,
      targetTab: "yearly",
      targetStep: 3,
    },
    {
      id: "reverse_gap",
      title: "Check 5 · 市场预期温差",
      metric:
        revG !== null
          ? `假设 g₁ ${(inputs.growth_stage1 * 100).toFixed(1)}% vs 隐含 ${(revG * 100).toFixed(1)}%`
          : `假设 g₁ ${(inputs.growth_stage1 * 100).toFixed(1)}% vs 历史 ${(meta.historical_fcff_cagr * 100).toFixed(1)}%`,
      level:
        inputs.growth_stage1 <= Math.max(meta.historical_fcff_cagr + 0.03, 0.12)
          ? "PASS"
          : "WARN",
      desc: `历史真实 FCFF 复合增速 ${(meta.historical_fcff_cagr * 100).toFixed(1)}%（反向推导约定 g₂ = 0.7×g₁）`,
      targetTab: "bridge",
      targetStep: 2,
    },
  ];

  const maxProjectedFcff = Math.max(
    1,
    ...result.projected_cash_flows.map((r) => Math.max(r.fcff_yi, r.pv_yi))
  );
  const sumNominalFcff = result.projected_cash_flows.reduce((acc, r) => acc + r.fcff_yi, 0);

  const currentMarketCapYi =
    meta.market_cap_yi > 0
      ? meta.market_cap_yi
      : result.current_price * inputs.shares_outstanding_yi;
  const impliedPe = latestNi > 0 ? result.equity_value_yi / latestNi : null;
  const impliedPfcf =
    inputs.base_fcff_yi > 0 ? result.equity_value_yi / inputs.base_fcff_yi : null;
  const currentPfcf =
    inputs.base_fcff_yi > 0 && currentMarketCapYi > 0
      ? currentMarketCapYi / inputs.base_fcff_yi
      : null;

  return (
    <div className="space-y-3.5 lg:col-span-7">
      {/* Top Verdict Cards + Visual Valuation Coordinate Ruler */}
      <div className="space-y-3 rounded-xl border border-slate-800 bg-slate-900/75 p-4">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <div className="rounded-xl border border-indigo-500/40 bg-indigo-950/25 p-3.5">
            <div className="text-xs text-indigo-300">每股理想内在价值 (IV)</div>
            <div className="mt-1 font-mono text-2xl font-bold text-white tabular-nums">
              {formatMoney(result.intrinsic_value_per_share)}{" "}
              <span className="text-xs font-normal text-slate-400">{meta.currency}</span>
            </div>
            <div className="mt-1 text-xs text-slate-400">
              较现价潜在空间:{" "}
              <strong
                className={result.upside_pct >= 0 ? "text-red-400" : "text-emerald-400"}
              >
                {result.upside_pct >= 0 ? "+" : ""}
                {result.upside_pct}%
              </strong>
            </div>
          </div>

          <div className="rounded-xl border border-emerald-500/40 bg-emerald-950/20 p-3.5">
            <div className="text-xs text-emerald-300">
              安全边际理想买点 ({((1 - inputs.margin_of_safety) * 100).toFixed(0)}折)
            </div>
            <div className="mt-1 font-mono text-2xl font-bold text-emerald-300 tabular-nums">
              {formatMoney(result.margin_of_safety_price)}{" "}
              <span className="text-xs font-normal text-slate-400">{meta.currency}</span>
            </div>
            <div className="mt-1 text-xs text-slate-300">{result.verdict_label}</div>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-3.5">
            <div className="text-xs text-amber-300">反向 DCF (市场隐含增速 g₁)</div>
            <div className="mt-1 font-mono text-2xl font-bold text-amber-300 tabular-nums">
              {result.implied_reverse_dcf_growth !== null
                ? `${(result.implied_reverse_dcf_growth * 100).toFixed(1)}%`
                : "--"}
            </div>
            <div className="mt-1 text-[11px] text-slate-400">
              现价 {formatMoney(result.current_price)} 隐含的未来增速（对比历史{" "}
              {(meta.historical_fcff_cagr * 100).toFixed(1)}%）
            </div>
          </div>
        </div>

        {/* Visual Valuation Price Ruler */}
        {result.current_price > 0 && result.intrinsic_value_per_share > 0 && (
          <div className="rounded-lg border border-slate-800/90 bg-slate-950/60 px-3 py-2">
            <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400">
              <span>价格定位标尺（左侧绿色区间为安全边际击球区）</span>
              <div className="flex flex-wrap items-center gap-3 font-mono">
                <span className="text-emerald-300">
                  买点 {formatMoney(result.margin_of_safety_price)}
                </span>
                <span className="text-amber-300">
                  现价 {formatMoney(result.current_price)}
                </span>
                <span className="text-indigo-300">
                  内在价值 {formatMoney(result.intrinsic_value_per_share)}
                </span>
              </div>
            </div>
            <div className="relative h-6 w-full overflow-hidden rounded-md bg-slate-900">
              {/* Margin of safety hit zone */}
              <div
                className="absolute inset-y-0 left-0 bg-emerald-500/20"
                style={{ width: `${rulerPct(result.margin_of_safety_price)}%` }}
              />
              {/* Fair discount zone (MOS -> IV) */}
              <div
                className="absolute inset-y-0 bg-indigo-500/15"
                style={{
                  left: `${rulerPct(result.margin_of_safety_price)}%`,
                  width: `${Math.max(
                    0,
                    rulerPct(result.intrinsic_value_per_share) -
                      rulerPct(result.margin_of_safety_price)
                  )}%`,
                }}
              />
              {/* MOS marker */}
              <div
                className="absolute inset-y-0 w-0.5 bg-emerald-400"
                style={{ left: `${rulerPct(result.margin_of_safety_price)}%` }}
                title={`安全边际买点: ${formatMoney(result.margin_of_safety_price)}`}
              />
              {/* IV marker */}
              <div
                className="absolute inset-y-0 w-0.5 bg-indigo-400"
                style={{ left: `${rulerPct(result.intrinsic_value_per_share)}%` }}
                title={`每股内在价值: ${formatMoney(result.intrinsic_value_per_share)}`}
              />
              {/* Current Price marker */}
              <div
                className="absolute inset-y-0 w-1 bg-amber-400 shadow"
                style={{ left: `${rulerPct(result.current_price)}%` }}
                title={`当前市价: ${formatMoney(result.current_price)}`}
              />
            </div>
          </div>
        )}
      </div>

      {/* 5 Intermediate Sanity Checkpoints */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/75 p-3.5">
        <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
          <h4 className="text-xs font-semibold text-white">
            中间计算合理性核查 (5 Sanity Checkpoints)
          </h4>
          <span className="text-[11px] text-slate-400">
            点击任一核查卡可定位至对应参数组与验算明细
          </span>
        </div>
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 xl:grid-cols-3">
          {sanityChecks.map((chk) => {
            const badgeStyle =
              chk.level === "PASS"
                ? "bg-emerald-500/15 text-emerald-300 border-emerald-500/30"
                : chk.level === "WARN"
                ? "bg-amber-500/15 text-amber-300 border-amber-500/30"
                : "bg-red-500/15 text-red-300 border-red-500/40";
            const badgeText =
              chk.level === "PASS" ? "通过" : chk.level === "WARN" ? "关注" : "预警";
            return (
              <button
                key={chk.id}
                type="button"
                onClick={() => {
                  onFocusStep(chk.targetStep);
                  onSelectTab(chk.targetTab);
                }}
                className="flex flex-col justify-between rounded-lg border border-slate-800 bg-slate-950/60 p-2.5 text-left transition hover:border-indigo-500/50"
              >
                <div className="flex w-full items-center justify-between gap-1.5">
                  <span className="text-[11px] font-semibold text-slate-200">{chk.title}</span>
                  <span
                    className={`inline-flex shrink-0 items-center gap-0.5 rounded border px-1.5 py-0.5 font-mono text-[10px] font-medium ${badgeStyle}`}
                  >
                    {chk.level === "PASS" ? (
                      <CheckCircle2 className="h-2.5 w-2.5" />
                    ) : chk.level === "WARN" ? (
                      <AlertTriangle className="h-2.5 w-2.5" />
                    ) : (
                      <ShieldAlert className="h-2.5 w-2.5" />
                    )}
                    {badgeText}
                  </span>
                </div>
                <div className="mt-1 font-mono text-xs font-bold text-white tabular-nums">
                  {chk.metric}
                </div>
                <div className="mt-1 text-[11px] leading-snug text-slate-400">{chk.desc}</div>
              </button>
            );
          })}
        </div>
      </div>

      {/* 3-Tab White-Box Calculation Audit Workbench */}
      <div className="space-y-3 rounded-xl border border-slate-800 bg-slate-900/75 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-2.5">
          <div className="flex flex-wrap gap-1.5">
            {(
              [
                ["yearly", `① 逐年折现与终值核对表 (1~${totalYears}年)`],
                ["bridge", "② EV → 股东价值桥接核对单"],
                ["matrix", "③ 5×5 敏感性估值矩阵"],
              ] as Array<[AuditTabId, string]>
            ).map(([tabId, label]) => {
              const active = activeTab === tabId;
              return (
                <button
                  key={tabId}
                  type="button"
                  onClick={() => onSelectTab(tabId)}
                  className={`rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                    active
                      ? "bg-indigo-600 text-white"
                      : "border border-slate-800 bg-slate-950/70 text-slate-300 hover:border-slate-700 hover:text-white"
                  }`}
                >
                  {label}
                </button>
              );
            })}
          </div>
          <span className="font-mono text-[11px] text-slate-400">
            白盒公式展开 · 支持逐项手算验算
          </span>
        </div>

        {/* Tab 1: Year-by-Year Cash Flow Projection & Terminal Value Verification */}
        {activeTab === "yearly" && (
          <div className="space-y-3.5">
            {/* Dual Bar Chart: Nominal FCFF vs Discounted PV */}
            <div className="rounded-lg border border-slate-800/90 bg-slate-950/50 p-3">
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400">
                <span>
                  显性预测期名义自由现金流 FCFFₜ（浅色柱）vs 折现回今日现值 PVₜ（深色柱）
                </span>
                <span className="font-mono">
                  折现率 r = {(effWacc * 100).toFixed(2)}% · 单位: 亿
                </span>
              </div>
              <div
                className="grid h-28 items-end gap-1.5 border-b border-slate-800 px-1 pt-3"
                style={{
                  gridTemplateColumns: `repeat(${Math.max(
                    1,
                    result.projected_cash_flows.length
                  )}, minmax(0, 1fr))`,
                }}
              >
                {result.projected_cash_flows.map((row) => {
                  const hNominal = Math.max(
                    8,
                    Math.round((Math.max(0, row.fcff_yi) / maxProjectedFcff) * 100)
                  );
                  const hPv = Math.max(
                    5,
                    Math.round((Math.max(0, row.pv_yi) / maxProjectedFcff) * 100)
                  );
                  return (
                    <div
                      key={row.year_index}
                      className="flex h-full flex-col items-center justify-end gap-1"
                      title={`第 ${row.year_index} 年 (${row.stage}): 预测 FCFF = ${formatMoney(
                        row.fcff_yi,
                        2
                      )}亿, 折现因子 = ${row.discount_factor.toFixed(4)}, 现值 PV = ${formatMoney(
                        row.pv_yi,
                        2
                      )}亿`}
                    >
                      <div className="flex h-full w-full items-end justify-center gap-0.5">
                        <div
                          className="w-1/2 rounded-t bg-indigo-400/35"
                          style={{ height: `${hNominal}%` }}
                        />
                        <div
                          className="w-1/2 rounded-t bg-indigo-500"
                          style={{ height: `${hPv}%` }}
                        />
                      </div>
                      <span className="font-mono text-[10px] text-slate-400">
                        Y{row.year_index}
                      </span>
                    </div>
                  );
                })}
              </div>
            </div>

            {/* Detailed Year-by-Year Verification Table */}
            <div className="max-h-80 overflow-auto">
              <table className="w-full border-collapse text-left font-mono text-xs tabular-nums">
                <thead>
                  <tr className="border-b border-slate-800 text-slate-400">
                    <th className="py-1.5 pr-2">年份</th>
                    <th className="py-1.5 px-2">阶段说明</th>
                    <th className="py-1.5 px-2 text-right">当年增速 gₜ</th>
                    <th className="py-1.5 px-2 text-right">预测现金流 FCFFₜ</th>
                    <th className="py-1.5 px-2 text-right">折现因子 1/(1+r)ᵗ</th>
                    <th className="py-1.5 px-2 text-right text-indigo-300">当年现值 PVₜ</th>
                    <th className="py-1.5 pl-2 text-right">占 EV 比</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60">
                  {result.projected_cash_flows.map((row) => {
                    const evWeight =
                      row.ev_weight_pct ??
                      (result.enterprise_value_yi > 0
                        ? (row.pv_yi / result.enterprise_value_yi) * 100
                        : 0);
                    return (
                      <tr key={row.year_index} className="hover:bg-slate-800/30">
                        <td className="py-1.5 pr-2 font-semibold text-slate-200">
                          Y{row.year_index}
                        </td>
                        <td className="py-1.5 px-2 text-slate-400">
                          {row.fade_step
                            ? `过渡线性退坡 (${row.fade_step})`
                            : row.stage}
                        </td>
                        <td className="py-1.5 px-2 text-right text-slate-200">
                          {(row.growth_rate * 100).toFixed(2)}%
                        </td>
                        <td className="py-1.5 px-2 text-right text-slate-200">
                          {formatMoney(row.fcff_yi, 2)}
                        </td>
                        <td className="py-1.5 px-2 text-right text-slate-400">
                          {row.discount_factor.toFixed(4)}
                        </td>
                        <td className="py-1.5 px-2 text-right font-semibold text-indigo-300">
                          {formatMoney(row.pv_yi, 2)}
                        </td>
                        <td className="py-1.5 pl-2 text-right text-slate-400">
                          {evWeight.toFixed(1)}%
                        </td>
                      </tr>
                    );
                  })}
                  <tr className="border-t-2 border-slate-700 bg-slate-950/60 font-semibold text-white">
                    <td className="py-2 pr-2" colSpan={3}>
                      显性预测期 (Y1~Y{totalYears}) 现值合计 PV_explicit
                    </td>
                    <td className="py-2 px-2 text-right text-slate-300">
                      {formatMoney(sumNominalFcff, 1)} (名义累计)
                    </td>
                    <td className="py-2 px-2 text-right text-slate-500">--</td>
                    <td className="py-2 px-2 text-right text-indigo-300">
                      {formatMoney(result.pv_explicit_yi, 2)} 亿
                    </td>
                    <td className="py-2 pl-2 text-right text-slate-300">
                      {explicitWeight.toFixed(1)}%
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>

            {/* Gordon Growth Model Step-by-Step Terminal Value Box */}
            <div className="space-y-1.5 rounded-lg border border-indigo-500/30 bg-indigo-950/20 p-3 font-mono text-xs leading-relaxed text-slate-200">
              <div className="font-sans text-xs font-semibold text-indigo-300">
                永续终值 (Gordon Growth Model) 三步代入核对：
              </div>
              <div>
                1) 永续首年现金流 FCFF_{totalYears + 1} = Y{totalYears} 现金流 (
                {formatMoney(finalFcff, 2)}) × (1 + 永续g{" "}
                {(inputs.terminal_growth * 100).toFixed(2)}%) ={" "}
                <strong className="text-white">{formatMoney(termFcfNext, 2)} 亿</strong>
              </div>
              <div>
                2) 第 {totalYears} 年末未折现终值 TV_{totalYears} = {formatMoney(termFcfNext, 2)} ÷
                (WACC {(effWacc * 100).toFixed(2)}% - g{" "}
                {(inputs.terminal_growth * 100).toFixed(2)}%) ={" "}
                <strong className="text-white">{formatMoney(tvUndiscounted, 2)} 亿</strong>
                <span className="ml-2 text-slate-400">
                  [隐含退出倍数 TV_{totalYears}/FCFF_{totalYears} = {exitMultiple.toFixed(1)}x]
                </span>
              </div>
              <div>
                3) 折现回今日现值 PV(终值) = {formatMoney(tvUndiscounted, 2)} × 1/(1 +{" "}
                {(effWacc * 100).toFixed(2)}%)^{totalYears} ({termDf.toFixed(4)}) ={" "}
                <strong className="text-indigo-300">
                  {formatMoney(result.pv_terminal_yi, 2)} 亿
                </strong>
                <span className="ml-2 text-slate-400">
                  [占企业价值 EV {result.terminal_value_weight_pct.toFixed(1)}%]
                </span>
              </div>
            </div>
          </div>
        )}

        {/* Tab 2: EV -> Equity -> Per-Share IV Bridge & Valuation Multiples Check */}
        {activeTab === "bridge" && (
          <div className="space-y-3.5">
            <div className="divide-y divide-slate-800/70 rounded-lg border border-slate-800 bg-slate-950/50 font-mono text-xs">
              {[
                {
                  step: `+ 显性预测期现值 (PV 1~${totalYears}年)`,
                  val: `${formatMoney(result.pv_explicit_yi, 2)} 亿`,
                  note: `占企业经营价值 ${explicitWeight.toFixed(1)}%`,
                  highlight: false,
                },
                {
                  step: "+ 永续终值现值 (PV_terminal)",
                  val: `${formatMoney(result.pv_terminal_yi, 2)} 亿`,
                  note: `占企业经营价值 ${result.terminal_value_weight_pct.toFixed(1)}%`,
                  highlight: false,
                },
                {
                  step: "= 企业核心经营价值 (Enterprise Value, EV)",
                  val: `${formatMoney(result.enterprise_value_yi, 2)} 亿`,
                  note:
                    inputs.base_fcff_yi > 0
                      ? `隐含 EV / FCFF₀ = ${(result.enterprise_value_yi / inputs.base_fcff_yi).toFixed(1)}x`
                      : "显性期现值 + 永续终值现值",
                  highlight: true,
                },
                {
                  step: "+ 广义现金及等价物",
                  val: `+${formatMoney(inputs.cash_and_equiv_yi, 2)} 亿`,
                  note: "最新资产负债表自由现金储备",
                  highlight: false,
                },
                {
                  step: "- 有息负债合计",
                  val: `-${formatMoney(inputs.total_debt_yi, 2)} 亿`,
                  note: "长短期借款及应付债券债权人求偿权",
                  highlight: false,
                },
                {
                  step: "- 少数股东权益",
                  val: `-${formatMoney(inputs.minority_interest_yi, 2)} 亿`,
                  note: `净现金桥接调整合计 = ${
                    result.net_cash_adjustment_yi >= 0 ? "+" : ""
                  }${formatMoney(result.net_cash_adjustment_yi, 2)} 亿`,
                  highlight: false,
                },
                {
                  step: "= 普通股股东内在总价值 (Equity Value)",
                  val: `${formatMoney(result.equity_value_yi, 2)} 亿`,
                  note: `对比当前总市值 ${formatMoney(currentMarketCapYi, 1)} 亿`,
                  highlight: true,
                },
                {
                  step: `÷ 总摊薄股本 (${formatMoney(inputs.shares_outstanding_yi, 2)} 亿股)`,
                  val: `${formatMoney(result.intrinsic_value_per_share)} ${meta.currency}/股`,
                  note: "每股理想内在价值 (IV)",
                  highlight: true,
                },
                {
                  step: `× (1 - 安全边际折扣 ${(inputs.margin_of_safety * 100).toFixed(0)}%)`,
                  val: `${formatMoney(result.margin_of_safety_price)} ${meta.currency}/股`,
                  note: "最终同步至看盘 K 线与自选列表的击球买点",
                  highlight: true,
                },
              ].map((row) => (
                <div
                  key={row.step}
                  className={`flex flex-wrap items-center justify-between gap-2 px-3 py-2 ${
                    row.highlight ? "bg-indigo-950/20 font-semibold text-white" : "text-slate-300"
                  }`}
                >
                  <span>{row.step}</span>
                  <div className="text-right">
                    <span className={row.highlight ? "text-indigo-300" : "text-slate-100"}>
                      {row.val}
                    </span>
                    <span className="ml-3 font-sans text-[11px] font-normal text-slate-400">
                      {row.note}
                    </span>
                  </div>
                </div>
              ))}
            </div>

            {/* Cross-Check Multiples Strip */}
            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
              <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5 text-xs">
                <div className="text-[11px] text-slate-400">内在价值隐含 PE vs 当前 PE(TTM)</div>
                <div className="mt-1 font-mono font-semibold text-white">
                  {impliedPe !== null ? `${impliedPe.toFixed(1)}x` : "--"}{" "}
                  <span className="text-slate-400">vs 现价 {meta.pe_ttm || "--"}x</span>
                </div>
              </div>
              <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5 text-xs">
                <div className="text-[11px] text-slate-400">内在价值隐含 P/FCF₀ vs 当前静态 P/FCF₀</div>
                <div className="mt-1 font-mono font-semibold text-white">
                  {impliedPfcf !== null ? `${impliedPfcf.toFixed(1)}x` : "--"}{" "}
                  <span className="text-slate-400">
                    vs 现价 {currentPfcf !== null ? `${currentPfcf.toFixed(1)}x` : "--"}
                  </span>
                </div>
              </div>
              <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5 text-xs">
                <div className="text-[11px] text-slate-400">净现金占当前总市值垫底比例</div>
                <div className="mt-1 font-mono font-semibold text-emerald-300">
                  {currentMarketCapYi > 0
                    ? `${((result.net_cash_adjustment_yi / currentMarketCapYi) * 100).toFixed(1)}%`
                    : "--"}
                </div>
              </div>
            </div>
          </div>
        )}

        {/* Tab 3: Interactive 5x5 WACC x Terminal Growth Sensitivity Matrix */}
        {activeTab === "matrix" && (
          <div className="space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs text-slate-300">
                折现率 WACC (横轴) × 永续增长率 g (纵轴) ·{" "}
                <span className="text-slate-400">点击任意单元格即可代入该组假设</span>
              </span>
              <button
                type="button"
                onClick={() => setMatrixShowUpside((v) => !v)}
                className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1 font-mono text-[11px] text-slate-200 transition hover:border-indigo-500/50 hover:text-white"
              >
                {matrixShowUpside
                  ? `切换为: 每股内在价值 (${meta.currency})`
                  : "切换为: 较现价涨跌空间 (%)"}
              </button>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-center font-mono text-xs tabular-nums">
                <thead>
                  <tr>
                    <th className="border border-slate-800 bg-slate-950 p-2 text-slate-400">
                      g \ WACC
                    </th>
                    {result.sensitivity.wacc_axis.map((w) => (
                      <th
                        key={w}
                        className="border border-slate-800 bg-slate-950 p-2 text-slate-300"
                      >
                        {(w * 100).toFixed(2)}%
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {result.sensitivity.terminal_growth_axis.map((gVal, rIdx) => (
                    <tr key={gVal}>
                      <td className="border border-slate-800 bg-slate-950 p-2 font-semibold text-slate-300">
                        {(gVal * 100).toFixed(2)}%
                      </td>
                      {result.sensitivity.matrix[rIdx].map((cellVal, cIdx) => {
                        const wVal = result.sensitivity.wacc_axis[cIdx];
                        const isCenter = rIdx === 2 && cIdx === 2;
                        const cheap =
                          result.current_price > 0 && cellVal >= result.current_price * 1.15;
                        const expensive =
                          result.current_price > 0 && cellVal < result.current_price * 0.9;
                        const cellUpside =
                          result.current_price > 0
                            ? ((cellVal - result.current_price) / result.current_price) * 100
                            : 0;
                        return (
                          <td
                            key={cIdx}
                            onClick={() => onApplyWaccAndGrowth(wVal, gVal)}
                            title={`点击代入 WACC=${(wVal * 100).toFixed(2)}%, 永续g=${(
                              gVal * 100
                            ).toFixed(2)}%`}
                            className={`cursor-pointer border border-slate-800 p-2 transition hover:ring-1 hover:ring-indigo-400 ${
                              isCenter
                                ? "bg-indigo-500/25 font-bold text-white ring-2 ring-inset ring-indigo-400"
                                : cheap
                                ? "bg-emerald-500/15 text-emerald-300"
                                : expensive
                                ? "bg-red-500/10 text-red-300"
                                : "text-slate-200"
                            }`}
                          >
                            {matrixShowUpside
                              ? `${cellUpside >= 0 ? "+" : ""}${cellUpside.toFixed(1)}%`
                              : formatMoney(cellVal)}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
