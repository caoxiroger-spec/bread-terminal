import { describe, expect, it } from "vitest";
import { createPlan, emptyBook, syntheticSnapshot } from "../synthetic";
import { evaluate, linearPriceAt } from "../model/evaluate";
import { applyPreset } from "../model/presets";
import { inferAmericanIv } from "../model/iv";
import { viewMultiplier, reconciliationResidual } from "../money";
import { optionExpiryInstant, parseEastern } from "../eastern";
import type { EquityPosition, ImportedSnapshot, OptionPosition, PlannedBook, ScenarioPlan } from "../types";

function snapshot(positions: ImportedSnapshot["positions"], account: Partial<ImportedSnapshot["account"]> = {}): ImportedSnapshot {
  return {
    schemaVersion: 1,
    recordType: "broker-snapshot",
    id: "synthetic-case",
    rawPayload: "",
    warnings: [],
    account: {
      capturedAt: "2026-01-15T21:00:00.000Z",
      source: "synthetic-file",
      currency: "USD",
      netLiquidation: 1000,
      cash: 500,
      buyingPower: 100,
      availableFunds: 80,
      excessLiquidity: 60,
      margin: 20,
      ...account,
    },
    positions,
  };
}

function equity(overrides: Partial<EquityPosition> = {}): EquityPosition {
  return {
    id: "eq",
    kind: "equity",
    assetClass: "stock",
    symbol: "ALPHA",
    description: "ALPHA 合成普通股",
    currency: "USD",
    quantity: 10,
    averageCost: 10,
    mark: 40,
    marketValue: 400,
    unrealizedPnl: 300,
    quoteTime: "2026-01-15T20:00:00.000Z",
    ...overrides,
  };
}

function option(overrides: Partial<OptionPosition> = {}): OptionPosition {
  return {
    id: "opt",
    kind: "option",
    symbol: "ALPHA",
    description: "ALPHA 合成期权",
    currency: "USD",
    quantity: 1,
    averageCost: 2,
    mark: 2,
    marketValue: 200,
    unrealizedPnl: 0,
    quoteTime: "2026-01-15T20:00:00.000Z",
    right: "call",
    strike: 40,
    expiry: "2026-06-18",
    multiplier: 100,
    multiplierSource: "snapshot",
    premium: 2,
    iv: 0.25,
    ivSource: "broker",
    ...overrides,
  };
}

function plan(base: ImportedSnapshot, patch: Partial<ScenarioPlan> = {}): ScenarioPlan {
  return { ...createPlan(base, "测试方案"), id: "plan-test", ...patch };
}

function book(base: ImportedSnapshot, patch: Partial<PlannedBook> = {}): PlannedBook {
  return { ...emptyBook(base.id, "plan-test"), ...patch };
}

function finiteNumbers(value: unknown, path = "result"): void {
  if (typeof value === "number") {
    expect(Number.isFinite(value), path).toBe(true);
    return;
  }
  if (Array.isArray(value)) {
    value.forEach((item, index) => finiteNumbers(item, `${path}[${index}]`));
    return;
  }
  if (value && typeof value === "object") {
    for (const [key, item] of Object.entries(value)) finiteNumbers(item, `${path}.${key}`);
  }
}

describe("scenario conservation and accounting", () => {
  it("has zero increment when every market parameter is unchanged, without treating the model gap as profit", () => {
    const base = syntheticSnapshot();
    const before = structuredClone(base);
    const result = evaluate(base, emptyBook(base.id), plan(base));
    expect(result.zeroShock).toBe(true);
    expect(result.scenarioIncrement).toBe(0);
    if (result.modelMarkGap != null) expect(result.modelMarkGap).not.toBe(result.scenarioIncrement);
    expect(base).toEqual(before);
    expect(result.combinedDeltaShares).toBeNull();
    expect(result.scenarioMarginLabel).toBe("未计算");
    expect(result.simulatedCash).toBe(base.account.cash);
    finiteNumbers(result);
  });

  it("keeps the reconciliation residual and does not spend buying power as cash", () => {
    const base = syntheticSnapshot();
    const residual = reconciliationResidual(base);
    expect(residual.complete).toBe(true);
    expect(residual.residual).not.toBe(0);
    const result = evaluate(base, emptyBook(base.id), plan(base));
    expect(result.residual).toBe(residual.residual);
    expect(result.baselineCash).toBe(40000);
    expect(result.simulatedCash).toBe(40000);
    expect(base.account.buyingPower).toBe(15000);
    expect(base.account.availableFunds).toBe(9000);
    expect(base.account.excessLiquidity).toBe(7000);
  });

  it("flips sign with short quantity and scales linearly", () => {
    const longBase = snapshot([equity({ quantity: 0, marketValue: 0, unrealizedPnl: 0 }), option({ quantity: 2, marketValue: 400 })]);
    const shortBase = snapshot([equity({ quantity: 0, marketValue: 0, unrealizedPnl: 0 }), option({ quantity: -2, marketValue: -400 })]);
    const shocked = (base: ImportedSnapshot) => plan(base, {
      underlyings: plan(base).underlyings.map((item) => item.symbol === "ALPHA" ? { ...item, priceChange: 0.1, targetPrice: null } : item),
    });
    const longResult = evaluate(longBase, emptyBook(longBase.id), shocked(longBase));
    const shortResult = evaluate(shortBase, emptyBook(shortBase.id), shocked(shortBase));
    const longDelta = longResult.underlyings.find((item) => item.symbol === "ALPHA")?.deltaShares;
    const shortDelta = shortResult.underlyings.find((item) => item.symbol === "ALPHA")?.deltaShares;
    expect(longDelta).not.toBeNull();
    expect(shortDelta).toBeCloseTo(-(longDelta ?? 0), 6);
    expect(shortResult.scenarioIncrement).toBeCloseTo(-(longResult.scenarioIncrement ?? 0), 6);
    const half = snapshot([equity({ quantity: 0, marketValue: 0, unrealizedPnl: 0 }), option({ quantity: 1, marketValue: 200 })]);
    const halfResult = evaluate(half, emptyBook(half.id), shocked(half));
    expect(longResult.scenarioIncrement).toBeCloseTo((halfResult.scenarioIncrement ?? 0) * 2, 6);
  });

  it("uses a non-100 multiplier and fractional shares", () => {
    const base = snapshot([
      equity({ symbol: "BETAETF", assetClass: "etf", quantity: 0.5, mark: 20, marketValue: 10, averageCost: 20, unrealizedPnl: 0 }),
      option({
        symbol: "BETAETF",
        quantity: -2,
        right: "put",
        strike: 18,
        multiplier: 10,
        marketValue: -16,
        mark: 0.8,
        iv: 0.22,
      }),
    ]);
    const result = evaluate(base, emptyBook(base.id), plan(base));
    const risk = result.underlyings.find((item) => item.symbol === "BETAETF");
    expect(risk?.shortPutShares).toBe(20);
    expect(risk?.shortPutObligation).toBe(360);
    expect(risk?.shortPutShares).not.toBe(200);
    const moved = plan(base, {
      underlyings: plan(base).underlyings.map((item) => ({ ...item, priceChange: 0.1, targetPrice: null })),
    });
    const shocked = evaluate(base, emptyBook(base.id), moved);
    const equityLeg = shocked.legs.find((leg) => leg.kind === "equity");
    expect(equityLeg?.scenarioIncrement).toBeCloseTo(1, 8);
  });

  it("settles an expired call into shares and cash", () => {
    const base = snapshot([
      equity({ quantity: 0, mark: 100, marketValue: 0, unrealizedPnl: 0 }),
      option({ strike: 100, expiry: "2026-02-15", quantity: 1, multiplier: 100, mark: 3, marketValue: 300, iv: 0.2 }),
    ]);
    const next = plan(base, { scenarioDate: "2026-02-15", scenarioTime: "16:00" });
    next.underlyings = next.underlyings.map((item) => item.symbol === "ALPHA" ? { ...item, targetPrice: 110, priceChange: null } : item);
    const result = evaluate(base, emptyBook(base.id), next);
    const leg = result.legs.find((item) => item.id === "opt");
    expect(leg?.settled).toBe(true);
    expect(leg?.quantityFinal).toBe(0);
    expect(result.settlementCash).toBe(-10000);
    const risk = result.underlyings.find((item) => item.symbol === "ALPHA");
    expect(risk?.sharesFinal).toBe(100);
    expect(result.simulatedCash).toBe(500 - 10000);
    expect(leg?.settlementNote).toContain("交割");
  });

  it("conserves cash against the model price and charges the fee", () => {
    const base = snapshot([equity({ quantity: 0, marketValue: 0, unrealizedPnl: 0 }), option({ quantity: 0, marketValue: 0 })]);
    const initial = evaluate(base, emptyBook(base.id), plan(base));
    const model = initial.legs.find((leg) => leg.id === "opt")?.modelNow;
    expect(model).not.toBeNull();
    const traded = book(base, {
      newLegs: [{
        id: "new-call",
        kind: "option",
        assetClass: "option",
        symbol: "ALPHA",
        description: "新买入",
        quantity: 1,
        fillPrice: model ?? null,
        fee: 5,
        right: "call",
        strike: 40,
        expiry: "2026-06-18",
        multiplier: 100,
        iv: 0.25,
      }],
    });
    const result = evaluate(base, traded, plan(base));
    expect(result.zeroShock).toBe(true);
    expect(result.scenarioIncrement).toBe(0);
    expect(result.tradeCash).toBeCloseTo(-(model ?? 0) * 100 - 5, 6);
    expect(result.simulatedCash).toBeCloseTo(500 - (model ?? 0) * 100 - 5, 6);
    expect((result.modelBaselineValue ?? 0) + (result.simulatedCash ?? 0)).toBeCloseTo((initial.modelBaselineValue ?? 0) + 500 - 5, 4);
  });

  it("closes a losing position with a cashflow and keeps the historical loss", () => {
    const losing = equity({ quantity: 10, averageCost: 10, mark: 4, marketValue: 40, unrealizedPnl: -60 });
    const base = snapshot([losing]);
    const closed = book(base, { edits: [{ positionId: "eq", quantity: 0, fillPrice: 4, fee: 0, multiplierOverride: null }] });
    const result = evaluate(base, closed, plan(base));
    expect(result.historicalUnrealized).toBe(-60);
    expect(result.scenarioIncrement).toBe(0);
    expect(result.tradeCash).toBe(40);
    expect(result.legs.find((leg) => leg.id === "eq")?.quantityApplied).toBe(0);
    expect(base.positions[0].unrealizedPnl).toBe(-60);
    const blocked = evaluate(base, book(base, { edits: [{ positionId: "eq", quantity: 0, fillPrice: null, fee: 0, multiplierOverride: null }] }), plan(base));
    expect(blocked.trades[0].applied).toBe(false);
    expect(blocked.tradeCash).toBe(0);
    expect(blocked.historicalUnrealized).toBe(-60);
    expect(blocked.errors.join(" ")).toContain("不会虚构可成交价");
  });

  it("increases cash and records a liability together when a new option is sold", () => {
    const base = snapshot([equity()]);
    const sold = book(base, {
      newLegs: [{
        id: "new-put",
        kind: "option",
        assetClass: "option",
        symbol: "ALPHA",
        description: "新卖出认沽",
        quantity: -1,
        fillPrice: 2,
        fee: 1,
        right: "put",
        strike: 35,
        expiry: "2026-06-18",
        multiplier: 10,
        iv: 0.3,
      }],
    });
    const result = evaluate(base, sold, plan(base));
    const leg = result.legs.find((item) => item.id === "new-put");
    expect(result.tradeCash).toBe(19);
    expect(result.simulatedCash).toBe(519);
    expect(leg?.modelNowValue).toBeLessThan(0);
    expect(result.scenarioIncrement).toBe(0);
    expect(leg?.multiplier).toBe(10);
  });

  it("keeps moving the shares after a short put is assigned", () => {
    const base = snapshot([
      equity({ quantity: 0, mark: 100, marketValue: 0, unrealizedPnl: 0 }),
      option({ id: "short-put", right: "put", strike: 95, quantity: -1, multiplier: 100, expiry: "2026-02-01", mark: 1, marketValue: -100, iv: 0.25 }),
    ]);
    const start = parseEastern("2026-01-15", "16:00")!;
    const expiry = optionExpiryInstant("2026-02-01")!;
    const end = parseEastern("2026-03-15", "16:00")!;
    const expirySpot = linearPriceAt(expiry, start, 100, end, 70)!;
    expect(expirySpot).toBeLessThan(95);
    const next = plan(base, { scenarioDate: "2026-03-15", scenarioTime: "16:00" });
    next.underlyings = next.underlyings.map((item) => item.symbol === "ALPHA" ? { ...item, targetPrice: 70, priceChange: null } : item);
    const result = evaluate(base, emptyBook(base.id), next);
    expect(result.settlementCash).toBe(-9500);
    expect(result.underlyings[0].sharesFinal).toBe(100);
    expect(result.underlyings[0].scenarioSpot).toBe(70);
    const pinned = plan(base, { scenarioDate: "2026-03-15", scenarioTime: "16:00" });
    pinned.underlyings = pinned.underlyings.map((item) => item.symbol === "ALPHA"
      ? { ...item, targetPrice: expirySpot, priceChange: null, expiryPrices: { "2026-02-01": expirySpot } }
      : item);
    const flat = evaluate(base, emptyBook(base.id), pinned);
    const continued = (result.scenarioIncrement ?? 0) - (flat.scenarioIncrement ?? 0);
    expect(continued).toBeCloseTo(100 * (70 - expirySpot), 4);
  });

  it("reports covered, partial, and naked short calls without summing another symbol", () => {
    const covered = snapshot([
      equity({ quantity: 100, mark: 50, marketValue: 5000, unrealizedPnl: 0 }),
      option({ id: "call", right: "call", strike: 55, quantity: -1, multiplier: 100, mark: 1, marketValue: -100 }),
      equity({ id: "other", symbol: "GAMMA", quantity: 1000, mark: 10, marketValue: 10000, unrealizedPnl: 0 }),
    ]);
    const result = evaluate(covered, emptyBook(covered.id), plan(covered));
    expect(result.underlyings.find((item) => item.symbol === "ALPHA")?.coverage).toBe("covered");
    expect(result.underlyings.find((item) => item.symbol === "ALPHA")?.shortCallDeliverShares).toBe(100);
    const partial = snapshot([
      equity({ quantity: 40, mark: 50, marketValue: 2000, unrealizedPnl: 0 }),
      option({ right: "call", strike: 55, quantity: -1, multiplier: 100, mark: 1, marketValue: -100 }),
    ]);
    expect(evaluate(partial, emptyBook(partial.id), plan(partial)).underlyings[0].coverage).toBe("partial");
    const naked = snapshot([
      equity({ quantity: 0, mark: 50, marketValue: 0, unrealizedPnl: 0 }),
      option({ right: "call", strike: 55, quantity: -1, multiplier: 100, mark: 1, marketValue: -100 }),
    ]);
    expect(evaluate(naked, emptyBook(naked.id), plan(naked)).underlyings[0].coverage).toBe("naked");
    expect(result.combinedDeltaShares).toBeNull();
  });

  it("settles a vertical spread and does not exercise the far leg of a diagonal", () => {
    const vertical = snapshot([
      equity({ quantity: 0, mark: 100, marketValue: 0, unrealizedPnl: 0 }),
      option({ id: "long", strike: 100, quantity: 1, multiplier: 100, expiry: "2026-03-20", mark: 5, marketValue: 500 }),
      option({ id: "short", strike: 110, quantity: -1, multiplier: 100, expiry: "2026-03-20", mark: 2, marketValue: -200 }),
    ]);
    const atExpiry = plan(vertical, { scenarioDate: "2026-03-20", scenarioTime: "16:00" });
    atExpiry.underlyings = atExpiry.underlyings.map((item) => item.symbol === "ALPHA" ? { ...item, targetPrice: 130, priceChange: null } : item);
    const spread = evaluate(vertical, emptyBook(vertical.id), atExpiry);
    expect(spread.settlementCash).toBe(1000);
    expect(spread.underlyings[0].sharesFinal).toBe(0);
    const diagonal = snapshot([
      equity({ quantity: 0, mark: 100, marketValue: 0, unrealizedPnl: 0 }),
      option({ id: "near", strike: 100, quantity: -1, multiplier: 100, expiry: "2026-03-20", mark: 3, marketValue: -300 }),
      option({ id: "far", strike: 100, quantity: 1, multiplier: 100, expiry: "2026-09-18", mark: 8, marketValue: 800 }),
    ]);
    const stress = plan(diagonal, { scenarioDate: "2026-02-15", scenarioTime: "16:00", stress: [{ positionId: "near", enabled: true }] });
    stress.underlyings = stress.underlyings.map((item) => item.symbol === "ALPHA" ? { ...item, targetPrice: 120, priceChange: null } : item);
    const stressed = evaluate(diagonal, emptyBook(diagonal.id), stress);
    expect(stressed.legs.find((leg) => leg.id === "near")?.settled).toBe(true);
    expect(stressed.legs.find((leg) => leg.id === "far")?.settled).toBe(false);
    expect(stressed.legs.find((leg) => leg.id === "far")?.quantityFinal).toBe(1);
    expect(stressed.settlementCash).toBe(10000);
  });

  it("does not infer IV from a stale or below-intrinsic quote, and ignores the mark gap", () => {
    const base = snapshot([
      equity({ mark: 110, quantity: 1, marketValue: 110, unrealizedPnl: 0 }),
      option({
        mark: 0.2,
        marketValue: 20,
        strike: 100,
        iv: null,
        ivSource: "unavailable",
        quoteTime: "2026-01-14T20:00:00.000Z",
        quantity: 1,
        multiplier: 100,
      }),
    ]);
    const inferred = inferAmericanIv({
      right: "call",
      spot: 110,
      strike: 100,
      rate: 0,
      dividendYield: 0,
      timeYears: 0.4,
      mark: 0.2,
      markQuoteTime: "2026-01-14T20:00:00.000Z",
      spotQuoteTime: "2026-01-15T20:00:00.000Z",
    });
    expect(inferred.ok).toBe(false);
    const unchanged = evaluate(base, emptyBook(base.id), plan(base));
    expect(unchanged.scenarioIncrement).toBe(0);
    expect(unchanged.legs.find((leg) => leg.id === "opt")?.ivSource).toBe("unavailable");
    const moved = plan(base);
    moved.underlyings = moved.underlyings.map((item) => ({ ...item, priceChange: 0.1, targetPrice: null }));
    const shocked = evaluate(base, emptyBook(base.id), moved);
    expect(shocked.legs.find((leg) => leg.id === "opt")?.scenarioIncrement).toBeNull();
    expect(shocked.scenarioIncrementComplete).toBe(false);
    expect(shocked.scenarioIncrement).not.toBe(0);
    const priced = snapshot([
      equity({ quantity: 0, mark: 40, marketValue: 0, unrealizedPnl: 0 }),
      option({ mark: 0.01, marketValue: 1, iv: 0.2, ivSource: "broker", quantity: 1, multiplier: 100 }),
    ]);
    const gap = evaluate(priced, emptyBook(priced.id), plan(priced));
    expect(gap.scenarioIncrement).toBe(0);
    expect(gap.modelMarkGap).not.toBe(0);
    const missingMultiplier = option({ multiplier: null, multiplierSource: "missing", mark: null, marketValue: null });
    expect(viewMultiplier(missingMultiplier, null).value).toBeNull();
  });

  it("keeps presets on the draft and leaves fills unset", () => {
    const base = syntheticSnapshot();
    const before = structuredClone(base);
    const current = plan(base);
    const raised = applyPreset(current, "price+10", base);
    expect(raised.plan.underlyings.every((item) => item.priceChange === 0.1)).toBe(true);
    expect(JSON.stringify(raised.plan)).not.toContain("fillPrice");
    const restored = applyPreset(raised.plan, "unchanged", base);
    const result = evaluate(base, emptyBook(base.id), restored.plan);
    expect(result.scenarioIncrement).toBe(0);
    expect(base).toEqual(before);
    const expanded = applyPreset(current, "iv-up", base);
    expect(expanded.plan.legIv.some((item) => item.source === "manual_assumption")).toBe(true);
    expect(expanded.notes.join(" ")).toContain("不虚构");
  });
});

describe("post-trade and scenario simulated NAV", () => {
  it("keeps original broker NAV and positions-plus-cash when nothing is traded", () => {
    const base = syntheticSnapshot();
    const result = evaluate(base, emptyBook(base.id), plan(base));
    expect(result.brokerNav).toBe(46000);
    expect(result.positionsPlusCash).toBe(44849);
    expect(result.residual).toBe(1151);
    expect(result.postTradeSimulatedNav).toBe(44849);
    expect(result.postTradeNavChange).toBe(0);
    expect(result.scenarioSimulatedNav).toBe(44849);
    expect(result.scenarioNavChange).toBe(0);
    expect(result.postTradeSimulatedNav).not.toBe(result.brokerNav);
  });

  it("reduces post-trade NAV by the fee only when buying more shares at the mark", () => {
    const base = snapshot([equity({ quantity: 10, mark: 40, marketValue: 400, averageCost: 30, unrealizedPnl: 100 })]);
    const before = structuredClone(base);
    const untouched = evaluate(base, emptyBook(base.id), plan(base));
    expect(untouched.positionsPlusCash).toBe(900);
    expect(untouched.brokerNav).toBe(1000);
    expect(untouched.residual).toBe(100);
    const traded = book(base, {
      edits: [{ positionId: "eq", quantity: 15, fillPrice: 40, fee: 5, multiplierOverride: null }],
    });
    const result = evaluate(base, traded, plan(base));
    expect(result.tradeCash).toBe(-205);
    expect(result.postTradePositionValue).toBe(600);
    expect(result.postTradeCash).toBe(295);
    expect(result.postTradeSimulatedNav).toBe(895);
    expect(result.postTradeNavChange).toBe(-5);
    expect(result.scenarioSimulatedNav).toBe(895);
    expect(result.scenarioNavChange).toBe(0);
    expect(result.brokerNav).toBe(1000);
    expect(result.positionsPlusCash).toBe(900);
    expect(result.residual).toBe(100);
    expect(result.modelBaselineEquity).toBeCloseTo((result.modelBaselineValue ?? 0) + 295, 6);
    expect((result.modelBaselineValue ?? 0) + (result.postTradeCash ?? 0)).toBeCloseTo((untouched.modelBaselineValue ?? 0) + 500 - 5, 4);
    expect(base).toEqual(before);
  });

  it("does not invent NAV when opening a short option, and fees still reduce NAV", () => {
    const base = snapshot([equity({ quantity: 0, marketValue: 0, unrealizedPnl: 0 })]);
    const sold = book(base, {
      newLegs: [{
        id: "new-put",
        kind: "option",
        assetClass: "option",
        symbol: "ALPHA",
        description: "新卖出认沽",
        quantity: -1,
        fillPrice: 2,
        fee: 1,
        right: "put",
        strike: 35,
        expiry: "2026-06-18",
        multiplier: 10,
        iv: 0.3,
      }],
    });
    const result = evaluate(base, sold, plan(base));
    expect(result.tradeCash).toBe(19);
    expect(result.postTradePositionValue).toBe(-20);
    expect(result.postTradeCash).toBe(519);
    expect(result.postTradeSimulatedNav).toBe(499);
    expect(result.postTradeNavChange).toBe(-1);
    expect(result.brokerNav).toBe(1000);
  });

  it("keeps the historical loss after a close and only moves NAV by the fill versus the mark and the fee", () => {
    const losing = equity({ quantity: 10, averageCost: 10, mark: 4, marketValue: 40, unrealizedPnl: -60 });
    const base = snapshot([losing], { netLiquidation: 600 });
    const closed = book(base, { edits: [{ positionId: "eq", quantity: 0, fillPrice: 3, fee: 1, multiplierOverride: null }] });
    const result = evaluate(base, closed, plan(base));
    expect(result.historicalUnrealized).toBe(-60);
    expect(result.tradeCash).toBe(29);
    expect(result.postTradePositionValue).toBe(0);
    expect(result.postTradeCash).toBe(529);
    expect(result.postTradeSimulatedNav).toBe(529);
    expect(result.postTradeNavChange).toBe(-11);
    expect(base.positions[0].unrealizedPnl).toBe(-60);
    expect(base.positions[0].quantity).toBe(10);
  });

  it("moves scenario NAV with a later price shock without rewriting the snapshot or post-trade NAV", () => {
    const base = snapshot([equity({ quantity: 10, mark: 40, marketValue: 400, averageCost: 30, unrealizedPnl: 100 })]);
    const traded = book(base, {
      edits: [{ positionId: "eq", quantity: 15, fillPrice: 40, fee: 5, multiplierOverride: null }],
    });
    const shocked = plan(base, {
      underlyings: plan(base).underlyings.map((item) => item.symbol === "ALPHA" ? { ...item, priceChange: 0.1, targetPrice: null } : item),
    });
    const result = evaluate(base, traded, shocked);
    expect(result.postTradeSimulatedNav).toBe(895);
    expect(result.scenarioIncrement).toBeCloseTo(60, 8);
    expect(result.scenarioSimulatedNav).toBeCloseTo(955, 8);
    expect(result.scenarioNavChange).toBeCloseTo(60, 8);
    expect(result.brokerNav).toBe(1000);
    expect(result.residual).toBe(100);
    expect(base.positions[0].quantity).toBe(10);
    expect(base.account.cash).toBe(500);
  });
});
