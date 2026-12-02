"use client";

import React, { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowUpRight,
  Bell,
  CheckCheck,
  Sparkles,
  Trash2,
  TrendingUp,
  X,
} from "lucide-react";
import { AlertRecord } from "@/lib/api";
import { useSettings } from "@/lib/settings-context";

function ruleBadgeMeta(alert: AlertRecord) {
  if (alert.rule_type === "below_target_buy") {
    return {
      label: "安全边际买点",
      cls: "bg-emerald-500/15 text-emerald-400 border-emerald-500/40",
      icon: <Sparkles className="h-4 w-4 text-emerald-400" />,
    };
  }
  if (alert.rule_type === "reach_intrinsic_value") {
    return {
      label: "触及DCF价值",
      cls: "bg-amber-500/15 text-amber-400 border-amber-500/40",
      icon: <TrendingUp className="h-4 w-4 text-amber-400" />,
    };
  }
  if (alert.rule_type === "pct_change") {
    return {
      label: "盘中大幅异动",
      cls: "bg-red-500/15 text-red-400 border-red-500/40",
      icon: <AlertTriangle className="h-4 w-4 text-red-400" />,
    };
  }
  return {
    label: "通道联调测试",
    cls: "bg-indigo-500/15 text-indigo-400 border-indigo-500/40",
    icon: <Bell className="h-4 w-4 text-indigo-400" />,
  };
}

export function InAppBannerStack({
  onSelectSymbol,
}: {
  onSelectSymbol?: (symbol: string) => void;
}) {
  const { bannerAlerts, dismissBanner, markAlertsRead } = useSettings();

  if (bannerAlerts.length === 0) return null;

  return (
    <div className="pointer-events-none fixed right-4 top-16 z-50 flex w-full max-w-sm flex-col gap-2.5 sm:right-6">
      {bannerAlerts.map((alert) => {
        const meta = ruleBadgeMeta(alert);
        return (
          <div
            key={alert.id}
            className="pointer-events-auto rounded-xl border border-slate-700/90 bg-slate-900/95 p-3.5 shadow-2xl shadow-black/35 backdrop-blur transition-all"
          >
            <div className="flex items-start justify-between gap-2.5">
              <div className="flex items-start gap-2.5">
                <div className="mt-0.5 shrink-0 rounded-lg bg-slate-800 p-1.5">{meta.icon}</div>
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span
                      className={`rounded border px-1.5 py-0.5 text-[10px] font-semibold ${meta.cls}`}
                    >
                      {meta.label}
                    </span>
                    <span className="font-mono text-[10px] text-slate-400">
                      {alert.created_at.slice(11, 19)}
                    </span>
                  </div>
                  <h4 className="mt-1 text-xs font-semibold text-white">{alert.title}</h4>
                  <p className="mt-1 text-[11px] leading-relaxed text-slate-300">{alert.message}</p>
                  <div className="mt-2 flex items-center gap-3 text-[11px]">
                    {alert.symbol && onSelectSymbol && (
                      <button
                        onClick={() => {
                          onSelectSymbol(alert.symbol);
                          markAlertsRead(alert.id);
                          dismissBanner(alert.id);
                        }}
                        className="inline-flex items-center gap-1 font-medium text-indigo-400 hover:underline"
                      >
                        定位至 {alert.name || alert.symbol} 盘口
                        <ArrowUpRight className="h-3 w-3" />
                      </button>
                    )}
                    <button
                      onClick={() => {
                        markAlertsRead(alert.id);
                        dismissBanner(alert.id);
                      }}
                      className="text-slate-400 hover:text-slate-200"
                    >
                      知道了
                    </button>
                  </div>
                </div>
              </div>
              <button
                onClick={() => dismissBanner(alert.id)}
                className="rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-slate-200"
                title="关闭横幅"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        );
      })}
    </div>
  );
}

export function HeaderNotificationBell({
  onSelectSymbol,
  onOpenSettings,
}: {
  onSelectSymbol: (symbol: string) => void;
  onOpenSettings: () => void;
}) {
  const { alerts, unreadAlertCount, markAlertsRead, clearAlerts } = useSettings();
  const [open, setOpen] = useState(false);
  const wrapRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open) return;
    const onOutside = (e: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", onOutside);
    return () => document.removeEventListener("mousedown", onOutside);
  }, [open]);

  return (
    <div ref={wrapRef} className="relative">
      <button
        onClick={() => setOpen((v) => !v)}
        className="relative inline-flex h-9 w-9 items-center justify-center rounded-xl border border-slate-800 bg-slate-900/80 text-slate-300 transition hover:bg-slate-800 hover:text-white"
        title="价格与买点消息中心"
      >
        <Bell className="h-4 w-4" />
        {unreadAlertCount > 0 && (
          <span className="keep-white absolute -right-1 -top-1 flex h-4 min-w-[16px] items-center justify-center rounded-full bg-red-600 px-1 font-mono text-[10px] font-bold text-white">
            {unreadAlertCount > 99 ? "99+" : unreadAlertCount}
          </span>
        )}
      </button>

      {open && (
        <div className="absolute right-0 top-11 z-50 w-96 rounded-xl border border-slate-700/90 bg-slate-900 p-3.5 shadow-2xl shadow-black/40">
          <div className="flex items-center justify-between border-b border-slate-800 pb-2.5">
            <div className="flex items-center gap-2">
              <span className="text-xs font-semibold text-white">实时监控提醒记录</span>
              {unreadAlertCount > 0 && (
                <span className="rounded bg-indigo-500/15 px-1.5 py-0.5 font-mono text-[10px] text-indigo-400">
                  {unreadAlertCount} 未读
                </span>
              )}
            </div>
            <div className="flex items-center gap-2 text-[11px]">
              {unreadAlertCount > 0 && (
                <button
                  onClick={() => markAlertsRead()}
                  className="inline-flex items-center gap-1 text-slate-400 hover:text-indigo-400"
                >
                  <CheckCheck className="h-3 w-3" /> 全部已读
                </button>
              )}
              {alerts.length > 0 && (
                <button
                  onClick={() => clearAlerts()}
                  className="inline-flex items-center gap-1 text-slate-400 hover:text-red-400"
                  title="清空提醒记录并重置冷却"
                >
                  <Trash2 className="h-3 w-3" /> 清空
                </button>
              )}
            </div>
          </div>

          <div className="mt-2.5 max-h-80 space-y-2 overflow-y-auto pr-1">
            {alerts.length === 0 ? (
              <div className="py-8 text-center text-xs text-slate-400">
                暂无已触发的价格/估值提醒
                <div className="mt-1 text-[11px] text-slate-500">
                  可在「系统设置 → 消息提醒」配置买点监控与 Webhook 机器人
                </div>
              </div>
            ) : (
              alerts.slice(0, 25).map((item) => {
                const meta = ruleBadgeMeta(item);
                return (
                  <div
                    key={item.id}
                    onClick={() => {
                      markAlertsRead(item.id);
                      if (item.symbol) onSelectSymbol(item.symbol);
                      setOpen(false);
                    }}
                    className={`cursor-pointer rounded-lg border p-2.5 text-xs transition ${
                      item.is_read
                        ? "border-slate-800/80 bg-slate-950/40 opacity-80 hover:opacity-100"
                        : "border-indigo-500/40 bg-indigo-950/25"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span
                        className={`rounded border px-1.5 py-0.5 text-[10px] font-medium ${meta.cls}`}
                      >
                        {meta.label}
                      </span>
                      <span className="font-mono text-[10px] text-slate-500">
                        {item.created_at.replace("T", " ").slice(5, 19)}
                      </span>
                    </div>
                    <div className="mt-1 font-medium text-white">{item.title}</div>
                    <p className="mt-0.5 line-clamp-2 text-[11px] text-slate-400">{item.message}</p>
                  </div>
                );
              })
            )}
          </div>

          <div className="mt-2.5 border-t border-slate-800 pt-2 text-right">
            <button
              onClick={() => {
                setOpen(false);
                onOpenSettings();
              }}
              className="text-[11px] font-medium text-indigo-400 hover:underline"
            >
              配置通知规则、原生通知与 Webhook →
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
