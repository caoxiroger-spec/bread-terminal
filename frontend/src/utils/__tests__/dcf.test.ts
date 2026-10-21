import { describe, it, expect } from "vitest";
import {
  num,
  normalizeMarket,
  buildDcfBody,
  buildDcfBodyFromDefaults,
  buildDcfBodyFromRows,
  defaultRowsFromDefaults,
  applyAssumptionOverrides,
  computeCases,
  computeProbabilityWeighted,
  computeBridgeData,
  type DcfAssum,
} from "@/utils/dcf";
import type { DCFResult, DcfDefaultAssumptions } from "@/types";

const assum: DcfAssum = {
  wacc: 8.6,
  tgr: 3.0,
  growth: 53.1,
  margin: 58.2,
  rev: 130.5,
  ebit: 75.9,
  da: 4.7,
  capex: 6.3,
  nwc: 2.4,
  shares: 2.45e9,
  currentPrice: 1064.69,
  bear: 845,
  base: 1141,
  bull: 1374,
};

const saneDcf = {
  checks: { dcf_valid: true },
  base: { intrinsic_per_share: 1141 },
  bear: { intrinsic_per_share: 845 },
  bull: { intrinsic_per_share: 1374 },
} as unknown as DCFResult;

describe("num", () => {
  it("parses numeric strings and numbers", () => {
    expect(num("123")).toBe(123);
    expect(num(12.5)).toBe(12.5);
  });
  it("returns null for empty / invalid", () => {
    expect(num("")).toBeNull();
    expect(num(null)).toBeNull();
    expect(num(undefined)).toBeNull();
    expect(num("abc")).toBeNull();
  });
});

describe("normalizeMarket", () => {
  it("converts Decimal string fields to numbers, keeps textual fields", () => {
    const m = normalizeMarket({
      ticker: "NVDA",
      price: "123.45",
      change_percent: "1.2",
      market_cap: "1e12",
      ev: "5e11",
      pe_ratio: "30",
      beta: "1.1",
      shares_outstanding: "2450000000",
      data_age_seconds: "5",
    } as never);
    expect((m as unknown as { ticker?: string }).ticker).toBe("NVDA");
    expect(m.price).toBe(123.45);
    expect(m.change_percent).toBe(1.2);
    expect(m.market_cap).toBe(1e12);
    expect(m.ev).toBe(5e11);
    expect(m.beta).toBe(1.1);
    expect(m.shares_outstanding).toBe(2450000000);
  });
  it("returns a null input as-is", () => {
    expect(normalizeMarket(null as never)).toBeNull();
  });
});

describe("buildDcfBody", () => {
  it("scales $B assumptions to absolute dollars and percents to decimals", () => {
    const body = buildDcfBody("NVDA", assum);
    expect(body.ticker).toBe("NVDA");
    expect(body.forecast_years).toBe(5);
    expect(body.base_revenue).toBe(130.5e9);
    expect(body.base_ebit).toBe(75.9e9);
    expect(body.base_da).toBe(4.7e9);
    expect(body.base_capex).toBe(6.3e9);
    expect(body.base_nwc_change).toBe(2.4e9);
    expect(body.currency).toBe("USD");

    const cagr = body.assumptions.find((a) => a.key === "revenue_cagr");
    expect(cagr?.value).toBeCloseTo(0.531, 5);
    expect(cagr?.source).toBe("user");

    expect(body.prob_bear).toBe(0.2);
    expect(body.prob_base).toBe(0.6);
    expect(body.prob_bull).toBe(0.2);
  });
});

describe("linked model contracts", () => {
  const base = { wacc: 0.09, tgr: 0.03, growth: 0.2, growth_years: [0.23456789, 0.18, 0.14, 0.1, 0.08], margin: 0.3, tax_rate: 0.155, rev: 10.123456, ebit: 3, da: 0.2, capex: 0.5, nwc: 0.1, shares: 1e9, currentPrice: 25 };
  const defaults: DcfDefaultAssumptions = { available: true, currency: "CNY", forecast_years: 5, discount_convention: "mid_year", assumptions: { base, bear: base, bull: base } };
  it("keeps the workbook horizon, currency and unrounded curve across pages", () => {
    const overview = buildDcfBodyFromDefaults("PDD", defaults)!;
    const model = buildDcfBodyFromRows("PDD", defaults, defaultRowsFromDefaults(defaults))!;
    expect(overview.forecast_years).toBe(model.forecast_years);
    expect(overview.currency).toBe("CNY");
    expect(overview.discount_convention).toBe("mid_year");
    expect(overview.assumptions.find((a) => a.key === "revenue_growth_y1")?.value).toBeCloseTo(base.growth_years[0], 10);
    expect(overview.base_revenue).toBe(base.rev * 1e9);
  });
  it("removes stale yearly overrides when a uniform growth rate is edited", () => {
    const body = buildDcfBodyFromDefaults("PDD", defaults, { revenue_cagr: 0.1, tax_rate: 0.25 })!;
    expect(body.assumptions.filter((a) => a.key === "tax_rate")).toHaveLength(1);
    expect(body.assumptions.some((a) => a.key.startsWith("revenue_growth_y"))).toBe(false);
    expect(body.assumptions.some((a) => a.key.startsWith("tax_rate_y"))).toBe(false);
    expect(body.assumptions.find((a) => a.key === "tax_rate")?.value).toBe(0.25);
  });
  it("keeps explicit yearly edits and never mutates the original assumptions", () => {
    const input = [{ key: "tax_rate", value: 0.1, source: "auto" }, { key: "tax_rate", value: 0.2, source: "auto" }];
    expect(applyAssumptionOverrides(input, { tax_rate: 0.3, tax_rate_y2: 0.4 })).toEqual([{ key: "tax_rate", value: 0.3, source: "user" }, { key: "tax_rate_y2", value: 0.4, source: "user" }]);
    expect(input[0].value).toBe(0.1);
  });
  it("preserves holding metadata and lossless request-only assumptions", () => {
    const linked: DcfDefaultAssumptions = { ...defaults, model_type: "HOLDING", holding_projection_method: "base_relative", dcf_request: { assumptions: [{ key: "portfolio_value", value: 100e9, source: "auto" }, { key: "operating_profit_base", value: 30e9, source: "auto" }] } };
    const body = buildDcfBodyFromDefaults("BRK.B", linked)!;
    expect(body.model_type).toBe("HOLDING");
    expect(body.holding_projection_method).toBe("base_relative");
    expect(body.assumptions.find((a) => a.key === "portfolio_value")?.value).toBe(100e9);
  });
  it("does not replace a negative model result with unavailable", () => {
    const result = { ...saneDcf, base: { intrinsic_per_share: -5 }, probability_weighted_intrinsic: -2 } as DCFResult;
    const cases = computeCases(result, assum, 20);
    expect(cases.base.price).toBe(-5);
    expect(computeProbabilityWeighted(result, cases)).toBe(-2);
  });
});

describe("computeCases", () => {
  it("uses backend intrinsic value per share when valid", () => {
    const cases = computeCases(saneDcf, assum, 1064.69);
    expect(cases.useDcf).toBe(true);
    expect(cases.base.price).toBeCloseTo(1141, 0);
    expect(cases.bear.price).toBeCloseTo(845, 0);
    expect(cases.bull.price).toBeCloseTo(1374, 0);
  });

  it("does not fabricate targets when the backend result is invalid", () => {
    const insane = {
      checks: { dcf_valid: false },
      base: { intrinsic_per_share: 1600 },
      bear: { intrinsic_per_share: 1000 },
      bull: { intrinsic_per_share: 2000 },
    } as unknown as DCFResult;
    const cases = computeCases(insane, assum, 1064.69);
    expect(cases.useDcf).toBe(false);
    expect(cases.base.price).toBeNull();
    expect(cases.bear.price).toBeNull();
    expect(cases.bull.price).toBeNull();
  });

  it("returns unavailable values when dcf is null", () => {
    const cases = computeCases(null, assum, 1064.69);
    expect(cases.useDcf).toBe(false);
    expect(cases.base.price).toBeNull();
  });
});

describe("computeProbabilityWeighted", () => {
  it("uses the backend probability-weighted intrinsic value", () => {
    const cases = computeCases(saneDcf, assum, 1064.69);
    const dcf = {
      ...saneDcf,
      probability_weighted_intrinsic: 1234.5,
    } as DCFResult;
    expect(computeProbabilityWeighted(dcf, cases)).toBe(1234.5);
  });

  it("returns unavailable when the backend has no weighted result", () => {
    const cases = computeCases(null, assum, 1064.69);
    expect(computeProbabilityWeighted(null, cases)).toBeNull();
  });
});

describe("computeBridgeData", () => {
  it("returns undefined when not using dcf", () => {
    const cases = computeCases(null, assum, 1064.69);
    expect(computeBridgeData({} as DCFResult, cases)).toBeUndefined();
  });

  it("maps bridge labels / values when using dcf", () => {
    const cases = computeCases(saneDcf, assum, 1064.69);
    const dcf = {
      ...saneDcf,
      bridge: [
        { label: "EBIT", value: 100 },
        { label: "Terminal", value: 200 },
      ],
    } as unknown as DCFResult;
    expect(computeBridgeData(dcf, cases)).toEqual([
      { name: "EBIT", value: 100 },
      { name: "Terminal", value: 200 },
    ]);
  });
});
