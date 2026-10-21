import type {
  DCFResult,
  DcfDefaultAssumptions,
  DcfDefaultBase,
  MarketData,
} from "@/types";
import type { AssumptionRow } from "@/components/dashboard/AssumptionsTable";
import { defaultAssumptionRows } from "@/components/dashboard/AssumptionsTable";

const B = 1e9;
const ROW_YEAR_KEYS: (keyof AssumptionRow)[] = ["y2026e", "y2027e", "y2028e", "y2029e", "y2030e"];
const ROW_KEY_MAP: Record<string, string> = {
  "Revenue Growth": "revenue_growth",
  "EBIT Margin": "ebit_margin",
  "Tax Rate": "tax_rate",
  "D&A % Revenue": "da_pct_revenue",
  "CapEx % Revenue": "capex_pct_revenue",
  "NWC % Revenue": "nwc_pct_revenue",
};

export const num = (value: unknown): number | null => {
  if (value === null || value === undefined || value === "") return null;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
};

export function parsePct(value: string): number | null {
  const text = String(value).trim().replace(/,/g, "");
  if (!text) return null;
  const parsed = text.endsWith("%") ? Number(text.slice(0, -1)) / 100 : Number(text);
  return Number.isFinite(parsed) ? parsed : null;
}

export function fmtPctStr(value: number | null | undefined, digits = 10): string {
  return value == null || !Number.isFinite(value) ? "--" : `${Number((value * 100).toFixed(digits))}%`;
}

export function getDefaultValue(defaults: DcfDefaultAssumptions | null, key: string): number | undefined {
  if (!defaults || defaults.available === false || !defaults.assumptions?.base) return undefined;
  const base = defaults.assumptions.base;
  const values: Record<string, number | undefined> = {
    revenue_cagr: num(base.growth) ?? undefined,
    ebit_margin: num(base.margin) ?? undefined,
    terminal_growth: num(base.tgr) ?? undefined,
    wacc: num(base.wacc) ?? undefined,
  };
  return values[key];
}

function isUsableBase(base?: DcfDefaultBase): base is DcfDefaultBase {
  if (!base) return false;
  return [base.wacc, base.tgr, base.growth, base.margin, base.rev, base.ebit, base.da, base.capex, base.nwc, base.shares]
    .every((value) => value != null && Number.isFinite(Number(value)));
}

export function defaultRowsFromDefaults(defaults: DcfDefaultAssumptions | null): AssumptionRow[] {
  const base = defaults?.assumptions?.base;
  if (defaults?.available === false || !isUsableBase(base)) return defaultAssumptionRows;

  const revenue = Number(base.rev);
  const growthYears = Array.isArray(base.growth_years) && base.growth_years.length >= ROW_YEAR_KEYS.length
    ? base.growth_years
    : ROW_YEAR_KEYS.map(() => Number(base.growth));
  const values: Record<string, number> = {
    "Revenue Growth": Number(base.growth),
    "EBIT Margin": Number(base.margin),
    "D&A % Revenue": revenue > 0 ? Number(base.da) / revenue : NaN,
    "CapEx % Revenue": revenue > 0 ? Number(base.capex) / revenue : NaN,
    "NWC % Revenue": revenue > 0 ? Number(base.nwc) / revenue : NaN,
  };

  return defaultAssumptionRows.map((row) => ({
    ...row,
    ...ROW_YEAR_KEYS.reduce((result, year) => {
      if (row.metric === "Tax Rate") {
        result[year] = fmtPctStr(num(base.tax_rate));
      } else if (row.metric === "Revenue Growth") {
        result[year] = fmtPctStr(Number(growthYears[ROW_YEAR_KEYS.indexOf(year)]));
      } else {
        result[year] = fmtPctStr(values[row.metric]);
      }
      return result;
    }, {} as Record<keyof AssumptionRow, string>),
  }));
}

export function assumptionsFromRows(rows: AssumptionRow[]): { key: string; value: number; source: string }[] {
  const output: { key: string; value: number; source: string }[] = [];
  for (const row of rows) {
    const baseKey = ROW_KEY_MAP[row.metric];
    if (!baseKey) continue;
    const yearValues: number[] = [];
    ROW_YEAR_KEYS.forEach((year, index) => {
      const value = parsePct(row[year]);
      if (value == null) return;
      output.push({ key: `${baseKey}_y${index + 1}`, value, source: "user" });
      yearValues.push(value);
    });
    if (yearValues.length > 0) output.push({ key: baseKey, value: yearValues[0], source: "user" });
  }
  return output;
}

export interface BalanceSheetInput {
  cash?: number;
  investments?: number;
  debt?: number;
  minority_interest?: number;
  market_cap?: number;
  beta?: number | null;
}

export interface DcfAssum {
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
  bear: number;
  base: number;
  bull: number;
}

function appendBalanceSheet(
  assumptions: { key: string; value: number; source: string }[],
  balanceSheet?: BalanceSheetInput,
  source = "auto",
) {
  if (!balanceSheet) return;
  for (const key of ["cash", "investments", "debt", "minority_interest", "market_cap", "beta"] as const) {
    const value = balanceSheet[key];
    if (value != null && Number.isFinite(value)) assumptions.push({ key, value, source });
  }
}

// Explicit scalar edits replace the old per-year curve. Explicit yearly edits
// then take precedence, with exactly one value per key in the request.
export function applyAssumptionOverrides(
  assumptions: { key: string; value?: number | null; source: string }[],
  overrides: Record<string, number>,
) {
  const values = new Map(assumptions.filter((a) => a.value != null).map((a) => [a.key, { ...a, value: Number(a.value) }]));
  const curves: Record<string, string> = { revenue_cagr: "revenue_growth", revenue_growth: "revenue_growth", ebit_margin: "ebit_margin", tax_rate: "tax_rate", da_pct_revenue: "da_pct_revenue", capex_pct_revenue: "capex_pct_revenue", nwc_pct_revenue: "nwc_pct_revenue" };
  for (const [key, value] of Object.entries(overrides)) {
    if (!Number.isFinite(value)) continue;
    const curve = curves[key];
    if (curve) {
      for (const oldKey of Array.from(values.keys())) {
        if (oldKey === curve || oldKey.startsWith(`${curve}_y`) || (curve === "revenue_growth" && oldKey === "revenue_cagr")) values.delete(oldKey);
      }
    }
  }
  for (const [key, value] of Object.entries(overrides)) {
    if (Number.isFinite(value)) values.set(key, { key, value, source: "user" });
  }
  return Array.from(values.values());
}

export function modelContext(defaults?: DcfDefaultAssumptions | null) {
  return {
    forecast_years: defaults?.dcf_request?.forecast_years ?? defaults?.forecast_years ?? 5,
    currency: defaults?.currency ?? "USD",
    model_type: defaults?.model_type ?? defaults?.dcf_request?.model_type ?? "OPERATING",
    discount_convention: defaults?.discount_convention ?? defaults?.dcf_request?.discount_convention ?? "mid_year",
    holding_projection_method: defaults?.holding_projection_method ?? defaults?.dcf_request?.holding_projection_method ?? "compound",
  };
}

export function buildDcfBodyFromRows(
  ticker: string,
  defaults: DcfDefaultAssumptions,
  rows: AssumptionRow[],
  overrides: Record<string, number> = {},
  forecastYears?: number,
) {
  const base = defaults.assumptions?.base;
  if (defaults.available === false || !isUsableBase(base)) return null;
  const assumptions: { key: string; value: number; source: string }[] = [
    { key: "terminal_growth", value: Number(base.tgr), source: "auto" },
    { key: "wacc", value: Number(base.wacc), source: "auto" },
    { key: "diluted_shares", value: Number(base.shares), source: "auto" },
    ...(Number.isFinite(Number(base.tax_rate)) ? [{ key: "tax_rate", value: Number(base.tax_rate), source: "auto" }] : []),
    ...assumptionsFromRows(rows),
  ];
  appendBalanceSheet(assumptions, defaults.balance_sheet);
  return {
    ...defaults.dcf_request,
    ...modelContext(defaults),
    ticker,
    forecast_years: forecastYears ?? modelContext(defaults).forecast_years,
    base_revenue: Number(base.rev) * B,
    base_ebit: Number(base.ebit) * B,
    base_da: Number(base.da) * B,
    base_capex: Number(base.capex) * B,
    base_nwc_change: Number(base.nwc) * B,
    currency: defaults.currency || "USD",
    unit: "raw",
    assumptions: applyAssumptionOverrides([...(defaults.dcf_request?.assumptions ?? []), ...assumptions], overrides),
    prob_bear: 0.2,
    prob_base: 0.6,
    prob_bull: 0.2,
  };
}

export function buildDcfBodyFromDefaults(
  ticker: string,
  defaults: DcfDefaultAssumptions,
  overrides: Record<string, number> = {},
) {
  const base = defaults.assumptions?.base;
  if (defaults.available === false || !isUsableBase(base)) return null;
  const assumptions: { key: string; value: number; source: string }[] = [
    { key: "revenue_cagr", value: Number(base.growth), source: "auto" },
    { key: "ebit_margin", value: Number(base.margin), source: "auto" },
    { key: "terminal_growth", value: Number(base.tgr), source: "auto" },
    { key: "wacc", value: Number(base.wacc), source: "auto" },
    { key: "diluted_shares", value: Number(base.shares), source: "auto" },
    ...(Number.isFinite(Number(base.tax_rate)) ? [{ key: "tax_rate", value: Number(base.tax_rate), source: "auto" }] : []),
    ...assumptionsFromRows(defaultRowsFromDefaults(defaults)),
  ];
  appendBalanceSheet(assumptions, defaults.balance_sheet);
  return {
    ...defaults.dcf_request,
    ...modelContext(defaults),
    ticker,
    base_revenue: Number(base.rev) * B,
    base_ebit: Number(base.ebit) * B,
    base_da: Number(base.da) * B,
    base_capex: Number(base.capex) * B,
    base_nwc_change: Number(base.nwc) * B,
    currency: defaults.currency || "USD",
    unit: "raw",
    assumptions: applyAssumptionOverrides(defaults.dcf_request?.assumptions ?? assumptions, overrides),
    prob_bear: 0.2,
    prob_base: 0.6,
    prob_bull: 0.2,
  };
}

export function buildSensitivityAssumptionsFromDefaults(defaults: DcfDefaultAssumptions) {
  const body = buildDcfBodyFromDefaults("sensitivity", defaults);
  if (!body) return null;
  return [
    ...body.assumptions,
    { key: "base_revenue", value: body.base_revenue, source: "auto" },
    { key: "base_ebit", value: body.base_ebit, source: "auto" },
    { key: "base_da", value: body.base_da, source: "auto" },
    { key: "base_capex", value: body.base_capex, source: "auto" },
    { key: "base_nwc_change", value: body.base_nwc_change, source: "auto" },
    { key: "forecast_years", value: body.forecast_years, source: "auto" },
  ];
}

export function buildDcfBody(
  ticker: string,
  assumptionsInput: DcfAssum,
  balanceSheet?: BalanceSheetInput,
  overrides: Record<string, number> = {},
  defaults?: DcfDefaultAssumptions | null,
) {
  const a = assumptionsInput;
  const assumptions: { key: string; value: number; source: string }[] = [
    { key: "revenue_cagr", value: a.growth / 100, source: "user" },
    { key: "ebit_margin", value: a.margin / 100, source: "user" },
    { key: "terminal_growth", value: a.tgr / 100, source: "user" },
    { key: "wacc", value: a.wacc / 100, source: "user" },
    { key: "diluted_shares", value: a.shares, source: "user" },
  ];
  appendBalanceSheet(assumptions, balanceSheet, "user");
  return {
    ...modelContext(defaults),
    ticker,
    base_revenue: a.rev * B,
    base_ebit: a.ebit * B,
    base_da: a.da * B,
    base_capex: a.capex * B,
    base_nwc_change: a.nwc * B,
    unit: "raw",
    assumptions: applyAssumptionOverrides([...(defaults?.dcf_request?.assumptions ?? []), ...assumptions], overrides),
    prob_bear: 0.2,
    prob_base: 0.6,
    prob_bull: 0.2,
  };
}

const MARKET_NUM_FIELDS = [
  "price", "change_percent", "market_cap", "ev", "pe_ratio", "forward_pe", "ev_ebitda",
  "ps_ratio", "ev_sales", "fcf_yield", "dividend_yield", "beta", "shares_outstanding", "data_age_seconds",
];

export function normalizeMarket(m: MarketData): MarketData {
  if (!m) return m;
  const normalized: Record<string, unknown> = { ...(m as Record<string, unknown>) };
  for (const field of MARKET_NUM_FIELDS) {
    const value = (m as Record<string, unknown>)[field];
    if (value !== null && value !== undefined && value !== "") normalized[field] = Number(value);
  }
  return normalized as MarketData;
}

export interface CasePoint {
  label: string;
  price: number | null;
  upside: number | null;
  color: string;
}

export interface Cases {
  useDcf: boolean;
  bear: CasePoint;
  base: CasePoint;
  bull: CasePoint;
}

export function computeCases(
  dcf: DCFResult | null,
  _assumptions: DcfAssum,
  currentPrice: number | null,
): Cases {
  const validByChecks = dcf?.checks
    ? dcf.checks.dcf_valid !== false && dcf.checks.valid !== false
    : true;
  const valueOf = (value: unknown) => {
    return num(value);
  };
  const makePoint = (label: string, value: unknown, color: string): CasePoint => {
    const price = valueOf(value);
    const upside = price != null && currentPrice != null && currentPrice > 0
      ? ((price - currentPrice) / currentPrice) * 100
      : null;
    return { label, price, upside, color };
  };
  const bear = makePoint("Bear", dcf?.bear?.intrinsic_per_share, "#ff6b6b");
  const base = makePoint("Base", dcf?.base?.intrinsic_per_share, "#4ea1ff");
  const bull = makePoint("Bull", dcf?.bull?.intrinsic_per_share, "#39d98a");
  const useDcf = Boolean(dcf && validByChecks && base.price != null);
  return {
    useDcf,
    bear: useDcf ? bear : { ...bear, price: null, upside: null },
    base: useDcf ? base : { ...base, price: null, upside: null },
    bull: useDcf ? bull : { ...bull, price: null, upside: null },
  };
}

export function computeProbabilityWeighted(dcf: DCFResult | null, cases: Cases): number | null {
  if (!cases.useDcf) return null;
  return num(dcf?.probability_weighted_intrinsic);
}

export function computeBridgeData(
  dcf: DCFResult | null,
  cases?: Cases,
): { name: string; value: number }[] | undefined {
  if (!cases?.useDcf || !dcf?.bridge?.length) return undefined;
  return dcf.bridge
    .map((step) => ({ name: step.label, value: Number(step.value) }))
    .filter((step) => Number.isFinite(step.value));
}
