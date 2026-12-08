"use client";

import React, { useCallback, useEffect, useState } from "react";
import { AlertTriangle, BookmarkCheck, Calculator, CheckCircle2, Info, Pin, RefreshCw, Search, ShieldCheck, Trash2 } from "lucide-react";
import { apiFetch, DCFInputs, DCFResult, FinancialYear, formatMoney } from "@/lib/api";
import { useSettings } from "@/lib/settings-context";

interface ValuationWorkspaceProps {
  initialSymbol: string;
}

interface FCFFPreset {
  id: string;
  label: string;
  value_yi: number;
  desc: string;
  recommended?: boolean;
}

interface CashAccrualAlert {
  triggered: boolean;
  direction: string;
  ocf_to_ni_ratio: number;
  message: string;
}

interface FundamentalsResponse {
  symbol: string;
  name: string;
  market: string;
  currency: string;
  current_price: number;
  pe_ttm: number;
  pb: number;
  market_cap_yi: number;
  is_estimated_baseline: boolean;
  data_source?: string;
  synced_at?: string;
  cache_ttl_hours?: number;
  latest_interim_text?: string;
  sync_warning?: string;
  cash_accrual_alert?: CashAccrualAlert | null;
  fcff_presets?: FCFFPreset[];
  macro_rf_pct: number;
  raw_macro_rf_pct?: number;
  rf_floor_applied?: boolean;
  suggested_wacc: number;
  historical_fcff_cagr: number;
  financials: FinancialYear[];
  defaults: DCFInputs;
}

interface SnapshotRecord {
  id: string;
  symbol: string;
  name: string;
  created_at: string;
  notes: string;
  is_active_anchor?: boolean;
  params?: Partial<DCFInputs>;
  result: {
    intrinsic_value_per_share: number;
    margin_of_safety_price: number;
    current_price: number;
    upside_pct: number;
    verdict_label: string;
  };
}

export default function ValuationWorkspace({ initialSymbol }: ValuationWorkspaceProps) {
  const { refreshWatchlist } = useSettings();
  const [symbolInput, setSymbolInput] = useState(initialSymbol || "600519.SH");
  const [meta, setMeta] = useState<FundamentalsResponse | null>(null);
  const [inputs, setInputs] = useState<DCFInputs>({
    base_fcff_yi: 750,
    shares_outstanding_yi: 12.52,
    cash_and_equiv_yi: 1900,
    total_debt_yi: 0,
    minority_interest_yi: 170,
    stage1_years: 5,
    growth_stage1: 0.1,
    stage2_years: 5,
    growth_stage2: 0.05,
    terminal_growth: 0.025,
    wacc: 0.08,
    margin_of_safety: 0.25,
  });
  const [result, setResult] = useState<DCFResult | null>(null);
  const [notes, setNotes] = useState("");
  const [syncToWatchlist, setSyncToWatchlist] = useState(true);
  const [onlyCurrentSymbolSnaps, setOnlyCurrentSymbolSnaps] = useState(false);
  const [savedBanner, setSavedBanner] = useState(false);
  const [snapshots, setSnapshots] = useState<SnapshotRecord[]>([]);
  const [loading, setLoading] = useState(false);
  const [syncingReport, setSyncingReport] = useState(false);

  const runCalculation = useCallback(
    async (
      sym: string,
      name: string,
      px: number,
      form: DCFInputs,
      saveSnapshot = false,
      noteText = "",
      syncWl = true
    ) => {
      const res = await apiFetch<{ valuation: DCFResult }>("/api/valuation/dcf", {
        method: "POST",
        body: JSON.stringify({
          symbol: sym,
          name,
          ...form,
          current_price: px,
          save_snapshot: saveSnapshot,
          sync_to_watchlist: syncWl,
          notes: noteText,
        }),
      });
      setResult(res.valuation);
      if (saveSnapshot) {
        setSavedBanner(true);
        setTimeout(() => setSavedBanner(false), 3500);
        const [snapRes] = await Promise.all([
          apiFetch<{ snapshots: SnapshotRecord[] }>("/api/valuation/snapshots"),
          refreshWatchlist(),
        ]);
        setSnapshots(snapRes.snapshots);
      }
    },
    [refreshWatchlist]
  );

  const loadFundamentals = useCallback(
    async (sym: string, forceRefresh = false, overrideParams?: Partial<DCFInputs>, overrideNotes?: string) => {
      if (forceRefresh) setSyncingReport(true);
      else setLoading(true);
      try {
        const endpoint = forceRefresh
          ? `/api/valuation/fundamentals/${encodeURIComponent(sym)}/sync`
          : `/api/valuation/fundamentals/${encodeURIComponent(sym)}`;
        const [fund, snapRes] = await Promise.all([
          apiFetch<FundamentalsResponse>(
            endpoint,
            forceRefresh ? { method: "POST" } : undefined
          ),
          apiFetch<{ snapshots: SnapshotRecord[] }>("/api/valuation/snapshots"),
        ]);
        const mergedInputs: DCFInputs = overrideParams
          ? {
              base_fcff_yi: overrideParams.base_fcff_yi ?? fund.defaults.base_fcff_yi,
              shares_outstanding_yi:
                overrideParams.shares_outstanding_yi ?? fund.defaults.shares_outstanding_yi,
              cash_and_equiv_yi:
                overrideParams.cash_and_equiv_yi ?? fund.defaults.cash_and_equiv_yi,
              total_debt_yi: overrideParams.total_debt_yi ?? fund.defaults.total_debt_yi,
              minority_interest_yi:
                overrideParams.minority_interest_yi ?? fund.defaults.minority_interest_yi,
              stage1_years: overrideParams.stage1_years ?? fund.defaults.stage1_years,
              growth_stage1: overrideParams.growth_stage1 ?? fund.defaults.growth_stage1,
              stage2_years: overrideParams.stage2_years ?? fund.defaults.stage2_years,
              growth_stage2: overrideParams.growth_stage2 ?? fund.defaults.growth_stage2,
              terminal_growth: overrideParams.terminal_growth ?? fund.defaults.terminal_growth,
              wacc: overrideParams.wacc ?? fund.defaults.wacc,
              margin_of_safety: overrideParams.margin_of_safety ?? fund.defaults.margin_of_safety,
            }
          : fund.defaults;

        setMeta(fund);
        setSymbolInput(fund.symbol);
        setInputs(mergedInputs);
        if (overrideNotes !== undefined) setNotes(overrideNotes);
        setSnapshots(snapRes.snapshots);
        await runCalculation(fund.symbol, fund.name, fund.current_price, mergedInputs, false);
      } catch (err) {
        alert(err instanceof Error ? err.message : "加载基本面数据失败");
      } finally {
        setLoading(false);
        setSyncingReport(false);
      }
    },
    [runCalculation]
  );

  const handlePinAnchor = async (e: React.MouseEvent, snapId: string) => {
    e.stopPropagation();
    try {
      await apiFetch(`/api/valuation/snapshots/${encodeURIComponent(snapId)}/anchor`, {
        method: "PUT",
      });
      const [snapRes] = await Promise.all([
        apiFetch<{ snapshots: SnapshotRecord[] }>("/api/valuation/snapshots"),
        refreshWatchlist(),
      ]);
      setSnapshots(snapRes.snapshots);
    } catch (err) {
      alert(err instanceof Error ? err.message : "设置看板锚点失败");
    }
  };

  const handleDeleteSnapshot = async (e: React.MouseEvent, snapId: string) => {
    e.stopPropagation();
    try {
      await apiFetch(`/api/valuation/snapshots/${encodeURIComponent(snapId)}`, {
        method: "DELETE",
      });
      const [snapRes] = await Promise.all([
        apiFetch<{ snapshots: SnapshotRecord[] }>("/api/valuation/snapshots"),
        refreshWatchlist(),
      ]);
      setSnapshots(snapRes.snapshots);
    } catch (err) {
      alert(err instanceof Error ? err.message : "删除快照失败");
    }
  };

  const handleClearSnapshots = async () => {
    const targetSym = onlyCurrentSymbolSnaps && meta ? meta.symbol : undefined;
    const label = targetSym ? `${meta?.name} (${targetSym}) 的全部` : "全部股票的";
    if (!window.confirm(`确定要删除${label}已归档估值快照吗？删除后对应 K 线与看板估值标识将立即清除。`)) {
      return;
    }
    try {
      const qs = targetSym ? `?symbol=${encodeURIComponent(targetSym)}` : "";
      await apiFetch(`/api/valuation/snapshots${qs}`, { method: "DELETE" });
      const [snapRes] = await Promise.all([
        apiFetch<{ snapshots: SnapshotRecord[] }>("/api/valuation/snapshots"),
        refreshWatchlist(),
      ]);
      setSnapshots(snapRes.snapshots);
    } catch (err) {
      alert(err instanceof Error ? err.message : "清空快照失败");
    }
  };

  const handleRestoreSnapshot = async (snap: SnapshotRecord) => {
    if (meta && snap.symbol === meta.symbol && snap.params) {
      const restored: DCFInputs = {
        base_fcff_yi: snap.params.base_fcff_yi ?? inputs.base_fcff_yi,
        shares_outstanding_yi: snap.params.shares_outstanding_yi ?? inputs.shares_outstanding_yi,
        cash_and_equiv_yi: snap.params.cash_and_equiv_yi ?? inputs.cash_and_equiv_yi,
        total_debt_yi: snap.params.total_debt_yi ?? inputs.total_debt_yi,
        minority_interest_yi: snap.params.minority_interest_yi ?? inputs.minority_interest_yi,
        stage1_years: snap.params.stage1_years ?? inputs.stage1_years,
        growth_stage1: snap.params.growth_stage1 ?? inputs.growth_stage1,
        stage2_years: snap.params.stage2_years ?? inputs.stage2_years,
        growth_stage2: snap.params.growth_stage2 ?? inputs.growth_stage2,
        terminal_growth: snap.params.terminal_growth ?? inputs.terminal_growth,
        wacc: snap.params.wacc ?? inputs.wacc,
        margin_of_safety: snap.params.margin_of_safety ?? inputs.margin_of_safety,
      };
      setInputs(restored);
      setNotes(snap.notes || "");
      await runCalculation(meta.symbol, meta.name, meta.current_price, restored, false);
    } else {
      await loadFundamentals(snap.symbol, false, snap.params, snap.notes || "");
    }
  };

  useEffect(() => {
    loadFundamentals(initialSymbol || "600519.SH");
  }, [initialSymbol, loadFundamentals]);

  const updateField = <K extends keyof DCFInputs>(key: K, val: DCFInputs[K]) => {
    const next = { ...inputs, [key]: val };
    setInputs(next);
    if (meta) {
      runCalculation(meta.symbol, meta.name, meta.current_price, next, false);
    }
  };

  return (
    <div className="space-y-5">
      {/* Top Stock Lookup Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-800 bg-slate-900/75 px-4 py-3">
        <div className="flex items-center gap-3">
          <Calculator className="h-5 w-5 text-indigo-400" />
          <div>
            <h2 className="text-sm font-semibold text-white">
              两阶段自由现金流折现模型 (FCFF DCF) & 反向预期推导工作台
            </h2>
            <p className="text-xs text-slate-400">
              自动联动宏观模块 10Y 国债无风险利率锚，支持敏感性矩阵测算与安全边际买点同步自选股
            </p>
          </div>
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (symbolInput.trim()) loadFundamentals(symbolInput.trim());
          }}
          className="flex items-center gap-2"
        >
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-500" />
            <input
              type="text"
              value={symbolInput}
              onChange={(e) => setSymbolInput(e.target.value)}
              placeholder="如 600519.SH 或 00700.HK"
              className="w-48 rounded-lg border border-slate-700 bg-slate-950 py-1.5 pl-8 pr-3 font-mono text-xs text-white focus:border-indigo-500 focus:outline-none"
            />
          </div>
          <button
            type="submit"
            disabled={loading}
            className="rounded-lg bg-indigo-600 px-3.5 py-1.5 text-xs font-medium text-white hover:bg-indigo-500"
          >
            {loading ? "加载中..." : "载入财报估值"}
          </button>
        </form>
      </div>

      {meta && (
        <>
          {/* Historical Financials Table */}
          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="text-sm font-semibold text-white">
                  {meta.name} ({meta.symbol}) 历年核心财务与自由现金流摘要
                </h3>
                <span className="rounded bg-slate-800 px-2 py-0.5 text-[11px] text-slate-300">
                  单位: 亿{meta.currency === "HKD" ? "港元" : "元人民币"} · 历史FCFF复合增速:{" "}
                  {(meta.historical_fcff_cagr * 100).toFixed(1)}%
                </span>
                {meta.is_estimated_baseline ? (
                  <span className="inline-flex items-center gap-1 rounded bg-amber-500/15 px-2 py-0.5 text-[11px] text-amber-300">
                    <Info className="h-3 w-3" /> 基于实时市值与PE估算初值（可在下方手动微调精算）
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-1 rounded bg-emerald-500/15 px-2 py-0.5 text-[11px] text-emerald-300">
                    <ShieldCheck className="h-3 w-3" />
                    {meta.data_source || "AKShare 经审计年报"}
                    {meta.synced_at ? ` · 校验于 ${meta.synced_at} (TTL ${meta.cache_ttl_hours || 24}h)` : ""}
                  </span>
                )}
                {meta.latest_interim_text && (
                  <span className="rounded bg-indigo-500/15 px-2 py-0.5 text-[11px] text-indigo-300">
                    {meta.latest_interim_text}
                  </span>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-3">
                <button
                  onClick={() => loadFundamentals(meta.symbol, true)}
                  disabled={syncingReport || loading}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-500/40 bg-indigo-500/15 px-2.5 py-1 text-xs font-medium text-indigo-300 transition hover:bg-indigo-500/25 disabled:opacity-50"
                  title="立即向巨潮/新浪/东财财报源拉取最新经审计及重述调整后的报表并刷新24h缓存"
                >
                  <RefreshCw className={`h-3.5 w-3.5 ${syncingReport ? "animate-spin" : ""}`} />
                  {syncingReport ? "正在拉取审计财报..." : "同步最新审计财报"}
                </button>
                <div className="font-mono text-xs text-slate-400">
                  当前市价: <strong className="text-white">{formatMoney(meta.current_price)}</strong>{" "}
                  {meta.currency} · PE(TTM): {meta.pe_ttm || "--"} · 估值无风险利率锚:{" "}
                  <span className="text-indigo-300">{meta.macro_rf_pct}%</span>
                  {meta.rf_floor_applied && meta.raw_macro_rf_pct !== undefined && (
                    <span className="ml-1 text-[11px] text-amber-300">
                      (保底≥2%，实盘10Y国债 {meta.raw_macro_rf_pct}%)
                    </span>
                  )}
                </div>
              </div>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left font-mono text-xs tabular-nums">
                <thead>
                  <tr className="border-b border-slate-800 text-slate-400">
                    <th className="py-2 pr-3">财年</th>
                    <th className="py-2 px-3">营业收入(亿)</th>
                    <th className="py-2 px-3">归母净利(亿)</th>
                    <th className="py-2 px-3">经营现金流OCF</th>
                    <th className="py-2 px-3">资本开支CapEx</th>
                    <th className="py-2 px-3 text-indigo-300">自由现金流FCFF</th>
                    <th className="py-2 px-3">账面现金</th>
                    <th className="py-2 px-3">有息负债</th>
                    <th className="py-2 px-3">总股本(亿股)</th>
                    <th className="py-2 pl-3">ROE(%)</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60">
                  {meta.financials.map((fy) => (
                    <tr key={fy.fiscal_year} className="hover:bg-slate-800/30">
                      <td className="py-2 pr-3 font-semibold text-slate-200">{fy.fiscal_year}</td>
                      <td className="py-2 px-3">{formatMoney(fy.revenue, 1)}</td>
                      <td className="py-2 px-3">{formatMoney(fy.net_income, 1)}</td>
                      <td className="py-2 px-3">{formatMoney(fy.operating_cf, 1)}</td>
                      <td className="py-2 px-3">{formatMoney(fy.capex, 1)}</td>
                      <td className="py-2 px-3 font-semibold text-indigo-300">
                        {formatMoney(fy.fcff, 1)}
                      </td>
                      <td className="py-2 px-3">{formatMoney(fy.cash_and_equiv, 1)}</td>
                      <td className="py-2 px-3">{formatMoney(fy.total_debt, 1)}</td>
                      <td className="py-2 px-3">{formatMoney(fy.shares_outstanding, 2)}</td>
                      <td className="py-2 pl-3">{fy.roe.toFixed(1)}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {meta.cash_accrual_alert?.triggered && (
              <div className="mt-3 flex items-start gap-2.5 rounded-lg border border-amber-500/40 bg-amber-950/25 px-3.5 py-2.5 text-xs text-amber-200">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
                <div className="leading-relaxed">
                  <span className="font-semibold text-amber-300">收现与审计净利背离预警：</span>
                  {meta.cash_accrual_alert.message}
                </div>
              </div>
            )}
          </div>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
            {/* Left: Interactive DCF Assumption Controls */}
            <div className="space-y-4 rounded-xl border border-slate-800 bg-slate-900/75 p-4 lg:col-span-5">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-semibold text-white">估值核心参数假设</h3>
                <button
                  onClick={() => updateField("wacc", meta.suggested_wacc)}
                  className="rounded bg-indigo-500/15 px-2 py-1 text-[11px] text-indigo-300 hover:bg-indigo-500/25"
                >
                  重置宏观建议 WACC ({(meta.suggested_wacc * 100).toFixed(2)}%)
                </button>
              </div>

              {/* Three FCFF₀ Baseline Presets Switcher */}
              {meta.fcff_presets && meta.fcff_presets.length > 0 && (
                <div className="space-y-1.5 rounded-lg border border-slate-800/90 bg-slate-950/60 p-2.5">
                  <div className="flex items-center justify-between text-[11px] text-slate-400">
                    <span>FCFF₀ 基准口径一键切换</span>
                    <span>点击即刻代入重算</span>
                  </div>
                  <div className="grid grid-cols-3 gap-1.5">
                    {meta.fcff_presets.map((preset) => {
                      const active = Math.abs(inputs.base_fcff_yi - preset.value_yi) < 0.05;
                      return (
                        <button
                          key={preset.id}
                          type="button"
                          title={preset.desc}
                          onClick={() => updateField("base_fcff_yi", preset.value_yi)}
                          className={`flex flex-col items-start rounded-md border px-2 py-1.5 text-left transition ${
                            active
                              ? "border-indigo-500 bg-indigo-500/20 text-white"
                              : "border-slate-800 bg-slate-900/80 text-slate-300 hover:border-slate-700 hover:text-white"
                          }`}
                        >
                          <div className="flex w-full items-center justify-between gap-1">
                            <span className="truncate text-[10px] text-slate-400">
                              {preset.label}
                            </span>
                            {preset.recommended && (
                              <span className="shrink-0 rounded bg-emerald-500/20 px-1 text-[9px] font-medium text-emerald-300">
                                推荐
                              </span>
                            )}
                          </div>
                          <span className="mt-0.5 font-mono text-xs font-semibold tabular-nums">
                            {formatMoney(preset.value_yi, 2)}亿
                          </span>
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}

              {/* Numeric Baseline Inputs */}
              <div className="grid grid-cols-2 gap-3 text-xs">
                {[
                  ["基准自由现金流 FCFF₀ (亿)", "base_fcff_yi"],
                  ["总摊薄股本 (亿股)", "shares_outstanding_yi"],
                  ["广义现金及等价物 (亿)", "cash_and_equiv_yi"],
                  ["有息负债合计 (亿)", "total_debt_yi"],
                ].map(([label, key]) => (
                  <label key={key} className="block">
                    <span className="text-slate-400">{label}</span>
                    <input
                      type="number"
                      step="0.1"
                      value={inputs[key as keyof DCFInputs]}
                      onChange={(e) =>
                        updateField(key as keyof DCFInputs, Number(e.target.value) || 0)
                      }
                      className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-slate-100"
                    />
                  </label>
                ))}
              </div>

              {/* Growth & Discount Rate Sliders */}
              <div className="space-y-3 border-t border-slate-800 pt-3 text-xs">
                {[
                  {
                    label: `第一阶段 (${inputs.stage1_years}年) FCFF 复合增速`,
                    key: "growth_stage1" as const,
                    min: -0.05,
                    max: 0.35,
                    step: 0.005,
                  },
                  {
                    label: `第二阶段 (${inputs.stage2_years}年过渡期) 目标增速`,
                    key: "growth_stage2" as const,
                    min: 0.0,
                    max: 0.2,
                    step: 0.005,
                  },
                  {
                    label: "永续增长率 (Terminal g)",
                    key: "terminal_growth" as const,
                    min: 0.0,
                    max: 0.045,
                    step: 0.0025,
                  },
                  {
                    label: "加权平均资本成本 (折现率 WACC)",
                    key: "wacc" as const,
                    min: 0.05,
                    max: 0.16,
                    step: 0.0025,
                  },
                  {
                    label: "安全边际折扣率 (Margin of Safety)",
                    key: "margin_of_safety" as const,
                    min: 0.05,
                    max: 0.5,
                    step: 0.05,
                  },
                ].map((sl) => (
                  <div key={sl.key}>
                    <div className="flex justify-between">
                      <span className="text-slate-300">{sl.label}</span>
                      <span className="font-mono font-semibold text-indigo-300">
                        {(inputs[sl.key] * 100).toFixed(2)}%
                      </span>
                    </div>
                    <input
                      type="range"
                      min={sl.min}
                      max={sl.max}
                      step={sl.step}
                      value={inputs[sl.key]}
                      onChange={(e) => updateField(sl.key, Number(e.target.value))}
                      className="mt-1 h-1.5 w-full cursor-pointer accent-indigo-500"
                    />
                  </div>
                ))}
              </div>

              {/* Save Snapshot & Sync to Watchlist */}
              <div className="space-y-2 border-t border-slate-800 pt-3">
                <input
                  type="text"
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  placeholder="投资逻辑备注（如：保守假设未来5年增速10%，75折击球区）"
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-slate-200"
                />
                <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-300">
                  <input
                    type="checkbox"
                    checked={syncToWatchlist}
                    onChange={(e) => setSyncToWatchlist(e.target.checked)}
                    className="rounded border-slate-700 bg-slate-900 text-emerald-500"
                  />
                  设为当前标的看板激活锚点（统一驱动 K 线内在价值线与自选买点标识）
                </label>
                <button
                  onClick={() =>
                    runCalculation(
                      meta.symbol,
                      meta.name,
                      meta.current_price,
                      inputs,
                      true,
                      notes,
                      syncToWatchlist
                    )
                  }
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

            {/* Right: Valuation Output, Reverse DCF & 5x5 Sensitivity Heatmap */}
            <div className="space-y-4 lg:col-span-7">
              {result && (
                <>
                  {/* Main Valuation Verdict Banner */}
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                    <div className="rounded-xl border border-indigo-500/40 bg-indigo-950/25 p-4">
                      <div className="text-xs text-indigo-300">每股理想内在价值 (IV)</div>
                      <div className="mt-1 font-mono text-2xl font-bold text-white tabular-nums">
                        {formatMoney(result.intrinsic_value_per_share)}{" "}
                        <span className="text-xs font-normal text-slate-400">{meta.currency}</span>
                      </div>
                      <div className="mt-1 text-xs text-slate-400">
                        潜在空间:{" "}
                        <strong
                          className={
                            result.upside_pct >= 0 ? "text-red-400" : "text-emerald-400"
                          }
                        >
                          {result.upside_pct >= 0 ? "+" : ""}
                          {result.upside_pct}%
                        </strong>
                      </div>
                    </div>

                    <div className="rounded-xl border border-emerald-500/40 bg-emerald-950/20 p-4">
                      <div className="text-xs text-emerald-300">
                        安全边际理想买点 ({((1 - inputs.margin_of_safety) * 100).toFixed(0)}折)
                      </div>
                      <div className="mt-1 font-mono text-2xl font-bold text-emerald-300 tabular-nums">
                        {formatMoney(result.margin_of_safety_price)}{" "}
                        <span className="text-xs font-normal text-slate-400">{meta.currency}</span>
                      </div>
                      <div className="mt-1 text-xs text-slate-300">{result.verdict_label}</div>
                    </div>

                    <div className="rounded-xl border border-slate-800 bg-slate-900/75 p-4">
                      <div className="text-xs text-amber-300">反向 DCF (市场隐含增速)</div>
                      <div className="mt-1 font-mono text-2xl font-bold text-amber-300 tabular-nums">
                        {result.implied_reverse_dcf_growth !== null
                          ? `${(result.implied_reverse_dcf_growth * 100).toFixed(1)}%`
                          : "--"}
                      </div>
                      <div className="mt-1 text-[11px] text-slate-400">
                        当前股价 {formatMoney(result.current_price)} 隐含的未来自由现金流年化增速
                      </div>
                    </div>
                  </div>

                  {/* EV Bridge Breakdown */}
                  <div className="grid grid-cols-2 gap-3 rounded-xl border border-slate-800 bg-slate-900/70 p-3.5 text-xs sm:grid-cols-4">
                    <div>
                      <span className="text-slate-400">前10年现值 PV(显性期)</span>
                      <div className="mt-0.5 font-mono font-semibold text-slate-100">
                        {formatMoney(result.pv_explicit_yi, 1)} 亿
                      </div>
                    </div>
                    <div>
                      <span className="text-slate-400">
                        永续终值现值 ({result.terminal_value_weight_pct}%)
                      </span>
                      <div className="mt-0.5 font-mono font-semibold text-slate-100">
                        {formatMoney(result.pv_terminal_yi, 1)} 亿
                      </div>
                    </div>
                    <div>
                      <span className="text-slate-400">净现金调整 (现金-债-少数)</span>
                      <div className="mt-0.5 font-mono font-semibold text-slate-100">
                        {result.net_cash_adjustment_yi >= 0 ? "+" : ""}
                        {formatMoney(result.net_cash_adjustment_yi, 1)} 亿
                      </div>
                    </div>
                    <div>
                      <span className="text-slate-400">估算股东总内在价值</span>
                      <div className="mt-0.5 font-mono font-semibold text-indigo-300">
                        {formatMoney(result.equity_value_yi, 1)} 亿
                      </div>
                    </div>
                  </div>

                  {/* 5x5 WACC x Terminal Growth Sensitivity Heatmap */}
                  <div className="rounded-xl border border-slate-800 bg-slate-900/75 p-4">
                    <h4 className="mb-2.5 text-xs font-semibold text-slate-200">
                      敏感性估值矩阵：折现率 WACC (横轴) × 永续增长率 g (纵轴) → 每股内在价值 (
                      {meta.currency})
                    </h4>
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
                                const isCenter = rIdx === 2 && cIdx === 2;
                                const cheap =
                                  result.current_price > 0 && cellVal >= result.current_price * 1.15;
                                const expensive =
                                  result.current_price > 0 && cellVal < result.current_price * 0.9;
                                return (
                                  <td
                                    key={cIdx}
                                    className={`border border-slate-800 p-2 transition ${
                                      isCenter
                                        ? "ring-2 ring-inset ring-indigo-400 font-bold text-white bg-indigo-500/25"
                                        : cheap
                                        ? "bg-emerald-500/15 text-emerald-300"
                                        : expensive
                                        ? "bg-red-500/10 text-red-300"
                                        : "text-slate-200"
                                    }`}
                                  >
                                    {formatMoney(cellVal)}
                                  </td>
                                );
                              })}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                </>
              )}
            </div>
          </div>

          {/* Saved Valuation Snapshots */}
          {snapshots.length > 0 && (
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-3">
                  <h3 className="text-xs font-semibold text-slate-200">
                    已归档价值估算记录（点击卡片可还原当时的假设参数）
                  </h3>
                  <label className="flex cursor-pointer items-center gap-1.5 text-xs text-slate-400">
                    <input
                      type="checkbox"
                      checked={onlyCurrentSymbolSnaps}
                      onChange={(e) => setOnlyCurrentSymbolSnaps(e.target.checked)}
                      className="rounded border-slate-700 bg-slate-900 text-indigo-500"
                    />
                    仅看当前标的 ({meta.symbol})
                  </label>
                </div>
                <button
                  type="button"
                  onClick={handleClearSnapshots}
                  className="inline-flex items-center gap-1 rounded-lg border border-red-500/30 bg-red-950/20 px-2.5 py-1 text-[11px] text-red-300 transition hover:bg-red-950/40"
                >
                  <Trash2 className="h-3 w-3" />
                  {onlyCurrentSymbolSnaps ? "清空当前标的快照" : "清空全部快照"}
                </button>
              </div>

              <div className="grid max-h-80 grid-cols-1 gap-2.5 overflow-y-auto pr-1 md:grid-cols-3">
                {snapshots
                  .filter((s) => (onlyCurrentSymbolSnaps ? s.symbol === meta.symbol : true))
                  .map((s) => (
                    <div
                      key={s.id}
                      onClick={() => handleRestoreSnapshot(s)}
                      className={`group relative cursor-pointer rounded-lg border p-3 text-xs transition ${
                        s.is_active_anchor
                          ? "border-emerald-500/50 bg-emerald-950/15 hover:border-emerald-400/70"
                          : "border-slate-800 bg-slate-950/60 hover:border-indigo-500/50"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex min-w-0 items-center gap-1.5">
                          <span className="truncate font-semibold text-white">
                            {s.name} ({s.symbol})
                          </span>
                          {s.is_active_anchor && (
                            <span
                              className="inline-flex shrink-0 items-center gap-0.5 rounded bg-emerald-500/20 px-1.5 py-0.5 text-[10px] font-medium text-emerald-300"
                              title="当前驱动 K 线图与自选看板价值线的唯一激活估值锚点；删除后将自动递补该股票最新历史快照"
                            >
                              <Pin className="h-2.5 w-2.5" />
                              当前看板锚点
                            </span>
                          )}
                        </div>
                        <div className="flex shrink-0 items-center gap-1">
                          {!s.is_active_anchor && (
                            <button
                              type="button"
                              onClick={(e) => handlePinAnchor(e, s.id)}
                              className="rounded border border-slate-700/80 bg-slate-900 px-1.5 py-0.5 text-[10px] text-slate-300 transition hover:border-emerald-500/50 hover:text-emerald-300"
                              title="将此历史快照设为当前 K 线与看板激活锚点"
                            >
                              设为锚点
                            </button>
                          )}
                          <span className="font-mono text-[10px] text-slate-500">
                            {s.created_at.slice(0, 16).replace("T", " ")}
                          </span>
                          <button
                            type="button"
                            onClick={(e) => handleDeleteSnapshot(e, s.id)}
                            className="rounded p-1 text-slate-500 transition hover:bg-red-500/15 hover:text-red-400"
                            title={
                              s.is_active_anchor
                                ? "删除此锚点快照（若该股仍有历史快照将自动递补最新一条，否则清除 K 线估值线）"
                                : "删除此条估值快照"
                            }
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </div>
                      <div className="mt-1.5 flex items-center justify-between font-mono">
                        <span className="text-indigo-300">
                          内在价值: {formatMoney(s.result.intrinsic_value_per_share)}
                        </span>
                        <span className="text-emerald-300">
                          买点: {formatMoney(s.result.margin_of_safety_price)}
                        </span>
                      </div>
                      {s.params?.base_fcff_yi !== undefined && (
                        <div className="mt-1 font-mono text-[10px] text-slate-500">
                          FCFF₀:{s.params.base_fcff_yi}亿 · g₁:
                          {((s.params.growth_stage1 ?? 0) * 100).toFixed(1)}% · WACC:
                          {((s.params.wacc ?? 0) * 100).toFixed(2)}%
                        </div>
                      )}
                      {s.notes && <p className="mt-1 truncate text-slate-400">{s.notes}</p>}
                    </div>
                  ))}
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}
