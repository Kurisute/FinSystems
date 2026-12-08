"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { Calculator, Pin, Search, Trash2 } from "lucide-react";
import { apiFetch, DCFInputs, DCFResult, formatMoney } from "@/lib/api";
import { useSettings } from "@/lib/settings-context";
import DcfAuditWorkbench from "./valuation/DcfAuditWorkbench";
import DcfHeaderAndPipeline from "./valuation/DcfHeaderAndPipeline";
import DcfParameterConsole from "./valuation/DcfParameterConsole";
import {
  AuditTabId,
  FundamentalsResponse,
  PipelineStepId,
  SnapshotRecord,
} from "./valuation/types";

interface ValuationWorkspaceProps {
  initialSymbol: string;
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

  // New UI state: collapsed financials by default, active pipeline step & audit tab
  const [showFullFinancials, setShowFullFinancials] = useState(false);
  const [activeStep, setActiveStep] = useState<PipelineStepId>(1);
  const [activeTab, setActiveTab] = useState<AuditTabId>("yearly");
  const calcSeqRef = useRef(0);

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
      const seq = ++calcSeqRef.current;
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
      if (seq === calcSeqRef.current || saveSnapshot) {
        setResult(res.valuation);
      }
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
    async (
      sym: string,
      forceRefresh = false,
      overrideParams?: Partial<DCFInputs>,
      overrideNotes?: string
    ) => {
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

  const updateFields = (patch: Partial<DCFInputs>) => {
    const next = { ...inputs, ...patch };
    setInputs(next);
    if (meta) {
      runCalculation(meta.symbol, meta.name, meta.current_price, next, false);
    }
  };

  const updateField = <K extends keyof DCFInputs>(key: K, val: DCFInputs[K]) => {
    updateFields({ [key]: val });
  };

  const handleResetDefaults = () => {
    if (!meta) return;
    setInputs(meta.defaults);
    runCalculation(meta.symbol, meta.name, meta.current_price, meta.defaults, false);
  };

  const handleSelectPipelineStep = (step: PipelineStepId, targetTab?: AuditTabId) => {
    setActiveStep(step);
    if (targetTab) setActiveTab(targetTab);
    const groupIdx = step === 5 ? 4 : step;
    const el = document.getElementById(`dcf-param-group-${groupIdx}`);
    el?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  };

  return (
    <div className="space-y-4">
      {/* Top Stock Lookup Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-800 bg-slate-900/75 px-4 py-3">
        <div className="flex items-center gap-3">
          <Calculator className="h-5 w-5 text-indigo-400" />
          <div>
            <h2 className="text-sm font-semibold text-white">
              两阶段自由现金流折现模型 (FCFF DCF) · 白盒流程与中间核验工作台
            </h2>
            <p className="text-xs text-slate-400">
              五步可视公式流水线 · 实时参数弹性提示 · 5 项中间结果合理性 Check · 逐年折现与股权桥接全链路验算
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
          {/* Collapsible Financials Summary Strip + 5-Step DCF Formula Pipeline */}
          <DcfHeaderAndPipeline
            meta={meta}
            inputs={inputs}
            result={result}
            showFullFinancials={showFullFinancials}
            onToggleFinancials={() => setShowFullFinancials((v) => !v)}
            syncingReport={syncingReport}
            loading={loading}
            onSyncReport={() => loadFundamentals(meta.symbol, true)}
            activeStep={activeStep}
            onSelectStep={handleSelectPipelineStep}
          />

          {/* Main 2-Column White-Box Workbench */}
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
            <DcfParameterConsole
              meta={meta}
              inputs={inputs}
              result={result}
              activeStep={activeStep}
              onFocusStep={(s) => setActiveStep(s)}
              onUpdateField={updateField}
              onUpdateFields={updateFields}
              onResetDefaults={handleResetDefaults}
              notes={notes}
              onChangeNotes={setNotes}
              syncToWatchlist={syncToWatchlist}
              onChangeSyncToWatchlist={setSyncToWatchlist}
              onSaveSnapshot={() =>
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
              savedBanner={savedBanner}
            />

            {result && (
              <DcfAuditWorkbench
                meta={meta}
                inputs={inputs}
                result={result}
                activeTab={activeTab}
                onSelectTab={setActiveTab}
                onFocusStep={(s) => setActiveStep(s)}
                onApplyWaccAndGrowth={(w, g) => {
                  setActiveStep(3);
                  updateFields({ wacc: w, terminal_growth: g });
                }}
              />
            )}
          </div>

          {/* Saved Valuation Snapshots */}
          {snapshots.length > 0 && (
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-3">
                  <h3 className="text-xs font-semibold text-slate-200">
                    已归档价值估算记录（点击卡片可还原当时的全套假设参数）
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
                          FCFF₀:{s.params.base_fcff_yi}亿 · 阶段:
                          {s.params.stage1_years ?? 5}+{s.params.stage2_years ?? 5}年 · g₁:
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
