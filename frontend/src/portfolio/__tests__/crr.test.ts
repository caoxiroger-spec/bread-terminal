import { describe, expect, it } from "vitest";
import { intrinsicValue, priceEquityOption, type OptionPrice } from "../model/crr";

function normCdf(x: number): number {
  const sign = x < 0 ? -1 : 1;
  const abs = Math.abs(x) / Math.SQRT2;
  const t = 1 / (1 + 0.3275911 * abs);
  const y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-abs * abs);
  return 0.5 * (1 + sign * y);
}

function blackScholesCall(spot: number, strike: number, rate: number, dividend: number, vol: number, time: number): number {
  const d1 = (Math.log(spot / strike) + (rate - dividend + 0.5 * vol * vol) * time) / (vol * Math.sqrt(time));
  const d2 = d1 - vol * Math.sqrt(time);
  return spot * Math.exp(-dividend * time) * normCdf(d1) - strike * Math.exp(-rate * time) * normCdf(d2);
}

function expectFinite(price: OptionPrice) {
  for (const value of [price.price, price.intrinsic, price.delta, price.gamma, price.thetaPerYear, price.vegaPerVol]) {
    expect(Number.isFinite(value)).toBe(true);
  }
}

describe("American equity option prices", () => {
  it("matches Black-Scholes for a non-dividend call and stays above intrinsic", () => {
    const input = { right: "call" as const, spot: 100, strike: 100, rate: 0.05, dividendYield: 0, volatility: 0.2, timeYears: 1, steps: 400 };
    const priced = priceEquityOption(input);
    expect(priced.price).toBeCloseTo(blackScholesCall(100, 100, 0.05, 0, 0.2, 1), 1);
    expect(priced.price).toBeGreaterThanOrEqual(intrinsicValue("call", 100, 100) - 1e-8);
    expectFinite(priced);
  });

  it("exercises a deep in-the-money American put above the European value", () => {
    const input = { right: "put" as const, spot: 60, strike: 100, rate: 0.1, dividendYield: 0, volatility: 0.15, timeYears: 2, steps: 200 };
    const american = priceEquityOption(input);
    const european = priceEquityOption({ ...input, exercise: "european" });
    expect(american.price).toBeGreaterThanOrEqual(40 - 1e-6);
    expect(american.price).toBeGreaterThan(european.price + 0.5);
    expectFinite(american);
  });

  it("uses exact intrinsic at expiry and stays finite at the boundaries", () => {
    const expired = priceEquityOption({ right: "call", spot: 110, strike: 100, rate: 0.03, dividendYield: 0, volatility: 0.4, timeYears: 0 });
    expect(expired.price).toBe(10);
    expect(expired.method).toBe("intrinsic");
    const cases = [
      { right: "put" as const, spot: 0, strike: 100, rate: 0.02, dividendYield: 0, volatility: 0.2, timeYears: 1 },
      { right: "call" as const, spot: 0, strike: 100, rate: 0.02, dividendYield: 0, volatility: 0.2, timeYears: 1 },
      { right: "call" as const, spot: 100, strike: 100, rate: 0.01, dividendYield: 0.02, volatility: 0, timeYears: 1 },
      { right: "put" as const, spot: 100, strike: 90, rate: 0.01, dividendYield: 0, volatility: 20, timeYears: 0.4 },
      { right: "call" as const, spot: 50, strike: 40, rate: 5, dividendYield: 0, volatility: 0.01, timeYears: 1 },
      { right: "call" as const, spot: 100, strike: 100, rate: 0.01, dividendYield: 0, volatility: 0.3, timeYears: 1e-12 },
    ];
    for (const input of cases) expectFinite(priceEquityOption(input));
    const clamped = priceEquityOption(cases[4]);
    expect(clamped.flags.some((flag) => flag.includes("风险中性概率"))).toBe(true);
    expect(priceEquityOption(cases[3]).flags.some((flag) => flag.includes("500%"))).toBe(true);
  });
});
