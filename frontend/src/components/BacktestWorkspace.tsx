"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { Code2, Play, Plus, Save, ShieldCheck } from "lucide-react";
import { apiFetch, BacktestRun, formatMoney, StrategyItem } from "@/lib/api";

interface BacktestWorkspaceProps {
  initialSymbol: string;
}

function EquityCurveSvg({ curve }: { curve: BacktestRun["equity_curve"] }) {
  const wrapRef = useRef<HTMLDivElement | null>(null);
  const [dims, setDims] = useState({ width: 780, height: 260 });

  useEffect(() => {
    const el = wrapRef.current;
    if (!el) return;
    const ro = new ResizeObserver((entries) => {
      const rect = entries[0]?.contentRect;
      if (rect && rect.width > 0 && rect.height > 0) {
        setDims({ width: Math.floor(rect.width), height: Math.floor(rect.height) });
      }
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  if (!curve.length) return null;
  const W = dims.width;
  const H = dims.height;
  const padL = 56;
  const padR = 16;
  const padT = 16;
  const padB = 28;
  const plotW = Math.max(120, W - padL - padR);
  const plotH = Math.max(80, H - padT - padB);

  const base = curve[0].equity || 1;
  const eqNorm = curve.map((c) => (c.equity / base - 1) * 100);
  const bmNorm = curve.map((c) => (c.benchmark / base - 1) * 100);
  const allVals = [...eqNorm, ...bmNorm, 0];
  const minV = Math.min(...allVals) - 2;
  const maxV = Math.max(...allVals) + 2;
  const span = Math.max(1, maxV - minV);

  const xOf = (i: number) =>
    curve.length <= 1 ? padL : padL + (i / (curve.length - 1)) * plotW;
  const yOf = (v: number) => padT + (1 - (v - minV) / span) * plotH;

  const eqPath = eqNorm.map((v, i) => `${i === 0 ? "M" : "L"} ${xOf(i)} ${yOf(v)}`).join(" ");
  const bmPath = bmNorm.map((v, i) => `${i === 0 ? "M" : "L"} ${xOf(i)} ${yOf(v)}`).join(" ");

  return (
    <div className="rounded-xl border border-slate-800 bg-[#0b1120] p-4">
      <div className="mb-2 flex items-center justify-between text-xs">
        <span className="font-semibold text-slate-200">策略累计收益率 vs 买入持有基准 (%)</span>
        <div className="flex items-center gap-4">
          <span className="flex items-center gap-1.5 text-indigo-300">
            <span className="inline-block h-2.5 w-2.5 rounded-full bg-indigo-400" /> 策略净值收益
          </span>
          <span className="flex items-center gap-1.5 text-slate-400">
            <span className="inline-block h-2.5 w-2.5 rounded-full bg-slate-500" /> 标的买入持有基准
          </span>
        </div>
      </div>

      <div ref={wrapRef} className="h-[clamp(230px,30vh,380px)] w-full">
        <svg width={W} height={H} className="block">
          {[0, 0.25, 0.5, 0.75, 1].map((t) => {
            const val = minV + span * (1 - t);
            const y = padT + t * plotH;
            return (
              <g key={t}>
                <line
                  x1={padL}
                  x2={W - padR}
                  y1={y}
                  y2={y}
                  stroke="rgb(var(--fs-slate-800))"
                  strokeDasharray="3 3"
                />
                <text
                  x={padL - 8}
                  y={y + 4}
                  textAnchor="end"
                  className="fill-slate-500 text-[10px]"
                >
                  {val >= 0 ? "+" : ""}
                  {val.toFixed(1)}%
                </text>
              </g>
            );
          })}

          <path d={bmPath} fill="none" stroke="#64748b" strokeWidth={1.6} strokeDasharray="4 3" />
          <path d={eqPath} fill="none" stroke="#818cf8" strokeWidth={2.3} />

          {[0, Math.floor(curve.length / 2), curve.length - 1].map((idx) => (
            <text
              key={idx}
              x={xOf(idx)}
              y={H - 6}
              textAnchor="middle"
              className="fill-slate-500 text-[10px]"
            >
              {curve[idx]?.trade_date}
            </text>
          ))}
        </svg>
      </div>
    </div>
  );
}

export default function BacktestWorkspace({ initialSymbol }: BacktestWorkspaceProps) {
  const [strategies, setStrategies] = useState<StrategyItem[]>([]);
  const [selectedId, setSelectedId] = useState<string>("");
  const [strategyName, setStrategyName] = useState("自定义策略");
  const [code, setCode] = useState("");
  const [paramsText, setParamsText] = useState("{}");

  const [symbol, setSymbol] = useState(initialSymbol || "600519.SH");
  const [startDate, setStartDate] = useState("2023-01-01");
  const [endDate, setEndDate] = useState("2026-12-01");
  const [initialCash, setInitialCash] = useState(1000000);
  const [slippageBps, setSlippageBps] = useState(5);

  const [running, setRunning] = useState(false);
  const [saving, setSaving] = useState(false);
  const [errorMsg, setErrorMsg] = useState("");
  const [activeRun, setActiveRun] = useState<BacktestRun | null>(null);

  useEffect(() => {
    if (initialSymbol) setSymbol(initialSymbol);
  }, [initialSymbol]);

  const loadStrategies = useCallback(async () => {
    const res = await apiFetch<{ strategies: StrategyItem[] }>("/api/backtest/strategies");
    setStrategies(res.strategies);
    if (res.strategies.length > 0 && !selectedId) {
      const first = res.strategies[0];
      setSelectedId(first.id);
      setStrategyName(first.name);
      setCode(first.code);
      setParamsText(JSON.stringify(first.default_params, null, 2));
    }
  }, [selectedId]);

  useEffect(() => {
    loadStrategies();
  }, [loadStrategies]);

  const handleSelectStrategy = (s: StrategyItem) => {
    setSelectedId(s.id);
    setStrategyName(s.name);
    setCode(s.code);
    setParamsText(JSON.stringify(s.default_params, null, 2));
    setErrorMsg("");
  };

  const handleNewCustomStrategy = () => {
    setSelectedId("");
    setStrategyName("我的自定义量价策略");
    setParamsText('{\n  "lookback": 15,\n  "position_pct": 0.9\n}');
    setCode(`class MyAlphaStrategy(Strategy):
    """自定义 Python 量化策略模板
    可用属性与方法:
      - self.params: 参数字典
      - self.position: 当前总持仓股数
      - self.available_position: 当前可卖股数 (A股自动受 T+1 约束)
      - self.cash / self.portfolio_value / self.avg_cost
      - self.history(field="close", length=20) -> list[float]
      - self.order_target_percent(0.95, reason="买入信号")
      - self.buy(shares, reason="...") / self.sell(shares, reason="...")
    """

    def on_init(self):
        self.lookback = int(self.params.get("lookback", 15))
        self.pos_pct = float(self.params.get("position_pct", 0.9))

    def on_bar(self, bar):
        closes = self.history("close", self.lookback + 1)
        if len(closes) < self.lookback + 1:
            return
        mean_px = sum(closes[:-1]) / self.lookback
        if bar["close"] > mean_px * 1.02 and self.position == 0:
            self.order_target_percent(self.pos_pct, reason="突破均线+2%多头入场")
        elif bar["close"] < mean_px * 0.98 and self.position > 0:
            self.order_target_percent(0.0, reason="跌破均线-2%趋势离场")
`);
  };

  const handleSaveStrategy = async () => {
    setSaving(true);
    setErrorMsg("");
    try {
      const parsedParams = JSON.parse(paramsText || "{}");
      const targetId = strategies.find((s) => s.id === selectedId)?.is_builtin
        ? undefined
        : selectedId || undefined;
      const res = await apiFetch<{ strategy: StrategyItem }>("/api/backtest/strategies", {
        method: "POST",
        body: JSON.stringify({
          id: targetId,
          name: targetId ? strategyName : `${strategyName} (自定义副本)`,
          code,
          default_params: parsedParams,
        }),
      });
      await loadStrategies();
      setSelectedId(res.strategy.id);
      setStrategyName(res.strategy.name);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "参数 JSON 格式或保存失败");
    } finally {
      setSaving(false);
    }
  };

  const handleRunBacktest = async () => {
    setRunning(true);
    setErrorMsg("");
    try {
      const parsedParams = JSON.parse(paramsText || "{}");
      const res = await apiFetch<{ run: BacktestRun }>("/api/backtest/run", {
        method: "POST",
        body: JSON.stringify({
          strategy_id: selectedId || null,
          strategy_name: strategyName,
          symbol: symbol.trim(),
          code,
          params: parsedParams,
          start_date: startDate,
          end_date: endDate,
          initial_cash: initialCash,
          slippage_bps: slippageBps,
          adjust: "hfq",
        }),
      });
      setActiveRun(res.run);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "回测执行失败");
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="space-y-5">
      {/* Execution Config Bar */}
      <div className="grid grid-cols-2 gap-3 rounded-xl border border-slate-800 bg-slate-900/75 p-4 md:grid-cols-6">
        <div>
          <label className="text-[11px] text-slate-400">回测股票代码 (A/H股)</label>
          <input
            type="text"
            value={symbol}
            onChange={(e) => setSymbol(e.target.value)}
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-xs text-white"
          />
        </div>
        <div>
          <label className="text-[11px] text-slate-400">起始日期</label>
          <input
            type="date"
            value={startDate}
            onChange={(e) => setStartDate(e.target.value)}
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-xs text-white"
          />
        </div>
        <div>
          <label className="text-[11px] text-slate-400">结束日期</label>
          <input
            type="date"
            value={endDate}
            onChange={(e) => setEndDate(e.target.value)}
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-xs text-white"
          />
        </div>
        <div>
          <label className="text-[11px] text-slate-400">初始本金</label>
          <input
            type="number"
            value={initialCash}
            onChange={(e) => setInitialCash(Number(e.target.value) || 1000000)}
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-xs text-white"
          />
        </div>
        <div>
          <label className="text-[11px] text-slate-400">冲击滑点 (bps)</label>
          <input
            type="number"
            value={slippageBps}
            onChange={(e) => setSlippageBps(Number(e.target.value) || 0)}
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 font-mono text-xs text-white"
          />
        </div>
        <div className="flex items-end">
          <button
            onClick={handleRunBacktest}
            disabled={running}
            className="flex w-full items-center justify-center gap-1.5 rounded-lg bg-indigo-600 py-2 text-xs font-semibold text-white transition hover:bg-indigo-500 disabled:opacity-50"
          >
            <Play className="h-3.5 w-3.5 fill-current" />
            {running ? "正在撮合回测..." : "运行量化回测"}
          </button>
        </div>
      </div>

      {errorMsg && (
        <div className="rounded-xl border border-red-500/40 bg-red-950/30 px-4 py-3 text-xs text-red-300">
          {errorMsg}
        </div>
      )}

      {/* Strategy Library + Python Editor (scales dynamically with window height) */}
      <div
        className={`grid grid-cols-1 gap-4 lg:grid-cols-12 ${
          activeRun
            ? "lg:h-[clamp(440px,52vh,680px)]"
            : "lg:h-[calc(100vh-195px)] lg:min-h-[460px]"
        }`}
      >
        <div className="flex min-h-0 flex-col gap-3 rounded-xl border border-slate-800 bg-slate-900/70 p-3.5 lg:col-span-4 xl:col-span-3">
          <div className="flex shrink-0 items-center justify-between">
            <h3 className="text-xs font-semibold text-slate-200">本地策略库</h3>
            <button
              onClick={handleNewCustomStrategy}
              className="inline-flex items-center gap-1 rounded bg-slate-800 px-2 py-1 text-[11px] text-indigo-300 hover:bg-slate-700"
            >
              <Plus className="h-3 w-3" /> 新建空白模板
            </button>
          </div>

          <div className="min-h-[140px] flex-1 space-y-1.5 overflow-y-auto pr-1">
            {strategies.map((s) => (
              <div
                key={s.id}
                onClick={() => handleSelectStrategy(s)}
                className={`cursor-pointer rounded-lg border p-2.5 text-xs transition ${
                  selectedId === s.id
                    ? "border-indigo-500/70 bg-indigo-950/30"
                    : "border-slate-800 bg-slate-950/50 hover:border-slate-700"
                }`}
              >
                <div className="flex items-center justify-between">
                  <span className="font-medium text-white">{s.name}</span>
                  <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-slate-400">
                    {s.is_builtin ? "内置模板" : "自定义"}
                  </span>
                </div>
                {s.description && (
                  <p className="mt-1 line-clamp-2 text-[11px] text-slate-400">{s.description}</p>
                )}
              </div>
            ))}
          </div>

          <div className="border-t border-slate-800 pt-3">
            <label className="text-xs font-medium text-slate-300">策略超参数 (JSON)</label>
            <textarea
              rows={5}
              value={paramsText}
              onChange={(e) => setParamsText(e.target.value)}
              className="mt-1.5 w-full rounded-lg border border-slate-700 bg-slate-950 p-2.5 font-mono text-xs text-amber-200 focus:border-indigo-500 focus:outline-none"
            />
          </div>
        </div>

        {/* Python Strategy Editor */}
        <div className="flex min-h-[380px] flex-col rounded-xl border border-slate-800 bg-slate-900/75 p-3.5 lg:col-span-8 xl:col-span-9">
          <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Code2 className="h-4 w-4 text-indigo-400" />
              <input
                type="text"
                value={strategyName}
                onChange={(e) => setStrategyName(e.target.value)}
                className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1 text-xs font-semibold text-white"
              />
              <span className="text-[11px] text-slate-400">
                信号在收盘生成，次日开盘撮合成交（防未来函数）
              </span>
            </div>
            <button
              onClick={handleSaveStrategy}
              disabled={saving}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1 text-xs text-slate-200 hover:bg-slate-700"
            >
              <Save className="h-3.5 w-3.5" />
              {saving ? "保存中..." : "保存至策略库"}
            </button>
          </div>

          <textarea
            rows={16}
            spellCheck={false}
            value={code}
            onChange={(e) => setCode(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Tab") {
                e.preventDefault();
                const start = e.currentTarget.selectionStart;
                const end = e.currentTarget.selectionEnd;
                const next = code.substring(0, start) + "    " + code.substring(end);
                setCode(next);
              }
            }}
            className="w-full flex-1 rounded-lg border border-slate-800 bg-[#080d1a] p-3.5 font-mono text-xs leading-relaxed text-emerald-100 focus:border-indigo-500 focus:outline-none"
          />
        </div>
      </div>

      {/* Backtest Performance Report */}
      {activeRun && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-emerald-500/30 bg-emerald-950/15 px-4 py-2.5 text-xs">
            <div className="flex items-center gap-2 text-emerald-300">
              <ShieldCheck className="h-4 w-4" />
              <span>
                已启用真实市场规则：<strong>{activeRun.metrics.settlement_rule}</strong> · 每手{" "}
                {activeRun.metrics.lot_size} 股 · 后复权真实涨跌幅撮合 · 累计扣除税费{" "}
                {formatMoney(activeRun.metrics.total_fees)} {activeRun.metrics.currency}
              </span>
            </div>
            <span className="font-mono text-slate-400">
              交易日数: {activeRun.metrics.trading_days} 天 · 成交笔数:{" "}
              {activeRun.metrics.total_trades} 笔
            </span>
          </div>

          {/* Metrics Grid */}
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-8">
            {[
              [
                "累计收益率",
                `${activeRun.metrics.total_return_pct >= 0 ? "+" : ""}${activeRun.metrics.total_return_pct}%`,
                activeRun.metrics.total_return_pct >= 0 ? "text-red-400" : "text-emerald-400",
              ],
              [
                "基准收益(持有)",
                `${activeRun.metrics.benchmark_return_pct >= 0 ? "+" : ""}${activeRun.metrics.benchmark_return_pct}%`,
                "text-slate-200",
              ],
              [
                "超额 Alpha",
                `${activeRun.metrics.alpha_pct >= 0 ? "+" : ""}${activeRun.metrics.alpha_pct}%`,
                activeRun.metrics.alpha_pct >= 0 ? "text-indigo-300" : "text-amber-300",
              ],
              ["年化收益 CAGR", `${activeRun.metrics.annualized_return_pct}%`, "text-white"],
              ["最大回撤", `${activeRun.metrics.max_drawdown_pct}%`, "text-emerald-400"],
              ["夏普比率 Sharpe", `${activeRun.metrics.sharpe_ratio}`, "text-sky-300"],
              ["索提诺 Sortino", `${activeRun.metrics.sortino_ratio}`, "text-sky-300"],
              [
                "胜率 / 盈亏比",
                `${activeRun.metrics.win_rate_pct}% / ${activeRun.metrics.profit_factor}`,
                "text-amber-300",
              ],
            ].map(([label, val, cls]) => (
              <div
                key={label}
                className="rounded-xl border border-slate-800 bg-slate-900/75 p-3"
              >
                <div className="text-[11px] text-slate-400">{label}</div>
                <div className={`mt-1 font-mono text-base font-bold tabular-nums ${cls}`}>
                  {val}
                </div>
              </div>
            ))}
          </div>

          <EquityCurveSvg curve={activeRun.equity_curve} />

          {/* Simulated Trade Blotter */}
          <div className="rounded-xl border border-slate-800 bg-slate-900/75 p-4">
            <h4 className="mb-2.5 text-xs font-semibold text-white">
              模拟交割单明细 ({activeRun.trades.length} 笔)
            </h4>
            <div className="max-h-72 overflow-y-auto">
              <table className="w-full text-left font-mono text-xs tabular-nums">
                <thead>
                  <tr className="border-b border-slate-800 text-slate-400">
                    <th className="py-2 pr-3">成交日期</th>
                    <th className="py-2 px-3">信号日期</th>
                    <th className="py-2 px-3">方向</th>
                    <th className="py-2 px-3">成交均价</th>
                    <th className="py-2 px-3">成交股数</th>
                    <th className="py-2 px-3">成交金额</th>
                    <th className="py-2 px-3">佣金及印花税</th>
                    <th className="py-2 px-3">实现盈亏</th>
                    <th className="py-2 pl-3">信号原因</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60">
                  {activeRun.trades.map((t, i) => (
                    <tr key={i} className="hover:bg-slate-800/30">
                      <td className="py-1.5 pr-3 text-slate-200">{t.trade_date}</td>
                      <td className="py-1.5 px-3 text-slate-500">{t.signal_date}</td>
                      <td className="py-1.5 px-3">
                        <span
                          className={`rounded px-1.5 py-0.5 text-[10px] font-bold ${
                            t.side === "BUY"
                              ? "bg-red-500/15 text-red-400"
                              : "bg-emerald-500/15 text-emerald-400"
                          }`}
                        >
                          {t.side === "BUY" ? "买入" : "卖出"}
                        </span>
                      </td>
                      <td className="py-1.5 px-3">{formatMoney(t.price, 3)}</td>
                      <td className="py-1.5 px-3">{t.shares.toLocaleString()}</td>
                      <td className="py-1.5 px-3">{formatMoney(t.notional)}</td>
                      <td className="py-1.5 px-3 text-slate-400">{formatMoney(t.fee)}</td>
                      <td
                        className={`py-1.5 px-3 font-semibold ${
                          t.realized_pnl === null
                            ? "text-slate-500"
                            : t.realized_pnl >= 0
                            ? "text-red-400"
                            : "text-emerald-400"
                        }`}
                      >
                        {t.realized_pnl !== null
                          ? `${t.realized_pnl >= 0 ? "+" : ""}${formatMoney(t.realized_pnl)}`
                          : "--"}
                      </td>
                      <td className="py-1.5 pl-3 font-sans text-slate-300">{t.reason}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
