"use client";

import React, { useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  ArrowUpCircle,
  CheckCircle2,
  ExternalLink,
  Loader2,
  RefreshCw,
  Sparkles,
  X,
  Zap,
} from "lucide-react";
import { DesktopUpdateState } from "@/lib/api";

function formatBytes(bytes: number): string {
  if (!bytes || bytes <= 0) return "~1 MB";
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  return `${Math.round(bytes / 1024)} KB`;
}

export default function UpdateCenter() {
  const [upState, setUpState] = useState<DesktopUpdateState | null>(null);
  const [openPopover, setOpenPopover] = useState(false);
  const [dismissedVersion, setDismissedVersion] = useState<string | null>(null);
  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const bridge = typeof window !== "undefined" ? window.finsystemsDesktop : undefined;
    if (!bridge?.getUpdateState) return;

    bridge.getUpdateState().then((st) => {
      if (st) setUpState(st);
    });

    const unsub = bridge.onUpdateState?.((st) => {
      setUpState(st);
      if (st.status === "error") {
        setOpenPopover(true);
      }
    });

    return () => {
      unsub?.();
    };
  }, []);

  // Auto-reset "up-to-date" badge back to "idle" after 4s so header stays clean
  useEffect(() => {
    if (upState?.status !== "up-to-date") return;
    const timer = setTimeout(() => {
      setUpState((prev) => (prev && prev.status === "up-to-date" ? { ...prev, status: "idle" } : prev));
    }, 4000);
    return () => clearTimeout(timer);
  }, [upState?.status]);

  // Close popover when clicking outside
  useEffect(() => {
    if (!openPopover) return;
    const onDocClick = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpenPopover(false);
      }
    };
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, [openPopover]);

  if (!upState) {
    return (
      <span className="rounded bg-indigo-500/15 px-1.5 py-0.5 font-mono text-[10px] font-medium text-indigo-300">
        v0.3.0
      </span>
    );
  }

  const handleManualCheck = async (e: React.MouseEvent) => {
    e.stopPropagation();
    setDismissedVersion(null);
    const next = await window.finsystemsDesktop?.checkForUpdates?.(true);
    if (next?.status === "available") {
      setOpenPopover(true);
    }
  };

  const handleTriggerUpdate = async () => {
    await window.finsystemsDesktop?.applyUpdate?.();
  };

  const hasNewUpdate =
    upState.status === "available" ||
    upState.status === "downloading" ||
    upState.status === "applying";
  const showHighlightBanner =
    hasNewUpdate && upState.latestVersion !== dismissedVersion;

  return (
    <div ref={containerRef} className="relative flex items-center gap-1.5">
      {/* Version badge + Check Updates Trigger */}
      <button
        onClick={() => setOpenPopover((v) => !v)}
        className="inline-flex items-center gap-1 rounded border border-slate-700/80 bg-slate-900 px-2 py-0.5 font-mono text-[10px] font-medium text-slate-300 transition hover:border-slate-600 hover:text-white"
        title="查看当前版本与更新详情"
      >
        <span>v{upState.currentVersion}</span>
        {upState.isHotSlot && (
          <span className="rounded bg-indigo-500/20 px-1 text-[9px] text-indigo-300">OTA</span>
        )}
      </button>

      {/* State-driven Action Pill (Codex / AGY style) */}
      {showHighlightBanner ? (
        <button
          onClick={() => setOpenPopover(true)}
          className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/50 bg-emerald-500/15 px-2.5 py-0.5 text-[11px] font-medium text-emerald-300 shadow-sm shadow-emerald-500/10 transition hover:bg-emerald-500/25"
        >
          {upState.status === "downloading" ? (
            <>
              <Loader2 className="h-3 w-3 animate-spin" />
              <span>下载更新中 {upState.downloadProgress}%</span>
            </>
          ) : upState.status === "applying" ? (
            <>
              <Loader2 className="h-3 w-3 animate-spin" />
              <span>正在热切换新版本...</span>
            </>
          ) : (
            <>
              <span className="relative flex h-2 w-2">
                <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-400 opacity-75" />
                <span className="relative inline-flex h-2 w-2 rounded-full bg-emerald-400" />
              </span>
              <span>新版本 v{upState.latestVersion} 可更新</span>
            </>
          )}
        </button>
      ) : upState.status === "checking" ? (
        <span className="inline-flex items-center gap-1 rounded border border-slate-800 bg-slate-900/70 px-2 py-0.5 text-[10px] text-slate-400">
          <Loader2 className="h-2.5 w-2.5 animate-spin text-indigo-400" />
          检查更新中...
        </span>
      ) : upState.status === "up-to-date" ? (
        <span className="inline-flex items-center gap-1 rounded border border-emerald-500/30 bg-emerald-950/30 px-2 py-0.5 text-[10px] text-emerald-300">
          <CheckCircle2 className="h-2.5 w-2.5" />
          已是最新版本
        </span>
      ) : upState.status === "updated" ? (
        <button
          onClick={() => setOpenPopover(true)}
          className="inline-flex items-center gap-1 rounded border border-indigo-500/40 bg-indigo-500/15 px-2 py-0.5 text-[10px] text-indigo-300"
        >
          <Sparkles className="h-2.5 w-2.5" />
          已热更至 v{upState.currentVersion}
        </button>
      ) : (
        <button
          onClick={handleManualCheck}
          className="inline-flex items-center gap-1 rounded border border-slate-700/80 bg-slate-900 px-2 py-0.5 text-[10px] text-slate-300 transition hover:border-indigo-500/50 hover:text-indigo-300"
          title="向远端检查是否有可用热更新"
        >
          <RefreshCw className="h-2.5 w-2.5" />
          检查更新
        </button>
      )}

      {/* Update Details & User Confirmation Popover */}
      {openPopover && (
        <div className="absolute left-0 top-8 z-50 w-96 rounded-xl border border-slate-700/90 bg-slate-900 p-4 shadow-2xl shadow-black/60">
          <div className="flex items-start justify-between border-b border-slate-800 pb-2.5">
            <div>
              <div className="flex items-center gap-2">
                <h3 className="text-xs font-semibold text-white">FinSystems 软件更新</h3>
                {upState.updateMode === "hot" && (
                  <span className="inline-flex items-center gap-0.5 rounded bg-emerald-500/15 px-1.5 py-0.5 text-[10px] font-medium text-emerald-300">
                    <Zap className="h-2.5 w-2.5" /> 免重装热更新
                  </span>
                )}
              </div>
              <p className="mt-0.5 font-mono text-[11px] text-slate-400">
                当前运行: v{upState.currentVersion} (底座 v{upState.shellVersion})
              </p>
            </div>
            <button
              onClick={() => setOpenPopover(false)}
              className="rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-white"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>

          <div className="mt-3 space-y-3 text-xs">
            {upState.error && (
              <div className="flex items-start gap-2 rounded-lg border border-red-500/40 bg-red-950/30 p-2.5 text-[11px] text-red-300">
                <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                <span>{upState.error}</span>
              </div>
            )}

            {hasNewUpdate ? (
              <>
                <div className="flex items-center justify-between rounded-lg bg-slate-950/70 px-3 py-2">
                  <div>
                    <div className="text-[11px] text-slate-400">发现可用新版本</div>
                    <div className="font-mono text-sm font-bold text-emerald-300">
                      v{upState.currentVersion} → v{upState.latestVersion}
                    </div>
                  </div>
                  <div className="text-right text-[11px] text-slate-400">
                    <div>
                      {upState.updateMode === "hot" ? "增量业务包" : "完整底座升级"}
                    </div>
                    <div className="font-mono text-slate-200">
                      {upState.updateMode === "hot"
                        ? formatBytes(upState.bundleSize)
                        : "系统安装包"}
                    </div>
                  </div>
                </div>

                {upState.releaseNotes && (
                  <div>
                    <div className="mb-1 flex items-center justify-between text-[11px] text-slate-400">
                      <span>更新说明</span>
                      {upState.releaseUrl && (
                        <button
                          onClick={() =>
                            window.finsystemsDesktop?.openExternalUrl?.(upState.releaseUrl)
                          }
                          className="inline-flex items-center gap-1 text-indigo-400 hover:underline"
                        >
                          发行详情 <ExternalLink className="h-2.5 w-2.5" />
                        </button>
                      )}
                    </div>
                    <div className="max-h-36 overflow-y-auto whitespace-pre-wrap rounded-lg border border-slate-800 bg-slate-950/60 p-2.5 text-[11px] leading-relaxed text-slate-300">
                      {upState.releaseNotes}
                    </div>
                  </div>
                )}

                {upState.status === "downloading" || upState.status === "applying" ? (
                  <div className="space-y-1.5 pt-1">
                    <div className="flex justify-between text-[11px] text-slate-300">
                      <span>
                        {upState.status === "downloading"
                          ? "正在下载并校验 SHA-256..."
                          : "正在切换引擎槽位并自检..."}
                      </span>
                      <span className="font-mono">{upState.downloadProgress}%</span>
                    </div>
                    <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
                      <div
                        className="h-full bg-emerald-500 transition-all duration-200"
                        style={{ width: `${upState.downloadProgress}%` }}
                      />
                    </div>
                  </div>
                ) : (
                  <div className="flex items-center gap-2 pt-1">
                    <button
                      onClick={handleTriggerUpdate}
                      className="flex flex-1 items-center justify-center gap-1.5 rounded-lg bg-emerald-600 py-2 text-xs font-semibold text-white transition hover:bg-emerald-500"
                    >
                      <ArrowUpCircle className="h-3.5 w-3.5" />
                      {upState.updateMode === "hot"
                        ? "立即下载并热更新 (免重装)"
                        : "下载并升级客户端底座"}
                    </button>
                    <button
                      onClick={() => {
                        setDismissedVersion(upState.latestVersion);
                        setOpenPopover(false);
                      }}
                      className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-2 text-xs text-slate-300 hover:bg-slate-700"
                    >
                      稍后
                    </button>
                  </div>
                )}
              </>
            ) : (
              <div className="flex items-center justify-between pt-1">
                <span className="text-slate-400">
                  {upState.status === "updated"
                    ? `已成功从 v${upState.justUpdatedFrom || "--"} 热更新至 v${upState.currentVersion}`
                    : "当前已是最新版本，本地 DuckDB 与自选数据安全保留。"}
                </span>
                <button
                  onClick={handleManualCheck}
                  disabled={upState.status === "checking"}
                  className="inline-flex shrink-0 items-center gap-1 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-500 disabled:opacity-50"
                >
                  <RefreshCw
                    className={`h-3 w-3 ${upState.status === "checking" ? "animate-spin" : ""}`}
                  />
                  检查更新
                </button>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
