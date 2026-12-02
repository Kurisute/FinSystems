"use client";

import React, { useEffect, useState } from "react";
import {
  Activity,
  Bell,
  CheckCircle2,
  Clock,
  Database,
  Eye,
  EyeOff,
  Gauge,
  Laptop,
  Loader2,
  Moon,
  Palette,
  Radio,
  RotateCcw,
  Save,
  Send,
  ShieldAlert,
  Sparkles,
  Sun,
  Trash2,
  Volume2,
  Webhook,
  Wifi,
} from "lucide-react";
import {
  apiFetch,
  MarketProviderId,
  ProviderProbeResult,
  TestNotificationResponse,
  ThemeMode,
  UpDownColorMode,
  UserSettings,
  WebhookProviderId,
} from "@/lib/api";
import { useSettings } from "@/lib/settings-context";

type SectionId = "appearance" | "market" | "polling" | "notifications";

const WEBHOOK_PRESETS: Array<{
  id: WebhookProviderId;
  label: string;
  urlPlaceholder: string;
  secretLabel: string;
  secretPlaceholder: string;
  hint: string;
}> = [
  {
    id: "feishu",
    label: "飞书自定义机器人 (Feishu)",
    urlPlaceholder: "https://open.feishu.cn/open-apis/bot/v2/hook/xxxxxxxx",
    secretLabel: "签名校验密钥 (可选)",
    secretPlaceholder: "飞书安全设置开启签名校验时的密钥",
    hint: "支持飞书群自定义机器人富文本卡片推送及 HMAC-SHA256 签名校验。",
  },
  {
    id: "dingtalk",
    label: "钉钉群机器人 (DingTalk)",
    urlPlaceholder: "https://oapi.dingtalk.com/robot/send?access_token=xxxxxxxx",
    secretLabel: "加签密钥 SEC... (可选)",
    secretPlaceholder: "SECxxxxxxxxxxxxxxxx",
    hint: "支持钉钉 Markdown 消息推送，若机器人开启“加签”请填入 SEC 开头密钥。",
  },
  {
    id: "wecom",
    label: "企业微信群机器人 (WeCom)",
    urlPlaceholder: "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=xxxxxxxx",
    secretLabel: "附加凭据 (通常留空)",
    secretPlaceholder: "企业微信群 Webhook 无需额外密钥",
    hint: "直接粘贴企业微信群机器人 Webhook 地址即可推送 Markdown 行情预警。",
  },
  {
    id: "bark",
    label: "Bark (iOS 苹果原生推送)",
    urlPlaceholder: "https://api.day.app/push 或 https://api.day.app/<你的Key>/",
    secretLabel: "Device Key (若 URL 已含可留空)",
    secretPlaceholder: "可选 Bark Device Key",
    hint: "适合个人投资者将 A/H 股买点提醒直接秒推至 iPhone 锁屏通知。",
  },
  {
    id: "telegram",
    label: "Telegram Bot",
    urlPlaceholder: "https://api.telegram.org/bot<TOKEN>/sendMessage",
    secretLabel: "Chat ID (必填)",
    secretPlaceholder: "例如 123456789 或 -100xxxxxxxxxx",
    hint: "填入 Bot API sendMessage 地址，并在右侧填入接收消息的 Chat ID。",
  },
  {
    id: "custom",
    label: "自定义通用 JSON Webhook",
    urlPlaceholder: "https://your-domain.com/webhook/finsystems",
    secretLabel: "Bearer Token / Authorization (可选)",
    secretPlaceholder: "可选鉴权 Token，将作为 Authorization: Bearer 发送",
    hint: "以标准 JSON POST 推送 { app, event, rule_type, symbol, price, title, message, timestamp }。",
  },
];

function Switch({
  checked,
  onChange,
  disabled = false,
}: {
  checked: boolean;
  onChange: (next: boolean) => void;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer items-center rounded-full border border-transparent transition-colors focus:outline-none disabled:cursor-not-allowed disabled:opacity-50 ${
        checked ? "bg-indigo-600" : "bg-slate-700"
      }`}
    >
      <span
        className={`keep-white pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow transition-transform ${
          checked ? "translate-x-5" : "translate-x-1"
        }`}
      />
    </button>
  );
}

export default function SettingsWorkspace() {
  const {
    settings,
    providers,
    activeProvider,
    inTradingHours,
    pollIntervalSec,
    alerts,
    saveSettings,
    resetSettings,
    clearAlerts,
    playAlertSound,
    dispatchNativeNotification,
  } = useSettings();

  const [activeSection, setActiveSection] = useState<SectionId>("appearance");
  const [draft, setDraft] = useState<UserSettings>(settings);
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [savedNotice, setSavedNotice] = useState("");

  const [probing, setProbing] = useState(false);
  const [probeMap, setProbeMap] = useState<Record<string, ProviderProbeResult>>({});
  const [showSecrets, setShowSecrets] = useState(false);

  const [testingNotif, setTestingNotif] = useState(false);
  const [testResult, setTestResult] = useState<TestNotificationResponse | null>(null);
  const [browserPerm, setBrowserPerm] = useState<string>("default");

  useEffect(() => {
    setDraft(settings);
    setDirty(false);
  }, [settings]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    if (window.finsystemsDesktop?.isDesktop) {
      setBrowserPerm("desktop-native");
    } else if ("Notification" in window) {
      setBrowserPerm(Notification.permission);
    } else {
      setBrowserPerm("unsupported");
    }
  }, []);

  const flashSaved = (msg = "设置已保存并实时生效") => {
    setSavedNotice(msg);
    setTimeout(() => setSavedNotice(""), 3200);
  };

  const handleInstantUiUpdate = async (patchUi: Partial<UserSettings["ui"]>) => {
    const nextUi = { ...draft.ui, ...patchUi };
    setDraft((prev) => ({ ...prev, ui: nextUi }));
    await saveSettings({ ui: nextUi });
    flashSaved("外观偏好已即时切换");
  };

  const handleSaveAll = async () => {
    setSaving(true);
    try {
      await saveSettings(draft);
      setDirty(false);
      flashSaved("全部配置已保存并同步至引擎");
    } catch (err) {
      alert(err instanceof Error ? err.message : "保存设置失败");
    } finally {
      setSaving(false);
    }
  };

  const handleResetAll = async () => {
    setSaving(true);
    try {
      const fresh = await resetSettings();
      setDraft(fresh);
      setDirty(false);
      setTestResult(null);
      flashSaved("已恢复系统默认参数");
    } finally {
      setSaving(false);
    }
  };

  const handleProbeAllProviders = async () => {
    setProbing(true);
    try {
      // Save network timeout/proxy first if changed so probe uses them
      if (dirty) {
        await saveSettings({ market: draft.market });
      }
      const res = await apiFetch<{ results: ProviderProbeResult[] }>(
        "/api/settings/providers/probe",
        {
          method: "POST",
          body: JSON.stringify({ provider: "all" }),
        }
      );
      const nextMap: Record<string, ProviderProbeResult> = {};
      for (const r of res.results || []) {
        nextMap[r.provider] = r;
      }
      setProbeMap(nextMap);
    } catch (err) {
      alert(err instanceof Error ? err.message : "渠道测速失败");
    } finally {
      setProbing(false);
    }
  };

  const handleRequestBrowserPermission = async () => {
    if (typeof window === "undefined") return;
    if (window.finsystemsDesktop?.isDesktop) {
      await dispatchNativeNotification(
        "FinSystems 桌面原生通知就绪",
        "当前运行于桌面端容器，系统级通知通道可直接送达。"
      );
      return;
    }
    if ("Notification" in window) {
      const p = await Notification.requestPermission();
      setBrowserPerm(p);
      if (p === "granted") {
        await dispatchNativeNotification(
          "浏览器原生通知已授权",
          "当自选股触及安全边际买点或异动阈值时，您将收到系统级弹窗。"
        );
      }
    }
  };

  const handleTestAllNotifications = async () => {
    setTestingNotif(true);
    setTestResult(null);
    try {
      // Save notification draft first so WS listener also uses latest toggles
      await saveSettings({ notifications: draft.notifications });
      setDirty(false);
      const res = await apiFetch<TestNotificationResponse>("/api/settings/notifications/test", {
        method: "POST",
        body: JSON.stringify({ notifications: draft.notifications }),
      });
      setTestResult(res);
    } catch (err) {
      alert(err instanceof Error ? err.message : "发送测试通知失败");
    } finally {
      setTestingNotif(false);
    }
  };

  const navItems: Array<{
    id: SectionId;
    title: string;
    subtitle: string;
    icon: React.ReactNode;
  }> = [
    {
      id: "appearance",
      title: "界面与日夜模式",
      subtitle: "深浅主题 · 红绿涨跌惯例 · 布局密度",
      icon: <Palette className="h-4 w-4" />,
    },
    {
      id: "market",
      title: "价格查询渠道",
      subtitle: "行情主源 · 延迟测速 · 容灾与 Token",
      icon: <Radio className="h-4 w-4" />,
    },
    {
      id: "polling",
      title: "查询与刷新间隔",
      subtitle: "看盘推送周期 · 后台扫描 · 交易时段节能",
      icon: <Clock className="h-4 w-4" />,
    },
    {
      id: "notifications",
      title: "消息提醒与推送",
      subtitle: "原生通知 · 应用内横幅 · Webhook 机器人",
      icon: <Bell className="h-4 w-4" />,
    },
  ];

  const currentWebhookMeta =
    WEBHOOK_PRESETS.find((w) => w.id === draft.notifications.webhook_provider) ||
    WEBHOOK_PRESETS[0];

  return (
    <div className="space-y-4">
      {/* Top Action Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-800 bg-slate-900/75 px-4 py-3">
        <div>
          <h1 className="text-sm font-semibold text-white">
            个人终端偏好与系统通道配置
          </h1>
          <p className="mt-0.5 text-xs text-slate-400">
            所有设置持久化存储于本地 SQLite 数据库（离线保留、重启不丢失），支持实时热更新行情源、轮询间隔与多渠道预警推送
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          {savedNotice && (
            <span className="inline-flex items-center gap-1 rounded-lg border border-emerald-500/40 bg-emerald-500/15 px-2.5 py-1 text-xs font-medium text-emerald-400">
              <CheckCircle2 className="h-3.5 w-3.5" />
              {savedNotice}
            </span>
          )}
          {dirty && !savedNotice && (
            <span className="rounded-lg bg-amber-500/15 px-2.5 py-1 text-xs text-amber-400">
              有未保存的配置项
            </span>
          )}
          <button
            onClick={handleResetAll}
            disabled={saving}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs text-slate-200 transition hover:bg-slate-700"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            恢复默认
          </button>
          <button
            onClick={handleSaveAll}
            disabled={saving}
            className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-1.5 text-xs font-semibold text-white shadow-sm shadow-indigo-600/20 transition hover:bg-indigo-500 disabled:opacity-50"
          >
            {saving ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Save className="h-3.5 w-3.5" />}
            保存全部设置
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        {/* Left Category Rail */}
        <aside className="space-y-3 lg:col-span-4 xl:col-span-3">
          <div className="space-y-1.5 rounded-xl border border-slate-800 bg-slate-900/75 p-2.5">
            {navItems.map((item) => {
              const active = activeSection === item.id;
              return (
                <button
                  key={item.id}
                  onClick={() => setActiveSection(item.id)}
                  className={`flex w-full items-start gap-3 rounded-lg px-3 py-2.5 text-left transition ${
                    active
                      ? "bg-indigo-600 text-white shadow-sm shadow-indigo-600/25"
                      : "text-slate-300 hover:bg-slate-800/80 hover:text-white"
                  }`}
                >
                  <div className="mt-0.5 shrink-0">{item.icon}</div>
                  <div>
                    <div className="text-xs font-semibold">{item.title}</div>
                    <div
                      className={`mt-0.5 text-[11px] ${
                        active ? "keep-white opacity-85" : "text-slate-400"
                      }`}
                    >
                      {item.subtitle}
                    </div>
                  </div>
                </button>
              );
            })}
          </div>

          {/* Live Engine Telemetry Card */}
          <div className="space-y-2.5 rounded-xl border border-slate-800 bg-slate-900/75 p-3.5 text-xs">
            <div className="flex items-center justify-between">
              <span className="font-semibold text-white">当前引擎运行摘要</span>
              <Activity className="h-3.5 w-3.5 text-indigo-400" />
            </div>
            <div className="space-y-1.5 border-t border-slate-800 pt-2 text-[11px]">
              <div className="flex items-center justify-between">
                <span className="text-slate-400">当前活跃行情源</span>
                <span className="font-mono font-semibold text-indigo-400">{activeProvider}</span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-slate-400">实际看盘推送周期</span>
                <span className="font-mono text-slate-200">{pollIntervalSec} 秒/次</span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-slate-400">沪深港交易时段</span>
                <span
                  className={
                    inTradingHours ? "font-medium text-emerald-400" : "font-medium text-slate-400"
                  }
                >
                  {inTradingHours ? "交易开盘中" : "休市时段"}
                </span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-slate-400">多通道消息预警</span>
                <span
                  className={
                    draft.notifications.enabled ? "text-emerald-400" : "text-slate-500"
                  }
                >
                  {draft.notifications.enabled ? "监控开启" : "已暂停"}
                </span>
              </div>
            </div>
          </div>
        </aside>

        {/* Right Main Configuration Panel */}
        <section className="space-y-4 lg:col-span-8 xl:col-span-9">
          {/* 1. APPEARANCE SECTION */}
          {activeSection === "appearance" && (
            <div className="space-y-4">
              <div className="rounded-xl border border-slate-800 bg-slate-900/75 p-5">
                <h2 className="text-sm font-semibold text-white">UI 日夜模式切换</h2>
                <p className="mt-1 text-xs text-slate-400">
                  点击下方卡片立即切换全局配色，自动适配顶部导航、自选盘口、TradingView K 线图与量化回测净值曲线
                </p>

                <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
                  {(
                    [
                      {
                        mode: "dark" as ThemeMode,
                        title: "深色投研终端",
                        desc: "低眩光高对比度暗色界面，适合长时间盯盘与夜间复盘",
                        icon: <Moon className="h-4 w-4 text-indigo-400" />,
                        previewBg: "bg-[#090f1d] border-slate-700",
                        previewCard: "bg-[#131d33]",
                      },
                      {
                        mode: "light" as ThemeMode,
                        title: "浅色日间研报",
                        desc: "清爽白底研报风格，适合日间高亮度环境阅读财报与估值矩阵",
                        icon: <Sun className="h-4 w-4 text-amber-500" />,
                        previewBg: "bg-[#f1f5f9] border-slate-300",
                        previewCard: "bg-white",
                      },
                      {
                        mode: "system" as ThemeMode,
                        title: "跟随操作系统",
                        desc: "根据 macOS / Windows 系统日夜外观自动无缝切换",
                        icon: <Laptop className="h-4 w-4 text-sky-400" />,
                        previewBg: "bg-gradient-to-r from-[#090f1d] to-[#f1f5f9] border-slate-500",
                        previewCard: "bg-indigo-500/30",
                      },
                    ] as const
                  ).map((item) => {
                    const selected = draft.ui.theme === item.mode;
                    return (
                      <button
                        key={item.mode}
                        type="button"
                        onClick={() => handleInstantUiUpdate({ theme: item.mode })}
                        className={`flex flex-col rounded-xl border p-3.5 text-left transition ${
                          selected
                            ? "border-indigo-500 bg-indigo-950/25 ring-1 ring-indigo-500"
                            : "border-slate-800 bg-slate-950/40 hover:border-slate-700"
                        }`}
                      >
                        <div
                          className={`mb-3 flex h-16 w-full items-center justify-between rounded-lg border p-2.5 ${item.previewBg}`}
                        >
                          <div className={`h-8 w-2/5 rounded ${item.previewCard}`} />
                          <div className="flex flex-col gap-1.5">
                            <span className="h-2 w-12 rounded bg-red-400/80" />
                            <span className="h-2 w-9 rounded bg-emerald-400/80" />
                          </div>
                        </div>
                        <div className="flex items-center justify-between">
                          <span className="flex items-center gap-1.5 text-xs font-semibold text-white">
                            {item.icon}
                            {item.title}
                          </span>
                          {selected && (
                            <span className="rounded bg-indigo-500/20 px-1.5 py-0.5 text-[10px] font-medium text-indigo-400">
                              使用中
                            </span>
                          )}
                        </div>
                        <p className="mt-1 text-[11px] leading-relaxed text-slate-400">
                          {item.desc}
                        </p>
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="rounded-xl border border-slate-800 bg-slate-900/75 p-5">
                <h2 className="text-sm font-semibold text-white">盘口视觉与涨跌色彩惯例</h2>
                <div className="mt-4 divide-y divide-slate-800/80">
                  <div className="flex flex-wrap items-center justify-between gap-3 pb-4">
                    <div>
                      <div className="text-xs font-medium text-white">K 线与报价涨跌颜色规则</div>
                      <div className="mt-0.5 text-[11px] text-slate-400">
                        同时作用于看盘指数条、自选报价池及 K 线阴阳烛图配色
                      </div>
                    </div>
                    <div className="inline-flex rounded-lg border border-slate-800 bg-slate-950 p-0.5 text-xs">
                      {(
                        [
                          ["cn", "A/H股惯例 (红涨绿跌)"],
                          ["intl", "国际惯例 (绿涨红跌)"],
                        ] as Array<[UpDownColorMode, string]>
                      ).map(([val, label]) => (
                        <button
                          key={val}
                          type="button"
                          onClick={() => handleInstantUiUpdate({ up_down_color: val })}
                          className={`rounded-md px-3 py-1.5 transition ${
                            draft.ui.up_down_color === val
                              ? "bg-indigo-600 font-medium text-white"
                              : "text-slate-400 hover:text-slate-200"
                          }`}
                        >
                          {label}
                        </button>
                      ))}
                    </div>
                  </div>

                  <div className="flex items-center justify-between gap-3 pt-4">
                    <div>
                      <div className="text-xs font-medium text-white">自选股高密度紧凑列表模式</div>
                      <div className="mt-0.5 text-[11px] text-slate-400">
                        缩减自选监控池行距，在单屏展示更多跟踪标的
                      </div>
                    </div>
                    <Switch
                      checked={draft.ui.compact_mode}
                      onChange={(next) => handleInstantUiUpdate({ compact_mode: next })}
                    />
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* 2. MARKET CHANNEL SECTION */}
          {activeSection === "market" && (
            <div className="space-y-4">
              <div className="rounded-xl border border-slate-800 bg-slate-900/75 p-5">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h2 className="text-sm font-semibold text-white">首选价格与 K 线查询渠道</h2>
                    <p className="mt-0.5 text-xs text-slate-400">
                      选择实时报价与复权 K 线主数据源；可随时点击右侧测速按钮检测当前网络到各行情网关的真实毫秒延迟
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={handleProbeAllProviders}
                    disabled={probing}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-500/40 bg-indigo-500/15 px-3 py-1.5 text-xs font-medium text-indigo-300 transition hover:bg-indigo-500/25 disabled:opacity-50"
                  >
                    {probing ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <Gauge className="h-3.5 w-3.5" />
                    )}
                    {probing ? "正在并发测速..." : "一键全渠道连通性与延迟测速"}
                  </button>
                </div>

                <div className="mt-4 space-y-2.5">
                  {providers.map((prov) => {
                    const selected = draft.market.primary_provider === prov.id;
                    const probe = probeMap[prov.id];
                    return (
                      <div
                        key={prov.id}
                        onClick={() => {
                          setDraft((prev) => ({
                            ...prev,
                            market: { ...prev.market, primary_provider: prov.id as MarketProviderId },
                          }));
                          setDirty(true);
                        }}
                        className={`cursor-pointer rounded-xl border p-3.5 transition ${
                          selected
                            ? "border-indigo-500 bg-indigo-950/25 ring-1 ring-indigo-500/60"
                            : "border-slate-800 bg-slate-950/40 hover:border-slate-700"
                        }`}
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-2">
                            <span
                              className={`flex h-4 w-4 items-center justify-center rounded-full border ${
                                selected ? "border-indigo-500 bg-indigo-600" : "border-slate-600"
                              }`}
                            >
                              {selected && <span className="keep-white h-1.5 w-1.5 rounded-full bg-white" />}
                            </span>
                            <span className="text-xs font-semibold text-white">{prov.name}</span>
                            <span className="rounded bg-slate-800 px-2 py-0.5 text-[10px] text-slate-300">
                              {prov.badge}
                            </span>
                            {activeProvider === prov.id && (
                              <span className="inline-flex items-center gap-1 rounded bg-emerald-500/15 px-1.5 py-0.5 text-[10px] font-medium text-emerald-400">
                                <Wifi className="h-2.5 w-2.5" /> 当前工作中
                              </span>
                            )}
                          </div>

                          {probe && (
                            <span
                              className={`rounded-full px-2.5 py-0.5 font-mono text-[11px] font-medium ${
                                probe.status === "ok"
                                  ? "bg-emerald-500/15 text-emerald-400"
                                  : "bg-red-500/15 text-red-400"
                              }`}
                            >
                              {probe.status === "ok"
                                ? `${probe.latency_ms} ms · 正常`
                                : `不可达 (${probe.latency_ms ?? "--"} ms)`}
                            </span>
                          )}
                        </div>

                        <p className="mt-1.5 pl-6 text-xs text-slate-400">{prov.description}</p>
                        {probe && (
                          <div className="mt-1.5 pl-6 font-mono text-[11px] text-slate-500">
                            诊断详情: {probe.detail}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>

              <div className="rounded-xl border border-slate-800 bg-slate-900/75 p-5">
                <div className="flex items-center justify-between">
                  <h2 className="text-sm font-semibold text-white">容灾策略、网络代理与投研 API 凭证</h2>
                  <button
                    type="button"
                    onClick={() => setShowSecrets((v) => !v)}
                    className="inline-flex items-center gap-1 text-xs text-slate-400 hover:text-slate-200"
                  >
                    {showSecrets ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
                    {showSecrets ? "隐藏密钥" : "显示密钥"}
                  </button>
                </div>

                <div className="mt-4 space-y-4 text-xs">
                  <div className="flex items-center justify-between border-b border-slate-800 pb-3.5">
                    <div>
                      <div className="font-medium text-white">主渠道超时自动主备容灾切换</div>
                      <div className="mt-0.5 text-[11px] text-slate-400">
                        开启后，当首选行情源超时或限流时，自动无缝降级至备选实时源及本地 DuckDB 历史缓存
                      </div>
                    </div>
                    <Switch
                      checked={draft.market.auto_fallback}
                      onChange={(next) => {
                        setDraft((prev) => ({
                          ...prev,
                          market: { ...prev.market, auto_fallback: next },
                        }));
                        setDirty(true);
                      }}
                    />
                  </div>

                  <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                    <label className="block">
                      <span className="text-slate-300">单次行情请求超时上限 (秒)</span>
                      <input
                        type="number"
                        min={2}
                        max={25}
                        step={0.5}
                        value={draft.market.request_timeout_sec}
                        onChange={(e) => {
                          setDraft((prev) => ({
                            ...prev,
                            market: {
                              ...prev.market,
                              request_timeout_sec: Number(e.target.value) || 6,
                            },
                          }));
                          setDirty(true);
                        }}
                        className="mt-1.5 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 font-mono text-xs text-white focus:border-indigo-500 focus:outline-none"
                      />
                    </label>

                    <label className="block">
                      <span className="text-slate-300">自定义 HTTP/HTTPS 代理 (可选)</span>
                      <input
                        type="text"
                        placeholder="如 http://127.0.0.1:7890 (留空直连)"
                        value={draft.market.custom_http_proxy}
                        onChange={(e) => {
                          setDraft((prev) => ({
                            ...prev,
                            market: { ...prev.market, custom_http_proxy: e.target.value },
                          }));
                          setDirty(true);
                        }}
                        className="mt-1.5 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 font-mono text-xs text-white focus:border-indigo-500 focus:outline-none"
                      />
                    </label>

                    <label className="block">
                      <span className="text-slate-300">Tushare Pro Token (可选，增强日线校准)</span>
                      <input
                        type={showSecrets ? "text" : "password"}
                        placeholder="填入 Tushare Pro API Token"
                        value={draft.market.tushare_token}
                        onChange={(e) => {
                          setDraft((prev) => ({
                            ...prev,
                            market: { ...prev.market, tushare_token: e.target.value },
                          }));
                          setDirty(true);
                        }}
                        className="mt-1.5 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 font-mono text-xs text-white focus:border-indigo-500 focus:outline-none"
                      />
                    </label>

                    <label className="block">
                      <span className="text-slate-300">美联储 FRED API Key (可选，联动宏观利率同步)</span>
                      <input
                        type={showSecrets ? "text" : "password"}
                        placeholder="填入 St. Louis Fed FRED API Key"
                        value={draft.market.fred_api_key}
                        onChange={(e) => {
                          setDraft((prev) => ({
                            ...prev,
                            market: { ...prev.market, fred_api_key: e.target.value },
                          }));
                          setDirty(true);
                        }}
                        className="mt-1.5 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 font-mono text-xs text-white focus:border-indigo-500 focus:outline-none"
                      />
                    </label>
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* 3. POLLING INTERVAL SECTION */}
          {activeSection === "polling" && (
            <div className="space-y-4">
              <div className="rounded-xl border border-slate-800 bg-slate-900/75 p-5 space-y-5">
                <div>
                  <h2 className="text-sm font-semibold text-white">实时看盘与后台监控查询间隔</h2>
                  <p className="mt-0.5 text-xs text-slate-400">
                    保存后无需重启程序，WebSocket 推送协程与后台 APScheduler 定时调度器将立即切换至新频率
                  </p>
                </div>

                {/* Foreground WS Poll Interval */}
                <div className="rounded-xl border border-slate-800 bg-slate-950/50 p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <div className="text-xs font-semibold text-white">
                        前台实时看盘推送间隔 (WebSocket)
                      </div>
                      <div className="mt-0.5 text-[11px] text-slate-400">
                        控制自选股报价池、大盘指数条与活跃标的盘口的实时刷新频率（范围 2 ~ 300 秒）
                      </div>
                    </div>
                    <div className="flex items-center gap-1.5">
                      <input
                        type="number"
                        min={2}
                        max={300}
                        value={draft.polling.quote_poll_interval_sec}
                        onChange={(e) => {
                          setDraft((prev) => ({
                            ...prev,
                            polling: {
                              ...prev.polling,
                              quote_poll_interval_sec: Math.max(2, Number(e.target.value) || 5),
                            },
                          }));
                          setDirty(true);
                        }}
                        className="w-20 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1 text-right font-mono text-xs font-semibold text-indigo-300"
                      />
                      <span className="text-xs text-slate-400">秒</span>
                    </div>
                  </div>

                  <div className="mt-3 flex flex-wrap gap-2">
                    {[
                      [2, "2秒 · 极速盯盘"],
                      [3, "3秒 · 高频"],
                      [5, "5秒 · 标准推荐"],
                      [10, "10秒 · 均衡"],
                      [15, "15秒"],
                      [30, "30秒"],
                      [60, "60秒 · 静默"],
                    ].map(([sec, label]) => {
                      const active = draft.polling.quote_poll_interval_sec === sec;
                      return (
                        <button
                          key={sec}
                          type="button"
                          onClick={() => {
                            setDraft((prev) => ({
                              ...prev,
                              polling: { ...prev.polling, quote_poll_interval_sec: Number(sec) },
                            }));
                            setDirty(true);
                          }}
                          className={`rounded-lg border px-3 py-1.5 text-xs transition ${
                            active
                              ? "border-indigo-500 bg-indigo-600 font-medium text-white"
                              : "border-slate-800 bg-slate-900 text-slate-300 hover:border-slate-700"
                          }`}
                        >
                          {label}
                        </button>
                      );
                    })}
                  </div>
                </div>

                {/* Background Alert Refresh Interval */}
                <div className="rounded-xl border border-slate-800 bg-slate-950/50 p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <div className="text-xs font-semibold text-white">
                        后台自选巡检与预警扫描周期
                      </div>
                      <div className="mt-0.5 text-[11px] text-slate-400">
                        即使未停留在看盘页面，后台引擎也会按此周期刷新自选股并检查买点与 Webhook 提醒（5 ~ 600 秒）
                      </div>
                    </div>
                    <div className="flex items-center gap-1.5">
                      <input
                        type="number"
                        min={5}
                        max={600}
                        value={draft.polling.background_refresh_interval_sec}
                        onChange={(e) => {
                          setDraft((prev) => ({
                            ...prev,
                            polling: {
                              ...prev.polling,
                              background_refresh_interval_sec: Math.max(
                                5,
                                Number(e.target.value) || 30
                              ),
                            },
                          }));
                          setDirty(true);
                        }}
                        className="w-20 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1 text-right font-mono text-xs font-semibold text-indigo-300"
                      />
                      <span className="text-xs text-slate-400">秒</span>
                    </div>
                  </div>

                  <div className="mt-3 flex flex-wrap gap-2">
                    {[10, 15, 30, 60, 120, 300].map((sec) => {
                      const active = draft.polling.background_refresh_interval_sec === sec;
                      return (
                        <button
                          key={sec}
                          type="button"
                          onClick={() => {
                            setDraft((prev) => ({
                              ...prev,
                              polling: { ...prev.polling, background_refresh_interval_sec: sec },
                            }));
                            setDirty(true);
                          }}
                          className={`rounded-lg border px-3 py-1.5 font-mono text-xs transition ${
                            active
                              ? "border-indigo-500 bg-indigo-600 font-medium text-white"
                              : "border-slate-800 bg-slate-900 text-slate-300 hover:border-slate-700"
                          }`}
                        >
                          {sec} 秒
                        </button>
                      );
                    })}
                  </div>
                </div>

                {/* Trading Hours Smart Throttle */}
                <div className="flex items-center justify-between rounded-xl border border-slate-800 bg-slate-950/50 p-4">
                  <div>
                    <div className="flex items-center gap-2 text-xs font-semibold text-white">
                      <span>非交易时段智能降频节能</span>
                      <span
                        className={`rounded px-1.5 py-0.5 text-[10px] ${
                          inTradingHours
                            ? "bg-emerald-500/15 text-emerald-400"
                            : "bg-slate-800 text-slate-400"
                        }`}
                      >
                        当前：{inTradingHours ? "A/H股交易时段" : "A/H股休市时段"}
                      </span>
                    </div>
                    <p className="mt-1 text-[11px] text-slate-400">
                      开启后，仅在周一至周五 09:15–16:10 (UTC+8) 保持高频轮询；夜间与周末自动降频至 ≥60 秒并暂停后台巡检请求
                    </p>
                  </div>
                  <Switch
                    checked={draft.polling.only_trading_hours}
                    onChange={(next) => {
                      setDraft((prev) => ({
                        ...prev,
                        polling: { ...prev.polling, only_trading_hours: next },
                      }));
                      setDirty(true);
                    }}
                  />
                </div>
              </div>
            </div>
          )}

          {/* 4. NOTIFICATIONS & WEBHOOK SECTION */}
          {activeSection === "notifications" && (
            <div className="space-y-4">
              {/* Master Switch + Test Button */}
              <div className="rounded-xl border border-slate-800 bg-slate-900/75 p-5">
                <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-4">
                  <div className="flex items-center gap-3">
                    <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-indigo-500/15 text-indigo-400">
                      <Bell className="h-5 w-5" />
                    </div>
                    <div>
                      <h2 className="text-sm font-semibold text-white">多通道消息提醒总控</h2>
                      <p className="text-xs text-slate-400">
                        支持系统桌面原生通知、应用内悬浮横幅 + 提示音、以及外部 Webhook 群机器人同步触达
                      </p>
                    </div>
                  </div>

                  <div className="flex items-center gap-3">
                    <button
                      type="button"
                      onClick={handleTestAllNotifications}
                      disabled={testingNotif}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3.5 py-1.5 text-xs font-semibold text-white transition hover:bg-emerald-500 disabled:opacity-50"
                    >
                      {testingNotif ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : (
                        <Send className="h-3.5 w-3.5" />
                      )}
                      {testingNotif ? "发送测试中..." : "发送全渠道测试通知"}
                    </button>
                    <Switch
                      checked={draft.notifications.enabled}
                      onChange={(next) => {
                        setDraft((prev) => ({
                          ...prev,
                          notifications: { ...prev.notifications, enabled: next },
                        }));
                        setDirty(true);
                      }}
                    />
                  </div>
                </div>

                {/* Test Delivery Report */}
                {testResult && (
                  <div className="mt-4 rounded-xl border border-indigo-500/40 bg-indigo-950/25 p-3.5 text-xs">
                    <div className="font-semibold text-white">最近一次通道联调回执：</div>
                    <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-3">
                      <div className="rounded-lg bg-slate-900/80 px-3 py-2">
                        <span className="text-slate-400">应用内横幅：</span>{" "}
                        <strong
                          className={
                            testResult.channels.in_app ? "text-emerald-400" : "text-slate-500"
                          }
                        >
                          {testResult.channels.in_app ? "已触发弹出" : "已关闭"}
                        </strong>
                      </div>
                      <div className="rounded-lg bg-slate-900/80 px-3 py-2">
                        <span className="text-slate-400">系统原生通知：</span>{" "}
                        <strong
                          className={
                            testResult.channels.desktop ? "text-emerald-400" : "text-slate-500"
                          }
                        >
                          {testResult.channels.desktop ? "已下发系统通知" : "已关闭"}
                        </strong>
                      </div>
                      <div className="rounded-lg bg-slate-900/80 px-3 py-2">
                        <span className="text-slate-400">Webhook 推送：</span>{" "}
                        <strong
                          className={
                            !testResult.channels.webhook.attempted
                              ? "text-slate-400"
                              : testResult.channels.webhook.ok
                              ? "text-emerald-400"
                              : "text-red-400"
                          }
                        >
                          {testResult.channels.webhook.detail}
                        </strong>
                      </div>
                    </div>
                  </div>
                )}

                {/* Channel 1 & 2: Native Notification + In-App Banner + Sound */}
                <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-3">
                  <div className="flex flex-col justify-between rounded-xl border border-slate-800 bg-slate-950/50 p-3.5">
                    <div>
                      <div className="flex items-center justify-between">
                        <span className="text-xs font-semibold text-white">系统桌面原生通知</span>
                        <Switch
                          checked={draft.notifications.desktop_native_enabled}
                          onChange={(next) => {
                            setDraft((prev) => ({
                              ...prev,
                              notifications: {
                                ...prev.notifications,
                                desktop_native_enabled: next,
                              },
                            }));
                            setDirty(true);
                          }}
                        />
                      </div>
                      <p className="mt-1.5 text-[11px] text-slate-400">
                        通过 macOS / Windows 系统通知中心或浏览器原生弹窗提醒，最小化窗口时也能即时感知
                      </p>
                    </div>
                    <div className="mt-3 flex items-center justify-between border-t border-slate-800/80 pt-2.5 text-[11px]">
                      <span className="text-slate-400">
                        状态:{" "}
                        <strong className="text-indigo-400">
                          {browserPerm === "desktop-native"
                            ? "桌面原生已就绪"
                            : browserPerm === "granted"
                            ? "已授权"
                            : browserPerm === "denied"
                            ? "已被系统拦截"
                            : "待授权"}
                        </strong>
                      </span>
                      <button
                        type="button"
                        onClick={handleRequestBrowserPermission}
                        className="font-medium text-indigo-400 hover:underline"
                      >
                        {browserPerm === "desktop-native" ? "单点试发" : "授权/测试"}
                      </button>
                    </div>
                  </div>

                  <div className="flex flex-col justify-between rounded-xl border border-slate-800 bg-slate-950/50 p-3.5">
                    <div>
                      <div className="flex items-center justify-between">
                        <span className="text-xs font-semibold text-white">应用内悬浮横幅</span>
                        <Switch
                          checked={draft.notifications.in_app_banner_enabled}
                          onChange={(next) => {
                            setDraft((prev) => ({
                              ...prev,
                              notifications: {
                                ...prev.notifications,
                                in_app_banner_enabled: next,
                              },
                            }));
                            setDirty(true);
                          }}
                        />
                      </div>
                      <p className="mt-1.5 text-[11px] text-slate-400">
                        在工作台右上角弹出实时卡片横幅，支持一键跳转至触发标的分时/K线盘口
                      </p>
                    </div>
                    <div className="mt-3 border-t border-slate-800/80 pt-2.5 text-[11px] text-slate-500">
                      同时归档至顶部导航铃铛消息中心
                    </div>
                  </div>

                  <div className="flex flex-col justify-between rounded-xl border border-slate-800 bg-slate-950/50 p-3.5">
                    <div>
                      <div className="flex items-center justify-between">
                        <span className="text-xs font-semibold text-white">预警清脆提示音</span>
                        <Switch
                          checked={draft.notifications.sound_enabled}
                          onChange={(next) => {
                            setDraft((prev) => ({
                              ...prev,
                              notifications: {
                                ...prev.notifications,
                                sound_enabled: next,
                              },
                            }));
                            setDirty(true);
                          }}
                        />
                      </div>
                      <p className="mt-1.5 text-[11px] text-slate-400">
                        触发买点或异动时使用内置双音合成器播放柔和提示音（无外部音频依赖）
                      </p>
                    </div>
                    <div className="mt-3 flex items-center justify-end border-t border-slate-800/80 pt-2.5 text-[11px]">
                      <button
                        type="button"
                        onClick={playAlertSound}
                        className="inline-flex items-center gap-1 font-medium text-indigo-400 hover:underline"
                      >
                        <Volume2 className="h-3.5 w-3.5" /> 试听提示音
                      </button>
                    </div>
                  </div>
                </div>
              </div>

              {/* Channel 3: Webhook Configuration */}
              <div className="rounded-xl border border-slate-800 bg-slate-900/75 p-5">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2.5">
                    <Webhook className="h-4 w-4 text-indigo-400" />
                    <div>
                      <h3 className="text-sm font-semibold text-white">
                        Webhook 机器人远程推送配置
                      </h3>
                      <p className="text-xs text-slate-400">
                        将买点与盘中异动实时推送到手机端飞书、钉钉、企业微信、Bark 或自定义自动化服务
                      </p>
                    </div>
                  </div>
                  <Switch
                    checked={draft.notifications.webhook_enabled}
                    onChange={(next) => {
                      setDraft((prev) => ({
                        ...prev,
                        notifications: { ...prev.notifications, webhook_enabled: next },
                      }));
                      setDirty(true);
                    }}
                  />
                </div>

                <div className="mt-4 space-y-3.5 text-xs">
                  <div className="flex flex-wrap gap-2">
                    {WEBHOOK_PRESETS.map((wp) => {
                      const active = draft.notifications.webhook_provider === wp.id;
                      return (
                        <button
                          key={wp.id}
                          type="button"
                          onClick={() => {
                            setDraft((prev) => ({
                              ...prev,
                              notifications: { ...prev.notifications, webhook_provider: wp.id },
                            }));
                            setDirty(true);
                          }}
                          className={`rounded-lg border px-3 py-1.5 text-xs transition ${
                            active
                              ? "border-indigo-500 bg-indigo-600 font-medium text-white"
                              : "border-slate-800 bg-slate-950 text-slate-300 hover:border-slate-700"
                          }`}
                        >
                          {wp.label}
                        </button>
                      );
                    })}
                  </div>

                  <p className="rounded-lg bg-slate-950/70 px-3 py-2 text-[11px] text-slate-400">
                    💡 {currentWebhookMeta.hint}
                  </p>

                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                    <label className="block sm:col-span-2">
                      <span className="text-slate-300">Webhook 接收地址 (URL)</span>
                      <input
                        type="url"
                        placeholder={currentWebhookMeta.urlPlaceholder}
                        value={draft.notifications.webhook_url}
                        onChange={(e) => {
                          setDraft((prev) => ({
                            ...prev,
                            notifications: { ...prev.notifications, webhook_url: e.target.value },
                          }));
                          setDirty(true);
                        }}
                        className="mt-1.5 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 font-mono text-xs text-white focus:border-indigo-500 focus:outline-none"
                      />
                    </label>

                    <label className="block">
                      <span className="text-slate-300">{currentWebhookMeta.secretLabel}</span>
                      <input
                        type={showSecrets ? "text" : "password"}
                        placeholder={currentWebhookMeta.secretPlaceholder}
                        value={draft.notifications.webhook_secret}
                        onChange={(e) => {
                          setDraft((prev) => ({
                            ...prev,
                            notifications: {
                              ...prev.notifications,
                              webhook_secret: e.target.value,
                            },
                          }));
                          setDirty(true);
                        }}
                        className="mt-1.5 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 font-mono text-xs text-white focus:border-indigo-500 focus:outline-none"
                      />
                    </label>
                  </div>
                </div>
              </div>

              {/* Alert Trigger Rules & Cooldown */}
              <div className="rounded-xl border border-slate-800 bg-slate-900/75 p-5">
                <div className="flex items-center gap-2">
                  <Sparkles className="h-4 w-4 text-emerald-400" />
                  <h3 className="text-sm font-semibold text-white">价格与估值预警触发条件</h3>
                </div>

                <div className="mt-4 divide-y divide-slate-800/80 text-xs">
                  <div className="flex items-center justify-between pb-3.5">
                    <div>
                      <div className="font-medium text-white">
                        跌入「安全边际目标买点」提醒
                      </div>
                      <div className="mt-0.5 text-[11px] text-slate-400">
                        当自选股最新成交价 ≤ 设定的安全边际买点价（可由 DCF 估值模块一键同步）时立即提醒
                      </div>
                    </div>
                    <Switch
                      checked={draft.notifications.rules.below_target_buy}
                      onChange={(next) => {
                        setDraft((prev) => ({
                          ...prev,
                          notifications: {
                            ...prev.notifications,
                            rules: { ...prev.notifications.rules, below_target_buy: next },
                          },
                        }));
                        setDirty(true);
                      }}
                    />
                  </div>

                  <div className="flex items-center justify-between py-3.5">
                    <div>
                      <div className="font-medium text-white">
                        触及或突破「DCF 每股内在价值」提醒
                      </div>
                      <div className="mt-0.5 text-[11px] text-slate-400">
                        当自选股最新成交价 ≥ 设定的 DCF 内在价值时发出估值兑现/重估提示
                      </div>
                    </div>
                    <Switch
                      checked={draft.notifications.rules.reach_intrinsic_value}
                      onChange={(next) => {
                        setDraft((prev) => ({
                          ...prev,
                          notifications: {
                            ...prev.notifications,
                            rules: { ...prev.notifications.rules, reach_intrinsic_value: next },
                          },
                        }));
                        setDirty(true);
                      }}
                    />
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-3 py-3.5">
                    <div>
                      <div className="font-medium text-white">单日涨跌幅大幅异动监控</div>
                      <div className="mt-0.5 text-[11px] text-slate-400">
                        当自选股当日涨跌幅绝对值达到或超过设定百分比阈值时触发提醒
                      </div>
                    </div>
                    <div className="flex items-center gap-3">
                      <div className="flex items-center gap-1.5">
                        <span className="text-slate-400">阈值 ±</span>
                        <input
                          type="number"
                          min={0.5}
                          max={30}
                          step={0.5}
                          value={draft.notifications.rules.pct_change_threshold}
                          onChange={(e) => {
                            setDraft((prev) => ({
                              ...prev,
                              notifications: {
                                ...prev.notifications,
                                rules: {
                                  ...prev.notifications.rules,
                                  pct_change_threshold: Number(e.target.value) || 5.0,
                                },
                              },
                            }));
                            setDirty(true);
                          }}
                          className="w-16 rounded-lg border border-slate-700 bg-slate-950 px-2 py-1 text-right font-mono text-xs text-white"
                        />
                        <span className="text-slate-400">%</span>
                      </div>
                      <Switch
                        checked={draft.notifications.rules.pct_change_alert}
                        onChange={(next) => {
                          setDraft((prev) => ({
                            ...prev,
                            notifications: {
                              ...prev.notifications,
                              rules: { ...prev.notifications.rules, pct_change_alert: next },
                            },
                          }));
                          setDirty(true);
                        }}
                      />
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-3 pt-3.5">
                    <div>
                      <div className="font-medium text-white">同一标的重复触发冷却时间</div>
                      <div className="mt-0.5 text-[11px] text-slate-400">
                        防止盘中在临界价位反复震荡造成消息轰炸（设为 0 表示每次轮询均提醒）
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      <input
                        type="number"
                        min={0}
                        max={1440}
                        value={draft.notifications.cooldown_minutes}
                        onChange={(e) => {
                          setDraft((prev) => ({
                            ...prev,
                            notifications: {
                              ...prev.notifications,
                              cooldown_minutes: Math.max(0, Number(e.target.value) || 0),
                            },
                          }));
                          setDirty(true);
                        }}
                        className="w-20 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1 text-right font-mono text-xs text-white"
                      />
                      <span className="text-slate-400">分钟</span>
                    </div>
                  </div>
                </div>
              </div>

              {/* Recent Alert History Management */}
              <div className="rounded-xl border border-slate-800 bg-slate-900/75 p-5">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <Database className="h-4 w-4 text-slate-400" />
                    <h3 className="text-xs font-semibold text-white">
                      本地已归档提醒日志 ({alerts.length} 条)
                    </h3>
                  </div>
                  {alerts.length > 0 && (
                    <button
                      type="button"
                      onClick={() => clearAlerts()}
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1 text-[11px] text-slate-300 hover:text-red-400"
                    >
                      <Trash2 className="h-3 w-3" /> 清空历史并重置冷却锁
                    </button>
                  )}
                </div>

                {alerts.length === 0 ? (
                  <div className="mt-3 flex items-center gap-2 rounded-lg bg-slate-950/50 px-3.5 py-3 text-xs text-slate-400">
                    <ShieldAlert className="h-4 w-4 text-slate-500" />
                    当前暂无提醒历史记录。可点击上方「发送全渠道测试通知」验证弹窗与 Webhook 配置。
                  </div>
                ) : (
                  <div className="mt-3 max-h-56 space-y-1.5 overflow-y-auto pr-1 text-xs">
                    {alerts.slice(0, 12).map((a) => (
                      <div
                        key={a.id}
                        className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800/80 bg-slate-950/40 px-3 py-2"
                      >
                        <div className="min-w-0 flex-1">
                          <span className="font-semibold text-white">{a.title}</span>
                          <span className="ml-2 text-[11px] text-slate-400">{a.message}</span>
                        </div>
                        <div className="flex items-center gap-2 font-mono text-[10px] text-slate-500">
                          <span>[{a.channels.join(", ") || "local"}]</span>
                          <span>{a.created_at.replace("T", " ")}</span>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
