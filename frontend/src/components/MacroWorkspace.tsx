"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { CalendarClock, Globe2, PlusCircle, RefreshCw, TrendingUp } from "lucide-react";
import { apiFetch, MacroOverview, MacroPoint } from "@/lib/api";

function MultiLineMacroSvg({
  title,
  subtitle,
  seriesList,
}: {
  title: string;
  subtitle: string;
  seriesList: Array<{ label: string; color: string; data: MacroPoint[] }>;
}) {
  const wrapRef = useRef<HTMLDivElement | null>(null);
  const [dims, setDims] = useState({ width: 640, height: 250 });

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

  const periods = Array.from(
    new Set(seriesList.flatMap((s) => s.data.map((d) => d.period)))
  ).sort();

  const values = seriesList
    .flatMap((s) => s.data.map((d) => d.actual))
    .filter((v): v is number => v !== null && !Number.isNaN(v));

  const minV = values.length ? Math.floor(Math.min(...values) - 0.5) : -3;
  const maxV = values.length ? Math.ceil(Math.max(...values) + 0.5) : 6;
  const span = Math.max(0.5, maxV - minV);

  const W = dims.width;
  const H = dims.height;
  const padL = 46;
  const padR = 18;
  const padT = 16;
  const padB = 26;
  const plotW = Math.max(100, W - padL - padR);
  const plotH = Math.max(80, H - padT - padB);

  const xOf = (period: string) => {
    const idx = periods.indexOf(period);
    if (periods.length <= 1) return padL + plotW / 2;
    return padL + (idx / (periods.length - 1)) * plotW;
  };
  const yOf = (val: number) => padT + (1 - (val - minV) / span) * plotH;

  return (
    <div className="flex flex-col rounded-xl border border-slate-800 bg-slate-900/75 p-4">
      <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold text-slate-100">{title}</h3>
          <p className="text-xs text-slate-400">{subtitle}</p>
        </div>
        <div className="flex flex-wrap items-center gap-3 text-xs">
          {seriesList.map((s) => (
            <span key={s.label} className="flex items-center gap-1.5 text-slate-300">
              <span
                className="inline-block h-2.5 w-2.5 rounded-full"
                style={{ backgroundColor: s.color }}
              />
              {s.label}
            </span>
          ))}
        </div>
      </div>

      <div ref={wrapRef} className="h-[clamp(220px,28vh,360px)] w-full">
        <svg width={W} height={H} className="block overflow-visible">
        {[0, 0.25, 0.5, 0.75, 1].map((t) => {
          const v = minV + span * (1 - t);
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
              <text x={padL - 6} y={y + 4} textAnchor="end" className="fill-slate-500 text-[10px]">
                {v.toFixed(1)}%
              </text>
            </g>
          );
        })}

        {minV < 0 && maxV > 0 && (
          <line
            x1={padL}
            x2={W - padR}
            y1={yOf(0)}
            y2={yOf(0)}
            stroke="#475569"
            strokeWidth={1}
          />
        )}

        {seriesList.map((s) => {
          const pts = s.data.filter((d) => d.actual !== null);
          if (pts.length === 0) return null;
          const dPath = pts
            .map((pt, i) => `${i === 0 ? "M" : "L"} ${xOf(pt.period)} ${yOf(pt.actual as number)}`)
            .join(" ");
          return (
            <g key={s.label}>
              <path d={dPath} fill="none" stroke={s.color} strokeWidth={2.2} />
              {pts.map((pt) => (
                <circle
                  key={`${s.label}-${pt.period}`}
                  cx={xOf(pt.period)}
                  cy={yOf(pt.actual as number)}
                  r={3}
                  fill={s.color}
                >
                  <title>{`${s.label} (${pt.period}): ${pt.actual}%`}</title>
                </circle>
              ))}
            </g>
          );
        })}

        {periods
          .filter((_, idx) => idx === 0 || idx === periods.length - 1 || idx % Math.max(1, Math.floor(periods.length / 5)) === 0)
          .map((p) => (
            <text
              key={p}
              x={xOf(p)}
              y={H - 6}
              textAnchor="middle"
              className="fill-slate-500 text-[10px]"
            >
              {p}
            </text>
          ))}
        </svg>
      </div>
    </div>
  );
}

export default function MacroWorkspace() {
  const [data, setData] = useState<MacroOverview | null>(null);
  const [syncing, setSyncing] = useState(false);
  const [regionFilter, setRegionFilter] = useState<"ALL" | "CN" | "US">("ALL");
  const [showAddForm, setShowAddForm] = useState(false);
  const [newEvt, setNewEvt] = useState({
    event_date: new Date().toISOString().slice(0, 10),
    region: "CN",
    category: "RATE_DECISION",
    title: "",
    actual: "",
    forecast: "",
    previous: "",
    surprise: "",
    summary: "",
  });

  const loadMacro = useCallback(async () => {
    const res = await apiFetch<MacroOverview>("/api/macro/overview");
    setData(res);
  }, []);

  useEffect(() => {
    loadMacro();
  }, [loadMacro]);

  const handleSync = async () => {
    setSyncing(true);
    try {
      const res = await apiFetch<{ overview: MacroOverview }>("/api/macro/sync", {
        method: "POST",
      });
      setData(res.overview);
    } finally {
      setSyncing(false);
    }
  };

  const handleAddEvent = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newEvt.title.trim()) return;
    await apiFetch("/api/macro/events", {
      method: "POST",
      body: JSON.stringify(newEvt),
    });
    setShowAddForm(false);
    setNewEvt({ ...newEvt, title: "", actual: "", forecast: "", previous: "", summary: "" });
    await loadMacro();
  };

  if (!data) {
    return <div className="p-8 text-sm text-slate-400">正在加载中美宏观金融指标...</div>;
  }

  const L = data.latest;
  const kpis = [
    {
      title: "FOMC 联邦基金利率上限",
      val: L.US_FFR?.actual,
      prev: L.US_FFR?.previous,
      period: L.US_FFR?.period,
      tag: "US",
    },
    {
      title: "美国 10Y 国债收益率",
      val: L.US_10Y?.actual,
      prev: L.US_10Y?.previous,
      period: L.US_10Y?.period,
      tag: "港股折现锚",
    },
    {
      title: "美国 CPI 同比",
      val: L.US_CPI_YOY?.actual,
      prev: L.US_CPI_YOY?.previous,
      period: L.US_CPI_YOY?.period,
      tag: "US通胀",
    },
    {
      title: "中国 1Y / 5Y LPR",
      custom: `${L.CN_LPR_1Y?.actual ?? "--"}% / ${L.CN_LPR_5Y?.actual ?? "--"}%`,
      period: L.CN_LPR_1Y?.period,
      tag: "国内政策利率",
    },
    {
      title: "中国 10Y 国债收益率",
      val: L.CN_10Y?.actual,
      prev: L.CN_10Y?.previous,
      period: L.CN_10Y?.period,
      tag: "A股折现锚",
    },
    {
      title: "中国 CPI / PPI 同比",
      custom: `${L.CN_CPI_YOY?.actual ?? "--"}% / ${L.CN_PPI_YOY?.actual ?? "--"}%`,
      period: L.CN_CPI_YOY?.period,
      tag: `剪刀差 ${data.derived.cn_cpi_ppi_scissors > 0 ? "+" : ""}${data.derived.cn_cpi_ppi_scissors}%`,
    },
  ];

  const eventsFiltered = data.events.filter((ev) =>
    regionFilter === "ALL" ? true : ev.region === regionFilter
  );

  return (
    <div className="space-y-5">
      {/* Header Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-800 bg-slate-900/75 px-4 py-3">
        <div className="flex items-center gap-2.5">
          <Globe2 className="h-5 w-5 text-indigo-400" />
          <div>
            <h2 className="text-sm font-semibold text-white">
              全球与国内核心宏观定价因子（FOMC · 央行 LPR · 国债锚 · CPI/PPI）
            </h2>
            <p className="text-xs text-slate-400">
              中美 10Y 利差:{" "}
              <span className="font-mono text-amber-300">
                {data.derived.us_cn_10y_spread_bp} bp
              </span>{" "}
              · 国内实际利率近似(10Y国债 - CPI):{" "}
              <span className="font-mono text-sky-300">{data.derived.cn_real_rate_approx}%</span>
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={() => setShowAddForm(!showAddForm)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs text-slate-200 hover:bg-slate-700"
          >
            <PlusCircle className="h-3.5 w-3.5" />
            记录宏观事件/决议
          </button>
          <button
            onClick={handleSync}
            disabled={syncing}
            className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3.5 py-1.5 text-xs font-medium text-white hover:bg-indigo-500 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${syncing ? "animate-spin" : ""}`} />
            {syncing ? "正在从 AKShare/FRED 同步..." : "同步最新宏观序列"}
          </button>
        </div>
      </div>

      {/* Add Custom Event Form */}
      {showAddForm && (
        <form
          onSubmit={handleAddEvent}
          className="grid grid-cols-1 gap-3 rounded-xl border border-indigo-500/40 bg-slate-900 p-4 md:grid-cols-6"
        >
          <input
            type="date"
            value={newEvt.event_date}
            onChange={(e) => setNewEvt({ ...newEvt, event_date: e.target.value })}
            className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs"
          />
          <select
            value={newEvt.region}
            onChange={(e) => setNewEvt({ ...newEvt, region: e.target.value })}
            className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs"
          >
            <option value="CN">中国 (CN)</option>
            <option value="US">美国 (US)</option>
          </select>
          <select
            value={newEvt.category}
            onChange={(e) => setNewEvt({ ...newEvt, category: e.target.value })}
            className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs"
          >
            <option value="FOMC">FOMC利率决策</option>
            <option value="RATE_DECISION">中国央行利率/降准</option>
            <option value="INFLATION">CPI / PPI 通胀数据</option>
          </select>
          <input
            type="text"
            placeholder="事件标题 (如：美联储议息会议维持利率不变)"
            value={newEvt.title}
            onChange={(e) => setNewEvt({ ...newEvt, title: e.target.value })}
            className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs md:col-span-3"
          />
          <input
            type="text"
            placeholder="公布值 (如 3.75%)"
            value={newEvt.actual}
            onChange={(e) => setNewEvt({ ...newEvt, actual: e.target.value })}
            className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs"
          />
          <input
            type="text"
            placeholder="预期值"
            value={newEvt.forecast}
            onChange={(e) => setNewEvt({ ...newEvt, forecast: e.target.value })}
            className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs"
          />
          <input
            type="text"
            placeholder="前值"
            value={newEvt.previous}
            onChange={(e) => setNewEvt({ ...newEvt, previous: e.target.value })}
            className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs"
          />
          <input
            type="text"
            placeholder="解读备注（影响分子/分母逻辑）"
            value={newEvt.summary}
            onChange={(e) => setNewEvt({ ...newEvt, summary: e.target.value })}
            className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs md:col-span-2"
          />
          <button
            type="submit"
            className="rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-500"
          >
            保存入库
          </button>
        </form>
      )}

      {/* KPI Grid */}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        {kpis.map((card) => (
          <div
            key={card.title}
            className="rounded-xl border border-slate-800 bg-slate-900/70 p-3.5"
          >
            <div className="flex items-center justify-between text-[11px] text-slate-400">
              <span>{card.tag}</span>
              <span className="font-mono">{card.period || "--"}</span>
            </div>
            <div className="mt-1 text-xs text-slate-300">{card.title}</div>
            <div className="mt-1.5 font-mono text-xl font-bold text-white tabular-nums">
              {card.custom ? card.custom : card.val !== undefined ? `${card.val}%` : "--"}
            </div>
            {card.prev !== undefined && card.prev !== null && (
              <div className="mt-1 font-mono text-[11px] text-slate-500">
                前值: {card.prev}%
              </div>
            )}
          </div>
        ))}
      </div>

      {/* Macro Comparison Charts */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <MultiLineMacroSvg
          title="中美政策利率与 10 年期国债无风险利率走廊"
          subtitle="直接决定港股与 A 股 DCF 估值模型分母端折现率 WACC 中枢"
          seriesList={[
            { label: "美联储FFR", color: "#60a5fa", data: data.series.US_FFR || [] },
            { label: "美债10Y", color: "#38bdf8", data: data.series.US_10Y || [] },
            { label: "中国1Y LPR", color: "#f59e0b", data: data.series.CN_LPR_1Y || [] },
            { label: "中债10Y", color: "#ef4444", data: data.series.CN_10Y || [] },
          ]}
        />
        <MultiLineMacroSvg
          title="中美通胀与工业盈利周期 (CPI & PPI 同比)"
          subtitle="追踪名义增长复苏与国内工业企业利润率剪刀差"
          seriesList={[
            { label: "美国CPI同比", color: "#a855f7", data: data.series.US_CPI_YOY || [] },
            { label: "中国CPI同比", color: "#f97316", data: data.series.CN_CPI_YOY || [] },
            { label: "中国PPI同比", color: "#10b981", data: data.series.CN_PPI_YOY || [] },
          ]}
        />
      </div>

      {/* Policy Decision & Release Timeline */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/75 p-4">
        <div className="mb-3.5 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <CalendarClock className="h-4 w-4 text-amber-400" />
            <h3 className="text-sm font-semibold text-white">
              重要利率决议与宏观经济发布时间轴（同步支持 K 线图锚点叠加）
            </h3>
          </div>
          <div className="inline-flex rounded-lg border border-slate-800 bg-slate-950 p-0.5 text-xs">
            {(
              [
                ["ALL", "全部市场"],
                ["CN", "中国国内"],
                ["US", "美联储 / 美国"],
              ] as const
            ).map(([k, label]) => (
              <button
                key={k}
                onClick={() => setRegionFilter(k)}
                className={`rounded-md px-3 py-1 ${
                  regionFilter === k
                    ? "bg-indigo-600 font-medium text-white"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        <div className="space-y-2.5">
          {eventsFiltered.map((ev) => (
            <div
              key={ev.event_id}
              className="rounded-lg border border-slate-800/90 bg-slate-950/50 p-3.5"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="font-mono text-xs text-slate-400">{ev.event_date}</span>
                  <span
                    className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                      ev.region === "US"
                        ? "bg-blue-500/15 text-blue-300"
                        : "bg-red-500/15 text-red-300"
                    }`}
                  >
                    {ev.region === "US" ? "美国 / FOMC" : "中国宏观"}
                  </span>
                  <span className="text-sm font-semibold text-slate-100">{ev.title}</span>
                </div>

                <div className="flex items-center gap-3 font-mono text-xs">
                  <span className="text-slate-300">
                    公布: <strong className="text-white">{ev.actual || "--"}</strong>
                  </span>
                  <span className="text-slate-400">预期: {ev.forecast || "--"}</span>
                  <span className="text-slate-500">前值: {ev.previous || "--"}</span>
                  {ev.surprise && (
                    <span className="inline-flex items-center gap-1 rounded bg-amber-500/15 px-2 py-0.5 text-[11px] text-amber-300">
                      <TrendingUp className="h-3 w-3" /> {ev.surprise}
                    </span>
                  )}
                </div>
              </div>
              {ev.summary && (
                <p className="mt-2 text-xs leading-relaxed text-slate-400">{ev.summary}</p>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
