"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  CalendarClock,
  CalendarDays,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  Globe2,
  PlusCircle,
  RefreshCw,
  TrendingUp,
} from "lucide-react";
import { apiFetch, MacroCalendarItem, MacroOverview } from "@/lib/api";
import {
  DEFAULT_INFLATION_CHART_IDS,
  DEFAULT_RATE_CHART_IDS,
  MACRO_SERIES_CATALOG,
  MacroSeriesMeta,
} from "./macro/catalog";
import MacroRateDirectory from "./macro/MacroRateDirectory";
import SelectableMacroChart from "./macro/SelectableMacroChart";

function formatRelativeDays(days: number, status: "released" | "upcoming"): string {
  if (days === 0) return status === "upcoming" ? "今日待发" : "今日已发";
  if (days === 1) return "明日";
  if (days > 1) return `${days}天后`;
  if (days === -1) return "昨日";
  return `${Math.abs(days)}天前`;
}

function MacroCalendarBlock({
  items,
  todayStr,
  regionFilter,
  onChangeRegion,
  onQuickAddDate,
}: {
  items: MacroCalendarItem[];
  todayStr: string;
  regionFilter: "ALL" | "CN" | "US";
  onChangeRegion: (r: "ALL" | "CN" | "US") => void;
  onQuickAddDate: (dt: string) => void;
}) {
  const initParts = (todayStr || new Date().toISOString().slice(0, 10)).split("-");
  const todayY = Number(initParts[0]) || 2026;
  const todayM = Number(initParts[1]) || 12;

  const [viewYear, setViewYear] = useState<number>(todayY);
  const [viewMonth, setViewMonth] = useState<number>(todayM);
  const [selectedDate, setSelectedDate] = useState<string | null>(null);

  const filteredItems = useMemo(
    () => items.filter((it) => (regionFilter === "ALL" ? true : it.region === regionFilter)),
    [items, regionFilter]
  );

  const byDate = useMemo(() => {
    const map: Record<string, MacroCalendarItem[]> = {};
    for (const it of filteredItems) {
      if (!map[it.date]) map[it.date] = [];
      map[it.date].push(it);
    }
    return map;
  }, [filteredItems]);

  const upcomingList = useMemo(
    () =>
      filteredItems
        .filter((it) => it.status === "upcoming")
        .sort((a, b) => `${a.date} ${a.time}`.localeCompare(`${b.date} ${b.time}`))
        .slice(0, 6),
    [filteredItems]
  );

  const recentReleasedList = useMemo(
    () =>
      filteredItems
        .filter((it) => it.status === "released")
        .sort((a, b) => `${b.date} ${b.time}`.localeCompare(`${a.date} ${a.time}`))
        .slice(0, 5),
    [filteredItems]
  );

  const nextHeadline = upcomingList[0] || null;

  const shiftMonth = (delta: number) => {
    const total = viewYear * 12 + (viewMonth - 1) + delta;
    const ny = Math.floor(total / 12);
    const nm = (total % 12) + 1;
    setViewYear(ny);
    setViewMonth(nm);
  };

  const firstWeekdayMon0 = (new Date(viewYear, viewMonth - 1, 1).getDay() + 6) % 7;
  const daysInMonth = new Date(viewYear, viewMonth, 0).getDate();
  const ymPrefix = `${viewYear}-${String(viewMonth).padStart(2, "0")}`;

  const selectedDayItems = selectedDate ? byDate[selectedDate] || [] : [];

  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/75 p-4">
      {/* Top Bar */}
      <div className="mb-3.5 flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-3">
        <div className="flex flex-wrap items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-500/15 text-indigo-400">
            <CalendarDays className="h-4 w-4" />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-sm font-semibold text-white">
                宏观消息与利率决议日历（近期已公布 & 即将更新）
              </h3>
              <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] text-slate-400">
                北京时间 UTC+8
              </span>
            </div>
            <p className="mt-0.5 text-xs text-slate-400">
              {nextHeadline ? (
                <>
                  下一场重磅更新：
                  <span className="ml-1 font-mono font-semibold text-amber-300">
                    {formatRelativeDays(nextHeadline.days_from_today, "upcoming")} ({nextHeadline.date}{" "}
                    {nextHeadline.time})
                  </span>{" "}
                  · <span className="text-slate-200">{nextHeadline.title}</span>
                </>
              ) : (
                "追踪央行 LPR、美联储 FOMC 议息、中美 CPI/PPI 与非农就业数据更新时间"
              )}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {/* Month Switcher */}
          <div className="inline-flex items-center rounded-lg border border-slate-800 bg-slate-950 p-0.5 text-xs">
            <button
              type="button"
              onClick={() => shiftMonth(-1)}
              className="rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-white"
              title="上一月"
            >
              <ChevronLeft className="h-3.5 w-3.5" />
            </button>
            <span className="px-2.5 font-mono font-semibold text-white">
              {viewYear}年 {String(viewMonth).padStart(2, "0")}月
            </span>
            <button
              type="button"
              onClick={() => shiftMonth(1)}
              className="rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-white"
              title="下一月"
            >
              <ChevronRight className="h-3.5 w-3.5" />
            </button>
            {(viewYear !== todayY || viewMonth !== todayM || selectedDate) && (
              <button
                type="button"
                onClick={() => {
                  setViewYear(todayY);
                  setViewMonth(todayM);
                  setSelectedDate(null);
                }}
                className="ml-1 rounded bg-slate-800 px-2 py-0.5 text-[11px] text-indigo-300 hover:bg-slate-700"
              >
                回到今日
              </button>
            )}
          </div>

          {/* Region Filter */}
          <div className="inline-flex rounded-lg border border-slate-800 bg-slate-950 p-0.5 text-xs">
            {(
              [
                ["ALL", "全部"],
                ["CN", "中国"],
                ["US", "美国"],
              ] as const
            ).map(([k, label]) => (
              <button
                key={k}
                type="button"
                onClick={() => onChangeRegion(k)}
                className={`rounded-md px-2.5 py-1 transition ${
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
      </div>

      {/* Main Split: Left Monthly Grid + Right Upcoming & Recent Schedule */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        {/* Left: Monthly Calendar Grid */}
        <div className="xl:col-span-7">
          <div className="mb-1.5 grid grid-cols-7 text-center text-[11px] font-medium text-slate-400">
            {["周一", "周二", "周三", "周四", "周五", "周六", "周日"].map((w) => (
              <div key={w} className="py-1">
                {w}
              </div>
            ))}
          </div>

          <div className="grid grid-cols-7 gap-1.5">
            {Array.from({ length: firstWeekdayMon0 }).map((_, idx) => (
              <div
                key={`pad-${idx}`}
                className="min-h-[68px] rounded-lg border border-transparent bg-slate-950/20"
              />
            ))}

            {Array.from({ length: daysInMonth }).map((_, idx) => {
              const dayNum = idx + 1;
              const dtStr = `${ymPrefix}-${String(dayNum).padStart(2, "0")}`;
              const dayEvents = byDate[dtStr] || [];
              const isToday = dtStr === todayStr;
              const isSelected = dtStr === selectedDate;
              const hasUpcoming = dayEvents.some((e) => e.status === "upcoming");

              return (
                <button
                  key={dtStr}
                  type="button"
                  onClick={() => setSelectedDate((prev) => (prev === dtStr ? null : dtStr))}
                  className={`flex min-h-[68px] flex-col justify-between rounded-lg border p-1.5 text-left transition ${
                    isSelected
                      ? "border-indigo-500 bg-indigo-950/30 ring-1 ring-indigo-500"
                      : isToday
                      ? "border-indigo-500/60 bg-indigo-950/20"
                      : dayEvents.length > 0
                      ? hasUpcoming
                        ? "border-amber-500/35 bg-slate-950/75 hover:border-amber-500/60"
                        : "border-slate-700/80 bg-slate-950/60 hover:border-slate-600"
                      : "border-slate-800/60 bg-slate-950/35 hover:border-slate-700"
                  }`}
                >
                  <div className="flex w-full items-center justify-between">
                    <span
                      className={`font-mono text-xs font-semibold ${
                        isToday
                          ? "text-indigo-400"
                          : dayEvents.length > 0
                          ? "text-white"
                          : "text-slate-400"
                      }`}
                    >
                      {dayNum}
                    </span>
                    {isToday && (
                      <span className="keep-white rounded bg-indigo-600 px-1 py-0.2 text-[9px] font-bold text-white">
                        今
                      </span>
                    )}
                  </div>

                  <div className="mt-1 flex w-full flex-col gap-1">
                    {dayEvents.slice(0, 2).map((ev) => {
                      const isUp = ev.status === "upcoming";
                      return (
                        <div
                          key={ev.id}
                          className={`truncate rounded px-1 py-0.5 text-[10px] font-medium leading-tight ${
                            isUp
                              ? ev.region === "US"
                                ? "bg-indigo-500/20 text-indigo-300"
                                : "bg-amber-500/20 text-amber-300"
                              : "bg-emerald-500/15 text-emerald-300"
                          }`}
                          title={`${ev.time} ${ev.title}`}
                        >
                          <span className="font-mono">{ev.time}</span> {ev.short_tag}
                        </div>
                      );
                    })}
                    {dayEvents.length > 2 && (
                      <span className="px-1 font-mono text-[9px] text-slate-400">
                        +{dayEvents.length - 2} 项更新
                      </span>
                    )}
                  </div>
                </button>
              );
            })}
          </div>

          <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400">
            <div className="flex flex-wrap items-center gap-3">
              <span className="inline-flex items-center gap-1">
                <span className="h-2 w-2 rounded-full bg-amber-400" /> 即将公布 (中国)
              </span>
              <span className="inline-flex items-center gap-1">
                <span className="h-2 w-2 rounded-full bg-indigo-400" /> 即将公布 (美国/FOMC)
              </span>
              <span className="inline-flex items-center gap-1">
                <span className="h-2 w-2 rounded-full bg-emerald-400" /> 最近已公布
              </span>
            </div>
            <span>点击日历格子可筛选单日详情</span>
          </div>
        </div>

        {/* Right: Upcoming Countdown + Recent Released Feed */}
        <div className="flex flex-col justify-between rounded-xl border border-slate-800 bg-slate-950/50 p-3.5 xl:col-span-5">
          {selectedDate ? (
            <div className="space-y-3">
              <div className="flex items-center justify-between border-b border-slate-800 pb-2.5">
                <div>
                  <span className="font-mono text-xs font-bold text-white">{selectedDate}</span>
                  <span className="ml-2 text-xs text-slate-400">
                    当日宏观日程 ({selectedDayItems.length} 项)
                  </span>
                </div>
                <div className="flex items-center gap-2 text-xs">
                  <button
                    type="button"
                    onClick={() => onQuickAddDate(selectedDate)}
                    className="text-indigo-400 hover:underline"
                  >
                    + 记录该日事件
                  </button>
                  <button
                    type="button"
                    onClick={() => setSelectedDate(null)}
                    className="rounded bg-slate-800 px-2 py-0.5 text-[11px] text-slate-300 hover:bg-slate-700"
                  >
                    返回近期全景
                  </button>
                </div>
              </div>

              {selectedDayItems.length === 0 ? (
                <div className="py-10 text-center text-xs text-slate-400">
                  该日期暂无预设例行宏观数据发布
                </div>
              ) : (
                <div className="space-y-2">
                  {selectedDayItems.map((it) => (
                    <div
                      key={it.id}
                      className="rounded-lg border border-slate-800 bg-slate-900/80 p-3 text-xs"
                    >
                      <div className="flex items-center justify-between">
                        <div className="flex items-center gap-1.5">
                          <span className="font-mono font-semibold text-indigo-300">
                            {it.time}
                          </span>
                          <span
                            className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                              it.region === "US"
                                ? "bg-blue-500/15 text-blue-300"
                                : "bg-red-500/15 text-red-300"
                            }`}
                          >
                            {it.region === "US" ? "US" : "CN"}
                          </span>
                        </div>
                        <span
                          className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${
                            it.status === "upcoming"
                              ? "bg-amber-500/15 text-amber-300"
                              : "bg-emerald-500/15 text-emerald-300"
                          }`}
                        >
                          {it.status === "upcoming" ? "即将更新" : "已公布"} ·{" "}
                          {formatRelativeDays(it.days_from_today, it.status)}
                        </span>
                      </div>
                      <div className="mt-1.5 font-semibold text-white">{it.title}</div>
                      <div className="mt-1.5 flex flex-wrap gap-3 font-mono text-[11px] text-slate-400">
                        {it.actual && (
                          <span>
                            公布值: <strong className="text-emerald-300">{it.actual}</strong>
                          </span>
                        )}
                        {it.forecast && <span>预期: {it.forecast}</span>}
                        {it.previous && <span>前值: {it.previous}</span>}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          ) : (
            <div className="space-y-3.5">
              {/* Upcoming Sub-list */}
              <div>
                <div className="mb-2 flex items-center justify-between">
                  <span className="flex items-center gap-1.5 text-xs font-semibold text-amber-300">
                    <Clock className="h-3.5 w-3.5" />
                    即将发生 · 宏观更新时间预告
                  </span>
                  <span className="text-[10px] text-slate-500">按更新时间由近及远</span>
                </div>

                <div className="space-y-1.5">
                  {upcomingList.length === 0 ? (
                    <div className="rounded-lg bg-slate-900/60 p-3 text-xs text-slate-400">
                      近期暂无待公布日程
                    </div>
                  ) : (
                    upcomingList.map((it) => (
                      <div
                        key={it.id}
                        onClick={() => {
                          const [y, m] = it.date.split("-").map(Number);
                          if (y && m) {
                            setViewYear(y);
                            setViewMonth(m);
                          }
                          setSelectedDate(it.date);
                        }}
                        className="flex cursor-pointer items-center justify-between gap-2 rounded-lg border border-slate-800/90 bg-slate-900/75 px-3 py-2 text-xs transition hover:border-amber-500/50"
                      >
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-1.5">
                            <span className="font-mono text-[11px] font-semibold text-slate-200">
                              {it.date.slice(5)} {it.time}
                            </span>
                            <span
                              className={`rounded px-1 py-0.2 text-[9px] font-semibold ${
                                it.region === "US"
                                  ? "bg-blue-500/15 text-blue-300"
                                  : "bg-red-500/15 text-red-300"
                              }`}
                            >
                              {it.region}
                            </span>
                            <span className="truncate font-medium text-white">{it.title}</span>
                          </div>
                          {it.previous && (
                            <div className="mt-0.5 font-mono text-[10px] text-slate-400">
                              前值参考: {it.previous}
                            </div>
                          )}
                        </div>
                        <span className="shrink-0 rounded bg-amber-500/15 px-2 py-0.5 font-mono text-[10px] font-semibold text-amber-300">
                          {formatRelativeDays(it.days_from_today, "upcoming")}
                        </span>
                      </div>
                    ))
                  )}
                </div>
              </div>

              {/* Recent Released Sub-list */}
              <div className="border-t border-slate-800 pt-3">
                <div className="mb-2 flex items-center justify-between">
                  <span className="flex items-center gap-1.5 text-xs font-semibold text-emerald-300">
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    最近已发生 · 已更新数据回顾
                  </span>
                  <span className="text-[10px] text-slate-500">最新落地优先</span>
                </div>

                <div className="space-y-1.5">
                  {recentReleasedList.map((it) => (
                    <div
                      key={it.id}
                      onClick={() => {
                        const [y, m] = it.date.split("-").map(Number);
                        if (y && m) {
                          setViewYear(y);
                          setViewMonth(m);
                        }
                        setSelectedDate(it.date);
                      }}
                      className="flex cursor-pointer items-center justify-between gap-2 rounded-lg border border-slate-800/70 bg-slate-900/50 px-3 py-1.5 text-xs transition hover:border-emerald-500/40"
                    >
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-1.5">
                          <span className="font-mono text-[11px] text-slate-400">
                            {it.date.slice(5)} {it.time}
                          </span>
                          <span
                            className={`rounded px-1 py-0.2 text-[9px] font-semibold ${
                              it.region === "US"
                                ? "bg-blue-500/15 text-blue-300"
                                : "bg-red-500/15 text-red-300"
                            }`}
                          >
                            {it.region}
                          </span>
                          <span className="truncate text-slate-200">{it.title}</span>
                        </div>
                      </div>
                      <div className="flex shrink-0 items-center gap-1.5 font-mono text-[11px]">
                        {it.actual && (
                          <span className="font-semibold text-emerald-300">{it.actual}</span>
                        )}
                        <span className="text-[10px] text-slate-500">
                          {formatRelativeDays(it.days_from_today, "released")}
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
const RATE_CHART_STORAGE_KEY = "finsystems_macro_rate_chart_ids";
const INF_CHART_STORAGE_KEY = "finsystems_macro_inf_chart_ids";

const RATE_CHART_CANDIDATES: MacroSeriesMeta[] = MACRO_SERIES_CATALOG.filter(
  (m) => m.group !== "INFLATION"
);

const INFLATION_CHART_CANDIDATES: MacroSeriesMeta[] = [
  ...MACRO_SERIES_CATALOG.filter((m) => m.group === "INFLATION"),
  ...MACRO_SERIES_CATALOG.filter((m) =>
    ["US_SOFR", "US_10Y", "CN_10Y", "CN_LPR_1Y"].includes(m.id)
  ),
];

function loadSavedSeriesIds(key: string, fallback: string[]): string[] {
  if (typeof window === "undefined") return fallback;
  try {
    const raw = window.localStorage.getItem(key);
    if (!raw) return fallback;
    const parsed = JSON.parse(raw);
    if (Array.isArray(parsed) && parsed.every((x) => typeof x === "string")) {
      return parsed;
    }
  } catch {
    // ignore localStorage read errors
  }
  return fallback;
}

export default function MacroWorkspace() {
  const [data, setData] = useState<MacroOverview | null>(null);
  const [syncing, setSyncing] = useState(false);
  const [regionFilter, setRegionFilter] = useState<"ALL" | "CN" | "US">("ALL");
  const [showAddForm, setShowAddForm] = useState(false);
  const [rateChartIds, setRateChartIds] = useState<string[]>(DEFAULT_RATE_CHART_IDS);
  const [inflationChartIds, setInflationChartIds] = useState<string[]>(
    DEFAULT_INFLATION_CHART_IDS
  );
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

  useEffect(() => {
    setRateChartIds(loadSavedSeriesIds(RATE_CHART_STORAGE_KEY, DEFAULT_RATE_CHART_IDS));
    setInflationChartIds(
      loadSavedSeriesIds(INF_CHART_STORAGE_KEY, DEFAULT_INFLATION_CHART_IDS)
    );
  }, []);

  const updateRateChartIds = useCallback((nextIds: string[]) => {
    setRateChartIds(nextIds);
    try {
      window.localStorage.setItem(RATE_CHART_STORAGE_KEY, JSON.stringify(nextIds));
    } catch {
      // ignore localStorage quota errors
    }
  }, []);

  const updateInflationChartIds = useCallback((nextIds: string[]) => {
    setInflationChartIds(nextIds);
    try {
      window.localStorage.setItem(INF_CHART_STORAGE_KEY, JSON.stringify(nextIds));
    } catch {
      // ignore localStorage quota errors
    }
  }, []);

  const handleDirectoryToggle = useCallback(
    (meta: MacroSeriesMeta) => {
      if (meta.group === "INFLATION") {
        updateInflationChartIds(
          inflationChartIds.includes(meta.id)
            ? inflationChartIds.filter((id) => id !== meta.id)
            : [...inflationChartIds, meta.id]
        );
      } else {
        updateRateChartIds(
          rateChartIds.includes(meta.id)
            ? rateChartIds.filter((id) => id !== meta.id)
            : [...rateChartIds, meta.id]
        );
      }
    },
    [inflationChartIds, rateChartIds, updateInflationChartIds, updateRateChartIds]
  );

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
  const sofrSpread = data.derived.us_sofr_effr_spread_bp;
  const usTermSpread = data.derived.us_10y_2y_spread_bp;
  const cnTermSpread = data.derived.cn_10y_2y_spread_bp;

  const kpis: Array<{
    title: string;
    tag: string;
    period?: string;
    val?: number | null;
    prev?: number | null;
    custom?: string;
    subNote?: string;
    accentColor?: string;
  }> = [
    {
      title: "美国 SOFR 隔夜担保利率",
      val: L.US_SOFR?.actual,
      prev: L.US_SOFR?.previous,
      period: L.US_SOFR?.period,
      tag: "美元回购基准",
      subNote: `EFFR ${L.US_EFFR?.actual ?? "--"}% · 利差 ${
        sofrSpread !== undefined ? `${sofrSpread > 0 ? "+" : ""}${sofrSpread}bp` : "--"
      }`,
      accentColor: "#22d3ee",
    },
    {
      title: "FOMC 联邦基金利率上限",
      val: L.US_FFR?.actual,
      prev: L.US_FFR?.previous,
      period: L.US_FFR?.period,
      tag: "US政策上限",
      accentColor: "#60a5fa",
    },
    {
      title: "美债 2Y / 10Y 收益率",
      custom: `${L.US_2Y?.actual ?? "--"}% / ${L.US_10Y?.actual ?? "--"}%`,
      period: L.US_10Y?.period,
      tag: "港股/全球折现锚",
      subNote: `10Y-2Y 期限利差: ${
        usTermSpread !== undefined ? `${usTermSpread > 0 ? "+" : ""}${usTermSpread}bp` : "--"
      }`,
      accentColor: "#38bdf8",
    },
    {
      title: "美国 CPI 同比",
      val: L.US_CPI_YOY?.actual,
      prev: L.US_CPI_YOY?.previous,
      period: L.US_CPI_YOY?.period,
      tag: "US通胀",
      accentColor: "#a855f7",
    },
    {
      title: "中国 SHIBOR 隔夜 / 1W",
      custom: `${L.CN_SHIBOR_ON?.actual ?? "--"}% / ${L.CN_SHIBOR_1W?.actual ?? "--"}%`,
      period: L.CN_SHIBOR_ON?.period,
      tag: "国内银行间资金",
      subNote: `前值 O/N: ${L.CN_SHIBOR_ON?.previous ?? "--"}%`,
      accentColor: "#fbbf24",
    },
    {
      title: "中国 1Y / 5Y LPR",
      custom: `${L.CN_LPR_1Y?.actual ?? "--"}% / ${L.CN_LPR_5Y?.actual ?? "--"}%`,
      period: L.CN_LPR_1Y?.period,
      tag: "国内信贷基准",
      accentColor: "#f59e0b",
    },
    {
      title: "中债 2Y / 10Y 收益率",
      custom: `${L.CN_2Y?.actual ?? "--"}% / ${L.CN_10Y?.actual ?? "--"}%`,
      period: L.CN_10Y?.period,
      tag: "A股折现锚",
      subNote: `10Y-2Y 期限利差: ${
        cnTermSpread !== undefined ? `${cnTermSpread > 0 ? "+" : ""}${cnTermSpread}bp` : "--"
      }`,
      accentColor: "#ef4444",
    },
    {
      title: "中国 CPI / PPI 同比",
      custom: `${L.CN_CPI_YOY?.actual ?? "--"}% / ${L.CN_PPI_YOY?.actual ?? "--"}%`,
      period: L.CN_CPI_YOY?.period,
      tag: `剪刀差 ${data.derived.cn_cpi_ppi_scissors > 0 ? "+" : ""}${data.derived.cn_cpi_ppi_scissors}%`,
      accentColor: "#10b981",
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
              全球与国内核心宏观定价因子（SOFR · EFFR · FOMC · SHIBOR · LPR · 国债锚 · CPI/PPI）
            </h2>
            <p className="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-400">
              <span>
                SOFR-EFFR 流动性利差:{" "}
                <span className="font-mono text-cyan-300">
                  {sofrSpread !== undefined ? `${sofrSpread > 0 ? "+" : ""}${sofrSpread}` : "--"} bp
                </span>
              </span>
              <span>·</span>
              <span>
                中美 10Y 利差:{" "}
                <span className="font-mono text-amber-300">
                  {data.derived.us_cn_10y_spread_bp} bp
                </span>
              </span>
              <span>·</span>
              <span>
                美债 10Y-2Y:{" "}
                <span className="font-mono text-purple-300">
                  {usTermSpread !== undefined ? `${usTermSpread > 0 ? "+" : ""}${usTermSpread}` : "--"} bp
                </span>
              </span>
              <span>·</span>
              <span>
                中债 10Y-2Y:{" "}
                <span className="font-mono text-emerald-300">
                  {cnTermSpread !== undefined ? `${cnTermSpread > 0 ? "+" : ""}${cnTermSpread}` : "--"} bp
                </span>
              </span>
              <span>·</span>
              <span>
                国内实际利率近似(10Y-CPI):{" "}
                <span className="font-mono text-sky-300">{data.derived.cn_real_rate_approx}%</span>
              </span>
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
            className="keep-white inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3.5 py-1.5 text-xs font-medium text-white hover:bg-indigo-500 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${syncing ? "animate-spin" : ""}`} />
            {syncing ? "正在从 NY Fed / AKShare 同步..." : "同步最新宏观序列"}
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
            className="keep-white rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-500"
          >
            保存入库
          </button>
        </form>
      )}

      {/* KPI Grid (8 core cards including SOFR & SHIBOR) */}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        {kpis.map((card) => (
          <div
            key={card.title}
            className="rounded-xl border border-slate-800 bg-slate-900/70 p-3.5"
          >
            <div className="flex items-center justify-between text-[11px] text-slate-400">
              <span className="inline-flex items-center gap-1.5">
                {card.accentColor && (
                  <span
                    className="inline-block h-2 w-2 rounded-full"
                    style={{ backgroundColor: card.accentColor }}
                  />
                )}
                {card.tag}
              </span>
              <span className="font-mono">{card.period || "--"}</span>
            </div>
            <div className="mt-1 text-xs text-slate-300">{card.title}</div>
            <div className="mt-1.5 font-mono text-lg font-bold text-white tabular-nums xl:text-xl">
              {card.custom ? card.custom : card.val !== undefined ? `${card.val}%` : "--"}
            </div>
            {card.subNote ? (
              <div className="mt-1 font-mono text-[11px] text-slate-400">{card.subNote}</div>
            ) : (
              card.prev !== undefined &&
              card.prev !== null && (
                <div className="mt-1 font-mono text-[11px] text-slate-500">
                  前值: {card.prev}%
                </div>
              )
            )}
          </div>
        ))}
      </div>

      {/* Selectable Multi-Curve Macro Line Charts */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <SelectableMacroChart
          title="全球与国内货币市场 (SOFR/SHIBOR)、政策利率与国债收益率曲线"
          subtitle="默认按天(日频)展示交易日高频波动，支持一键切换按周/按月及自由勾选曲线"
          candidates={RATE_CHART_CANDIDATES}
          selectedIds={rateChartIds}
          onChangeSelectedIds={updateRateChartIds}
          defaultIds={DEFAULT_RATE_CHART_IDS}
          defaultGranularity="DAY"
          defaultRange="1Y"
          presets={[
            { label: "核心默认", ids: DEFAULT_RATE_CHART_IDS },
            { label: "美元流动性(SOFR·EFFR·FFR)", ids: ["US_SOFR", "US_EFFR", "US_FFR"] },
            { label: "美债期限(SOFR·2Y·10Y)", ids: ["US_SOFR", "US_2Y", "US_10Y"] },
            {
              label: "国内资金(SHIBOR·LPR·10Y)",
              ids: ["CN_SHIBOR_ON", "CN_SHIBOR_1W", "CN_LPR_1Y", "CN_LPR_5Y", "CN_2Y", "CN_10Y"],
            },
            { label: "中美2Y/10Y国债", ids: ["US_2Y", "US_10Y", "CN_2Y", "CN_10Y"] },
          ]}
          seriesMap={data.series}
          latestMap={data.latest}
        />

        <SelectableMacroChart
          title="中美通胀周期与名义利率跨维对比 (CPI · PPI · 可叠加日频利率锚)"
          subtitle="支持按天/按周/按月在 CPI/PPI 通胀曲线上叠加日频 SOFR、10Y 国债或 LPR"
          candidates={INFLATION_CHART_CANDIDATES}
          selectedIds={inflationChartIds}
          onChangeSelectedIds={updateInflationChartIds}
          defaultIds={DEFAULT_INFLATION_CHART_IDS}
          defaultGranularity="WEEK"
          defaultRange="ALL"
          presets={[
            { label: "通胀默认", ids: DEFAULT_INFLATION_CHART_IDS },
            { label: "美国实际利率(SOFR·10Y vs CPI)", ids: ["US_SOFR", "US_10Y", "US_CPI_YOY"] },
            {
              label: "国内实际利率(10Y·LPR vs CPI/PPI)",
              ids: ["CN_10Y", "CN_LPR_1Y", "CN_CPI_YOY", "CN_PPI_YOY"],
            },
          ]}
          seriesMap={data.series}
          latestMap={data.latest}
        />
      </div>

      {/* Full Macro & Money-Market Rate Directory Table (with Chart Visibility Toggles) */}
      <MacroRateDirectory
        latestMap={data.latest}
        seriesMap={data.series}
        rateChartSelectedIds={rateChartIds}
        inflationChartSelectedIds={inflationChartIds}
        onToggleOnChart={handleDirectoryToggle}
      />

      {/* Macro Release & Rate Decision Calendar Block */}
      <MacroCalendarBlock
        items={data.calendar || []}
        todayStr={data.today || new Date().toISOString().slice(0, 10)}
        regionFilter={regionFilter}
        onChangeRegion={setRegionFilter}
        onQuickAddDate={(dt) => {
          setNewEvt((prev) => ({ ...prev, event_date: dt }));
          setShowAddForm(true);
        }}
      />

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
                    ? "keep-white bg-indigo-600 font-medium text-white"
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
