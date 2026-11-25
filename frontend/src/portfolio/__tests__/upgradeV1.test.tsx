import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { indexedDB } from "fake-indexeddb";
import PortfolioView from "@/components/portfolio/PortfolioView";
import { createIndexedDbRepository, createMemoryRepository, DB_NAME, migrateV1Records, normalizeStoredSnapshot, setRepositoryFactory, STORE_PLANNED, STORE_SNAPSHOT, UNTRACEABLE_RAW_NOTE } from "../storage";
import type { ImportedSnapshot } from "../types";

vi.mock("next/navigation", () => ({
  usePathname: () => "/portfolio",
  useSearchParams: () => new URLSearchParams(),
  useRouter: () => ({ push: vi.fn() }),
}));

const v1Snapshot = {
  schemaVersion: 1,
  recordType: "broker-snapshot",
  id: "synthetic-v1",
  account: {
    capturedAt: null,
    source: "synthetic-file",
    currency: "USD",
    netLiquidation: 10,
    cash: 4,
    buyingPower: null,
    availableFunds: null,
    excessLiquidity: null,
    margin: null,
    leverage: "0.9",
  },
  positions: [
    {
      id: "eq",
      kind: "equity",
      assetClass: "stock",
      symbol: "ALPHA",
      description: "ALPHA 合成普通股",
      currency: "USD",
      quantity: 7,
      averageCost: 1,
      mark: 1,
      marketValue: 7,
      unrealizedPnl: 0,
      quoteTime: null,
    },
  ],
};

const v1Book = {
  schemaVersion: 1,
  snapshotId: "synthetic-v1",
  activePlanId: "A",
  edits: [{ positionId: "eq", quantity: 7, fillPrice: 1, fee: 0, multiplierOverride: null }],
  newLegs: [],
};

async function deleteDb(): Promise<void> {
  await new Promise<void>((resolve, reject) => {
    const request = indexedDB.deleteDatabase(DB_NAME);
    request.onsuccess = () => resolve();
    request.onerror = () => reject(request.error);
    request.onblocked = () => resolve();
  });
}

async function seedV1(): Promise<void> {
  await new Promise<void>((resolve, reject) => {
    const request = indexedDB.open(DB_NAME, 1);
    request.onupgradeneeded = () => {
      const db = request.result;
      db.createObjectStore(STORE_SNAPSHOT);
      db.createObjectStore(STORE_PLANNED);
      db.createObjectStore("scenarioPlans");
    };
    request.onerror = () => reject(request.error);
    request.onsuccess = () => {
      const db = request.result;
      const tx = db.transaction([STORE_SNAPSHOT, STORE_PLANNED], "readwrite");
      tx.objectStore(STORE_SNAPSHOT).put(v1Snapshot, "current");
      tx.objectStore(STORE_PLANNED).put(v1Book, "current");
      tx.oncomplete = () => {
        db.close();
        resolve();
      };
      tx.onerror = () => reject(tx.error);
    };
  });
}

async function rawGet(storeName: string, key: string): Promise<unknown> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DB_NAME);
    request.onerror = () => reject(request.error);
    request.onsuccess = () => {
      const db = request.result;
      const tx = db.transaction(storeName, "readonly");
      const get = tx.objectStore(storeName).get(key);
      get.onsuccess = () => {
        resolve(get.result);
        db.close();
      };
      get.onerror = () => reject(get.error);
    };
  });
}

describe("IndexedDB v1 upgrade", () => {
  afterEach(async () => {
    await deleteDb();
    delete (globalThis as { indexedDB?: unknown }).indexedDB;
  });

  it("upgrades a real v1 database without inventing raw JSON or letting the archive overwrite a newer book", async () => {
    (globalThis as { indexedDB?: unknown }).indexedDB = indexedDB;
    await seedV1();
    const repo = createIndexedDbRepository();
    const first = await repo.readSnapshot();
    expect(first?.rawPayload).toBeNull();
    expect(first?.rawPayloadTraceable).toBe(false);
    expect(first?.migrationNote).toBe(UNTRACEABLE_RAW_NOTE);
    expect(first?.warnings).toEqual([]);
    expect(first?.account.leverage).toBe(0.9);
    expect(first?.account.numberLiterals?.leverage).toBe("0.9");
    expect(first?.account.cash).toBe(4);
    expect(JSON.stringify(first?.rawPayload ?? "")).not.toContain("逐字恢复的导入原文");
    expect(await repo.readActivePlanId()).toBe("A");
    expect((await repo.readBooks())).toEqual([expect.objectContaining({ planId: "A" })]);
    expect((await repo.readBook("A"))?.edits[0].quantity).toBe(7);

    await repo.writeBook({
      schemaVersion: 1,
      planId: "A",
      snapshotId: "synthetic-v1",
      edits: [{ positionId: "eq", quantity: 9, fillPrice: 1, fee: 0, multiplierOverride: null }],
      newLegs: [],
      trades: [],
    });
    expect((await repo.readBook("A"))?.edits[0].quantity).toBe(9);
    expect((await repo.readBooks()).map((book) => book.edits[0].quantity)).toEqual([9]);

    await new Promise<void>((resolve, reject) => {
      const request = indexedDB.open(DB_NAME);
      request.onerror = () => reject(request.error);
      request.onsuccess = () => {
        const db = request.result;
        const tx = db.transaction([STORE_SNAPSHOT, STORE_PLANNED], "readwrite");
        migrateV1Records(tx);
        tx.oncomplete = () => {
          db.close();
          resolve();
        };
        tx.onerror = () => reject(tx.error);
      };
    });

    expect((await repo.readBook("A"))?.edits[0].quantity).toBe(9);
    expect((await repo.readBooks())).toHaveLength(1);
    expect(await repo.readActivePlanId()).toBe("A");
    const archive = await rawGet(STORE_PLANNED, "legacy-current") as { edits: Array<{ quantity: number }>; activePlanId: string };
    const originalCurrent = await rawGet(STORE_PLANNED, "current") as { edits: Array<{ quantity: number }> };
    expect(archive.edits[0].quantity).toBe(7);
    expect(archive.activePlanId).toBe("A");
    expect(originalCurrent.edits[0].quantity).toBe(7);
    const archivedSnapshot = await rawGet(STORE_SNAPSHOT, "legacy-current") as { rawPayload?: string; account: { leverage: string } };
    expect(archivedSnapshot.rawPayload).toBeUndefined();
    expect(archivedSnapshot.account.leverage).toBe("0.9");
  });

  it("renders a v1 snapshot that has no warnings array", async () => {
    const repo = createMemoryRepository();
    await repo.writeSnapshot(v1Snapshot as unknown as ImportedSnapshot);
    setRepositoryFactory(() => repo);
    render(<PortfolioView />);
    expect(await screen.findByText("0.9")).toBeInTheDocument();
    expect(screen.getByText(UNTRACEABLE_RAW_NOTE)).toBeInTheDocument();
    expect(normalizeStoredSnapshot(v1Snapshot)?.warnings).toEqual([]);
  });
});
