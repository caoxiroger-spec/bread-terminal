import { describe, expect, it } from "vitest";
import { createPlan, emptyBook, syntheticSnapshot } from "../synthetic";
import { evaluate } from "../model/evaluate";
import { accountNavCurve } from "../model/grids";
import type { PlannedBook } from "../types";

describe("accountNavCurve", () => {
  it("plots whole-account scenario NAV with and without assumed trades as ALPHA price changes", () => {
    const snapshot = syntheticSnapshot();
    const plan = createPlan(snapshot);
    const imported = accountNavCurve(snapshot, null, plan, "ALPHA");
    expect(imported.length).toBe(7);
    const atSpot = imported.find((point) => point.shock === 0);
    const plusTen = imported.find((point) => point.shock === 0.1);
    const baseline = evaluate(snapshot, emptyBook(snapshot.id, plan.id), plan);
    expect(atSpot?.spot).toBe(40);
    expect(atSpot?.importedNav).toBeCloseTo(baseline.scenarioSimulatedNav ?? NaN, 6);
    expect(atSpot?.afterTradeNav).toBeCloseTo(atSpot?.importedNav ?? NaN, 6);
    expect(plusTen?.spot).toBeCloseTo(44, 8);
    expect(plusTen?.importedNav).not.toBeCloseTo(atSpot?.importedNav ?? NaN, 2);

    const book: PlannedBook = {
      ...emptyBook(snapshot.id, plan.id),
      edits: [{ positionId: "eq-alpha", quantity: 80, fillPrice: 40, fee: 5, multiplierOverride: null }],
      trades: [{ id: "edit-eq-alpha", positionId: "eq-alpha", quantityBefore: 100, quantityAfter: 80, fillPrice: 40, fee: 5 }],
    };
    const after = accountNavCurve(snapshot, book, plan, "ALPHA");
    const afterSpot = after.find((point) => point.shock === 0);
    const traded = evaluate(snapshot, book, plan);
    expect(afterSpot?.importedNav).toBeCloseTo(atSpot?.importedNav ?? NaN, 6);
    expect(afterSpot?.afterTradeNav).toBeCloseTo(traded.scenarioSimulatedNav ?? NaN, 6);
    expect(afterSpot?.afterTradeNav).not.toBeCloseTo(afterSpot?.importedNav ?? NaN, 2);
    expect(traded.postTradeSimulatedNav).toBeCloseTo((baseline.postTradeSimulatedNav ?? 0) - 5, 6);
  });
});
