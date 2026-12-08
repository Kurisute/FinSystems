"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity,
  Calculator,
  FlaskConical,
  FolderCog,
  FolderPlus,
  Plus,
  RefreshCw,
  Search,
  Sparkles,
  Trash2,
} from "lucide-react";
import KlineChart from "@/components/KlineChart";
import {
  getGroupColorMeta,
  getItemGroups,
  GroupManagerModal,
  StockGroupPopover,
} from "@/components/WatchlistGroupManager";
import {
  ActiveValuationAnchor,
  apiFetch,
  formatCompactTurnover,
  formatMoney,
  KlineBar,
  MacroMarker,
  Quote,
} from "@/lib/api";
import { useSettings } from "@/lib/settings-context";

interface MarketWorkspaceProps {
  selectedSymbol: string;
  onSelectSymbol: (sym: string) => void;
  onJumpToValuation: (sym: string) => void;
  onJumpToBacktest: (sym: string) => void;
}

interface SearchHit {
  symbol: string;
  name: string;
  market: string;
  currency: string;
  type: string;
}

export default function MarketWorkspace({
  selectedSymbol,
  onSelectSymbol,
  onJumpToValuation,
  onJumpToBacktest,
}: MarketWorkspaceProps) {
  const {
    watchlist,
    watchlistGroups,
    indices,
    wsConnected,
    activeProvider,
    pollIntervalSec,
    refreshWatchlist,
    settings,
  } = useSettings();

  const [activeGroup, setActiveGroup] = useState<string>("__ALL__");
  const [showGroupModal, setShowGroupModal] = useState(false);
  const [inlineCreatingGroup, setInlineCreatingGroup] = useState(false);
  const [inlineGroupName, setInlineGroupName] = useState("");
  const [dragOverGroup, setDragOverGroup] = useState<string | null>(null);

  const [period, setPeriod] = useState<"day" | "week" | "month">("day");
  const [adjust, setAdjust] = useState<"qfq" | "hfq" | "none">("qfq");
  const [showMacro, setShowMacro] = useState(true);
  const [bars, setBars] = useState<KlineBar[]>([]);
  const [macroMarkers, setMacroMarkers] = useState<MacroMarker[]>([]);
  const [activeQuote, setActiveQuote] = useState<Quote | null>(null);
  const [klineValuation, setKlineValuation] = useState<ActiveValuationAnchor | null>(null);
  const [loadingKline, setLoadingKline] = useState(false);

  const [searchQuery, setSearchQuery] = useState("");
  const [searchHits, setSearchHits] = useState<SearchHit[]>([]);
  const [searching, setSearching] = useState(false);

  const isIntlColor = settings.ui.up_down_color === "intl";
  const compactMode = settings.ui.compact_mode;

  const upTextCls = isIntlColor ? "text-emerald-400" : "text-red-400";
  const downTextCls = isIntlColor ? "text-red-400" : "text-emerald-400";
  const upPillCls = isIntlColor
    ? "bg-emerald-500/15 text-emerald-400"
    : "bg-red-500/15 text-red-400";
  const downPillCls = isIntlColor
    ? "bg-red-500/15 text-red-400"
    : "bg-emerald-500/15 text-emerald-400";

  // Fallback group list derived from watchlist if initial groups response hasn't arrived yet
  const effectiveGroups = useMemo(() => {
    if (watchlistGroups.length > 0) return watchlistGroups;
    const counts: Record<string, number> = {};
    for (const item of watchlist) {
      for (const g of getItemGroups(item)) {
        counts[g] = (counts[g] || 0) + 1;
      }
    }
    return Object.entries(counts).map(([name, stock_count], idx) => ({
      name,
      color: "indigo",
      sort_order: idx,
      stock_count,
    }));
  }, [watchlistGroups, watchlist]);

  // Reset activeGroup to __ALL__ if the currently selected custom group was deleted
  useEffect(() => {
    if (
      activeGroup !== "__ALL__" &&
      activeGroup !== "__BUY_ZONE__" &&
      effectiveGroups.length > 0 &&
      !effectiveGroups.some((g) => g.name === activeGroup)
    ) {
      setActiveGroup("__ALL__");
    }
  }, [activeGroup, effectiveGroups]);

  const buyZoneCount = useMemo(
    () => watchlist.filter((it) => it.below_target_buy).length,
    [watchlist]
  );

  const visibleWatchlist = useMemo(() => {
    if (activeGroup === "__ALL__") return watchlist;
    if (activeGroup === "__BUY_ZONE__") {
      return watchlist.filter((it) => it.below_target_buy);
    }
    return watchlist.filter((it) => getItemGroups(it).includes(activeGroup));
  }, [watchlist, activeGroup]);

  const isCustomGroupActive =
    activeGroup !== "__ALL__" && activeGroup !== "__BUY_ZONE__";

  const loadKlines = useCallback(async () => {
    if (!selectedSymbol) return;
    setLoadingKline(true);
    try {
      const res = await apiFetch<{
        quote: Quote | null;
        bars: KlineBar[];
        macro_markers: MacroMarker[];
        active_valuation?: ActiveValuationAnchor | null;
      }>(
        `/api/market/klines?symbol=${encodeURIComponent(selectedSymbol)}&period=${period}&adjust=${adjust}&count=320`
      );
      setBars(res.bars);
      setMacroMarkers(res.macro_markers || []);
      setKlineValuation(res.active_valuation ?? null);
      if (res.quote) setActiveQuote(res.quote);
    } catch (err) {
      console.error("Failed to fetch klines:", err);
    } finally {
      setLoadingKline(false);
    }
  }, [selectedSymbol, period, adjust]);

  useEffect(() => {
    loadKlines();
  }, [loadKlines, activeProvider]);

  useEffect(() => {
    const found = watchlist.find((it) => it.symbol === selectedSymbol);
    if (found?.quote?.price) {
      setActiveQuote(found.quote as Quote);
    }
  }, [watchlist, selectedSymbol]);

  const handleSearch = async (q: string) => {
    setSearchQuery(q);
    if (!q.trim()) {
      setSearchHits([]);
      return;
    }
    setSearching(true);
    try {
      const res = await apiFetch<{ results: SearchHit[] }>(
        `/api/market/search?q=${encodeURIComponent(q.trim())}`
      );
      setSearchHits(res.results);
    } catch {
      setSearchHits([]);
    } finally {
      setSearching(false);
    }
  };

  const handleAddWatchlist = async (sym: string, name?: string) => {
    const targetGroup = isCustomGroupActive ? activeGroup : "默认自选";
    try {
      await apiFetch("/api/market/watchlist", {
        method: "POST",
        body: JSON.stringify({
          symbol: sym,
          name,
          group_name: targetGroup,
        }),
      });
      setSearchQuery("");
      setSearchHits([]);
      onSelectSymbol(sym);
      await refreshWatchlist();
    } catch (err) {
      alert(err instanceof Error ? err.message : "添加失败");
    }
  };

  const handleRemoveWatchlist = async (e: React.MouseEvent, sym: string) => {
    e.stopPropagation();
    await apiFetch(`/api/market/watchlist/${encodeURIComponent(sym)}`, {
      method: "DELETE",
    });
    await refreshWatchlist();
  };

  const handleInlineCreateGroup = async (e: React.FormEvent) => {
    e.preventDefault();
    const clean = inlineGroupName.trim();
    if (!clean) {
      setInlineCreatingGroup(false);
      return;
    }
    try {
      await apiFetch("/api/market/groups", {
        method: "POST",
        body: JSON.stringify({ name: clean }),
      });
      setInlineGroupName("");
      setInlineCreatingGroup(false);
      await refreshWatchlist();
      setActiveGroup(clean);
    } catch (err) {
      alert(err instanceof Error ? err.message : "新建分组失败");
    }
  };

  const handleDropStockToGroup = async (symbol: string, targetGroup: string) => {
    setDragOverGroup(null);
    const item = watchlist.find((w) => w.symbol === symbol);
    if (!item) return;
    const cur = getItemGroups(item);
    if (cur.includes(targetGroup)) return;
    try {
      await apiFetch(`/api/market/watchlist/${encodeURIComponent(symbol)}/groups`, {
        method: "PUT",
        body: JSON.stringify({ groups: [...cur, targetGroup] }),
      });
      await refreshWatchlist();
    } catch {
      // ignore
    }
  };

  const currentWlItem = watchlist.find((it) => it.symbol === selectedSymbol);
  const pct = activeQuote?.pct_chg ?? 0;
  const priceColor = pct > 0 ? upTextCls : pct < 0 ? downTextCls : "text-slate-200";

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-3">
      {/* Major Indices Strip */}
      <div className="grid shrink-0 grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-5">
        {indices.map((idx) => {
          const up = idx.pct_chg > 0;
          const down = idx.pct_chg < 0;
          return (
            <div
              key={idx.symbol}
              className="flex items-center justify-between rounded-xl border border-slate-800/90 bg-slate-900/75 px-3.5 py-2.5"
            >
              <div>
                <div className="flex items-center gap-1.5 text-xs text-slate-400">
                  <span
                    className={`rounded px-1 py-0.5 text-[10px] font-medium ${
                      idx.market === "HK"
                        ? "bg-amber-500/15 text-amber-300"
                        : "bg-red-500/15 text-red-300"
                    }`}
                  >
                    {idx.market === "HK" ? "港" : "沪深"}
                  </span>
                  <span>{idx.name}</span>
                </div>
                <div
                  className={`mt-0.5 font-mono text-base font-semibold tabular-nums ${
                    up ? upTextCls : down ? downTextCls : "text-slate-200"
                  }`}
                >
                  {formatMoney(idx.price)}
                </div>
              </div>
              <div
                className={`text-right font-mono text-xs tabular-nums ${
                  up ? upTextCls : down ? downTextCls : "text-slate-400"
                }`}
              >
                <div>
                  {up ? "+" : ""}
                  {idx.pct_chg.toFixed(2)}%
                </div>
                <div className="text-[11px] opacity-80">
                  {up ? "+" : ""}
                  {idx.change.toFixed(2)}
                </div>
              </div>
            </div>
          );
        })}
      </div>

      <div className="grid min-h-0 flex-1 grid-cols-1 gap-3 lg:grid-cols-12">
        {/* Left Sidebar: Watchlist, Custom Category Tabs & Search */}
        <div className="flex min-h-0 flex-col rounded-xl border border-slate-800 bg-slate-900/70 p-3.5 lg:col-span-4 xl:col-span-3">
          <div className="mb-2.5 flex shrink-0 items-center justify-between">
            <div className="flex flex-wrap items-center gap-1.5">
              <h2 className="text-sm font-semibold text-slate-100">A/H 股自选监控池</h2>
              <span
                className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 font-mono text-[10px] ${
                  wsConnected
                    ? "bg-emerald-500/15 text-emerald-400"
                    : "bg-slate-700/60 text-slate-400"
                }`}
                title="当前实时数据源与轮询周期（可在用户偏好设置中切换）"
              >
                <Activity className="h-2.5 w-2.5" />
                {wsConnected ? `${activeProvider}·${pollIntervalSec}s` : "重连中"}
              </span>
            </div>

            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => setShowGroupModal(true)}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-700/80 bg-slate-900 px-2 py-1 text-[11px] text-slate-300 transition hover:border-indigo-500/60 hover:text-indigo-300"
                title="管理自定义分类、排序与批量勾选成分股"
              >
                <FolderCog className="h-3.5 w-3.5" />
                <span>分组</span>
              </button>
              <button
                type="button"
                onClick={refreshWatchlist}
                className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-slate-200"
                title="立即刷新最新行情"
              >
                <RefreshCw className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>

          {/* Search box */}
          <div className="relative mb-2.5 shrink-0">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => handleSearch(e.target.value)}
              placeholder={
                isCustomGroupActive
                  ? `搜索并直接添加至「${activeGroup}」...`
                  : "输入代码/名称/拼音 (如 600519, 00700, 比亚迪)"
              }
              className="w-full rounded-lg border border-slate-700/80 bg-slate-950 py-2 pl-9 pr-3 text-xs text-slate-100 placeholder:text-slate-500 focus:border-indigo-500 focus:outline-none"
            />
            {searchQuery.trim() && (
              <div className="absolute left-0 right-0 top-10 z-30 max-h-64 overflow-y-auto rounded-lg border border-slate-700 bg-slate-900 shadow-2xl">
                {searching ? (
                  <div className="p-3 text-xs text-slate-400">搜索中...</div>
                ) : searchHits.length === 0 ? (
                  <div className="flex items-center justify-between p-3 text-xs text-slate-400">
                    <span>未匹配列表，尝试直接按代码添加</span>
                    <button
                      onClick={() => handleAddWatchlist(searchQuery.trim())}
                      className="keep-white rounded bg-indigo-600 px-2 py-1 text-white hover:bg-indigo-500"
                    >
                      添加 {searchQuery.trim()}
                    </button>
                  </div>
                ) : (
                  searchHits.map((hit) => (
                    <div
                      key={hit.symbol}
                      onClick={() => handleAddWatchlist(hit.symbol, hit.name)}
                      className="flex cursor-pointer items-center justify-between border-b border-slate-800/70 px-3 py-2 text-xs hover:bg-slate-800"
                    >
                      <div>
                        <span className="font-medium text-slate-100">{hit.name}</span>
                        <span className="ml-2 font-mono text-slate-400">{hit.symbol}</span>
                      </div>
                      <span className="inline-flex items-center gap-1 text-indigo-400">
                        <Plus className="h-3.5 w-3.5" />
                        {isCustomGroupActive ? `入「${activeGroup}」` : "自选"}
                      </span>
                    </div>
                  ))
                )}
              </div>
            )}
          </div>

          {/* Custom Category Group Pill Bar (supports click-to-filter & drag-stock-to-assign) */}
          <div className="mb-2.5 flex shrink-0 flex-wrap items-center gap-1.5 border-b border-slate-800/80 pb-2">
            <button
              type="button"
              onClick={() => setActiveGroup("__ALL__")}
              className={`inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-[11px] font-medium transition ${
                activeGroup === "__ALL__"
                  ? "border-indigo-500 bg-indigo-600 text-white"
                  : "border-slate-800 bg-slate-950/70 text-slate-300 hover:border-slate-700"
              }`}
            >
              <span>全部</span>
              <span
                className={`font-mono text-[10px] ${
                  activeGroup === "__ALL__" ? "keep-white opacity-80" : "text-slate-500"
                }`}
              >
                {watchlist.length}
              </span>
            </button>

            {buyZoneCount > 0 && (
              <button
                type="button"
                onClick={() => setActiveGroup("__BUY_ZONE__")}
                className={`inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-[11px] font-medium transition ${
                  activeGroup === "__BUY_ZONE__"
                    ? "border-emerald-500 bg-emerald-600 text-white"
                    : "border-emerald-500/30 bg-emerald-500/10 text-emerald-300 hover:border-emerald-500/60"
                }`}
                title="筛选当前现价已跌入 DCF 安全边际目标买点的自选股"
              >
                <Sparkles className="h-2.5 w-2.5" />
                <span>买点</span>
                <span className="font-mono text-[10px]">{buyZoneCount}</span>
              </button>
            )}

            {effectiveGroups.map((grp) => {
              const active = activeGroup === grp.name;
              const isDropTarget = dragOverGroup === grp.name;
              const cm = getGroupColorMeta(grp.color);
              return (
                <button
                  key={grp.name}
                  type="button"
                  onClick={() => setActiveGroup(grp.name)}
                  onDragOver={(e) => {
                    e.preventDefault();
                    if (dragOverGroup !== grp.name) setDragOverGroup(grp.name);
                  }}
                  onDragLeave={() => setDragOverGroup(null)}
                  onDrop={(e) => {
                    e.preventDefault();
                    const sym = e.dataTransfer.getData("text/finsystems-symbol");
                    if (sym) handleDropStockToGroup(sym, grp.name);
                  }}
                  className={`inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-[11px] font-medium transition ${
                    isDropTarget
                      ? "border-indigo-400 bg-indigo-500/30 text-white ring-1 ring-indigo-400"
                      : active
                      ? "border-indigo-500 bg-indigo-600 text-white"
                      : "border-slate-800 bg-slate-950/70 text-slate-300 hover:border-slate-700"
                  }`}
                  title={`点击查看「${grp.name}」，也可将下方股票卡片拖拽至此标签快速归类`}
                >
                  <span
                    className={`h-1.5 w-1.5 rounded-full ${
                      active ? "keep-white bg-white" : cm.dotCls
                    }`}
                  />
                  <span className="max-w-[84px] truncate">{grp.name}</span>
                  <span
                    className={`font-mono text-[10px] ${
                      active ? "keep-white opacity-80" : "text-slate-500"
                    }`}
                  >
                    {grp.stock_count}
                  </span>
                </button>
              );
            })}

            {inlineCreatingGroup ? (
              <form onSubmit={handleInlineCreateGroup} className="inline-flex items-center gap-1">
                <input
                  type="text"
                  autoFocus
                  value={inlineGroupName}
                  onChange={(e) => setInlineGroupName(e.target.value)}
                  onBlur={() => {
                    if (!inlineGroupName.trim()) setInlineCreatingGroup(false);
                  }}
                  onKeyDown={(e) => {
                    if (e.key === "Escape") {
                      setInlineGroupName("");
                      setInlineCreatingGroup(false);
                    }
                  }}
                  placeholder="分类名+回车"
                  className="w-24 rounded-lg border border-indigo-500 bg-slate-950 px-2 py-0.5 text-[11px] text-white focus:outline-none"
                />
              </form>
            ) : (
              <button
                type="button"
                onClick={() => setInlineCreatingGroup(true)}
                className="inline-flex items-center gap-0.5 rounded-lg border border-dashed border-slate-700 px-1.5 py-1 text-[11px] text-slate-400 transition hover:border-indigo-500 hover:text-indigo-300"
                title="快速新建自定义股票分类"
              >
                <Plus className="h-3 w-3" />
              </button>
            )}
          </div>

          {/* Watchlist items (stretches vertically with window height) */}
          <div className="max-h-[420px] min-h-[220px] flex-1 space-y-1.5 overflow-y-auto pr-1 lg:max-h-none">
            {visibleWatchlist.length === 0 ? (
              <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-slate-800 bg-slate-950/40 px-4 py-8 text-center text-xs text-slate-400">
                <p>
                  {isCustomGroupActive
                    ? `「${activeGroup}」分类下暂无股票`
                    : "当前筛选条件下暂无标的"}
                </p>
                {isCustomGroupActive && (
                  <button
                    type="button"
                    onClick={() => setShowGroupModal(true)}
                    className="mt-2.5 inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-500"
                  >
                    <FolderPlus className="h-3.5 w-3.5" />
                    从已有自选股批量勾选归入
                  </button>
                )}
              </div>
            ) : (
              visibleWatchlist.map((item) => {
                const q = item.quote || {};
                const qPct = q.pct_chg ?? 0;
                const isSelected = item.symbol === selectedSymbol;
                const itemGroups = getItemGroups(item);

                return (
                  <div
                    key={item.symbol}
                    draggable
                    onDragStart={(e) => {
                      e.dataTransfer.setData("text/finsystems-symbol", item.symbol);
                      e.dataTransfer.effectAllowed = "copyMove";
                    }}
                    onClick={() => onSelectSymbol(item.symbol)}
                    className={`group cursor-pointer rounded-lg border px-3 transition ${
                      compactMode ? "py-1.5" : "py-2.5"
                    } ${
                      isSelected
                        ? "border-indigo-500/70 bg-indigo-950/30"
                        : "border-slate-800/70 bg-slate-950/40 hover:border-slate-700 hover:bg-slate-800/40"
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-1.5">
                        <span
                          className={`rounded px-1 py-0.5 text-[10px] font-semibold ${
                            item.market === "HK"
                              ? "bg-amber-500/15 text-amber-300"
                              : "bg-indigo-500/15 text-indigo-300"
                          }`}
                        >
                          {item.market === "HK" ? "H股" : "A股"}
                        </span>
                        <span className="text-sm font-medium text-slate-100">{item.name}</span>
                      </div>
                      <div className="flex items-center gap-2">
                        <span
                          className={`font-mono text-sm font-semibold tabular-nums ${
                            qPct > 0 ? upTextCls : qPct < 0 ? downTextCls : "text-slate-200"
                          }`}
                        >
                          {q.price ? q.price.toFixed(2) : "--"}
                        </span>
                        <span
                          className={`min-w-[54px] rounded px-1.5 py-0.5 text-right font-mono text-xs tabular-nums ${
                            qPct > 0
                              ? upPillCls
                              : qPct < 0
                              ? downPillCls
                              : "bg-slate-800 text-slate-300"
                          }`}
                        >
                          {qPct > 0 ? "+" : ""}
                          {qPct.toFixed(2)}%
                        </span>
                      </div>
                    </div>

                    <div className="mt-1 flex items-center justify-between text-[11px] text-slate-400">
                      <div className="flex items-center gap-1.5">
                        <span className="font-mono">{item.symbol}</span>
                        <StockGroupPopover
                          symbol={item.symbol}
                          stockName={item.name}
                          currentGroups={itemGroups}
                          isInWatchlist={true}
                          allGroups={effectiveGroups}
                          onChanged={refreshWatchlist}
                          align="left"
                          compact={true}
                        />
                      </div>

                      <div className="flex items-center gap-1.5">
                        {item.below_target_buy && (
                          <span className="inline-flex items-center gap-0.5 rounded bg-emerald-500/20 px-1.5 py-0.5 text-[10px] font-medium text-emerald-300">
                            <Sparkles className="h-2.5 w-2.5" /> 低估买点
                          </span>
                        )}
                        {item.intrinsic_value ? (
                          <span className="font-mono text-[10px] text-slate-400">
                            IV:{item.intrinsic_value.toFixed(0)}
                          </span>
                        ) : null}
                        <button
                          onClick={(e) => handleRemoveWatchlist(e, item.symbol)}
                          className="hidden rounded p-0.5 text-slate-500 hover:text-red-400 group-hover:inline-block"
                          title="移出自选"
                        >
                          <Trash2 className="h-3 w-3" />
                        </button>
                      </div>
                    </div>
                  </div>
                );
              })
            )}
          </div>
        </div>

        {/* Right Main Panel: Quote Header + Interactive K-line */}
        <div className="flex min-h-0 min-w-0 flex-col gap-2.5 rounded-xl border border-slate-800 bg-slate-900/70 p-3.5 lg:col-span-8 xl:col-span-9">
          {/* Stock Real-time Quote Header */}
          <div className="flex shrink-0 flex-wrap items-start justify-between gap-3 border-b border-slate-800 pb-3">
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="text-xl font-bold text-white">
                  {activeQuote?.name || currentWlItem?.name || selectedSymbol}
                </h1>
                <span className="rounded-md bg-slate-800 px-2 py-0.5 font-mono text-xs text-slate-300">
                  {selectedSymbol}
                </span>
                <span className="rounded-md bg-slate-800/80 px-2 py-0.5 text-xs text-slate-400">
                  {activeQuote?.currency || (selectedSymbol.endsWith(".HK") ? "HKD" : "CNY")} · 每手{" "}
                  {activeQuote?.lot_size || 100} 股
                </span>

                {/* 1-Click Stock Group Selector right in the Quote Header */}
                <StockGroupPopover
                  symbol={selectedSymbol}
                  stockName={activeQuote?.name || currentWlItem?.name || selectedSymbol}
                  currentGroups={getItemGroups(currentWlItem)}
                  isInWatchlist={Boolean(currentWlItem)}
                  allGroups={effectiveGroups}
                  onChanged={refreshWatchlist}
                  align="left"
                  compact={false}
                />
              </div>

              <div className="mt-2 flex items-baseline gap-3 font-mono tabular-nums">
                <span className={`text-3xl font-bold ${priceColor}`}>
                  {activeQuote ? formatMoney(activeQuote.price) : "--"}
                </span>
                <span className={`text-sm font-medium ${priceColor}`}>
                  {pct > 0 ? "+" : ""}
                  {activeQuote ? activeQuote.change.toFixed(2) : "--"} ({pct > 0 ? "+" : ""}
                  {pct.toFixed(2)}%)
                </span>
                <span className="text-xs text-slate-500">
                  更新: {activeQuote?.updated_at || "--"}
                </span>
              </div>
            </div>

            {/* Cross-module Quick Actions */}
            <div className="flex items-center gap-2">
              <button
                onClick={() => onJumpToValuation(selectedSymbol)}
                className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-500/40 bg-indigo-500/15 px-3 py-1.5 text-xs font-medium text-indigo-300 transition hover:bg-indigo-500/25"
              >
                <Calculator className="h-3.5 w-3.5" />
                DCF 价值估算
              </button>
              <button
                onClick={() => onJumpToBacktest(selectedSymbol)}
                className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/40 bg-emerald-500/15 px-3 py-1.5 text-xs font-medium text-emerald-300 transition hover:bg-emerald-500/25"
              >
                <FlaskConical className="h-3.5 w-3.5" />
                量化策略回测
              </button>
            </div>
          </div>

          {/* Level-1 Market Metrics Grid */}
          <div className="grid shrink-0 grid-cols-4 gap-2 text-xs md:grid-cols-8">
            {[
              ["今开", formatMoney(activeQuote?.open)],
              ["最高", formatMoney(activeQuote?.high)],
              ["最低", formatMoney(activeQuote?.low)],
              ["昨收", formatMoney(activeQuote?.prev_close)],
              [
                "成交量",
                activeQuote?.volume ? `${(activeQuote.volume / 10000).toFixed(1)}万股` : "--",
              ],
              ["成交额", formatCompactTurnover(activeQuote?.turnover)],
              ["PE(TTM)", activeQuote?.pe_ttm ? activeQuote.pe_ttm.toFixed(2) : "--"],
              [
                "总市值",
                activeQuote?.market_cap_yi ? `${activeQuote.market_cap_yi.toFixed(0)}亿` : "--",
              ],
            ].map(([label, val]) => (
              <div key={label} className="rounded-lg bg-slate-950/60 px-2.5 py-2">
                <div className="text-slate-500">{label}</div>
                <div className="mt-0.5 font-mono font-medium text-slate-200 tabular-nums">
                  {val}
                </div>
              </div>
            ))}
          </div>

          {/* Chart Toolbar */}
          <div className="flex shrink-0 flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <div className="inline-flex rounded-lg border border-slate-800 bg-slate-950 p-0.5 text-xs">
                {(
                  [
                    ["day", "日K"],
                    ["week", "周K"],
                    ["month", "月K"],
                  ] as const
                ).map(([k, label]) => (
                  <button
                    key={k}
                    onClick={() => setPeriod(k)}
                    className={`rounded-md px-3 py-1 transition ${
                      period === k
                        ? "bg-indigo-600 font-medium text-white"
                        : "text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>

              <div className="inline-flex rounded-lg border border-slate-800 bg-slate-950 p-0.5 text-xs">
                {(
                  [
                    ["qfq", "前复权"],
                    ["hfq", "后复权"],
                    ["none", "不复权"],
                  ] as const
                ).map(([k, label]) => (
                  <button
                    key={k}
                    onClick={() => setAdjust(k)}
                    className={`rounded-md px-2.5 py-1 transition ${
                      adjust === k
                        ? "bg-slate-800 font-medium text-indigo-300"
                        : "text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>

            <div className="flex items-center gap-3 text-xs">
              <label className="flex cursor-pointer items-center gap-1.5 text-slate-300">
                <input
                  type="checkbox"
                  checked={showMacro}
                  onChange={(e) => setShowMacro(e.target.checked)}
                  className="rounded border-slate-700 bg-slate-900 text-indigo-500"
                />
                叠加宏观政策锚点 (FOMC / LPR / CPI)
              </label>
              {loadingKline && <span className="text-indigo-400">加载K线中...</span>}
            </div>
          </div>

          {/* TradingView Lightweight Chart (driven solely by Valuation active anchor) */}
          <KlineChart
            bars={bars}
            macroMarkers={macroMarkers}
            showMacroMarkers={showMacro}
            targetBuyPrice={
              currentWlItem ? currentWlItem.target_buy_price : klineValuation?.target_buy_price
            }
            intrinsicValue={
              currentWlItem ? currentWlItem.intrinsic_value : klineValuation?.intrinsic_value
            }
          />
        </div>
      </div>

      {/* Batch & Full-Featured Custom Category Manager Modal */}
      <GroupManagerModal
        open={showGroupModal}
        initialFocusGroup={isCustomGroupActive ? activeGroup : undefined}
        groups={effectiveGroups}
        watchlist={watchlist}
        onClose={() => setShowGroupModal(false)}
        onChanged={refreshWatchlist}
        onSelectActiveGroup={setActiveGroup}
      />
    </div>
  );
}
