/** 全局 TypeScript 类型定义。 */

export interface Company {
  ticker: string;
  name: string;
  exchange?: string;
  currency?: string;
  sector?: string;
  industry?: string;
  country?: string;
  description?: string;
  website?: string;
  last_updated?: string;
}

export interface SearchResult {
  ticker: string;
  name: string;
  exchange?: string;
  currency?: string;
  sector?: string;
}

export interface CompanyProfile {
  ticker: string;
  name: string;
  exchange?: string;
  currency?: string;
  sector?: string;
  industry?: string;
  country?: string;
  description?: string;
  website?: string;
  price?: number;
  change_percent?: number;
  market_cap?: number;
  enterprise_value?: number;
  fifty_two_week_high?: number;
  fifty_two_week_low?: number;
  last_updated?: string;
}

export interface MarketData {
  price?: number;
  change_percent?: number;
  currency?: string;
  market_cap?: number;
  ev?: number;
  pe_ratio?: number;
  forward_pe?: number;
  ev_ebitda?: number;
  ps_ratio?: number;
  ev_sales?: number;
  fcf_yield?: number;
  dividend_yield?: number;
  beta?: number;
  shares_outstanding?: number;
  fifty_two_week_high?: number;
  fifty_two_week_low?: number;
  market_time?: string;
  source?: Record<string, unknown>;
  data_age_seconds?: number;
  data_available?: boolean;
  is_demo?: boolean;
  warning?: string;
  last_updated?: string;
}

export interface EarningsInfo {
  last?: {
    date?: string;
    eps_estimate?: number;
    reported_eps?: number;
    surprise_pct?: number;
    revenue_actual?: number;
    revenue_estimate?: number;
  };
  next?: {
    date?: string;
    eps_estimate?: number;
  };
  result?: "Beat" | "Miss" | "Meet";
  data_available?: boolean;
  is_demo?: boolean;
  warning?: string;
  error?: string;
}

export interface FinancialData {
  period: string;
  fiscal_year: number;
  statement_type: "income" | "balance" | "cashflow";
  currency?: string;
  unit?: string;
  is_actual: boolean;
  data: Record<string, unknown>;
  source?: Record<string, unknown>;
}

export interface ScenarioResult {
  scenario: string;
  ev: number;
  equity_value: number;
  intrinsic_per_share: number;
  terminal_value: number;
  upside: number;
  fcff_series?: Record<string, number>;
  terminal_growth: number;
  wacc: number;
}

export interface ProbabilityWeighting {
  probabilities: { bear: number; base: number; bull: number };
  normalized: boolean;
  sum: number;
  weighted_intrinsic: number;
  note?: string;
}

export interface DCFResult {
  ticker?: string;
  currency?: string;
  unit?: string;
  forecast_years: number;
  model_type?: "OPERATING" | "HOLDING";
  discount_convention?: "mid_year" | "year_end";
  holding_projection_method?: "compound" | "base_relative";
  scenario_errors?: Record<string, string>;
  price_comparison?: { data_available?: boolean; available?: boolean; market_price?: number; market_currency?: string; valuation_price?: number; valuation_currency?: string; fx_rate?: number; reason?: string | null; source?: string };
  base?: ScenarioResult;
  bull?: ScenarioResult;
  bear?: ScenarioResult;
  probability_weighted_intrinsic?: number;
  probability_weighting?: ProbabilityWeighting;
  bridge?: Array<{ label: string; value: number; unit?: string }>;
  wacc_detail?: WaccDetail;
  metrics?: {
    revenue_cagr?: number;
    ebit_margin?: number;
    wacc?: number;
    terminal_growth?: number;
    fcff_yield?: number;
    ev_ebitda?: number;
  };
  sensitivity?: Record<string, unknown>;
  checks?: Record<string, boolean>;
}

export interface WaccDetail {
  mode: "auto" | "manual";
  wacc: number;
  wacc_calculated: number;
  is_override: boolean;
  cost_of_equity: number;
  cost_of_debt_after_tax: number;
  weight_equity: number;
  weight_debt: number;
  risk_free_rate: number;
  beta: number;
  erp: number;
  pre_tax_cost_of_debt: number;
  tax_rate: number;
  market_cap?: number;
  debt?: number;
}

// ============ P2: Valuation Cross Check ============

export interface CrossCheckMethod {
  method: string;
  label: string;
  implied_price?: number;
  upside?: number;
  data_available: boolean;
  multiple_used: boolean;
  note?: string;
}

export interface CrossCheckResult {
  ticker?: string;
  currency?: string;
  current_price?: number;
  methods: CrossCheckMethod[];
  median_implied_price?: number;
  consensus_implied_price?: number;
}

// ============ P2: Scenario Matrix ============

export interface MatrixCombination {
  revenue_growth: number;
  ebit_margin: number;
  wacc: number;
  intrinsic_per_share?: number;
  equity_value?: number;
  ev?: number;
  fcff_terminal?: number;
  valid: boolean;
}

export interface MatrixStats {
  min?: number;
  max?: number;
  mean?: number;
  median?: number;
  p5?: number;
  p25?: number;
  p75?: number;
  p95?: number;
  count: number;
}

export interface ScenarioMatrixResult {
  ticker?: string;
  dimensions: Record<string, number[]>;
  total_combinations: number;
  combinations: MatrixCombination[];
  stats?: MatrixStats;
  probability_weighted_intrinsic?: {
    value: number;
    weights: Record<string, { values: number[]; probabilities: number[] }>;
  };
}

// ============ P3: X Intelligence ============

export interface XAuthor {
  handle?: string;
  name?: string;
  verified?: boolean;
  followers?: number;
  category?: string;
}

export interface XDcfImpactAssumption {
  assumption: string;
  direction: "up" | "down";
  suggested_delta?: string;
  probability?: string;
  confidence?: number;
}

export interface XDcfImpact {
  kind: string;
  assumptions: XDcfImpactAssumption[];
  source: string;
  requires_apply: boolean;
}

export interface XEvent {
  event_type: string;
  materiality: "high" | "medium" | "low";
  confidence: number;
  title: string;
  post_id?: string;
  text?: string;
  source_score?: number;
  posted_at?: string;
}

export interface XPost {
  id?: string;
  text: string;
  created_at?: string;
  url?: string;
  public_metrics?: { like_count?: number; retweet_count?: number; reply_count?: number };
  author?: XAuthor;
  is_demo?: boolean;
  topic: string;
  topic_label: string;
  sentiment: "positive" | "neutral" | "negative";
  sentiment_score?: number;
  source_score: number;
  category?: string;
  confidence?: number;
  engagement?: { likes?: number; replies?: number; retweets?: number };
  topics?: string[];
  event?: XEvent;
  dcf_impact?: XDcfImpact;
  requires_apply: boolean;
}

export interface XAggregate {
  sentiment_dist: { positive: number; neutral: number; negative: number };
  sentiment_percent: { positive: number; neutral: number; negative: number };
  top_topics: Array<{ topic: string; count: number; label: string }>;
  total_posts: number;
}

export interface XPostsResult {
  configured: boolean;
  is_demo: boolean;
  data_available: boolean;
  provider?: string;
  posts: XPost[];
  message?: string;
}

export interface XSummaryResult {
  configured: boolean;
  is_demo: boolean;
  data_available: boolean;
  provider?: string;
  summary?: string;
  narrative_vs_reality?: string;
  ai_configured?: boolean;
  what_changed?: string;
  aggregate?: XAggregate;
  message?: string;
}

export interface XEventsResult {
  configured: boolean;
  is_demo: boolean;
  data_available: boolean;
  events: XEvent[];
}

export interface XImpactsResult {
  configured: boolean;
  is_demo: boolean;
  data_available: boolean;
  impacts: Array<{
    post_id?: string;
    text?: string;
    source_score?: number;
    impact: XDcfImpact;
  }>;
}

export interface SensitivityResult {
  currency?: string;
  x_axis: string;
  y_axis: string;
  x_values: number[];
  y_values: number[];
  grid: number[][];
  base_intrinsic?: number;
}

export interface AssumptionIn {
  key: string;
  value?: number | null;
  source: string;
  is_override?: boolean;
  note?: string;
}

export interface DCFCalculateRequest {
  ticker?: string;
  base_revenue?: number;
  base_ebit?: number;
  base_da?: number;
  base_capex?: number;
  base_nwc_change?: number;
  forecast_years?: number;
  model_type?: "OPERATING" | "HOLDING";
  discount_convention?: "mid_year" | "year_end";
  holding_projection_method?: "compound" | "base_relative";
  currency?: string;
  unit?: string;
  assumptions: AssumptionIn[];
  prob_bear?: number;
  prob_base?: number;
  prob_bull?: number;
}

export interface DcfBalanceSheet {
  cash?: number;
  investments?: number;
  debt?: number;
  minority_interest?: number;
  market_cap?: number;
  beta?: number | null;
}

export interface DcfDefaultBase {
  wacc: number;
  tgr: number;
  growth: number;
  margin: number;
  rev: number;
  ebit: number;
  da: number;
  capex: number;
  nwc: number;
  shares: number;
  currentPrice: number;
  tax_rate?: number;
  growth_years?: number[];
  operating_profit_base?: number;
  portfolio_value?: number;
  holding_discount?: number;
}

export interface DcfDefaultAssumptions {
  available?: boolean;
  current_price?: number;
  currency?: string;
  quote_currency?: string;
  forecast_years?: number;
  model_type?: "OPERATING" | "HOLDING";
  discount_convention?: "mid_year" | "year_end";
  holding_projection_method?: "compound" | "base_relative";
  dcf_request?: DCFCalculateRequest;
  assumptions?: { base: DcfDefaultBase; bear: DcfDefaultBase; bull: DcfDefaultBase };
  balance_sheet?: DcfBalanceSheet;
  base_intrinsic?: number;
  meta?: Record<string, unknown>;
  model?: {
    workbook_name?: string;
    workbook_path?: string;
    last_modified?: string;
    model_type?: string;
    unit_label?: string;
    base_year?: string;
    tax_rate?: number;
    valuation?: Record<string, unknown>;
  };
}

// ============ P4: Excel Export ============

export interface ExportAuditItem {
  check: string;
  status: "pass" | "warn" | "fail" | "info";
  message: string;
  details?: string;
}

export interface ExportAudit {
  items: ExportAuditItem[];
  summary: { pass: number; warn: number; fail: number; info: number };
}

export interface ExportJobResponse {
  file_id: string;
  status: string;
  poll_url: string;
}

export interface ExportStatus {
  file_id: string;
  ticker?: string;
  status: "pending" | "running" | "completed" | "failed" | "not_found";
  progress: number;
  message?: string;
  created_at?: string;
  started_at?: string;
  finished_at?: string;
  data_available?: boolean;
  filename?: string;
  file_path?: string;
  sheets?: string[];
  audit?: ExportAudit;
  is_demo?: boolean;
  error?: string;
}
