"use client";

import React, { useEffect, useState } from "react";
import {
  Calculator,
  CandlestickChart,
  FlaskConical,
  FolderOpen,
  Globe2,
  Moon,
  SlidersHorizontal,
  Sun,
  TrendingUp,
} from "lucide-react";
import MarketWorkspace from "@/components/MarketWorkspace";
import MacroWorkspace from "@/components/MacroWorkspace";
import ValuationWorkspace from "@/components/ValuationWorkspace";
import BacktestWorkspace from "@/components/BacktestWorkspace";
import SettingsWorkspace from "@/components/SettingsWorkspace";
import UpdateCenter from "@/components/UpdateCenter";
import { HeaderNotificationBell, InAppBannerStack } from "@/components/NotificationCenter";
import { useSettings } from "@/lib/settings-context";

type TabId = "market" | "macro" | "valuation" | "backtest" | "settings";

export default function HomePage() {
  const [activeTab, setActiveTab] = useState<TabId>("market");
  const [selectedSymbol, setSelectedSymbol] = useState<string>("600519.SH");
  const [desktopPlatform, setDesktopPlatform] = useState<string | null>(null);
  const { resolvedTheme, saveSettings } = useSettings();

  useEffect(() => {
    if (typeof window !== "undefined" && window.finsystemsDesktop?.isDesktop) {
      const p = window.finsystemsDesktop.platform;
      setDesktopPlatform(p === "win32" ? "Windows" : p === "darwin" ? "macOS" : p);
    }
  }, []);

  const handleToggleQuickTheme = () => {
    const next = resolvedTheme === "dark" ? "light" : "dark";
    saveSettings({ ui: { theme: next } });
  };

  const tabs: Array<{ id: TabId; label: string; sub: string; icon: React.ReactNode }> = [
    {
      id: "market",
      label: "A/H 股实时看盘",
      sub: "盘口 · 复权K线 · 买点监控",
      icon: <CandlestickChart className="h-4 w-4 shrink-0" />,
    },
    {
      id: "macro",
      label: "宏观与利率决策",
      sub: "FOMC · LPR · CPI/PPI",
      icon: <Globe2 className="h-4 w-4 shrink-0" />,
    },
    {
      id: "valuation",
      label: "DCF 价值投资估算",
      sub: "自由现金流 · 反向DCF · 敏感性",
      icon: <Calculator className="h-4 w-4 shrink-0" />,
    },
    {
      id: "backtest",
      label: "量化策略与回测",
      sub: "自定义Python · A股T+1 / 港股T+0",
      icon: <FlaskConical className="h-4 w-4 shrink-0" />,
    },
    {
      id: "settings",
      label: "用户偏好设置",
      sub: "日夜主题 · 渠道 · 提醒推送",
      icon: <SlidersHorizontal className="h-4 w-4 shrink-0" />,
    },
  ];

  return (
    <div className="flex h-screen w-screen flex-col overflow-hidden bg-slate-950 text-slate-100">
      {/* Top Navigation Bar (fixed height shrink-0, full fluid width) */}
      <header className="z-40 shrink-0 border-b border-slate-800/90 bg-slate-950/95 backdrop-blur">
        <div className="flex w-full flex-wrap items-center justify-between gap-2.5 px-3.5 py-2 sm:px-5">
          <div className="flex items-center gap-2.5">
            <div className="keep-white flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-gradient-to-br from-indigo-500 to-cyan-500 text-white shadow-lg shadow-indigo-500/20">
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
              <p className="hidden text-[11px] text-slate-400 xl:block">
                个人金融投研终端 · A/H股量价 · 宏观定价 · 自由现金流估值 · 量化回测
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <nav className="flex flex-wrap items-center gap-1.5">
              {tabs.map((tab) => {
                const active = activeTab === tab.id;
                return (
                  <button
                    key={tab.id}
                    onClick={() => setActiveTab(tab.id)}
                    className={`flex items-center gap-2 rounded-xl px-3 py-1.5 text-left transition ${
                      active
                        ? "bg-indigo-600 text-white shadow-md shadow-indigo-600/25"
                        : "border border-slate-800/80 bg-slate-900/80 text-slate-300 hover:bg-slate-800 hover:text-white"
                    }`}
                  >
                    {tab.icon}
                    <div>
                      <div className="text-xs font-semibold leading-none">{tab.label}</div>
                      <div
                        className={`mt-1 hidden text-[10px] leading-none md:block ${
                          active ? "keep-white opacity-85" : "text-slate-500"
                        }`}
                      >
                        {tab.sub}
                      </div>
                    </div>
                  </button>
                );
              })}
            </nav>

            {/* Quick Day/Night Toggle & Notification Center */}
            <div className="flex items-center gap-1.5 pl-1">
              <button
                onClick={handleToggleQuickTheme}
                className="inline-flex h-9 w-9 items-center justify-center rounded-xl border border-slate-800 bg-slate-900/80 text-slate-300 transition hover:bg-slate-800 hover:text-white"
                title={resolvedTheme === "dark" ? "切换至浅色日间模式" : "切换至深色夜间模式"}
              >
                {resolvedTheme === "dark" ? (
                  <Sun className="h-4 w-4 text-amber-400" />
                ) : (
                  <Moon className="h-4 w-4 text-indigo-500" />
                )}
              </button>

              <HeaderNotificationBell
                onSelectSymbol={(sym) => {
                  setSelectedSymbol(sym);
                  setActiveTab("market");
                }}
                onOpenSettings={() => setActiveTab("settings")}
              />
            </div>
          </div>
        </div>
      </header>

      {/* Global In-App Floating Alert Banners */}
      <InAppBannerStack
        onSelectSymbol={(sym) => {
          setSelectedSymbol(sym);
          setActiveTab("market");
        }}
      />

      {/* Active Fluid Workspace */}
      <main
        className={`flex min-h-0 w-full flex-1 flex-col px-3.5 py-3 sm:px-5 ${
          activeTab === "market" ? "overflow-y-auto lg:overflow-hidden" : "overflow-y-auto"
        }`}
      >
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
        {activeTab === "settings" && <SettingsWorkspace />}
      </main>
    </div>
  );
}
