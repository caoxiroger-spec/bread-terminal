import { describe, expect, it } from "vitest";
import type { ImportedSnapshot, PlannedBook } from "../types";
import { createPlan, emptyBook, syntheticSnapshot } from "../synthetic";
import { evaluate, holdingContributions } from "../model/evaluate";
import { priceIvGrid, spotCurve } from "../model/grids";
import { applyStockToCall, applyTemplate, replaceNewLegIdentity, replaceSnapshotContract, suggestReplacementContracts } from "../model/ledger";
import { createMemoryRepository } from "../storage";

function spot100(): ImportedSnapshot {
  return {
    schemaVersion: 1,
    recordType: "broker-snapshot",
    id: "iv-spot",
    rawPayload: "{\"synthetic\":true}",
    warnings: [],
    account: {
      capturedAt: "2026-01-15T21:00:00.000Z",
      source: "synthetic-file",
      currency: "USD",
      netLiquidation: 20000,
      cash: 10000,
      buyingPower: 1000,
      availableFunds: 1000,
      excessLiquidity: 1000,
      margin: 0,
    },
    positions: [{
      id: "eq-alpha",
      kind: "equity",
      assetClass: "stock",
      symbol: "ALPHA",
      description: "ALPHA",
      currency: "USD",
      quantity: 0,
      averageCost: 100,
      mark: 100,
      marketValue: 0,
      unrealizedPnl: 0,
      quoteTime: "2026-01-15T20:00:00.000Z",
    }],
  };
}

function callBook(snapshotId: string): PlannedBook {
  return {
    ...emptyBook(snapshotId, "A"),
    newLegs: [{
      id: "new-call",
      kind: "option",
      assetClass: "option",
      symbol: "ALPHA",
      description: "ALPHA 新认购",
      quantity: 1,
      fillPrice: 1,
      fee: 0,
      right: "call",
      strike: 100,
      expiry: "2027-01-15",
      multiplier: 100,
      deliverable: 100,
      iv: 0.2,
    }],
  };
}

describe("scenario IV does not rewrite the baseline", () => {
  it("keeps a new call at 20% baseline when the scenario IV is 40%", () => {
    const snapshot = spot100();
    const plan = createPlan(snapshot);
    plan.baselineDate = "2026-01-15";
    plan.baselineTime = "16:00";
    plan.scenarioDate = "2026-01-15";
    plan.scenarioTime = "16:00";
    plan.rate = 0;
    const book = callBook(snapshot.id);
    const calm = evaluate(snapshot, book, plan);
    const legCalm = calm.legs.find((leg) => leg.id === "new-call");
    expect(legCalm?.ivBaseline).toBeCloseTo(0.2, 8);
    expect(legCalm?.ivScenario).toBeCloseTo(0.2, 8);
    expect(calm.scenarioIncrement).toBe(0);
    expect(legCalm?.modelNowValue).toBeCloseTo(794.8990099442992, 6);

    plan.legIv = [{ positionId: "new-call", iv: 0.4, source: "manual_assumption" }];
    const shocked = evaluate(snapshot, book, plan);
    const leg = shocked.legs.find((item) => item.id === "new-call");
    expect(leg?.ivBaseline).toBeCloseTo(0.2, 8);
    expect(leg?.ivScenario).toBeCloseTo(0.4, 8);
    expect(leg?.modelNowValue).toBeCloseTo(794.8990099442992, 6);
    expect(leg?.modelScenarioValue).toBeCloseTo(1581.8955255722265, 6);
    expect(leg?.scenarioIncrement).toBeCloseTo(786.9965156279273, 6);
    expect(shocked.scenarioIncrement).toBeCloseTo(786.9965156279273, 6);
    expect(book.newLegs[0].iv).toBe(0.2);
  });

  it("uses a manual baseline on an existing leg that cannot be inferred", () => {
    const snapshot = syntheticSnapshot();
    const put = snapshot.positions.find((position) => position.id === "opt-alpha-put");
    if (put?.kind !== "option") throw new Error("missing put");
    put.iv = null;
    put.ivSource = "unavailable";
    put.mark = null;
    put.quoteTime = null;
    put.marketValue = null;
    const plan = createPlan(snapshot);
    const book = {
      ...emptyBook(snapshot.id, plan.id),
      edits: [{ positionId: put.id, quantity: put.quantity, fillPrice: null, fee: 0, multiplierOverride: null, manualBaselineIv: 0.2 }],
    };
    plan.legIv = [{ positionId: put.id, iv: 0.4, source: "manual_assumption" }];
    const result = evaluate(snapshot, book, plan);
    const leg = result.legs.find((item) => item.id === put.id);
    expect(leg?.ivBaseline).toBeCloseTo(0.2, 8);
    expect(leg?.ivScenario).toBeCloseTo(0.4, 8);
    expect(leg?.scenarioIncrement).not.toBe(0);
    expect(put.iv).toBeNull();
  });

  it("does not move a broker IV when the scenario IV changes", () => {
    const snapshot = syntheticSnapshot();
    const plan = createPlan(snapshot);
    const book = emptyBook(snapshot.id, plan.id);
    const calm = evaluate(snapshot, book, plan);
    expect(calm.scenarioIncrement).toBe(0);
    expect(calm.legs.find((leg) => leg.id === "opt-alpha-put")?.ivBaseline).toBeCloseTo(0.3, 8);
    plan.legIv = [{ positionId: "opt-alpha-put", iv: 0.4, source: "manual_assumption" }];
    const shocked = evaluate(snapshot, book, plan);
    const leg = shocked.legs.find((item) => item.id === "opt-alpha-put");
    expect(leg?.ivBaseline).toBeCloseTo(0.3, 8);
    expect(leg?.ivScenario).toBeCloseTo(0.4, 8);
    expect(leg?.ivSource).toBe("broker");
    expect(shocked.scenarioIncrement).not.toBe(0);
  });
});

describe("charts include new legs and the same baseline", () => {
  it("moves the IV grid off zero for a new call", () => {
    const snapshot = spot100();
    const plan = createPlan(snapshot);
    plan.baselineDate = "2026-01-15";
    plan.baselineTime = "16:00";
    plan.scenarioDate = "2026-01-15";
    plan.scenarioTime = "16:00";
    const book = callBook(snapshot.id);
    const scope = { kind: "leg" as const, legId: "new-call" };
    const grid = priceIvGrid(snapshot, book, plan, "ALPHA", scope);
    const flat = grid.rows.find((row) => row[0]?.row === "+0%");
    expect(flat?.find((cell) => cell.column === "IV ×1")?.value).toBeCloseTo(0, 6);
    const lower = flat?.find((cell) => cell.column === "IV ×0.8")?.value;
    const higher = flat?.find((cell) => cell.column === "IV ×1.25")?.value;
    expect(lower).not.toBe(0);
    expect(higher).not.toBe(0);
    expect(lower).not.toBeNull();
    expect(higher).not.toBeNull();
    plan.legIv = [{ positionId: "new-call", iv: 0.4, source: "manual_assumption" }];
    const curve = spotCurve(snapshot, book, plan, "ALPHA", scope);
    const unchanged = curve.find((point) => point.shock === 0);
    expect(unchanged?.baselinePnl).toBeCloseTo(0, 6);
    expect(unchanged?.adjustedPnl).toBeCloseTo(786.9965156279273, 4);
  });
});

describe("stock replacement and identity", () => {
  it("does not turn 100 shares into 100 calls", () => {
    const snapshot = syntheticSnapshot();
    const book = emptyBook(snapshot.id, "A");
    const untouched = applyTemplate(snapshot, book, "stock-to-far-call", "ALPHA");
    expect(untouched.book).toEqual(book);
    expect(suggestReplacementContracts(100, null)).toBeNull();
    expect(suggestReplacementContracts(100, 100)).toBe(1);
    const tooMany = applyStockToCall(snapshot, book, "ALPHA", { sharesToReduce: 100, contracts: 100, deliverable: 100 });
    expect(tooMany.applied).toBe(false);
    expect(tooMany.book).toEqual(book);
    const drafted = applyStockToCall(snapshot, book, "ALPHA", { sharesToReduce: 100, contracts: 1, deliverable: 100 });
    expect(drafted.applied).toBe(true);
    expect(drafted.book.edits[0]).toMatchObject({ positionId: "eq-alpha", quantity: 0, fillPrice: null });
    expect(drafted.book.newLegs[0]).toMatchObject({ quantity: 1, deliverable: 100, fillPrice: null, multiplier: null, iv: null });
    const valued = evaluate(snapshot, drafted.book, createPlan(snapshot));
    expect(valued.legs.find((leg) => leg.id === "eq-alpha")?.quantityApplied).toBe(100);
    expect(valued.trades.some((trade) => trade.applied && trade.symbol === "ALPHA" && trade.label.includes("远期"))).toBe(false);
  });

  it("closes an opened new leg before changing call or put", () => {
    const snapshot = syntheticSnapshot();
    const book = callBook(snapshot.id);
    const blocked = replaceNewLegIdentity(book, "new-call", { symbol: "ALPHA", right: "put", strike: 100, expiry: "2027-01-15" }, null, 0);
    expect(blocked.applied).toBe(false);
    expect(blocked.book.newLegs).toHaveLength(1);
    const changed = replaceNewLegIdentity(book, "new-call", { symbol: "ALPHA", right: "put", strike: 100, expiry: "2027-01-15" }, 1.5, 0);
    expect(changed.applied).toBe(true);
    expect(changed.book.newLegs[0].closeFill).toBe(1.5);
    expect(changed.book.newLegs[1].right).toBe("put");
    expect(changed.book.newLegs[1].fillPrice).toBeNull();
    const result = evaluate(snapshot, changed.book, createPlan(snapshot));
    expect(result.tradeCash).toBeCloseTo(-1 * 1 * 100 + 1.5 * 1 * 100, 6);
    expect(result.legs.find((leg) => leg.id === changed.book.newLegs[1].id)?.quantityApplied).toBe(0);
    const position = snapshot.positions.find((item) => item.id === "opt-alpha-near");
    if (position?.kind !== "option") throw new Error("missing call");
    const renamed = replaceSnapshotContract(emptyBook(snapshot.id, "A"), position, {
      symbol: "BETA", right: "put", strike: position.strike, expiry: position.expiry, quantity: position.quantity, quoteMultiplier: position.multiplier, deliverable: 100,
    }, null, 0);
    expect(renamed.applied).toBe(false);
  });
});

describe("nav stays on two broker bases", () => {
  it("does not add the model gap to either equity", () => {
    const snapshot = syntheticSnapshot();
    const plan = createPlan(snapshot);
    const result = evaluate(snapshot, emptyBook(snapshot.id, plan.id), plan);
    expect(result.brokerNav).toBe(snapshot.account.netLiquidation);
    expect(result.positionsPlusCash).toBeCloseTo((result.brokerMarketValue ?? 0) + (result.baselineCash ?? 0), 6);
    expect(result.residual).toBeCloseTo((result.brokerNav ?? 0) - (result.positionsPlusCash ?? 0), 6);
    expect(result.assumptions.join(" ")).toContain("不分段计息");
    expect(result.modelBaselineEquity).toBeCloseTo((result.modelBaselineValue ?? 0) + (result.baselineCash ?? 0), 6);
    expect(result.scenarioEquity).toBeCloseTo((result.modelScenarioValue ?? 0) + (result.simulatedCash ?? 0), 6);
    expect(result.postTradeSimulatedNav).toBeCloseTo(result.positionsPlusCash ?? 0, 6);
    expect(result.postTradeNavChange).toBe(0);
    expect(result.scenarioSimulatedNav).toBeCloseTo((result.postTradeSimulatedNav ?? 0) + (result.scenarioIncrement ?? 0), 6);
    if (result.modelMarkGap != null && Math.abs(result.modelMarkGap) > 1e-6 && result.scenarioSimulatedNav != null && result.postTradeSimulatedNav != null) {
      expect(result.scenarioSimulatedNav - result.postTradeSimulatedNav).not.toBeCloseTo((result.scenarioIncrement ?? 0) + result.modelMarkGap, 4);
    }
    if (result.modelMarkGap != null && Math.abs(result.modelMarkGap) > 1e-6 && result.scenarioEquity != null) {
      expect(result.scenarioEquity).not.toBeCloseTo((result.modelScenarioValue ?? 0) + (result.simulatedCash ?? 0) + result.modelMarkGap, 4);
    }
    const weights = holdingContributions(result);
    const stock = weights.find((item) => item.id === "eq-alpha");
    expect(stock?.weightOfPositionsAndCash).toBeCloseTo(4000 / (result.positionsPlusCash ?? 1), 6);
    expect(weights.find((item) => item.id === "new-call")).toBeUndefined();
    expect(result.cashInterestNote).toContain("导入时的现金");
  });
});

describe("plans stay isolated", () => {
  it("still reads plan A without the archived book", async () => {
    const snapshot = syntheticSnapshot();
    const repo = createMemoryRepository();
    await repo.writeSnapshot(snapshot);
    const bookA = emptyBook(snapshot.id, "A");
    bookA.edits = [{ positionId: "eq-alpha", quantity: 9, fillPrice: 40, fee: 0, multiplierOverride: null }];
    const bookB = emptyBook(snapshot.id, "B");
    bookB.edits = [{ positionId: "eq-alpha", quantity: 7, fillPrice: 40, fee: 0, multiplierOverride: null }];
    await repo.writeBook(bookA);
    await repo.writeBook(bookB);
    expect((await repo.readBook("A"))?.edits[0].quantity).toBe(9);
    expect((await repo.readBooks()).find((book) => book.planId === "A")?.edits[0].quantity).toBe(9);
    expect((await repo.readSnapshot())?.rawPayload).toBe(snapshot.rawPayload);
  });
});
