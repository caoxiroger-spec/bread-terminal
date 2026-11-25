import { describe, expect, it } from "vitest";
import { createPlan, emptyBook, syntheticSnapshot } from "../synthetic";
import { createMemoryRepository, exportBundle, exportSnapshot, importBundleText, importSnapshotText, migrateLegacyBook } from "../storage";
import { validateSnapshotJson } from "../validate";
import { evaluate } from "../model/evaluate";

const losslessFile = `{
  "schemaVersion": 1,
  "recordType": "broker-snapshot",
  "id": "synthetic-lossless",
  "account": {
    "capturedAt": "2026-01-15T21:00:00.000Z",
    "source": "synthetic-file",
    "currency": "USD",
    "netLiquidation": 1000,
    "cash": 400,
    "buyingPower": 150,
    "availableFunds": 90,
    "excessLiquidity": 70,
    "margin": 30,
    "equityWithLoanValue": 1000.50,
    "grossPositionValue": 600.25,
    "initialMargin": 12.50,
    "maintenanceMargin": 10.25,
    "dividends": 0.0100,
    "leverage": 1.50,
    "customAuditNote": "keep-me"
  },
  "positions": [
    {
      "id": "eq-1",
      "kind": "equity",
      "assetClass": "stock",
      "symbol": "Alpha",
      "description": "ALPHA 合成普通股 原始描述",
      "currency": "USD",
      "quantity": 7.25,
      "averageCost": 10,
      "mark": 11,
      "marketValue": 79.75,
      "unrealizedPnl": 7.25,
      "dailyPnl": 0.00000012,
      "quoteTime": null,
      "direction": "long"
    },
    {
      "id": "opt-1",
      "kind": "option",
      "symbol": "Alpha",
      "description": "微小权利金认购",
      "currency": "USD",
      "quantity": -1,
      "right": "call",
      "strike": 10,
      "expiry": "2026-06-18",
      "multiplier": 100,
      "multiplierSource": "inferred_from_market_value",
      "premium": 0.00000012,
      "mark": 0.00000012,
      "marketValue": -0.000012,
      "unrealizedPnl": 0,
      "dailyPnl": -0.00000001,
      "quoteTime": null,
      "iv": null,
      "ivSource": "unavailable"
    },
    {
      "id": "bond-1",
      "kind": "bond",
      "symbol": "SYNTHBOND",
      "description": "未支持的合成债券，必须保留",
      "currency": "USD",
      "quantity": 3,
      "marketValue": 30
    }
  ]
}`;

describe("lossless snapshot import", () => {
  it("keeps every field, decimal literal, and unknown record through save, reload, export, and reimport", async () => {
    const repo = createMemoryRepository();
    const imported = await importSnapshotText(repo, losslessFile);
    expect(imported.ok).toBe(true);
    if (!imported.ok) return;
    const stored = await repo.readSnapshot();
    expect(stored?.rawPayload).toBe(losslessFile);
    expect(exportSnapshot(stored!)).toBe(losslessFile);
    expect(stored?.account.equityWithLoanValue).toBe(1000.5);
    expect(stored?.account.grossPositionValue).toBe(600.25);
    expect(stored?.account.initialMargin).toBe(12.5);
    expect(stored?.account.maintenanceMargin).toBe(10.25);
    expect(stored?.account.dividends).toBe(0.01);
    expect(stored?.account.leverage).toBe(1.5);
    expect(stored?.account.extra?.customAuditNote).toBe("keep-me");
    expect(stored?.account.numberLiterals?.dividends).toBe("0.0100");
    expect(stored?.account.numberLiterals?.equityWithLoanValue).toBe("1000.50");
    const equity = stored?.positions.find((position) => position.id === "eq-1");
    const option = stored?.positions.find((position) => position.id === "opt-1");
    const bond = stored?.positions.find((position) => position.id === "bond-1");
    expect(equity?.kind).toBe("equity");
    if (equity?.kind === "equity") {
      expect(equity.symbol).toBe("Alpha");
      expect(equity.description).toBe("ALPHA 合成普通股 原始描述");
      expect(equity.quantity).toBe(7.25);
      expect(equity.dailyPnl).toBe(0.00000012);
      expect(equity.numberLiterals?.dailyPnl).toBe("0.00000012");
      expect(equity.quoteTime).toBeNull();
      expect(equity.extra?.direction).toBe("long");
    }
    expect(option?.kind).toBe("option");
    if (option?.kind === "option") {
      expect(option.multiplier).toBe(100);
      expect(option.multiplierSource).toBe("inferred_from_market_value");
      expect(option.numberLiterals?.premium).toBe("0.00000012");
      expect(option.quoteTime).toBeNull();
    }
    expect(bond?.kind).toBe("unrecognized");
    expect((stored?.warnings ?? []).join(" ")).toContain("bond");
    const other = createMemoryRepository();
    const again = await importSnapshotText(other, exportSnapshot(stored!));
    expect(again.ok).toBe(true);
    expect((await other.readSnapshot())?.rawPayload).toBe(losslessFile);
  });

  it("rolls back an invalid file without touching the saved snapshot or books", async () => {
    const repo = createMemoryRepository();
    const snapshot = syntheticSnapshot();
    await repo.writeSnapshot(snapshot);
    const book = emptyBook(snapshot.id, "plan-a");
    book.edits.push({ positionId: "eq-alpha", quantity: 7, fillPrice: 40, fee: 0, multiplierOverride: null });
    await repo.writeBook(book);
    const failed = await importSnapshotText(repo, "{");
    expect(failed.ok).toBe(false);
    expect((await repo.readSnapshot())?.rawPayload).toBe(snapshot.rawPayload);
    expect(await repo.readBook("plan-a")).toEqual(book);
    const rejected = validateSnapshotJson(JSON.stringify({ schemaVersion: 9, recordType: "broker-snapshot", id: "x", account: {}, positions: [] }));
    expect(rejected.ok).toBe(false);
    expect((await repo.readSnapshot())?.id).toBe(snapshot.id);
  });
});

describe("independent plan books", () => {
  it("keeps plan A at 7 shares when plan B is selected", async () => {
    const repo = createMemoryRepository();
    const snapshot = syntheticSnapshot();
    await repo.writeSnapshot(snapshot);
    const planA = { ...createPlan(snapshot, "方案 A"), id: "A" };
    const planB = { ...createPlan(snapshot, "方案 B"), id: "B" };
    await repo.writePlan(planA);
    await repo.writePlan(planB);
    const bookA = emptyBook(snapshot.id, "A");
    bookA.edits.push({ positionId: "eq-alpha", quantity: 7, fillPrice: 40, fee: 1.5, multiplierOverride: null });
    bookA.trades.push({ id: "t-a", positionId: "eq-alpha", quantityBefore: 100, quantityAfter: 7, fillPrice: 40, fee: 1.5 });
    await repo.writeBook(bookA);
    await repo.writeBook(emptyBook(snapshot.id, "B"));
    await repo.writeActivePlanId("B");
    expect((await repo.readBook("A"))?.edits[0].quantity).toBe(7);
    expect((await repo.readBook("B"))?.edits).toEqual([]);
    expect((await repo.readBook("A"))?.trades[0].fee).toBe(1.5);
    expect((await repo.readBook("B"))?.trades).toEqual([]);
    expect((await repo.readSnapshot())?.rawPayload).toBe(snapshot.rawPayload);
    const activeA = evaluate(snapshot, await repo.readBook("A"), planA);
    const activeB = evaluate(snapshot, await repo.readBook("B"), planB);
    expect(activeA.legs.find((leg) => leg.id === "eq-alpha")?.quantityApplied).toBe(7);
    expect(activeB.legs.find((leg) => leg.id === "eq-alpha")?.quantityApplied).toBe(100);
    const exported = exportBundle(snapshot, await repo.readBooks(), await repo.readPlans(), "B");
    const other = createMemoryRepository();
    expect((await importBundleText(other, exported)).ok).toBe(true);
    expect((await other.readBook("A"))?.edits[0].quantity).toBe(7);
    expect((await other.readBook("B"))?.edits).toEqual([]);
    expect(await other.readActivePlanId()).toBe("B");
    expect((await other.readSnapshot())?.rawPayload).toBe(snapshot.rawPayload);
  });

  it("copies a legacy shared book onto its plan without deleting the original record", () => {
    const legacy = {
      schemaVersion: 1,
      snapshotId: "synthetic-snapshot",
      activePlanId: "A",
      edits: [{ positionId: "eq-alpha", quantity: 7, fillPrice: 40, fee: 0, multiplierOverride: null }],
      newLegs: [],
      customNote: "keep",
    };
    const migrated = migrateLegacyBook(legacy);
    expect(migrated?.planId).toBe("A");
    expect(migrated?.edits[0].quantity).toBe(7);
    expect(legacy.customNote).toBe("keep");
    expect(legacy.edits[0].quantity).toBe(7);
  });
});
