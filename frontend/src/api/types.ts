export interface AdvisorOption {
  value: string;
  label: string;
}

export interface AdvisorQuestion {
  key: string;
  text: string;
  type: "single" | "number" | "city" | "multi" | "budget";
  options: AdvisorOption[];
}

export interface AdvisorResponse {
  done: boolean;
  question?: AdvisorQuestion;
  profile?: Profile;
  meta?: Record<string, unknown>;
  answers?: Record<string, unknown>;
  llm_used: boolean;
  advisor_mode: string;
  clarification?: string;
  translated?: boolean;
  detected_lang?: string;
  slot_attempts?: Record<string, number>;
  skipped_slots?: string[];
}

export interface Profile {
  business_type: string;
  segment: string;
  employees: number;
  sites: number;
  city: string;
  city_tier: number;
  has_gstin: boolean;
  budget_inr: number | null;
  fibre_feasible: boolean;
  devices: number;
}

export interface QuoteItem {
  id: string;
  name: string;
  qty: number;
  unit: string;
  reason: string;
  unit_price: number;
  line_monthly: number;
  setup: number;
  min_contract: number;
  install_days: number;
}

export interface ExcludedItem {
  id: string;
  name: string;
  reasons: string[];
  unlock: string[];
}

export interface Quote {
  quote_id: string;
  template: string;
  items: QuoteItem[];
  excluded: ExcludedItem[];
  dropped_for_budget: string[];
  dropped_for_budget_detail: Array<{ id: string; name: string }>;
  optional_item_ids: string[];
  removed_by_user: Array<{ id: string; name: string; reason: string; unit_price: number }>;
  monthly_before_gst: number;
  gst: number;
  monthly_incl_gst: number;
  setup_total: number;
  catalogue_range: [number, number];
  contract_months: number;
  install_days: number;
  expected_activation: string;
  within_budget: boolean;
  trace: string[];
  first_month_total: number;
}

export interface KycFinding {
  severity: "info" | "review" | "reject";
  code: string;
  message: string;
}

export interface KycResult {
  doc_type?: string;
  app?: string;
  verdict: "PASS" | "NEEDS REVIEW" | "REJECT";
  findings: KycFinding[];
  cached?: boolean;
  docs_read?: string[];
}

export interface OrderEvent {
  stage: string;
  message: string;
  created_at: string;
}

export interface Order {
  order_id: string;
  quote_id: string;
  consent_id: string;
  kyc_verdict: string;
  stage: string;
  stages: string[];
  expected_activation: string;
  created_at: string;
  status: "Active" | "Paused" | "Cancelled";
  paused_until: string | null;
  pause_reason: string | null;
  active_boost: SeasonalBoost | null;
  gstin: string | null;
  quote: Quote;
  setup_emi_months: number;
  setup_emi_plan: number[] | null;
  setup_emi_paid_count: number;
  events: OrderEvent[];
}

export interface EmiOption {
  months: number;
  installments_incl_gst: number[];
  first_month_total: number;
}

export type EmiOptions = Record<string, EmiOption>;

export interface AddSiteOffer {
  current_sites: number;
  new_sites: number;
  current_monthly_incl_gst: number;
  new_monthly_incl_gst: number;
  added_monthly_incl_gst: number;
  added_setup_total: number;
}

export interface SeasonalBoost {
  window_key: string;
  label: string;
  reason: string;
  product_id: string;
  product_name: string;
  added_units: number;
  current_monthly_incl_gst: number;
  boosted_monthly_incl_gst: number;
  added_monthly_incl_gst: number;
  until?: string;
}

export interface RetentionOffer {
  order_id: string;
  current_monthly_incl_gst: number;
  pause_offer: { max_months: number; monthly_hold_fee: number; normal_monthly_fee: number };
  downgrade_offer: { monthly_incl_gst: number; monthly_savings: number; removed_items: string[] } | null;
}

export interface PublicStats {
  leads_analysed: number;
  activated_last_quarter: number;
  activation_rate_pct: number;
  blended_cost_per_lead: number;
}

export interface PausedOrderRow {
  order_id: string;
  template: string;
  monthly_incl_gst: number;
  paused_until: string;
  pause_reason: string | null;
  created_at: string;
}

export interface StalledLead {
  lead_id: string;
  business_name: string;
  city: string;
  segment: string;
  stage_reached: string;
  reason: string;
  next_action: string;
  owner: string;
}

export interface Insights {
  funnel: Record<string, number>;
  fixable_dropoffs: { fixable: number; total_dropped: number; pct: number };
  gstin_effect: { with_gstin_pct: number; without_gstin_pct: number };
  registry_status: Record<string, number>;
  ineligible_asks: {
    count: number; pct: number;
    activation_if_ineligible_pct: number; activation_if_eligible_pct: number;
  };
  segments: Array<{
    segment: string; leads: number; act: number; "activation_%": number;
    cost_per_lead: number; avg_bundle_inr: number;
  }>;
  churn_by_followups: { le_2_calls_pct: number; ge_4_calls_pct: number };
  cost_per_lead_by_source: Record<string, number>;
  activation_by_language_pct: Record<string, number>;
  blended_cost_per_lead: number;
  propensity: { mean_auc: number; sd_auc: number; "captured_top_10_20_30_50_%": number[] };
}

export interface SimulateResult {
  activations: number;
  rate_pct: number;
  cost_per_customer_inr: number;
  added_monthly_revenue_inr: number;
}

export interface FullStoryError {
  code: "invalid_format" | "invalid_checksum" | "not_found";
  message: string;
  nearest_match: string | null;
}

export interface FullStoryErrorResponse {
  step: string;
  masked_gstin?: string;
  error: FullStoryError;
}

export interface ReadinessCategoryScore {
  connectivity: number;
  communication: number;
  security: number;
  operations: number;
  compliance: number;
  total: number;
}

export interface FullStoryResponse {
  masked_gstin: string;
  step2_registry: { found: boolean; status: "Active" | "Cancelled" | "Suspended"; next_step_message: string | null };
  step3_profile: {
    legal_name: string; trade_name: string; constitution: string; address: string;
    city: string; state: string; city_tier: number; segment: string; employees: number; sites: number;
  };
  step4_bundle: Quote;
  step5_readiness: {
    current: ReadinessCategoryScore;
    bundle: ReadinessCategoryScore;
    current_internet: string;
    current_provider: string;
  };
  step6_peer_insights: {
    matched_count: number;
    top_products: Array<{ product_id: string; product_name: string; count: number; total: number; percentage: number }>;
  };
  step7_kyc_prefill: {
    prefilled: Record<string, { value: string; source: string }>;
    needed: Array<{ document: string; status: string }>;
  };
  step8_share_message: string;
}
