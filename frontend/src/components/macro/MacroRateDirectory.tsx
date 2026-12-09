"use client";

import React, { useState } from "react";
import { Check, ChevronDown, ChevronUp, LineChart } from "lucide-react";
import { MacroPoint } from "@/lib/api";
import { MACRO_SERIES_CATALOG, MacroSeriesMeta } from "./catalog";

type DirectoryFilter = "ALL" | "US_RATES" | "CN_RATES" | "INFLATION";

interface MacroRateDirectoryProps {
  latestMap: Record<string, MacroPoint>;
  seriesMap: Record<string, MacroPoint[]>;
  rateChartSelectedIds: string[];
  inflationChartSelectedIds: string[];
  onToggleOnChart: (meta: MacroSeriesMeta) => void;
}

export default function MacroRateDirectory({
  latestMap,
  seriesMap,
  rateChartSelectedIds,
  inflationChartSelectedIds,
  onToggleOnChart,
}: MacroRateDirectoryProps) {
  const [filter, setFilter] = useState<DirectoryFilter>("ALL");
  const [expanded, setExpanded] = useState(true);

  const items = MACRO_SERIES_CATALOG.filter((m) =>
    filter === "ALL" ? true : m.group === filter
  );

  const isPlotted = (m: MacroSeriesMeta) =>
    m.group === "INFLATION"
      ? inflationChartSelectedIds.includes(m.id)
      : rateChartSelectedIds.includes(m.id);

  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/75 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex items-center gap-2">
          <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-cyan-500/15 text-cyan-300">
            <LineChart className="h-4 w-4" />
          </div>
          <div>
            <h3 className="text-sm font-semibold text-white">
              全球与国内货币市场、政策利率及宏观序列全表（含日频 SOFR · EFFR · SHIBOR · 国债期限）
            </h3>
            <p className="text-xs text-slate-400">
              点击首列「折线图显示」开关，即可自由选择将该条数据曲线加入或移出上方趋势折线图
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-lg border border-slate-800 bg-slate-950 p-0.5 text-xs">
            {(
              [
                ["ALL", `全部 (${MACRO_SERIES_CATALOG.length})`],
                ["US_RATES", "美元利率/SOFR/美债"],
                ["CN_RATES", "国内资金/SHIBOR/LPR"],
                ["INFLATION", "中美通胀 (CPI/PPI)"],
              ] as Array<[DirectoryFilter, string]>
            ).map(([k, label]) => (
              <button
                key={k}
                type="button"
                onClick={() => setFilter(k)}
                className={`rounded-md px-2.5 py-1 transition ${
                  filter === k
                    ? "keep-white bg-indigo-600 font-medium text-white"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={() => setExpanded((v) => !v)}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1 text-xs text-slate-300 hover:border-indigo-500/50 hover:text-white"
          >
            {expanded ? (
              <>
                收起清单 <ChevronUp className="h-3.5 w-3.5" />
              </>
            ) : (
              <>
                展开清单 <ChevronDown className="h-3.5 w-3.5" />
              </>
            )}
          </button>
        </div>
      </div>

      {expanded && (
        <div className="mt-3 overflow-x-auto border-t border-slate-800 pt-2.5">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-800 text-slate-400">
                <th className="py-2 pr-2">折线图显示</th>
                <th className="py-2 px-2">指标名称 / 代码</th>
                <th className="py-2 px-2">市场与频率</th>
                <th className="py-2 px-2 text-right font-mono">最新值</th>
                <th className="py-2 px-2 text-right font-mono">前一期值</th>
                <th className="py-2 px-2 text-right font-mono">单期变动</th>
                <th className="py-2 px-2 font-mono">最新观测日 (样本数)</th>
                <th className="py-2 pl-2">投研定价含义</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {items.map((m) => {
                const pt = latestMap[m.id];
                const sampleCount = (seriesMap[m.id] || []).length;
                const act = pt?.actual;
                const prev = pt?.previous;
                const onChart = isPlotted(m);
                const diffBp =
                  act !== undefined && act !== null && prev !== undefined && prev !== null
                    ? (act - prev) * (m.group === "INFLATION" ? 1 : 100)
                    : null;

                return (
                  <tr
                    key={m.id}
                    onClick={() => onToggleOnChart(m)}
                    className="cursor-pointer transition hover:bg-slate-800/35"
                  >
                    <td className="py-2 pr-2">
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          onToggleOnChart(m);
                        }}
                        className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-[11px] transition ${
                          onChart
                            ? "border-slate-700 bg-slate-900 font-medium text-white"
                            : "border-slate-800 bg-slate-950/60 text-slate-500"
                        }`}
                        style={onChart ? { borderColor: `${m.color}88` } : undefined}
                      >
                        <span
                          className="inline-flex h-3 w-3 items-center justify-center rounded-sm"
                          style={{
                            backgroundColor: onChart ? m.color : "transparent",
                            border: `1.5px solid ${m.color}`,
                          }}
                        >
                          {onChart && <Check className="h-2.5 w-2.5 text-slate-950 stroke-[3]" />}
                        </span>
                        {onChart ? "已显示" : "未显示"}
                      </button>
                    </td>

                    <td className="py-2 px-2">
                      <div className="font-medium text-slate-100">{m.fullName}</div>
                      <div className="font-mono text-[10px] text-slate-500">{m.id}</div>
                    </td>

                    <td className="py-2 px-2">
                      <span
                        className={`mr-1 rounded px-1.5 py-0.5 font-mono text-[10px] font-semibold ${
                          m.region === "US"
                            ? "bg-blue-500/15 text-blue-300"
                            : "bg-red-500/15 text-red-300"
                        }`}
                      >
                        {m.region}
                      </span>
                      <span
                        className={`mr-1.5 rounded px-1.5 py-0.5 font-mono text-[10px] font-medium ${
                          m.nativeFreq === "DAILY"
                            ? "bg-cyan-500/15 text-cyan-300"
                            : "bg-purple-500/15 text-purple-300"
                        }`}
                      >
                        {m.nativeFreq === "DAILY" ? "日频" : "月频"}
                      </span>
                      <span className="text-slate-300">{m.categoryTag}</span>
                    </td>

                    <td className="py-2 px-2 text-right font-mono font-bold text-white tabular-nums">
                      {act !== undefined && act !== null ? `${act.toFixed(2)}%` : "--"}
                    </td>

                    <td className="py-2 px-2 text-right font-mono text-slate-400 tabular-nums">
                      {prev !== undefined && prev !== null ? `${prev.toFixed(2)}%` : "--"}
                    </td>

                    <td className="py-2 px-2 text-right font-mono tabular-nums">
                      {diffBp === null ? (
                        <span className="text-slate-500">--</span>
                      ) : Math.abs(diffBp) < 1e-6 ? (
                        <span className="text-slate-400">持平</span>
                      ) : m.group === "INFLATION" ? (
                        <span className={diffBp > 0 ? "text-amber-300" : "text-emerald-300"}>
                          {diffBp > 0 ? "+" : ""}
                          {diffBp.toFixed(2)} pct
                        </span>
                      ) : (
                        <span className={diffBp > 0 ? "text-amber-300" : "text-emerald-300"}>
                          {diffBp > 0 ? "+" : ""}
                          {diffBp.toFixed(1)} bp
                        </span>
                      )}
                    </td>

                    <td className="py-2 px-2 font-mono text-[11px] text-slate-400">
                      <span>{pt?.release_date || pt?.period || "--"}</span>
                      {sampleCount > 0 && (
                        <span className="ml-1.5 text-[10px] text-slate-500">
                          ({sampleCount}条)
                        </span>
                      )}
                    </td>

                    <td className="max-w-md py-2 pl-2 text-[11px] leading-snug text-slate-400">
                      {m.roleDesc}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
