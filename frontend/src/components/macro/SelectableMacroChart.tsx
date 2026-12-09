"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import { Check, EyeOff, RotateCcw } from "lucide-react";
import { MacroPoint } from "@/lib/api";
import { MacroSeriesMeta } from "./catalog";

export type MacroGranularity = "DAY" | "WEEK" | "MONTH";
export type MacroTimeRange = "3M" | "6M" | "1Y" | "ALL";

export interface ChartPresetOption {
  label: string;
  ids: string[];
}

interface SelectableMacroChartProps {
  title: string;
  subtitle: string;
  candidates: MacroSeriesMeta[];
  selectedIds: string[];
  onChangeSelectedIds: (nextIds: string[]) => void;
  defaultIds: string[];
  defaultGranularity?: MacroGranularity;
  defaultRange?: MacroTimeRange;
  presets: ChartPresetOption[];
  seriesMap: Record<string, MacroPoint[]>;
  latestMap: Record<string, MacroPoint>;
}

interface PlottedPoint {
  dayNum: number;
  dateStr: string;
  val: number;
}

const MS_PER_DAY = 86_400_000;

function normalizeDateStr(period: string, releaseDate?: string): string {
  const p = (period || "").trim();
  if (p.length >= 10) return p.slice(0, 10);
  if (p.length === 7) {
    // YYYY-MM monthly observation -> anchor at last day of that calendar month
    const [ys, ms] = p.split("-");
    const y = Number(ys) || 2025;
    const m = Number(ms) || 1;
    const lastDay = new Date(Date.UTC(y, m, 0)).getUTCDate();
    return `${y}-${String(m).padStart(2, "0")}-${String(lastDay).padStart(2, "0")}`;
  }
  if (releaseDate && releaseDate.length >= 10) return releaseDate.slice(0, 10);
  return "2025-01-01";
}

function dateStrToDayNum(ds: string): number {
  const parts = ds.split("-");
  const y = Number(parts[0]) || 2025;
  const m = (Number(parts[1]) || 1) - 1;
  const d = Number(parts[2]) || 1;
  return Math.floor(Date.UTC(y, m, d) / MS_PER_DAY);
}

function dayNumToDateStr(dayNum: number): string {
  const dt = new Date(dayNum * MS_PER_DAY);
  const y = dt.getUTCFullYear();
  const m = String(dt.getUTCMonth() + 1).padStart(2, "0");
  const d = String(dt.getUTCDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

function isoWeekKey(dayNum: number): string {
  // Group Monday..Sunday into the same week bucket
  // 1970-01-01 (dayNum 0) was Thursday (offset +3 makes Monday=0)
  const weekIdx = Math.floor((dayNum + 3) / 7);
  return `W${weekIdx}`;
}

function resamplePoints(
  rawPoints: PlottedPoint[],
  granularity: MacroGranularity
): PlottedPoint[] {
  if (rawPoints.length === 0 || granularity === "DAY") {
    return rawPoints;
  }
  const buckets = new Map<string, PlottedPoint>();
  for (const pt of rawPoints) {
    const key =
      granularity === "WEEK" ? isoWeekKey(pt.dayNum) : pt.dateStr.slice(0, 7);
    // Keep the latest observation within each week / month
    buckets.set(key, pt);
  }
  return Array.from(buckets.values()).sort((a, b) => a.dayNum - b.dayNum);
}

const RANGE_DAYS: Record<MacroTimeRange, number | null> = {
  "3M": 92,
  "6M": 184,
  "1Y": 366,
  ALL: null,
};

export default function SelectableMacroChart({
  title,
  subtitle,
  candidates,
  selectedIds,
  onChangeSelectedIds,
  defaultIds,
  defaultGranularity = "DAY",
  defaultRange = "1Y",
  presets,
  seriesMap,
  latestMap,
}: SelectableMacroChartProps) {
  const wrapRef = useRef<HTMLDivElement | null>(null);
  const [dims, setDims] = useState({ width: 640, height: 270 });
  const [granularity, setGranularity] = useState<MacroGranularity>(defaultGranularity);
  const [timeRange, setTimeRange] = useState<MacroTimeRange>(defaultRange);
  const [hoverDayNum, setHoverDayNum] = useState<number | null>(null);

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

  const activeCandidates = useMemo(
    () => candidates.filter((c) => selectedIds.includes(c.id)),
    [candidates, selectedIds]
  );

  const toggleOne = (id: string) => {
    if (selectedIds.includes(id)) {
      onChangeSelectedIds(selectedIds.filter((x) => x !== id));
    } else {
      onChangeSelectedIds([...selectedIds, id]);
    }
  };

  // Parse, resample by DAY/WEEK/MONTH, and slice to selected time window
  const { activeSeriesList, allDayNums, minDay, maxDay } = useMemo(() => {
    const preResampled = activeCandidates.map((meta) => {
      const raw: PlottedPoint[] = (seriesMap[meta.id] || [])
        .filter((d) => d.actual !== null && !Number.isNaN(d.actual))
        .map((d) => {
          const ds = normalizeDateStr(d.period, d.release_date);
          return {
            dayNum: dateStrToDayNum(ds),
            dateStr: ds,
            val: Number(d.actual),
          };
        })
        .sort((a, b) => a.dayNum - b.dayNum);

      // Deduplicate identical dayNums (keep last)
      const dedupMap = new Map<number, PlottedPoint>();
      for (const p of raw) dedupMap.set(p.dayNum, p);
      const dedup = Array.from(dedupMap.values());

      return {
        meta,
        fullPoints: resamplePoints(dedup, granularity),
      };
    });

    const globalMax = preResampled.reduce((mx, s) => {
      const last = s.fullPoints[s.fullPoints.length - 1];
      return last && last.dayNum > mx ? last.dayNum : mx;
    }, 0);

    const globalMin = preResampled.reduce((mn, s) => {
      const first = s.fullPoints[0];
      return first && first.dayNum < mn ? first.dayNum : mn;
    }, Number.POSITIVE_INFINITY);

    const effectiveMax = globalMax > 0 ? globalMax : dateStrToDayNum("2026-12-04");
    const windowDays = RANGE_DAYS[timeRange];
    const cutoffMin =
      windowDays !== null
        ? effectiveMax - windowDays
        : Number.isFinite(globalMin)
        ? globalMin
        : effectiveMax - 365;

    const sliced = preResampled.map(({ meta, fullPoints }) => {
      let pts = fullPoints.filter((p) => p.dayNum >= cutoffMin);

      // For policy step curves (e.g. monthly LPR or FOMC target), carry latest prior value
      // at the left window boundary and extend horizontally to effectiveMax so daily comparisons align cleanly.
      if (meta.stepCurve && fullPoints.length > 0) {
        let prior: PlottedPoint | null = null;
        for (const p of fullPoints) {
          if (p.dayNum <= cutoffMin) prior = p;
        }
        if (prior && (pts.length === 0 || pts[0].dayNum > cutoffMin)) {
          pts = [
            { dayNum: cutoffMin, dateStr: dayNumToDateStr(cutoffMin), val: prior.val },
            ...pts,
          ];
        }
        const lastPt = pts[pts.length - 1];
        if (lastPt && lastPt.dayNum < effectiveMax) {
          pts = [
            ...pts,
            {
              dayNum: effectiveMax,
              dateStr: dayNumToDateStr(effectiveMax),
              val: lastPt.val,
            },
          ];
        }
      } else if (pts.length < 2 && fullPoints.length > 0) {
        // Ensure monthly series still show recent context on narrow 3M window
        pts = fullPoints.slice(-Math.min(4, fullPoints.length));
      }

      return { meta, points: pts };
    });

    const daySet = Array.from(
      new Set(sliced.flatMap((s) => s.points.map((p) => p.dayNum)))
    ).sort((a, b) => a - b);

    const mnD = daySet.length ? daySet[0] : cutoffMin;
    const mxD = daySet.length ? daySet[daySet.length - 1] : effectiveMax;

    return {
      activeSeriesList: sliced,
      allDayNums: daySet,
      minDay: mnD,
      maxDay: mxD,
    };
  }, [activeCandidates, seriesMap, granularity, timeRange]);

  const daySpan = Math.max(1, maxDay - minDay);

  const values = activeSeriesList.flatMap((s) => s.points.map((p) => p.val));
  const rawMin = values.length ? Math.min(...values) : 0;
  const rawMax = values.length ? Math.max(...values) : 5;
  const padVal = Math.max(0.15, (rawMax - rawMin) * 0.12);
  const minV = Number((rawMin - padVal).toFixed(2));
  const maxV = Number((rawMax + padVal).toFixed(2));
  const span = Math.max(0.3, maxV - minV);

  const W = dims.width;
  const H = dims.height;
  const padL = 50;
  const padR = 18;
  const padT = 14;
  const padB = 26;
  const plotW = Math.max(100, W - padL - padR);
  const plotH = Math.max(80, H - padT - padB);

  const xOfDay = (dNum: number) => {
    if (maxDay === minDay) return padL + plotW / 2;
    return padL + ((dNum - minDay) / daySpan) * plotW;
  };
  const yOf = (val: number) => padT + (1 - (val - minV) / span) * plotH;

  const xTicks = useMemo(() => {
    if (allDayNums.length === 0) return [];
    const count = W >= 560 ? 6 : 4;
    const ticks: number[] = [];
    for (let i = 0; i < count; i++) {
      ticks.push(Math.round(minDay + (i / (count - 1)) * daySpan));
    }
    return Array.from(new Set(ticks));
  }, [allDayNums.length, W, minDay, daySpan]);

  const formatTickDate = (dNum: number) => {
    const ds = dayNumToDateStr(dNum);
    if (granularity === "MONTH") return ds.slice(0, 7);
    if (daySpan <= 200) return ds.slice(5); // MM-DD for 3M/6M zoom
    return ds; // YYYY-MM-DD for 1Y/ALL
  };

  const handleMouseMove = (e: React.MouseEvent<SVGSVGElement>) => {
    if (allDayNums.length === 0) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const relX = e.clientX - rect.left;
    const ratio = Math.min(1, Math.max(0, (relX - padL) / plotW));
    const targetDay = minDay + ratio * daySpan;

    // Binary search nearest dayNum in allDayNums
    let lo = 0;
    let hi = allDayNums.length - 1;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (allDayNums[mid] < targetDay) lo = mid + 1;
      else hi = mid;
    }
    let best = allDayNums[lo];
    if (lo > 0 && Math.abs(allDayNums[lo - 1] - targetDay) < Math.abs(best - targetDay)) {
      best = allDayNums[lo - 1];
    }
    setHoverDayNum(best);
  };

  const hoverDateLabel = useMemo(() => {
    if (hoverDayNum === null) return null;
    const ds = dayNumToDateStr(hoverDayNum);
    return granularity === "MONTH" ? ds.slice(0, 7) : ds;
  }, [hoverDayNum, granularity]);

  const buildSvgPath = (points: PlottedPoint[], isStep?: boolean): string => {
    if (points.length === 0) return "";
    if (!isStep || granularity === "MONTH") {
      return points
        .map((pt, i) => `${i === 0 ? "M" : "L"} ${xOfDay(pt.dayNum).toFixed(1)} ${yOf(pt.val).toFixed(1)}`)
        .join(" ");
    }
    // Step-after path for policy target rates (FFR, LPR)
    const cmds: string[] = [];
    for (let i = 0; i < points.length; i++) {
      const x = xOfDay(points[i].dayNum).toFixed(1);
      const y = yOf(points[i].val).toFixed(1);
      if (i === 0) {
        cmds.push(`M ${x} ${y}`);
      } else {
        const prevY = yOf(points[i - 1].val).toFixed(1);
        cmds.push(`L ${x} ${prevY} L ${x} ${y}`);
      }
    }
    return cmds.join(" ");
  };

  return (
    <div className="flex flex-col rounded-xl border border-slate-800 bg-slate-900/75 p-4">
      {/* Title + Frequency & Window Controls */}
      <div className="mb-2 flex flex-wrap items-start justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold text-slate-100">{title}</h3>
          <p className="text-xs text-slate-400">{subtitle}</p>
        </div>

        {/* Granularity (Day / Week / Month) & Time Window (3M / 6M / 1Y / ALL) */}
        <div className="flex flex-wrap items-center gap-1.5">
          <div className="inline-flex rounded-lg border border-slate-800 bg-slate-950 p-0.5 text-[11px]">
            {(
              [
                ["DAY", "按天(日频)"],
                ["WEEK", "按周(周频)"],
                ["MONTH", "按月"],
              ] as Array<[MacroGranularity, string]>
            ).map(([g, label]) => (
              <button
                key={g}
                type="button"
                onClick={() => setGranularity(g)}
                className={`rounded-md px-2 py-0.5 transition ${
                  granularity === g
                    ? "keep-white bg-indigo-600 font-medium text-white"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          <div className="inline-flex rounded-lg border border-slate-800 bg-slate-950 p-0.5 text-[11px]">
            {(
              [
                ["3M", "近3月"],
                ["6M", "近6月"],
                ["1Y", "近1年"],
                ["ALL", "全部"],
              ] as Array<[MacroTimeRange, string]>
            ).map(([rng, label]) => (
              <button
                key={rng}
                type="button"
                onClick={() => setTimeRange(rng)}
                className={`rounded-md px-2 py-0.5 transition ${
                  timeRange === rng
                    ? "border border-cyan-500/40 bg-cyan-500/15 font-medium text-cyan-300"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Quick Presets Row */}
      <div className="mb-2 flex flex-wrap items-center justify-between gap-1.5">
        <div className="flex flex-wrap items-center gap-1">
          <span className="mr-0.5 text-[11px] text-slate-500">组合预设：</span>
          {presets.map((pr) => {
            const isMatch =
              pr.ids.length === selectedIds.length &&
              pr.ids.every((id) => selectedIds.includes(id));
            return (
              <button
                key={pr.label}
                type="button"
                onClick={() => onChangeSelectedIds(pr.ids)}
                className={`rounded-md border px-2 py-0.5 text-[11px] transition ${
                  isMatch
                    ? "border-indigo-500 bg-indigo-500/20 font-medium text-indigo-300"
                    : "border-slate-800 bg-slate-950/70 text-slate-400 hover:border-slate-700 hover:text-slate-200"
                }`}
              >
                {pr.label}
              </button>
            );
          })}
          <button
            type="button"
            onClick={() => onChangeSelectedIds(candidates.map((c) => c.id))}
            className="rounded-md border border-slate-800 bg-slate-950/70 px-2 py-0.5 text-[11px] text-slate-400 hover:border-slate-700 hover:text-slate-200"
          >
            全选
          </button>
          <button
            type="button"
            onClick={() => onChangeSelectedIds([])}
            className="rounded-md border border-slate-800 bg-slate-950/70 px-2 py-0.5 text-[11px] text-slate-400 hover:border-slate-700 hover:text-slate-200"
          >
            清空
          </button>
        </div>

        <span className="font-mono text-[10px] text-slate-500">
          {allDayNums.length > 0
            ? `${dayNumToDateStr(minDay)} ~ ${dayNumToDateStr(maxDay)} (${allDayNums.length}个时间点)`
            : "--"}
        </span>
      </div>

      {/* Interactive Curve Selector Chips */}
      <div className="mb-2.5 flex flex-wrap items-center gap-1.5 rounded-lg border border-slate-800/80 bg-slate-950/50 p-2">
        <span className="mr-1 text-[11px] text-slate-400">
          勾选曲线 ({activeCandidates.length}/{candidates.length})：
        </span>
        {candidates.map((c) => {
          const on = selectedIds.includes(c.id);
          const latestVal = latestMap[c.id]?.actual;
          return (
            <button
              key={c.id}
              type="button"
              onClick={() => toggleOne(c.id)}
              title={`${c.fullName} (${c.nativeFreq === "DAILY" ? "日频更新" : "月频发布"}) — 点击${
                on ? "隐藏" : "显示"
              }该曲线`}
              className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-1 text-[11px] transition ${
                on
                  ? "border-slate-700 bg-slate-900 text-slate-100 shadow-sm"
                  : "border-slate-800/60 bg-slate-950/40 text-slate-500 opacity-65 hover:opacity-100"
              }`}
              style={on ? { borderColor: `${c.color}80` } : undefined}
            >
              <span
                className="inline-flex h-3 w-3 items-center justify-center rounded-sm"
                style={{
                  backgroundColor: on ? c.color : "transparent",
                  border: `1.5px solid ${c.color}`,
                }}
              >
                {on && <Check className="h-2.5 w-2.5 text-slate-950 stroke-[3]" />}
              </span>
              <span className="font-medium">{c.shortLabel}</span>
              {latestVal !== undefined && latestVal !== null && (
                <span className="font-mono text-[10px] text-slate-400">{latestVal}%</span>
              )}
            </button>
          );
        })}
      </div>

      {/* Hover Readout Strip */}
      <div className="mb-1.5 flex min-h-[20px] flex-wrap items-center gap-x-3 gap-y-1 font-mono text-[11px]">
        {hoverDateLabel && hoverDayNum !== null ? (
          <>
            <span className="rounded bg-slate-800 px-1.5 py-0.5 font-semibold text-white">
              {hoverDateLabel}
            </span>
            {activeSeriesList.map(({ meta, points }) => {
              let matched: PlottedPoint | null = null;
              for (const p of points) {
                if (p.dayNum <= hoverDayNum) matched = p;
                else break;
              }
              return (
                <span key={meta.id} className="inline-flex items-center gap-1 text-slate-300">
                  <span
                    className="inline-block h-2 w-2 rounded-full"
                    style={{ backgroundColor: meta.color }}
                  />
                  {meta.shortLabel}:{" "}
                  <strong className="text-white">
                    {matched ? `${matched.val.toFixed(2)}%` : "--"}
                  </strong>
                </span>
              );
            })}
          </>
        ) : (
          <span className="font-sans text-[11px] text-slate-500">
            支持右上角「按天 / 按周 / 按月」及时间窗口自由缩放；悬停图表可逐日/逐周对比多条利率读数
          </span>
        )}
      </div>

      {/* SVG Plot Area or Empty State */}
      <div ref={wrapRef} className="h-[clamp(240px,30vh,370px)] w-full">
        {activeSeriesList.length === 0 ? (
          <div className="flex h-full flex-col items-center justify-center gap-2 rounded-lg border border-dashed border-slate-800 bg-slate-950/30 text-xs text-slate-400">
            <EyeOff className="h-5 w-5 text-slate-500" />
            <span>当前未勾选任何数据曲线</span>
            <button
              type="button"
              onClick={() => onChangeSelectedIds(defaultIds)}
              className="inline-flex items-center gap-1 rounded-lg border border-indigo-500/40 bg-indigo-500/15 px-3 py-1 text-xs font-medium text-indigo-300 hover:bg-indigo-500/25"
            >
              <RotateCcw className="h-3 w-3" />
              恢复默认推荐曲线
            </button>
          </div>
        ) : (
          <svg
            width={W}
            height={H}
            onMouseMove={handleMouseMove}
            onMouseLeave={() => setHoverDayNum(null)}
            className="block cursor-crosshair overflow-visible"
          >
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
                  <text
                    x={padL - 6}
                    y={y + 4}
                    textAnchor="end"
                    className="fill-slate-500 font-mono text-[10px]"
                  >
                    {v.toFixed(2)}%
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

            {/* Hover Vertical Crosshair */}
            {hoverDayNum !== null && (
              <line
                x1={xOfDay(hoverDayNum)}
                x2={xOfDay(hoverDayNum)}
                y1={padT}
                y2={padT + plotH}
                stroke="#6366f1"
                strokeDasharray="3 3"
                strokeWidth={1.2}
              />
            )}

            {activeSeriesList.map(({ meta, points }) => {
              if (points.length === 0) return null;
              const dPath = buildSvgPath(points, meta.stepCurve);
              const showAllDots = points.length <= 48 && !meta.stepCurve;
              const lastPt = points[points.length - 1];

              let hoverMatched: PlottedPoint | null = null;
              if (hoverDayNum !== null) {
                for (const p of points) {
                  if (p.dayNum <= hoverDayNum) hoverMatched = p;
                  else break;
                }
              }

              return (
                <g key={meta.id}>
                  <path
                    d={dPath}
                    fill="none"
                    stroke={meta.color}
                    strokeWidth={1.9}
                    strokeLinejoin="round"
                    strokeLinecap="round"
                    strokeDasharray={meta.dashed ? "5 3" : undefined}
                  />

                  {showAllDots ? (
                    points.map((pt) => (
                      <circle
                        key={`${meta.id}-${pt.dayNum}`}
                        cx={xOfDay(pt.dayNum)}
                        cy={yOf(pt.val)}
                        r={hoverDayNum === pt.dayNum ? 4.2 : 2.5}
                        fill={meta.color}
                      >
                        <title>{`${meta.fullName} (${pt.dateStr}): ${pt.val}%`}</title>
                      </circle>
                    ))
                  ) : (
                    lastPt && (
                      <circle
                        cx={xOfDay(lastPt.dayNum)}
                        cy={yOf(lastPt.val)}
                        r={2.8}
                        fill={meta.color}
                      >
                        <title>{`${meta.fullName} (${lastPt.dateStr}): ${lastPt.val}%`}</title>
                      </circle>
                    )
                  )}

                  {hoverMatched && hoverDayNum !== null && (
                    <circle
                      cx={xOfDay(meta.stepCurve ? hoverDayNum : hoverMatched.dayNum)}
                      cy={yOf(hoverMatched.val)}
                      r={4.2}
                      fill={meta.color}
                      stroke="rgb(var(--fs-slate-950))"
                      strokeWidth={1.5}
                    />
                  )}
                </g>
              );
            })}

            {xTicks.map((dNum) => (
              <text
                key={dNum}
                x={xOfDay(dNum)}
                y={H - 6}
                textAnchor="middle"
                className="fill-slate-500 font-mono text-[10px]"
              >
                {formatTickDate(dNum)}
              </text>
            ))}
          </svg>
        )}
      </div>
    </div>
  );
}
