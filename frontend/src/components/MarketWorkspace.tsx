"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  Activity,
  Calculator,
  FlaskConical,
  Plus,
  RefreshCw,
  Search,
  Sparkles,
  Trash2,
} from "lucide-react";
import KlineChart from "@/components/KlineChart";
import {
  apiFetch,
  formatCompactTurnover,
  formatMoney,
  getWsUrl,
  IndexQuote,
  KlineBar,
  MacroMarker,
  Quote,
  WatchlistItem,
} from "@/lib/api";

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
  const [watchlist, setWatchlist] = useState<WatchlistItem[]>([]);
  const [indices, setIndices] = useState<IndexQuote[]>([]);
  const [wsConnected, setWsConnected] = useState(false);

  const [period, setPeriod] = useState<"day" | "week" | "month">("day");
  const [adjust, setAdjust] = useState<"qfq" | "hfq" | "none">("qfq");
  const [showMacro, setShowMacro] = useState(true);
  const [bars, setBars] = useState<KlineBar[]>([]);
  const [macroMarkers, setMacroMarkers] = useState<MacroMarker[]>([]);
  const [activeQuote, setActiveQuote] = useState<Quote | null>(null);
  const [loadingKline, setLoadingKline] = useState(false);

  const [searchQuery, setSearchQuery] = useState("");
  const [searchHits, setSearchHits] = useState<SearchHit[]>([]);
  const [searching, setSearching] = useState(false);

  const loadWatchlist = useCallback(async () => {
    try {
      const data = await apiFetch<{ items: WatchlistItem[]; indices: IndexQuote[] }>(
        "/api/market/watchlist"
      );
      setWatchlist(data.items);
      setIndices(data.indices);
    } catch (err) {
      console.error("Failed to fetch watchlist:", err);
    }
  }, []);

  const loadKlines = useCallback(async () => {
    if (!selectedSymbol) return;
    setLoadingKline(true);
    try {
      const res = await apiFetch<{
        quote: Quote | null;
        bars: KlineBar[];
        macro_markers: MacroMarker[];
      }>(
        `/api/market/klines?symbol=${encodeURIComponent(selectedSymbol)}&period=${period}&adjust=${adjust}&count=320`
      );
      setBars(res.bars);
      setMacroMarkers(res.macro_markers || []);
      if (res.quote) setActiveQuote(res.quote);
    } catch (err) {
      console.error("Failed to fetch klines:", err);
    } finally {
      setLoadingKline(false);
    }
  }, [selectedSymbol, period, adjust]);

  useEffect(() => {
    loadWatchlist();
  }, [loadWatchlist]);

  useEffect(() => {
    loadKlines();
  }, [loadKlines]);

  // Live WebSocket feed for real-time A/H watchlist & index quotes
  useEffect(() => {
    let ws: WebSocket | null = null;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
    let unmounted = false;

    const connect = () => {
      if (unmounted) return;
      try {
        ws = new WebSocket(getWsUrl());
        ws.onopen = () => setWsConnected(true);
        ws.onmessage = (evt) => {
          try {
            const msg = JSON.parse(evt.data);
            if (msg.type === "snapshot") {
              setWatchlist(msg.items || []);
              setIndices(msg.indices || []);
              const found = (msg.items || []).find(
                (it: WatchlistItem) => it.symbol === selectedSymbol
              );
              if (found?.quote?.price) {
                setActiveQuote(found.quote as Quote);
              }
            }
          } catch {
            // ignore
          }
        };
        ws.onclose = () => {
          setWsConnected(false);
          if (!unmounted) {
            reconnectTimer = setTimeout(connect, 5000);
          }
        };
      } catch {
        setWsConnected(false);
      }
    };

    connect();
    return () => {
      unmounted = true;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      ws?.close();
    };
  }, [selectedSymbol]);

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
    try {
      await apiFetch("/api/market/watchlist", {
        method: "POST",
        body: JSON.stringify({ symbol: sym, name }),
      });
      setSearchQuery("");
      setSearchHits([]);
      onSelectSymbol(sym);
      await loadWatchlist();
    } catch (err) {
      alert(err instanceof Error ? err.message : "添加失败");
    }
  };

  const handleRemoveWatchlist = async (e: React.MouseEvent, sym: string) => {
    e.stopPropagation();
    await apiFetch(`/api/market/watchlist/${encodeURIComponent(sym)}`, {
      method: "DELETE",
    });
    await loadWatchlist();
  };

  const currentWlItem = watchlist.find((it) => it.symbol === selectedSymbol);
  const pct = activeQuote?.pct_chg ?? 0;
  const priceColor =
    pct > 0 ? "text-red-400" : pct < 0 ? "text-emerald-400" : "text-slate-200";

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
                    up ? "text-red-400" : down ? "text-emerald-400" : "text-slate-200"
                  }`}
                >
                  {formatMoney(idx.price)}
                </div>
              </div>
              <div
                className={`text-right font-mono text-xs tabular-nums ${
                  up ? "text-red-400" : down ? "text-emerald-400" : "text-slate-400"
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
        {/* Left Sidebar: Watchlist & Search */}
        <div className="flex min-h-0 flex-col rounded-xl border border-slate-800 bg-slate-900/70 p-3.5 lg:col-span-4 xl:col-span-3">
          <div className="mb-2.5 flex shrink-0 items-center justify-between">
            <div className="flex items-center gap-2">
              <h2 className="text-sm font-semibold text-slate-100">A/H 股自选监控池</h2>
              <span
                className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] ${
                  wsConnected
                    ? "bg-emerald-500/15 text-emerald-400"
                    : "bg-slate-700/60 text-slate-400"
                }`}
              >
                <Activity className="h-2.5 w-2.5" />
                {wsConnected ? "实时推送" : "轮询就绪"}
              </span>
            </div>
            <button
              onClick={loadWatchlist}
              className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-slate-200"
              title="立即刷新最新行情"
            >
              <RefreshCw className="h-3.5 w-3.5" />
            </button>
          </div>

          {/* Search box */}
          <div className="relative mb-3">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => handleSearch(e.target.value)}
              placeholder="输入代码/名称/拼音 (如 600519, 00700, 比亚迪)"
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
                      className="rounded bg-indigo-600 px-2 py-1 text-white hover:bg-indigo-500"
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
                        <Plus className="h-3.5 w-3.5" /> 自选
                      </span>
                    </div>
                  ))
                )}
              </div>
            )}
          </div>

          {/* Watchlist items (stretches vertically with window height) */}
          <div className="max-h-[420px] min-h-[220px] flex-1 space-y-1.5 overflow-y-auto pr-1 lg:max-h-none">
            {watchlist.map((item) => {
              const q = item.quote || {};
              const qPct = q.pct_chg ?? 0;
              const isSelected = item.symbol === selectedSymbol;
              return (
                <div
                  key={item.symbol}
                  onClick={() => onSelectSymbol(item.symbol)}
                  className={`group cursor-pointer rounded-lg border px-3 py-2.5 transition ${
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
                          qPct > 0
                            ? "text-red-400"
                            : qPct < 0
                            ? "text-emerald-400"
                            : "text-slate-200"
                        }`}
                      >
                        {q.price ? q.price.toFixed(item.market === "HK" ? 2 : 2) : "--"}
                      </span>
                      <span
                        className={`min-w-[54px] rounded px-1.5 py-0.5 text-right font-mono text-xs tabular-nums ${
                          qPct > 0
                            ? "bg-red-500/15 text-red-400"
                            : qPct < 0
                            ? "bg-emerald-500/15 text-emerald-400"
                            : "bg-slate-800 text-slate-300"
                        }`}
                      >
                        {qPct > 0 ? "+" : ""}
                        {qPct.toFixed(2)}%
                      </span>
                    </div>
                  </div>

                  <div className="mt-1.5 flex items-center justify-between text-[11px] text-slate-400">
                    <span className="font-mono">{item.symbol}</span>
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
            })}
          </div>
        </div>

        {/* Right Main Panel: Quote Header + Interactive K-line */}
        <div className="flex min-h-0 min-w-0 flex-col gap-2.5 rounded-xl border border-slate-800 bg-slate-900/70 p-3.5 lg:col-span-8 xl:col-span-9">
          {/* Stock Real-time Quote Header */}
          <div className="flex shrink-0 flex-wrap items-start justify-between gap-3 border-b border-slate-800 pb-3">
            <div>
              <div className="flex items-center gap-2.5">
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

          {/* TradingView Lightweight Chart */}
          <KlineChart
            bars={bars}
            macroMarkers={macroMarkers}
            showMacroMarkers={showMacro}
            targetBuyPrice={currentWlItem?.target_buy_price}
            intrinsicValue={currentWlItem?.intrinsic_value}
          />
        </div>
      </div>
    </div>
  );
}
