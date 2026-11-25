import { describe, expect, it } from "vitest";
import { validateSnapshotJson } from "../validate";
import { syntheticSnapshot } from "../synthetic";
import { viewMultiplier } from "../money";

describe("snapshot validation", () => {
  it("keeps an unknown quote time unknown and does not mix account balances", () => {
    const snapshot = syntheticSnapshot();
    const beta = snapshot.positions.find((position) => position.id === "eq-beta");
    expect(beta?.quoteTime).toBeNull();
    expect(snapshot.account.capturedAt).not.toBe(beta?.quoteTime);
    expect(new Set([
      snapshot.account.cash,
      snapshot.account.buyingPower,
      snapshot.account.availableFunds,
      snapshot.account.excessLiquidity,
      snapshot.account.margin,
    ]).size).toBe(5);
  });

  it("does not invent a multiplier, buying power, or quote time", () => {
    const raw = {
      schemaVersion: 1,
      recordType: "broker-snapshot",
      id: "synthetic-import",
      account: { capturedAt: "2026-01-15T21:00:00.000Z", source: "synthetic-file", currency: "USD", netLiquidation: 10, cash: 4, leverageMultiple: 3 },
      positions: [{
        id: "opt-1",
        kind: "option",
        symbol: "ALPHA",
        description: "合成",
        currency: "USD",
        quantity: 1,
        mark: 1,
        marketValue: 25,
        right: "call",
        strike: 10,
        expiry: "2026-06-18",
        iv: null,
        ivSource: "unavailable",
        leverageMultiple: 3,
      }],
    };
    const result = validateSnapshotJson(JSON.stringify(raw));
    expect(result.ok).toBe(true);
    if (!result.ok) return;
    expect(result.value.account.buyingPower).toBeNull();
    expect(result.value.account.availableFunds).toBeNull();
    expect(result.value.account.excessLiquidity).toBeNull();
    expect(result.value.account.cash).toBe(4);
    const option = result.value.positions[0];
    expect(option.kind).toBe("option");
    if (option.kind !== "option") return;
    expect(option.multiplier).toBeNull();
    expect(option.quoteTime).toBeNull();
    expect(viewMultiplier(option, null)).toMatchObject({ value: 25, source: "inferred_from_market_value" });
    expect(result.value.rawPayload).toContain("leverageMultiple");
    expect(result.value.account.extra?.leverageMultiple).toBe(3);
    expect(option.extra?.leverageMultiple).toBe(3);
    expect(option.multiplier).toBeNull();
    expect(option.multiplierSource).toBeNull();
    const leverageFile = JSON.stringify({
      schemaVersion: 1, recordType: "broker-snapshot", id: "synthetic-leverage",
      account: { capturedAt: null, source: "synthetic-file", currency: "USD", netLiquidation: 10, cash: 4, leverage: "0.9" },
      positions: [],
    });
    const parsed = validateSnapshotJson(leverageFile);
    expect(parsed.ok).toBe(true);
    if (!parsed.ok) return;
    expect(parsed.value.account.leverage).toBe(0.9);
    expect(parsed.value.account.numberLiterals?.leverage).toBe("0.9");
    expect(parsed.value.rawPayload).toContain("\"leverage\":\"0.9\"");
    expect(viewMultiplier(option, null).value).not.toBe(100);
  });
});
