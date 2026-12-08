import { DCFInputs, FinancialYear } from "@/lib/api";

export interface FCFFPreset {
  id: string;
  label: string;
  value_yi: number;
  formula?: string;
  desc: string;
  recommended?: boolean;
}

export interface CashAccrualAlert {
  triggered: boolean;
  direction: string;
  ocf_to_ni_ratio: number;
  message: string;
}

export interface FundamentalsResponse {
  symbol: string;
  name: string;
  market: string;
  currency: string;
  current_price: number;
  pe_ttm: number;
  pb: number;
  market_cap_yi: number;
  is_estimated_baseline: boolean;
  data_source?: string;
  synced_at?: string;
  cache_ttl_hours?: number;
  latest_interim_text?: string;
  sync_warning?: string;
  cash_accrual_alert?: CashAccrualAlert | null;
  fcff_presets?: FCFFPreset[];
  macro_rf_pct: number;
  raw_macro_rf_pct?: number;
  rf_floor_applied?: boolean;
  equity_risk_premium_pct?: number;
  suggested_wacc: number;
  historical_fcff_cagr: number;
  financials: FinancialYear[];
  defaults: DCFInputs;
}

export interface SnapshotRecord {
  id: string;
  symbol: string;
  name: string;
  created_at: string;
  notes: string;
  is_active_anchor?: boolean;
  params?: Partial<DCFInputs>;
  result: {
    intrinsic_value_per_share: number;
    margin_of_safety_price: number;
    current_price: number;
    upside_pct: number;
    verdict_label: string;
  };
}

export type PipelineStepId = 1 | 2 | 3 | 4 | 5;
export type AuditTabId = "yearly" | "bridge" | "matrix";

export function formatSignedDelta(delta: number, digits = 1): string {
  const sign = delta >= 0 ? "+" : "";
  return `${sign}${delta.toFixed(digits)}`;
}
