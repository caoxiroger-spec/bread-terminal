import { describe, expect, it } from "vitest";
import { commitDecimal, decimalDraft } from "../money";
import { createPlan, emptyBook, syntheticSnapshot } from "../synthetic";
import { evaluate } from "../model/evaluate";
import { applyTemplate, replaceSnapshotContract, setSymbolTarget } from "../model/ledger";
import { applyPreset } from "../model/presets";
import { createMemoryRepository, exportBundle, importBundleText } from "../storage";

describe("decimal entry", () => {
  it("keeps an unfinished decimal instead of treating it as empty", () => {
    expect(decimalDraft("0.")).toEqual({ accept: true, value: null, complete: false });
    expect(decimalDraft("0.02")).toEqual({ accept: true, value: 0.02, complete: true });
    expect(decimalDraft("")).toEqual({ accept: true, value: null, complete: true });
    expect(decimalDraft("abc").accept).toBe(false);
    expect(decimalDraft("-1.5e-1")).toMatchObject({ accept: true, complete: true, value: -0.15 });
    const dotted = commitDecimal("0.");
    expect(dotted.ok ? dotted.value : null).toBe(0);
    expect(commitDecimal("1e-3")).toEqual({ ok: true, value: 0.001 });
    expect(commitDecimal("-2", { min: 0 }).ok).toBe(false);
  });
});

describe("editable contracts and templates", () => {
  it("does not change contract identity or erase historical loss without a closing fill", () => {
    const snapshot = syntheticSnapshot();
    const position = snapshot.positions.find((item) => item.id === "opt-alpha-near");
    expect(position?.kind).toBe("option");
    if (position?.kind !== "option") return;
    const book = emptyBook(snapshot.id, "A");
    const blocked = replaceSnapshotContract(book, position, {
      symbol: position.symbol, right: position.right, strike: 50, expiry: position.expiry, quantity: position.quantity, quoteMultiplier: position.multiplier, deliverable: null,
    }, null, 0);
    expect(blocked.applied).toBe(false);
    expect(blocked.book.newLegs).toHaveLength(0);
    const historical = evaluate(snapshot, blocked.book, createPlan(snapshot)).historicalUnrealized;
    expect(historical).toBe(evaluate(snapshot, book, createPlan(snapshot)).historicalUnrealized);
  });

  it("closes the old contract and opens a blank new leg when a fill is supplied", () => {
    const snapshot = syntheticSnapshot();
    const position = snapshot.positions.find((item) => item.id === "opt-alpha-near");
    if (position?.kind !== "option") throw new Error("missing option");
    const book = emptyBook(snapshot.id, "A");
    const changed = replaceSnapshotContract(book, position, {
      symbol: "ALPHA", right: "call", strike: 50, expiry: "2026-09-18", quantity: -1, quoteMultiplier: 100, deliverable: 100,
    }, 0.4, 0);
    expect(changed.applied).toBe(true);
    const plan = createPlan(snapshot);
    const result = evaluate(snapshot, changed.book, plan);
    expect(result.legs.find((leg) => leg.id === "opt-alpha-near")?.quantityApplied).toBe(0);
    expect(result.historicalUnrealized).toBe(evaluate(snapshot, book, plan).historicalUnrealized);
    expect(result.tradeCash).toBeCloseTo(-0.4 * 100, 6);
    const opened = changed.book.newLegs[0];
    expect(opened.strike).toBe(50);
    expect(opened.fillPrice).toBeNull();
    expect(opened.iv).toBeNull();
    expect(result.legs.find((leg) => leg.id === opened.id)?.quantityApplied).toBe(0);
  });

  it("settles deliverable shares separately from the quote multiplier", () => {
    const snapshot = syntheticSnapshot();
    const plan = createPlan(snapshot);
    plan.scenarioDate = "2026-01-22";
    plan.scenarioTime = "16:00";
    plan.underlyings = plan.underlyings.map((item) => item.symbol === "ALPHA" ? { ...item, targetPrice: 80, priceChange: null, expiryPrices: { "2026-01-22": 80 } } : item);
    const standard = evaluate(snapshot, emptyBook(snapshot.id, plan.id), plan);
    const custom = evaluate(snapshot, {
      ...emptyBook(snapshot.id, plan.id),
      edits: [{ positionId: "opt-alpha-near", quantity: -1, fillPrice: null, fee: 0, multiplierOverride: 100, deliverableOverride: 10 }],
    }, plan);
    expect(standard.settlementCash).not.toBe(custom.settlementCash);
    expect(custom.legs.find((leg) => leg.id === "opt-alpha-near")?.settlementNote).toContain("非标准交付");
    expect(custom.underlyings.find((item) => item.symbol === "ALPHA")?.shortCallDeliverShares).toBe(10);
  });

  it("creates editable template legs with blank prices", () => {
    const snapshot = syntheticSnapshot();
    const book = emptyBook(snapshot.id, "A");
    const spread = applyTemplate(snapshot, book, "bull-call-spread", "ALPHA");
    expect(spread.book.newLegs).toHaveLength(2);
    expect(spread.book.newLegs.every((leg) => leg.fillPrice == null && leg.iv == null && leg.strike == null && leg.multiplier == null)).toBe(true);
    const rolled = applyTemplate(snapshot, book, "roll-put", "BETAETF");
    expect(rolled.book.edits[0].fillPrice).toBeNull();
    expect(rolled.book.newLegs[0].fillPrice).toBeNull();
    expect(JSON.stringify(rolled.book)).not.toContain(`"fillPrice":0.8`);
    const missing = applyTemplate(snapshot, book, "buyback-put", "GAMMA");
    expect(missing.book).toEqual(book);
    expect(missing.notes.join(" ")).toContain("没有虚构");
  });
});

describe("scenario controls and preserved payload", () => {
  it("moves IV by percentage points and can set a 12 month target", () => {
    const snapshot = syntheticSnapshot();
    const plan = createPlan(snapshot);
    const raised = applyPreset(plan, "iv-up", snapshot);
    const leg = raised.plan.legIv.find((item) => item.positionId === "opt-alpha-put");
    expect(leg?.source).toBe("manual_assumption");
    expect(leg?.iv).toBeCloseTo(0.35, 6);
    const year = applyPreset(plan, "months-12", snapshot);
    expect(year.plan.scenarioDate).toBe("2027-01-15");
    const targeted = setSymbolTarget(plan, "ALPHA", 80);
    expect(targeted.underlyings.find((item) => item.symbol === "ALPHA")?.targetPrice).toBe(80);
  });

  it("adds cash interest and per-share slippage without mixing them into unchanged option value", () => {
    const snapshot = syntheticSnapshot();
    const plan = { ...createPlan(snapshot), scenarioDate: "2027-01-15", cashRate: 0.1, slippagePerShare: 0.5 };
    const base = evaluate(snapshot, emptyBook(snapshot.id, plan.id), plan);
    expect(base.cashInterest).toBeCloseTo(40000 * 0.1, 4);
    expect(base.explicitSlippage).toBe(0);
    const traded = evaluate(snapshot, {
      ...emptyBook(snapshot.id, plan.id),
      edits: [{ positionId: "eq-alpha", quantity: 90, fillPrice: 40, fee: 0, multiplierOverride: null }],
    }, plan);
    expect(traded.explicitSlippage).toBeCloseTo(10 * 0.5, 6);
    expect(traded.simulatedCash).toBeCloseTo((base.simulatedCash ?? 0) + 400 - traded.explicitSlippage, 4);
  });

  it("keeps raw payload and structured account fields through a bundle round trip", async () => {
    const snapshot = syntheticSnapshot();
    const repo = createMemoryRepository();
    const plan = createPlan(snapshot);
    await importBundleText(repo, exportBundle(snapshot, [emptyBook(snapshot.id, plan.id)], [plan], plan.id));
    const stored = await repo.readSnapshot();
    expect(stored?.rawPayload).toBe(snapshot.rawPayload);
    expect(stored?.account.equityWithLoanValue).toBe(snapshot.account.equityWithLoanValue);
    expect(stored?.account.initialMargin).toBe(snapshot.account.initialMargin);
    expect(stored?.account.maintenanceMargin).toBe(snapshot.account.maintenanceMargin);
    expect(stored?.positions.find((position) => position.id === "eq-alpha")?.dailyPnl).toBe(1.25);
  });
});
