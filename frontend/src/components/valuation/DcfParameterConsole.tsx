"use client";

import React from "react";
import {
  AlertCircle,
  BookmarkCheck,
  CheckCircle2,
  Minus,
  Plus,
  RotateCcw,
} from "lucide-react";
import { DCFInputs, DCFResult, formatMoney } from "@/lib/api";
import { formatSignedDelta, FundamentalsResponse, PipelineStepId } from "./types";

interface DcfParameterConsoleProps {
  meta: FundamentalsResponse;
  inputs: DCFInputs;
  result: DCFResult | null;
  activeStep: PipelineStepId;
  onFocusStep: (step: PipelineStepId) => void;
  onUpdateField: <K extends keyof DCFInputs>(key: K, val: DCFInputs[K]) => void;
  onUpdateFields: (patch: Partial<DCFInputs>) => void;
  onResetDefaults: () => void;
  notes: string;
  onChangeNotes: (val: string) => void;
  syncToWatchlist: boolean;
  onChangeSyncToWatchlist: (val: boolean) => void;
  onSaveSnapshot: () => void;
  savedBanner: boolean;
}

export default function DcfParameterConsole({
  meta,
  inputs,
  result,
  activeStep,
  onFocusStep,
  onUpdateField,
  onUpdateFields,
  onResetDefaults,
  notes,
  onChangeNotes,
  syncToWatchlist,
  onChangeSyncToWatchlist,
  onSaveSnapshot,
  savedBanner,
}: DcfParameterConsoleProps) {
  const impacts = result?.parameter_impacts;
  const totalYears = Math.max(1, inputs.stage1_years + inputs.stage2_years);
  const erpPct =
    meta.equity_risk_premium_pct ??
    Number((meta.suggested_wacc * 100 - meta.macro_rf_pct).toFixed(2));

  const fcffSliderMax = Math.max(
    100,
    Math.ceil(Math.max(meta.defaults.base_fcff_yi, inputs.base_fcff_yi, 50) * 2.2)
  );
  const fcffSliderStep = fcffSliderMax > 1000 ? 5 : fcffSliderMax > 200 ? 1 : 0.5;

  // Compute preview growth rates across explicit horizon
  const previewRates: Array<{ yr: number; rate: number; isStage1: boolean }> = [];
  for (let yr = 1; yr <= totalYears; yr++) {
    if (yr <= inputs.stage1_years) {
      previewRates.push({ yr, rate: inputs.growth_stage1, isStage1: true });
    } else {
      const step = (yr - inputs.stage1_years) / Math.max(1, inputs.stage2_years);
      const r = inputs.growth_stage1 + (inputs.growth_stage2 - inputs.growth_stage1) * step;
      previewRates.push({ yr, rate: r, isStage1: false });
    }
  }
  const maxAbsRate = Math.max(0.01, ...previewRates.map((p) => Math.max(0, p.rate)));

  const cardCls = (matchSteps: PipelineStepId[]) =>
    `space-y-2.5 rounded-xl border p-3.5 transition ${
      matchSteps.includes(activeStep)
        ? "border-indigo-500/70 bg-slate-900/90 ring-1 ring-indigo-500/30"
        : "border-slate-800 bg-slate-900/75 hover:border-slate-700"
    }`;

  return (
    <div className="space-y-3 lg:col-span-5">
      {/* Console Top Header */}
      <div className="flex items-center justify-between px-0.5">
        <div>
          <h3 className="text-sm font-semibold text-white">分步可解释参数控制台</h3>
          <p className="text-[11px] text-slate-400">
            按估值流水线分组 · 实时显示每个参数的作用方向与每股价值边际弹性
          </p>
        </div>
        <button
          type="button"
          onClick={onResetDefaults}
          className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1 text-[11px] text-slate-300 transition hover:border-indigo-500/50 hover:text-white"
          title="将所有参数一键还原为当前财报与宏观利率建议初值"
        >
          <RotateCcw className="h-3 w-3" />
          恢复默认假设
        </button>
      </div>

      {/* Group 1: Cash Flow Baseline FCFF₀ */}
      <div
        id="dcf-param-group-1"
        onClick={() => onFocusStep(1)}
        className={cardCls([1])}
      >
        <div className="flex items-center justify-between gap-2">
          <span className="text-xs font-semibold text-white">① 现金流起点 (FCFF₀)</span>
          <span className="rounded bg-indigo-500/15 px-1.5 py-0.5 font-mono text-[10px] text-indigo-300">
            ↑ 正向线性地基
          </span>
        </div>
        <p className="text-[11px] leading-relaxed text-slate-400">
          企业每年扣除维持性资本开支后可自由分给全体出资人的真实现金起点。作为复利推演地基，FCFF₀ 变动会等比例放大显性期与永续终值。
        </p>

        {meta.fcff_presets && meta.fcff_presets.length > 0 && (
          <div className="grid grid-cols-3 gap-1.5">
            {meta.fcff_presets.map((preset) => {
              const active = Math.abs(inputs.base_fcff_yi - preset.value_yi) < 0.05;
              return (
                <button
                  key={preset.id}
                  type="button"
                  title={preset.desc}
                  onClick={(e) => {
                    e.stopPropagation();
                    onFocusStep(1);
                    onUpdateField("base_fcff_yi", preset.value_yi);
                  }}
                  className={`flex flex-col items-start rounded-lg border p-2 text-left transition ${
                    active
                      ? "border-indigo-500 bg-indigo-500/20 text-white"
                      : "border-slate-800 bg-slate-950/70 text-slate-300 hover:border-slate-700 hover:text-white"
                  }`}
                >
                  <div className="flex w-full items-center justify-between gap-1">
                    <span className="truncate text-[10px] font-medium text-slate-300">
                      {preset.label}
                    </span>
                    {preset.recommended && (
                      <span className="shrink-0 rounded bg-emerald-500/20 px-1 text-[9px] font-medium text-emerald-300">
                        推荐
                      </span>
                    )}
                  </div>
                  <span className="mt-0.5 font-mono text-xs font-bold tabular-nums">
                    {formatMoney(preset.value_yi, 2)} 亿
                  </span>
                  {preset.formula && (
                    <span
                      className="mt-0.5 w-full truncate font-mono text-[10px] text-slate-400"
                      title={preset.formula}
                    >
                      {preset.formula}
                    </span>
                  )}
                </button>
              );
            })}
          </div>
        )}

        <div className="pt-0.5 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-1">
            <span className="text-slate-300">基准自由现金流 FCFF₀ (亿)</span>
            {impacts && (
              <span className="font-mono text-[11px] text-indigo-300">
                每 +10% → IV {formatSignedDelta(impacts.fcff_plus_10pct_iv_delta)} {meta.currency}
              </span>
            )}
          </div>
          <div className="mt-1.5 flex items-center gap-2.5">
            <input
              type="range"
              min={0}
              max={fcffSliderMax}
              step={fcffSliderStep}
              value={Math.min(fcffSliderMax, Math.max(0, inputs.base_fcff_yi))}
              onChange={(e) => onUpdateField("base_fcff_yi", Number(e.target.value))}
              className="h-1.5 w-full cursor-pointer accent-indigo-500"
            />
            <input
              type="number"
              step="0.1"
              value={inputs.base_fcff_yi}
              onChange={(e) => onUpdateField("base_fcff_yi", Number(e.target.value) || 0)}
              className="w-24 shrink-0 rounded-lg border border-slate-700 bg-slate-950 px-2 py-1 text-right font-mono text-xs text-slate-100 focus:border-indigo-500 focus:outline-none"
            />
          </div>
        </div>
      </div>

      {/* Group 2: Two-Stage Growth Trajectory & Open Stage Years */}
      <div
        id="dcf-param-group-2"
        onClick={() => onFocusStep(2)}
        className={cardCls([2])}
      >
        <div className="flex items-center justify-between gap-2">
          <span className="text-xs font-semibold text-white">
            ② 两阶段显性增长路径 (共 {totalYears} 年)
          </span>
          <span className="rounded bg-indigo-500/15 px-1.5 py-0.5 font-mono text-[10px] text-indigo-300">
            ↑ 复利增长 + 线性退坡
          </span>
        </div>
        <p className="text-[11px] leading-relaxed text-slate-400">
          第一阶段反映竞争优势红利期的高确定性增长；第二阶段为竞争趋稳过渡期，增速从 g₁ <strong>逐年线性退坡</strong>至期末目标增速 g₂（而非断崖跳变）。
        </p>

        {/* Open Stage Years Controls */}
        <div className="grid grid-cols-2 gap-2.5 rounded-lg border border-slate-800/90 bg-slate-950/60 p-2.5 text-xs">
          <div>
            <span className="text-[11px] text-slate-400">第一阶段年限 N₁ (1~15年)</span>
            <div className="mt-1 flex items-center gap-1.5">
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  onUpdateField("stage1_years", Math.max(1, inputs.stage1_years - 1));
                }}
                className="flex h-7 w-7 items-center justify-center rounded border border-slate-700 bg-slate-900 text-slate-300 hover:border-indigo-500 hover:text-white"
              >
                <Minus className="h-3 w-3" />
              </button>
              <input
                type="number"
                min={1}
                max={15}
                value={inputs.stage1_years}
                onChange={(e) =>
                  onUpdateField(
                    "stage1_years",
                    Math.min(15, Math.max(1, Math.round(Number(e.target.value) || 1)))
                  )
                }
                className="w-full rounded border border-slate-700 bg-slate-950 py-1 text-center font-mono text-xs text-white"
              />
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  onUpdateField("stage1_years", Math.min(15, inputs.stage1_years + 1));
                }}
                className="flex h-7 w-7 items-center justify-center rounded border border-slate-700 bg-slate-900 text-slate-300 hover:border-indigo-500 hover:text-white"
              >
                <Plus className="h-3 w-3" />
              </button>
            </div>
          </div>

          <div>
            <span className="text-[11px] text-slate-400">第二阶段年限 N₂ (0~15年)</span>
            <div className="mt-1 flex items-center gap-1.5">
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  onUpdateField("stage2_years", Math.max(0, inputs.stage2_years - 1));
                }}
                className="flex h-7 w-7 items-center justify-center rounded border border-slate-700 bg-slate-900 text-slate-300 hover:border-indigo-500 hover:text-white"
              >
                <Minus className="h-3 w-3" />
              </button>
              <input
                type="number"
                min={0}
                max={15}
                value={inputs.stage2_years}
                onChange={(e) =>
                  onUpdateField(
                    "stage2_years",
                    Math.min(15, Math.max(0, Math.round(Number(e.target.value) || 0)))
                  )
                }
                className="w-full rounded border border-slate-700 bg-slate-950 py-1 text-center font-mono text-xs text-white"
              />
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  onUpdateField("stage2_years", Math.min(15, inputs.stage2_years + 1));
                }}
                className="flex h-7 w-7 items-center justify-center rounded border border-slate-700 bg-slate-900 text-slate-300 hover:border-indigo-500 hover:text-white"
              >
                <Plus className="h-3 w-3" />
              </button>
            </div>
          </div>
        </div>

        {/* Stage 1 Growth Slider */}
        <div className="text-xs">
          <div className="flex flex-wrap items-center justify-between gap-1">
            <span className="text-slate-300">
              第一阶段 ({inputs.stage1_years}年) 复合增速 g₁
              <span className="ml-1.5 font-mono text-[10px] text-slate-400">
                (历史CAGR {(meta.historical_fcff_cagr * 100).toFixed(1)}%)
              </span>
            </span>
            <span className="font-mono">
              <strong className="text-indigo-300">{(inputs.growth_stage1 * 100).toFixed(2)}%</strong>
              {impacts && (
                <span className="ml-1.5 text-[10px] text-slate-400">
                  (每+1% → {formatSignedDelta(impacts.g1_plus_1pct_iv_delta)})
                </span>
              )}
            </span>
          </div>
          <input
            type="range"
            min={-0.05}
            max={0.35}
            step={0.005}
            value={inputs.growth_stage1}
            onChange={(e) => onUpdateField("growth_stage1", Number(e.target.value))}
            className="mt-1 h-1.5 w-full cursor-pointer accent-indigo-500"
          />
        </div>

        {/* Stage 2 Growth Slider */}
        <div className={`text-xs ${inputs.stage2_years === 0 ? "opacity-50" : ""}`}>
          <div className="flex flex-wrap items-center justify-between gap-1">
            <span className="text-slate-300">
              {inputs.stage2_years > 0
                ? `第二阶段期末 (第${totalYears}年) 目标增速 g₂`
                : "第二阶段过渡期已设为 0 年（直接进入永续期）"}
            </span>
            <span className="font-mono">
              <strong className="text-indigo-300">{(inputs.growth_stage2 * 100).toFixed(2)}%</strong>
              {impacts && inputs.stage2_years > 0 && (
                <span className="ml-1.5 text-[10px] text-slate-400">
                  (每+1% → {formatSignedDelta(impacts.g2_plus_1pct_iv_delta)})
                </span>
              )}
            </span>
          </div>
          <input
            type="range"
            min={0.0}
            max={0.2}
            step={0.005}
            disabled={inputs.stage2_years === 0}
            value={inputs.growth_stage2}
            onChange={(e) => onUpdateField("growth_stage2", Number(e.target.value))}
            className="mt-1 h-1.5 w-full cursor-pointer accent-indigo-500 disabled:cursor-not-allowed"
          />
        </div>

        {/* Visual Fade Trajectory Preview */}
        <div className="border-t border-slate-800/80 pt-2">
          <div className="mb-1 flex items-center justify-between text-[11px] text-slate-400">
            <span>显性期逐年增速轨迹预览 (Y1 → Y{totalYears})</span>
            <span className="font-mono text-[10px]">
              靛蓝=阶段一 · 青绿=阶段二线性退坡
            </span>
          </div>
          <div
            className="grid h-12 items-end gap-1 pt-2"
            style={{
              gridTemplateColumns: `repeat(${previewRates.length}, minmax(0, 1fr))`,
            }}
          >
            {previewRates.map((p) => {
              const hPct = Math.max(14, Math.round((Math.max(0, p.rate) / maxAbsRate) * 100));
              return (
                <div
                  key={p.yr}
                  className="flex h-full flex-col items-center justify-end gap-0.5"
                  title={`第 ${p.yr} 年预测增速: ${(p.rate * 100).toFixed(2)}%`}
                >
                  <div
                    className={`w-full rounded-t transition-all ${
                      p.isStage1 ? "bg-indigo-500/85" : "bg-emerald-500/75"
                    }`}
                    style={{ height: `${hPct}%` }}
                  />
                  {previewRates.length <= 15 && (
                    <span className="font-mono text-[9px] text-slate-400">
                      {(p.rate * 100).toFixed(0)}%
                    </span>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      </div>

      {/* Group 3: Discount Rate WACC & Terminal Growth */}
      <div
        id="dcf-param-group-3"
        onClick={() => onFocusStep(3)}
        className={cardCls([3])}
      >
        <div className="flex items-center justify-between gap-2">
          <span className="text-xs font-semibold text-white">③ 折现率 WACC & 永续增长率 g</span>
          <span className="rounded bg-amber-500/15 px-1.5 py-0.5 font-mono text-[10px] text-amber-300">
            核心分母 · 高敏感
          </span>
        </div>

        {/* Macro WACC Formula Breakdown */}
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800/90 bg-slate-950/60 px-2.5 py-2 text-[11px]">
          <div className="font-mono text-slate-300">
            宏观锚{" "}
            <strong className="text-indigo-300">{(meta.suggested_wacc * 100).toFixed(2)}%</strong> =
            无风险 Rf <span className="text-slate-200">{meta.macro_rf_pct}%</span> + 风险溢价 ERP{" "}
            <span className="text-slate-200">{erpPct.toFixed(2)}%</span>
          </div>
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              onUpdateField("wacc", meta.suggested_wacc);
            }}
            className="rounded bg-indigo-500/15 px-2 py-0.5 text-[10px] font-medium text-indigo-300 hover:bg-indigo-500/25"
          >
            代入建议 WACC
          </button>
        </div>

        {/* WACC Slider */}
        <div className="text-xs">
          <div className="flex flex-wrap items-center justify-between gap-1">
            <span className="text-slate-300">
              加权资本成本 (折现率 WACC){" "}
              <span className="text-[10px] text-slate-400">↓ 要求回报越高，现值越低</span>
            </span>
            <span className="font-mono">
              <strong className="text-indigo-300">{(inputs.wacc * 100).toFixed(2)}%</strong>
              {impacts && (
                <span className="ml-1.5 text-[10px] text-slate-400">
                  (每+0.5% → {formatSignedDelta(impacts.wacc_plus_50bp_iv_delta)})
                </span>
              )}
            </span>
          </div>
          <input
            type="range"
            min={0.05}
            max={0.16}
            step={0.0025}
            value={inputs.wacc}
            onChange={(e) => onUpdateField("wacc", Number(e.target.value))}
            className="mt-1 h-1.5 w-full cursor-pointer accent-indigo-500"
          />
        </div>

        {/* Terminal Growth Slider */}
        <div className="text-xs">
          <div className="flex flex-wrap items-center justify-between gap-1">
            <span className="text-slate-300">
              永续增长率 (Terminal g){" "}
              <span className="text-[10px] text-slate-400">↑ 锚定长期通胀~GDP (2%~3%)</span>
            </span>
            <span className="font-mono">
              <strong className="text-indigo-300">
                {(inputs.terminal_growth * 100).toFixed(2)}%
              </strong>
              {impacts && (
                <span className="ml-1.5 text-[10px] text-slate-400">
                  (每+0.5% → {formatSignedDelta(impacts.g_term_plus_50bp_iv_delta)})
                </span>
              )}
            </span>
          </div>
          <input
            type="range"
            min={0.0}
            max={0.045}
            step={0.0025}
            value={inputs.terminal_growth}
            onChange={(e) => onUpdateField("terminal_growth", Number(e.target.value))}
            className="mt-1 h-1.5 w-full cursor-pointer accent-indigo-500"
          />
        </div>

        {result?.wacc_clamped && result.effective_wacc !== undefined && (
          <div className="flex items-start gap-1.5 rounded-lg border border-red-500/40 bg-red-950/30 px-2.5 py-1.5 text-[11px] text-red-300">
            <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            <span>
              永续模型分母保护：当前 WACC ≤ g + 0.50%，引擎已自动按实际生效折现率{" "}
              <strong className="font-mono">{(result.effective_wacc * 100).toFixed(2)}%</strong>{" "}
              计算以防终值发散。
            </span>
          </div>
        )}
      </div>

      {/* Group 4 & 5: Equity Bridge Balance Sheet Items & Margin of Safety */}
      <div
        id="dcf-param-group-4"
        onClick={() => onFocusStep(4)}
        className={cardCls([4, 5])}
      >
        <div className="flex items-center justify-between gap-2">
          <span className="text-xs font-semibold text-white">④ 股权桥接项 & ⑤ 安全边际</span>
          <span className="rounded bg-emerald-500/15 px-1.5 py-0.5 font-mono text-[10px] text-emerald-300">
            资产负债表精确勾稽
          </span>
        </div>
        <p className="text-[11px] leading-relaxed text-slate-400">
          从企业经营价值 EV 加回账面现金，扣除有息债务与合并报表中<strong>少数股东权益</strong>，得到归属普通股股东总价值，再除以总股本并打安全边际折扣。
        </p>

        <div className="grid grid-cols-2 gap-2.5 text-xs">
          <label className="block">
            <span className="text-[11px] text-slate-400">+ 广义现金及等价物 (亿)</span>
            <input
              type="number"
              step="1"
              value={inputs.cash_and_equiv_yi}
              onChange={(e) => onUpdateField("cash_and_equiv_yi", Number(e.target.value) || 0)}
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-slate-100 focus:border-indigo-500 focus:outline-none"
            />
          </label>

          <label className="block">
            <span className="text-[11px] text-slate-400">- 有息负债合计 (亿)</span>
            <input
              type="number"
              step="1"
              value={inputs.total_debt_yi}
              onChange={(e) => onUpdateField("total_debt_yi", Number(e.target.value) || 0)}
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-slate-100 focus:border-indigo-500 focus:outline-none"
            />
          </label>

          <label
            className="block"
            title="合并报表中归属于非全资子公司少数股东的净资产份额，不属于上市公司母公司普通股股东，桥接时需扣除"
          >
            <span className="text-[11px] text-slate-400">- 少数股东权益 (亿)</span>
            <input
              type="number"
              step="1"
              value={inputs.minority_interest_yi}
              onChange={(e) => onUpdateField("minority_interest_yi", Number(e.target.value) || 0)}
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-slate-100 focus:border-indigo-500 focus:outline-none"
            />
          </label>

          <label className="block">
            <span className="text-[11px] text-slate-400">÷ 总摊薄股本 (亿股)</span>
            <input
              type="number"
              step="0.01"
              min="0.01"
              value={inputs.shares_outstanding_yi}
              onChange={(e) =>
                onUpdateField("shares_outstanding_yi", Math.max(0.01, Number(e.target.value) || 0.01))
              }
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-slate-100 focus:border-indigo-500 focus:outline-none"
            />
          </label>
        </div>

        <div
          className="border-t border-slate-800/80 pt-2 text-xs"
          onClick={(e) => {
            e.stopPropagation();
            onFocusStep(5);
          }}
        >
          <div className="flex justify-between">
            <span className="text-slate-300">
              ⑤ 安全边际折扣率 (Margin of Safety){" "}
              <span className="text-[10px] text-slate-400">容错缓冲垫</span>
            </span>
            <span className="font-mono font-semibold text-emerald-300">
              {(inputs.margin_of_safety * 100).toFixed(0)}% (即{" "}
              {((1 - inputs.margin_of_safety) * 100).toFixed(0)} 折买点)
            </span>
          </div>
          <input
            type="range"
            min={0.05}
            max={0.5}
            step={0.05}
            value={inputs.margin_of_safety}
            onChange={(e) => onUpdateFields({ margin_of_safety: Number(e.target.value) })}
            className="mt-1 h-1.5 w-full cursor-pointer accent-emerald-500"
          />
        </div>

        {/* Save Snapshot & Sync to Watchlist */}
        <div className="space-y-2 border-t border-slate-800 pt-2.5">
          <input
            type="text"
            value={notes}
            onChange={(e) => onChangeNotes(e.target.value)}
            placeholder="投资逻辑备注（如：保守假设未来5年增速10%，75折击球区）"
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-slate-200 focus:border-indigo-500 focus:outline-none"
          />
          <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-300">
            <input
              type="checkbox"
              checked={syncToWatchlist}
              onChange={(e) => onChangeSyncToWatchlist(e.target.checked)}
              className="rounded border-slate-700 bg-slate-900 text-emerald-500"
            />
            设为当前标的看板激活锚点（统一驱动 K 线内在价值线与自选买点标识）
          </label>
          <button
            type="button"
            onClick={onSaveSnapshot}
            className="flex w-full items-center justify-center gap-2 rounded-lg bg-emerald-600 py-2 text-xs font-semibold text-white transition hover:bg-emerald-500"
          >
            <BookmarkCheck className="h-4 w-4" />
            {syncToWatchlist
              ? "保存估值快照并设为看板锚点"
              : "仅归档保存估值快照（保持原锚点不变）"}
          </button>
          {savedBanner && (
            <div className="flex items-center gap-1.5 text-xs text-emerald-400">
              <CheckCircle2 className="h-3.5 w-3.5" />
              {syncToWatchlist
                ? "已归档快照并同步更新看盘 K 线理想买点线！"
                : "已归档保存估值快照！"}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
