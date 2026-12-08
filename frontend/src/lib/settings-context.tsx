"use client";

import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import {
  AlertRecord,
  apiFetch,
  getWsUrl,
  IndexQuote,
  ProviderCatalogItem,
  ThemeMode,
  UserSettings,
  WatchlistGroup,
  WatchlistItem,
} from "@/lib/api";

export const DEFAULT_FRONTEND_SETTINGS: UserSettings = {
  ui: {
    theme: "dark",
    up_down_color: "cn",
    compact_mode: false,
  },
  market: {
    primary_provider: "tencent",
    auto_fallback: true,
    request_timeout_sec: 6,
    tushare_token: "",
    fred_api_key: "",
    custom_http_proxy: "",
  },
  polling: {
    quote_poll_interval_sec: 5,
    background_refresh_interval_sec: 30,
    only_trading_hours: false,
  },
  notifications: {
    enabled: true,
    desktop_native_enabled: true,
    in_app_banner_enabled: true,
    sound_enabled: true,
    webhook_enabled: false,
    webhook_provider: "feishu",
    webhook_url: "",
    webhook_secret: "",
    cooldown_minutes: 30,
    rules: {
      below_target_buy: true,
      reach_intrinsic_value: true,
      pct_change_alert: true,
      pct_change_threshold: 5.0,
    },
  },
};

type DeepPartial<T> = {
  [P in keyof T]?: T[P] extends object ? DeepPartial<T[P]> : T[P];
};

interface SettingsContextValue {
  settings: UserSettings;
  resolvedTheme: "dark" | "light";
  providers: ProviderCatalogItem[];
  activeProvider: string;
  inTradingHours: boolean;
  pollIntervalSec: number;
  wsConnected: boolean;
  watchlist: WatchlistItem[];
  watchlistGroups: WatchlistGroup[];
  indices: IndexQuote[];
  alerts: AlertRecord[];
  unreadAlertCount: number;
  bannerAlerts: AlertRecord[];
  loadingSettings: boolean;
  saveSettings: (patch: DeepPartial<UserSettings>) => Promise<UserSettings>;
  resetSettings: () => Promise<UserSettings>;
  refreshWatchlist: () => Promise<void>;
  reloadAlerts: () => Promise<void>;
  markAlertsRead: (alertId?: string) => Promise<void>;
  clearAlerts: () => Promise<void>;
  dismissBanner: (alertId: string) => void;
  playAlertSound: () => void;
  dispatchNativeNotification: (title: string, body: string, silent?: boolean) => Promise<boolean>;
}

const SettingsContext = createContext<SettingsContextValue | null>(null);

const LOCAL_THEME_CACHE_KEY = "finsystems_theme_pref";

export function playChimeSound() {
  if (typeof window === "undefined") return;
  try {
    const AudioCtx =
      window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const now = ctx.currentTime;

    const notes = [880, 1174.66]; // A5 -> D6 crisp financial chime
    notes.forEach((freq, idx) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.setValueAtTime(freq, now + idx * 0.11);
      gain.gain.setValueAtTime(0.001, now + idx * 0.11);
      gain.gain.exponentialRampToValueAtTime(0.12, now + idx * 0.11 + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + idx * 0.11 + 0.28);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now + idx * 0.11);
      osc.stop(now + idx * 0.11 + 0.3);
    });
    setTimeout(() => {
      ctx.close().catch(() => {});
    }, 800);
  } catch {
    // ignore autoplay restriction if no user gesture yet
  }
}

export function SettingsProvider({ children }: { children: React.ReactNode }) {
  const [settings, setSettings] = useState<UserSettings>(DEFAULT_FRONTEND_SETTINGS);
  const [systemDark, setSystemDark] = useState<boolean>(true);
  const [providers, setProviders] = useState<ProviderCatalogItem[]>([]);
  const [activeProvider, setActiveProvider] = useState<string>("tencent");
  const [inTradingHours, setInTradingHours] = useState<boolean>(false);
  const [pollIntervalSec, setPollIntervalSec] = useState<number>(5);
  const [wsConnected, setWsConnected] = useState<boolean>(false);

  const [watchlist, setWatchlist] = useState<WatchlistItem[]>([]);
  const [watchlistGroups, setWatchlistGroups] = useState<WatchlistGroup[]>([]);
  const [indices, setIndices] = useState<IndexQuote[]>([]);

  const [alerts, setAlerts] = useState<AlertRecord[]>([]);
  const [unreadAlertCount, setUnreadAlertCount] = useState<number>(0);
  const [bannerAlerts, setBannerAlerts] = useState<AlertRecord[]>([]);
  const [loadingSettings, setLoadingSettings] = useState<boolean>(true);

  const settingsRef = useRef<UserSettings>(settings);
  settingsRef.current = settings;
  const seenAlertIdsRef = useRef<Set<string>>(new Set());

  // Track OS dark/light preference for "system" mode
  useEffect(() => {
    if (typeof window === "undefined") return;
    try {
      const cached = localStorage.getItem(LOCAL_THEME_CACHE_KEY) as ThemeMode | null;
      if (cached === "light" || cached === "dark" || cached === "system") {
        setSettings((prev) => ({ ...prev, ui: { ...prev.ui, theme: cached } }));
      }
    } catch {
      // ignore
    }

    const mql = window.matchMedia("(prefers-color-scheme: dark)");
    setSystemDark(mql.matches);
    const handler = (e: MediaQueryListEvent) => setSystemDark(e.matches);
    mql.addEventListener("change", handler);
    return () => mql.removeEventListener("change", handler);
  }, []);

  const resolvedTheme: "dark" | "light" =
    settings.ui.theme === "system" ? (systemDark ? "dark" : "light") : settings.ui.theme;

  // Apply theme attributes to <html> and sync Electron nativeTheme
  useEffect(() => {
    if (typeof document === "undefined") return;
    const root = document.documentElement;
    root.setAttribute("data-theme", resolvedTheme);
    root.setAttribute("data-up-down", settings.ui.up_down_color);
    try {
      localStorage.setItem(LOCAL_THEME_CACHE_KEY, settings.ui.theme);
    } catch {
      // ignore
    }
    window.finsystemsDesktop?.setNativeTheme?.(settings.ui.theme).catch(() => {});
  }, [resolvedTheme, settings.ui.theme, settings.ui.up_down_color]);

  const dispatchNativeNotification = useCallback(
    async (title: string, body: string, silent = false): Promise<boolean> => {
      if (typeof window === "undefined") return false;
      if (window.finsystemsDesktop?.sendDesktopNotification) {
        const res = await window.finsystemsDesktop.sendDesktopNotification({
          title,
          body,
          silent,
        });
        return Boolean(res?.ok);
      }
      if ("Notification" in window) {
        if (Notification.permission === "granted") {
          new Notification(title, { body, silent });
          return true;
        }
        if (Notification.permission === "default") {
          const perm = await Notification.requestPermission();
          if (perm === "granted") {
            new Notification(title, { body, silent });
            return true;
          }
        }
      }
      return false;
    },
    []
  );

  const reloadAlerts = useCallback(async () => {
    try {
      const res = await apiFetch<{ alerts: AlertRecord[]; unread_count: number }>(
        "/api/settings/alerts?limit=40"
      );
      setAlerts(res.alerts || []);
      setUnreadAlertCount(res.unread_count || 0);
      for (const a of res.alerts || []) {
        seenAlertIdsRef.current.add(a.id);
      }
    } catch {
      // ignore initial offline error
    }
  }, []);

  const refreshWatchlist = useCallback(async () => {
    try {
      const data = await apiFetch<{
        items: WatchlistItem[];
        indices: IndexQuote[];
        groups?: WatchlistGroup[];
      }>("/api/market/watchlist");
      setWatchlist(data.items || []);
      setIndices(data.indices || []);
      if (data.groups) setWatchlistGroups(data.groups);
    } catch (err) {
      console.error("Failed to fetch watchlist:", err);
    }
  }, []);

  // Load persisted settings + initial alert history + initial watchlist
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [cfgRes] = await Promise.all([
          apiFetch<{
            settings: UserSettings;
            providers: ProviderCatalogItem[];
            active_provider: string;
            in_trading_hours: boolean;
            unread_alert_count: number;
          }>("/api/settings"),
          reloadAlerts(),
          refreshWatchlist(),
        ]);
        if (cancelled) return;
        setSettings(cfgRes.settings);
        setProviders(cfgRes.providers || []);
        setActiveProvider(cfgRes.active_provider || cfgRes.settings.market.primary_provider);
        setInTradingHours(Boolean(cfgRes.in_trading_hours));
        setPollIntervalSec(cfgRes.settings.polling.quote_poll_interval_sec);
        setUnreadAlertCount(cfgRes.unread_alert_count || 0);
      } catch (err) {
        console.error("Failed to load user settings:", err);
      } finally {
        if (!cancelled) setLoadingSettings(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [reloadAlerts, refreshWatchlist]);

  const dismissBanner = useCallback((alertId: string) => {
    setBannerAlerts((prev) => prev.filter((a) => a.id !== alertId));
  }, []);

  const handleIncomingAlerts = useCallback(
    (incoming: AlertRecord[], isTest = false) => {
      const fresh = incoming.filter((a) => !seenAlertIdsRef.current.has(a.id));
      if (fresh.length === 0) return;
      for (const a of fresh) {
        seenAlertIdsRef.current.add(a.id);
      }

      setAlerts((prev) => [...fresh, ...prev].slice(0, 60));
      setUnreadAlertCount((prev) => prev + fresh.length);

      const nCfg = settingsRef.current.notifications;
      if (!nCfg.enabled && !isTest) return;

      if (nCfg.sound_enabled) {
        playChimeSound();
      }

      if (nCfg.in_app_banner_enabled) {
        setBannerAlerts((prev) => [...fresh, ...prev].slice(0, 4));
        for (const item of fresh) {
          setTimeout(() => {
            setBannerAlerts((curr) => curr.filter((x) => x.id !== item.id));
          }, 9500);
        }
      }

      if (nCfg.desktop_native_enabled) {
        for (const item of fresh.slice(0, 2)) {
          dispatchNativeNotification(item.title, item.message, !nCfg.sound_enabled);
        }
      }
    },
    [dispatchNativeNotification]
  );

  // Global WebSocket connection for quotes + real-time alert push across all workspaces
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
              if (Array.isArray(msg.groups)) setWatchlistGroups(msg.groups);
              if (msg.active_provider) setActiveProvider(msg.active_provider);
              if (typeof msg.poll_interval_sec === "number") {
                setPollIntervalSec(msg.poll_interval_sec);
              }
              if (typeof msg.in_trading_hours === "boolean") {
                setInTradingHours(msg.in_trading_hours);
              }
            } else if (msg.type === "alerts" && Array.isArray(msg.alerts)) {
              handleIncomingAlerts(msg.alerts, Boolean(msg.is_test));
            } else if (msg.type === "settings_updated" && msg.settings) {
              setSettings(msg.settings);
            } else if (msg.type === "valuation_anchor_changed" && msg.symbol) {
              setWatchlist((prev) =>
                prev.map((item) => {
                  if (item.symbol !== msg.symbol) return item;
                  const px = Number(item.quote?.price || 0);
                  const iv: number | null =
                    typeof msg.intrinsic_value === "number" ? msg.intrinsic_value : null;
                  const buyPx: number | null =
                    typeof msg.target_buy_price === "number" ? msg.target_buy_price : null;
                  return {
                    ...item,
                    active_valuation_id: msg.active_snapshot_id ?? null,
                    intrinsic_value: iv,
                    target_buy_price: buyPx,
                    below_target_buy: Boolean(px > 0 && buyPx !== null && px <= buyPx),
                    upside_to_iv_pct:
                      px > 0 && iv !== null
                        ? Number((((iv - px) / px) * 100).toFixed(2))
                        : null,
                  };
                })
              );
            }
          } catch {
            // ignore malformed frame
          }
        };
        ws.onclose = () => {
          setWsConnected(false);
          if (!unmounted) {
            reconnectTimer = setTimeout(connect, 4000);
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
  }, [handleIncomingAlerts]);

  const saveSettings = useCallback(async (patch: DeepPartial<UserSettings>): Promise<UserSettings> => {
    const res = await apiFetch<{
      settings: UserSettings;
      active_provider: string;
      in_trading_hours: boolean;
    }>("/api/settings", {
      method: "PUT",
      body: JSON.stringify(patch),
    });
    setSettings(res.settings);
    if (res.active_provider) setActiveProvider(res.active_provider);
    setInTradingHours(Boolean(res.in_trading_hours));
    setPollIntervalSec(res.settings.polling.quote_poll_interval_sec);
    return res.settings;
  }, []);

  const resetSettings = useCallback(async (): Promise<UserSettings> => {
    const res = await apiFetch<{ settings: UserSettings }>("/api/settings/reset", {
      method: "POST",
    });
    setSettings(res.settings);
    setPollIntervalSec(res.settings.polling.quote_poll_interval_sec);
    return res.settings;
  }, []);

  const markAlertsRead = useCallback(async (alertId?: string) => {
    const res = await apiFetch<{ unread_count: number }>("/api/settings/alerts/read", {
      method: "POST",
      body: JSON.stringify({ alert_id: alertId || null }),
    });
    setUnreadAlertCount(res.unread_count);
    setAlerts((prev) =>
      prev.map((a) => (!alertId || a.id === alertId ? { ...a, is_read: true } : a))
    );
  }, []);

  const clearAlerts = useCallback(async () => {
    await apiFetch("/api/settings/alerts", { method: "DELETE" });
    setAlerts([]);
    setBannerAlerts([]);
    setUnreadAlertCount(0);
    seenAlertIdsRef.current.clear();
  }, []);

  return (
    <SettingsContext.Provider
      value={{
        settings,
        resolvedTheme,
        providers,
        activeProvider,
        inTradingHours,
        pollIntervalSec,
        wsConnected,
        watchlist,
        watchlistGroups,
        indices,
        alerts,
        unreadAlertCount,
        bannerAlerts,
        loadingSettings,
        saveSettings,
        resetSettings,
        refreshWatchlist,
        reloadAlerts,
        markAlertsRead,
        clearAlerts,
        dismissBanner,
        playAlertSound: playChimeSound,
        dispatchNativeNotification,
      }}
    >
      {children}
    </SettingsContext.Provider>
  );
}

export function useSettings() {
  const ctx = useContext(SettingsContext);
  if (!ctx) {
    throw new Error("useSettings must be used inside SettingsProvider");
  }
  return ctx;
}
