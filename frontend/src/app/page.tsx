"use client";

import React, { useEffect, useState } from "react";
import {
  Calculator,
  CandlestickChart,
  FlaskConical,
  FolderOpen,
  Globe2,
  TrendingUp,
} from "lucide-react";
import MarketWorkspace from "@/components/MarketWorkspace";
import MacroWorkspace from "@/components/MacroWorkspace";
import ValuationWorkspace from "@/components/ValuationWorkspace";
import BacktestWorkspace from "@/components/BacktestWorkspace";
import UpdateCenter from "@/components/UpdateCenter";

type TabId = "market" | "macro" | "valuation" | "backtest";

export default function HomePage() {
  const [activeTab, setActiveTab] = useState<TabId>("market");
  const [selectedSymbol, setSelectedSymbol] = useState<string>("600519.SH");
  const [desktopPlatform, setDesktopPlatform] = useState<string | null>(null);

  useEffect(() => {
    if (typeof window !== "undefined" && window.finsystemsDesktop?.isDesktop) {
      const p = window.finsystemsDesktop.platform;
      setDesktopPlatform(p === "win32" ? "Windows" : p === "darwin" ? "macOS" : p);
    }
  }, []);

  const tabs: Array<{ id: TabId; label: string; sub: string; icon: React.ReactNode }> = [
    {
      id: "market",
      label: "A/H 股实时看盘",
      sub: "盘口 · 复权K线 · 买点监控",
      icon: <CandlestickChart className="h-4 w-4" />,
    },
    {
      id: "macro",
      label: "宏观与利率决策",
      sub: "FOMC · LPR · CPI/PPI",
      icon: <Globe2 className="h-4 w-4" />,
    },
    {
      id: "valuation",
      label: "DCF 价值投资估算",
      sub: "自由现金流 · 反向DCF · 敏感性",
      icon: <Calculator className="h-4 w-4" />,
    },
    {
      id: "backtest",
      label: "量化策略与回测",
      sub: "自定义Python · A股T+1 / 港股T+0",
      icon: <FlaskConical className="h-4 w-4" />,
    },
  ];

  return (
    <div className="flex min-h-screen flex-col">
      {/* Top Navigation Bar */}
      <header className="sticky top-0 z-40 border-b border-slate-800/90 bg-slate-950/90 backdrop-blur">
        <div className="mx-auto flex max-w-[1600px] flex-wrap items-center justify-between gap-3 px-4 py-2.5 sm:px-6">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-indigo-500 to-cyan-500 text-white shadow-lg shadow-indigo-500/20">
              <TrendingUp className="h-4 w-4" />
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-base font-bold tracking-tight text-white">FinSystems</span>
                <span className="rounded bg-indigo-500/15 px-1.5 py-0.5 font-mono text-[10px] font-medium text-indigo-300">
                  {desktopPlatform ? `Desktop · ${desktopPlatform}` : "Desktop"}
                </span>
                {desktopPlatform && (
                  <>
                    <UpdateCenter />
                    <button
                      onClick={() => window.finsystemsDesktop?.openDataDir?.()}
                      className="inline-flex items-center gap-1 rounded border border-slate-700/80 bg-slate-900 px-1.5 py-0.5 text-[10px] text-slate-300 hover:border-slate-600 hover:text-white"
                      title="在系统文件管理器中打开本地 DuckDB / SQLite 数据目录"
                    >
                      <FolderOpen className="h-2.5 w-2.5" /> 数据目录
                    </button>
                  </>
                )}
              </div>
              <p className="text-[11px] text-slate-400">
                个人金融投研终端 · A/H股量价 · 宏观定价 · 自由现金流估值 · 量化回测
              </p>
            </div>
          </div>

          <nav className="flex flex-wrap items-center gap-1.5">
            {tabs.map((tab) => {
              const active = activeTab === tab.id;
              return (
                <button
                  key={tab.id}
                  onClick={() => setActiveTab(tab.id)}
                  className={`flex items-center gap-2 rounded-xl px-3.5 py-2 text-left transition ${
                    active
                      ? "bg-indigo-600 text-white shadow-md shadow-indigo-600/25"
                      : "bg-slate-900/80 text-slate-300 hover:bg-slate-800 hover:text-white"
                  }`}
                >
                  {tab.icon}
                  <div>
                    <div className="text-xs font-semibold leading-none">{tab.label}</div>
                    <div
                      className={`mt-1 text-[10px] leading-none ${
                        active ? "text-indigo-200" : "text-slate-500"
                      }`}
                    >
                      {tab.sub}
                    </div>
                  </div>
                </button>
              );
            })}
          </nav>
        </div>
      </header>

      {/* Active Workspace */}
      <main className="mx-auto w-full max-w-[1600px] flex-1 px-4 py-4 sm:px-6">
        {activeTab === "market" && (
          <MarketWorkspace
            selectedSymbol={selectedSymbol}
            onSelectSymbol={setSelectedSymbol}
            onJumpToValuation={(sym) => {
              setSelectedSymbol(sym);
              setActiveTab("valuation");
            }}
            onJumpToBacktest={(sym) => {
              setSelectedSymbol(sym);
              setActiveTab("backtest");
            }}
          />
        )}
        {activeTab === "macro" && <MacroWorkspace />}
        {activeTab === "valuation" && <ValuationWorkspace initialSymbol={selectedSymbol} />}
        {activeTab === "backtest" && <BacktestWorkspace initialSymbol={selectedSymbol} />}
      </main>
    </div>
  );
}
