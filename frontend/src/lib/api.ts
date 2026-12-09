export interface Quote {
  symbol: string;
  name: string;
  market: "CN" | "HK";
  currency: "CNY" | "HKD";
  price: number;
  prev_close: number;
  open: number;
  high: number;
  low: number;
  change: number;
  pct_chg: number;
  volume: number;
  turnover: number;
  turnover_rate: number;
  bid1: number;
  ask1: number;
  pe_ttm: number;
  pb: number;
  market_cap_yi: number;
  lot_size: number;
  updated_at: string;
}

export interface IndexQuote {
  symbol: string;
  name: string;
  market: string;
  price: number;
  change: number;
  pct_chg: number;
  high: number;
  low: number;
}

export type GroupColorId = "indigo" | "emerald" | "amber" | "rose" | "sky" | "purple";

export interface WatchlistGroup {
  name: string;
  color: GroupColorId | string;
  sort_order: number;
  stock_count: number;
  created_at?: string;
}

export interface ActiveValuationAnchor {
  id: string;
  intrinsic_value: number | null;
  target_buy_price: number | null;
  verdict_label?: string;
  created_at?: string;
}

export interface WatchlistItem {
  symbol: string;
  name: string;
  market: "CN" | "HK";
  group_name: string;
  groups?: string[];
  active_valuation_id?: string | null;
  target_buy_price: number | null;
  intrinsic_value: number | null;
  notes: string;
  quote: Partial<Quote>;
  below_target_buy: boolean;
  upside_to_iv_pct: number | null;
}

export interface KlineBar {
  trade_date: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  turnover: number;
  pct_chg: number;
}

export interface MacroMarker {
  trade_date: string;
  event_date: string;
  region: string;
  category: string;
  title: string;
  surprise: string;
}

export interface MacroPoint {
  indicator_id: string;
  name: string;
  region: string;
  category: string;
  unit: string;
  period: string;
  release_date: string;
  actual: number | null;
  forecast: number | null;
  previous: number | null;
}

export interface MacroEvent {
  event_id: string;
  event_date: string;
  region: string;
  category: string;
  title: string;
  actual: string;
  forecast: string;
  previous: string;
  surprise: string;
  impact: string;
  summary: string;
}

export interface MacroCalendarItem {
  id: string;
  date: string;
  time: string;
  region: string;
  category: string;
  short_tag: string;
  title: string;
  status: "released" | "upcoming";
  days_from_today: number;
  actual: string;
  forecast: string;
  previous: string;
  importance: "HIGH" | "MEDIUM" | string;
}

export interface MacroOverview {
  today?: string;
  latest: Record<string, MacroPoint>;
  derived: {
    us_cn_10y_spread_bp: number;
    cn_cpi_ppi_scissors: number;
    cn_real_rate_approx: number;
    us_sofr_effr_spread_bp?: number;
    us_10y_2y_spread_bp?: number;
    cn_10y_2y_spread_bp?: number;
  };
  series: Record<string, MacroPoint[]>;
  events: MacroEvent[];
  calendar?: MacroCalendarItem[];
  fred_configured: boolean;
}

export interface FinancialYear {
  symbol: string;
  fiscal_year: number;
  ann_date: string;
  currency: string;
  revenue: number;
  net_income: number;
  operating_cf: number;
  capex: number;
  fcff: number;
  cash_and_equiv: number;
  total_debt: number;
  minority_interest: number;
  shares_outstanding: number;
  roe: number;
}

export interface DCFInputs {
  base_fcff_yi: number;
  shares_outstanding_yi: number;
  cash_and_equiv_yi: number;
  total_debt_yi: number;
  minority_interest_yi: number;
  stage1_years: number;
  growth_stage1: number;
  stage2_years: number;
  growth_stage2: number;
  terminal_growth: number;
  wacc: number;
  margin_of_safety: number;
}

export interface ProjectedCashFlowYear {
  year_index: number;
  stage: string;
  fade_step?: string | null;
  growth_rate: number;
  fcff_yi: number;
  discount_factor: number;
  pv_yi: number;
  ev_weight_pct?: number;
}

export interface DCFParameterImpacts {
  fcff_plus_10pct_iv_delta: number;
  g1_plus_1pct_iv_delta: number;
  g2_plus_1pct_iv_delta: number;
  wacc_plus_50bp_iv_delta: number;
  g_term_plus_50bp_iv_delta: number;
}

export interface DCFResult {
  effective_wacc?: number;
  wacc_clamped?: boolean;
  explicit_years?: number;
  final_explicit_fcff_yi?: number;
  fcff_expansion_multiple?: number;
  terminal_fcf_yi?: number;
  terminal_value_yi?: number;
  terminal_discount_factor?: number;
  implied_exit_multiple?: number;
  enterprise_value_yi: number;
  pv_explicit_yi: number;
  pv_terminal_yi: number;
  terminal_value_weight_pct: number;
  net_cash_adjustment_yi: number;
  equity_value_yi: number;
  intrinsic_value_per_share: number;
  margin_of_safety_price: number;
  current_price: number;
  upside_pct: number;
  implied_reverse_dcf_growth: number | null;
  verdict: string;
  verdict_label: string;
  parameter_impacts?: DCFParameterImpacts;
  projected_cash_flows: ProjectedCashFlowYear[];
  sensitivity: {
    wacc_axis: number[];
    terminal_growth_axis: number[];
    matrix: number[][];
  };
}

export interface StrategyItem {
  id: string;
  name: string;
  description: string;
  code: string;
  default_params: Record<string, number | string>;
  is_builtin: boolean;
  updated_at: string;
}

export interface BacktestRun {
  id: string;
  strategy_id: string | null;
  strategy_name: string;
  symbol: string;
  start_date: string;
  end_date: string;
  initial_cash: number;
  params: Record<string, unknown>;
  metrics: {
    market: string;
    currency: string;
    settlement_rule: string;
    lot_size: number;
    trading_days: number;
    initial_cash: number;
    final_equity: number;
    total_return_pct: number;
    benchmark_return_pct: number;
    alpha_pct: number;
    annualized_return_pct: number;
    annualized_volatility_pct: number;
    max_drawdown_pct: number;
    sharpe_ratio: number;
    sortino_ratio: number;
    calmar_ratio: number;
    total_trades: number;
    closed_roundtrips: number;
    win_rate_pct: number;
    profit_factor: number;
    total_fees: number;
  };
  equity_curve: Array<{
    trade_date: string;
    equity: number;
    benchmark: number;
    cash: number;
    position: number;
    close: number;
    drawdown_pct: number;
  }>;
  trades: Array<{
    trade_date: string;
    signal_date: string;
    side: "BUY" | "SELL";
    price: number;
    shares: number;
    notional: number;
    fee: number;
    realized_pnl: number | null;
    reason: string;
  }>;
  created_at: string;
}

export interface DesktopUpdateState {
  status:
    | "idle"
    | "checking"
    | "up-to-date"
    | "available"
    | "downloading"
    | "applying"
    | "updated"
    | "error";
  currentVersion: string;
  shellVersion: string;
  isHotSlot: boolean;
  justUpdatedFrom: string | null;
  latestVersion: string | null;
  updateMode: "hot" | "shell" | null;
  bundleSize: number;
  downloadProgress: number;
  releaseNotes: string;
  releaseUrl: string;
  error: string | null;
}

export type ThemeMode = "dark" | "light" | "system";
export type UpDownColorMode = "cn" | "intl";
export type MarketProviderId = "tencent" | "eastmoney" | "sina" | "akshare" | "offline";
export type WebhookProviderId = "feishu" | "dingtalk" | "wecom" | "bark" | "telegram" | "custom";

export interface UserSettings {
  ui: {
    theme: ThemeMode;
    up_down_color: UpDownColorMode;
    compact_mode: boolean;
  };
  market: {
    primary_provider: MarketProviderId;
    auto_fallback: boolean;
    request_timeout_sec: number;
    tushare_token: string;
    fred_api_key: string;
    custom_http_proxy: string;
  };
  polling: {
    quote_poll_interval_sec: number;
    background_refresh_interval_sec: number;
    only_trading_hours: boolean;
  };
  notifications: {
    enabled: boolean;
    desktop_native_enabled: boolean;
    in_app_banner_enabled: boolean;
    sound_enabled: boolean;
    webhook_enabled: boolean;
    webhook_provider: WebhookProviderId;
    webhook_url: string;
    webhook_secret: string;
    cooldown_minutes: number;
    rules: {
      below_target_buy: boolean;
      reach_intrinsic_value: boolean;
      pct_change_alert: boolean;
      pct_change_threshold: number;
    };
  };
}

export interface ProviderCatalogItem {
  id: MarketProviderId;
  name: string;
  badge: string;
  description: string;
  supports_realtime: boolean;
  supports_hk: boolean;
  requires_token: boolean;
}

export interface ProviderProbeResult {
  provider: MarketProviderId;
  name: string;
  status: "ok" | "error";
  latency_ms: number | null;
  sample_price: number | null;
  detail: string;
}

export interface AlertRecord {
  id: string;
  symbol: string;
  name: string;
  rule_type: "below_target_buy" | "reach_intrinsic_value" | "pct_change" | "test" | string;
  severity: "opportunity" | "warning" | "info" | string;
  title: string;
  message: string;
  price: number | null;
  threshold_value: number | null;
  channels: string[];
  is_read: boolean;
  created_at: string;
}

export interface TestNotificationResponse {
  alert: AlertRecord;
  channels: {
    in_app: boolean;
    desktop: boolean;
    sound: boolean;
    webhook: {
      attempted: boolean;
      ok: boolean;
      status_code: number | null;
      detail: string;
    };
  };
}

declare global {
  interface Window {
    finsystemsDesktop?: {
      isDesktop: boolean;
      platform: string;
      apiBase: string;
      wsUrl: string;
      appVersion?: string;
      openDataDir?: () => Promise<string>;
      getUpdateState?: () => Promise<DesktopUpdateState>;
      checkForUpdates?: (manual?: boolean) => Promise<DesktopUpdateState>;
      applyUpdate?: () => Promise<DesktopUpdateState>;
      openExternalUrl?: (url: string) => Promise<void>;
      sendDesktopNotification?: (payload: {
        title: string;
        body: string;
        silent?: boolean;
      }) => Promise<{ ok: boolean; reason?: string }>;
      setNativeTheme?: (
        mode: ThemeMode
      ) => Promise<{ themeSource: string; shouldUseDarkColors: boolean }>;
      onUpdateState?: (cb: (state: DesktopUpdateState) => void) => () => void;
    };
  }
}

export function getApiBase(): string {
  if (typeof window !== "undefined" && window.finsystemsDesktop?.apiBase) {
    return window.finsystemsDesktop.apiBase;
  }
  return process.env.NEXT_PUBLIC_API_BASE || "http://127.0.0.1:18765";
}

export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${getApiBase()}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
  });
  if (!res.ok) {
    let errMsg = `请求失败 (${res.status})`;
    try {
      const body = await res.json();
      if (body.detail) errMsg = body.detail;
    } catch {
      // ignore
    }
    throw new Error(errMsg);
  }
  return res.json() as Promise<T>;
}

export function getWsUrl(): string {
  if (typeof window !== "undefined" && window.finsystemsDesktop?.wsUrl) {
    return window.finsystemsDesktop.wsUrl;
  }
  const base = getApiBase().replace(/^http/, "ws");
  return `${base}/ws/quotes`;
}

export function formatMoney(val: number | undefined | null, digits = 2): string {
  if (val === undefined || val === null || Number.isNaN(val)) return "--";
  return val.toLocaleString("zh-CN", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

export function formatCompactTurnover(val: number | undefined): string {
  if (!val) return "--";
  if (val >= 1e8) return `${(val / 1e8).toFixed(2)}亿`;
  if (val >= 1e4) return `${(val / 1e4).toFixed(1)}万`;
  return val.toFixed(0);
}
