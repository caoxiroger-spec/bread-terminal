import { afterEach, describe, expect, it } from "vitest";
import { createMemoryRepository, exportBundle, importBundleText, importSnapshotText, STORE_PLANNED, STORE_PLANS, STORE_SNAPSHOT, upgradePortfolioDb } from "../storage";
import { emptyBook, syntheticSnapshot } from "../synthetic";
import type { ImportedSnapshot } from "../types";

afterEach(() => {
  delete (globalThis as { indexedDB?: unknown }).indexedDB;
});

describe("three local stores", () => {
  it("keeps the imported snapshot unchanged when the plan book is edited", async () => {
    const repo = createMemoryRepository();
    const snapshot = syntheticSnapshot();
    await repo.writeSnapshot(snapshot);
    await repo.writeBook({ ...emptyBook(snapshot.id, "plan-a"), edits: [{ positionId: "eq-alpha", quantity: 0, fillPrice: 4, fee: 1, multiplierOverride: null }] });
    await repo.writePlan({
      schemaVersion: 1,
      id: "plan-a",
      name: "方案 A",
      snapshotId: snapshot.id,
      baselineDate: "2026-01-15",
      baselineTime: "16:00",
      scenarioDate: "2026-02-15",
      scenarioTime: "16:00",
      rate: 0.01,
      underlyings: [],
      legIv: [],
      stress: [],
      focusedSymbol: "ALPHA",
      pathAssumption: "linear_price_v1",
    });
    const stored = await repo.readSnapshot();
    expect(stored).toEqual(snapshot);
    expect((await repo.readBook("plan-a"))?.edits).toHaveLength(1);
    expect(await repo.readPlans()).toHaveLength(1);
  });

  it("rejects a bad file without replacing any store", async () => {
    const repo = createMemoryRepository();
    const snapshot = syntheticSnapshot();
    await repo.writeSnapshot(snapshot);
    await repo.writeBook(emptyBook(snapshot.id));
    const failed = await importSnapshotText(repo, "{");
    expect(failed.ok).toBe(false);
    expect(await repo.readSnapshot()).toEqual(snapshot);
    const wrong = await importSnapshotText(repo, JSON.stringify({ schemaVersion: 2, recordType: "broker-snapshot" }));
    expect(wrong.ok).toBe(false);
    expect(await repo.readSnapshot()).toEqual(snapshot);
    expect(await repo.readBook("plan-test")).toEqual(emptyBook(snapshot.id));
  });

  it("reimports only the snapshot and can round-trip a bundle", async () => {
    const repo = createMemoryRepository();
    const first = syntheticSnapshot();
    await importSnapshotText(repo, first.rawPayload ?? "");
    const book = emptyBook(first.id, "plan-a");
    await repo.writeBook(book);
    const broker = JSON.parse(first.rawPayload ?? "{}") as { id: string; account: { cash: number } };
    broker.id = "synthetic-snapshot-2";
    broker.account.cash = 10;
    const again = await importSnapshotText(repo, JSON.stringify(broker));
    expect(again.ok).toBe(true);
    expect((await repo.readSnapshot())?.id).toBe("synthetic-snapshot-2");
    expect((await repo.readSnapshot())?.account.cash).toBe(10);
    expect(await repo.readBook("plan-a")).toEqual(book);
    const bundleText = exportBundle((await repo.readSnapshot()) ?? first, [book], [], "plan-a");
    const other = createMemoryRepository();
    await other.writeSnapshot(first);
    const badBundle = await importBundleText(other, bundleText.slice(0, 12));
    expect(badBundle.ok).toBe(false);
    expect(await other.readSnapshot()).toEqual(first);
    const loaded = await importBundleText(other, bundleText);
    expect(loaded.ok).toBe(true);
    expect((await other.readSnapshot())?.account.cash).toBe(10);
    expect(await other.readBook("plan-a")).toEqual(book);
  });

  it("opens three independent IndexedDB stores", async () => {
    const created: string[] = [];
    const rows = new Map<string, Map<unknown, unknown>>();
    class Request {
      result: unknown;
      error: Error | null = null;
      onsuccess: (() => void) | null = null;
      onerror: (() => void) | null = null;
      constructor(result: unknown) {
        this.result = result;
        queueMicrotask(() => this.onsuccess?.());
      }
    }
    const fakeDb = {
      objectStoreNames: { contains: (name: string) => rows.has(name) },
      createObjectStore: (name: string) => {
        created.push(name);
        rows.set(name, new Map());
      },
      transaction: (names: string | string[]) => {
        const list = Array.isArray(names) ? names : [names];
        const tx = {
          objectStore: (name: string) => ({
            get: (key: unknown) => new Request(rows.get(name)?.get(key)),
            getAll: () => new Request(Array.from(rows.get(name)?.values() ?? [])),
            put: (value: unknown, key: unknown) => {
              rows.get(name)?.set(key, value);
              return new Request(key);
            },
            delete: (key: unknown) => {
              rows.get(name)?.delete(key);
              return new Request(undefined);
            },
            clear: () => {
              rows.get(name)?.clear();
              return new Request(undefined);
            },
          }),
          _oncomplete: null as (() => void) | null,
          onerror: null as (() => void) | null,
          onabort: null as (() => void) | null,
          error: null,
          set oncomplete(fn: (() => void) | null) {
            this._oncomplete = fn;
            queueMicrotask(() => fn?.());
          },
          get oncomplete() {
            return this._oncomplete;
          },
        };
        void list;
        return tx;
      },
    };
    (globalThis as { indexedDB?: unknown }).indexedDB = {
      open: () => {
        const request = {
          result: fakeDb,
          onsuccess: null as (() => void) | null,
          onerror: null as (() => void) | null,
          onupgradeneeded: null as (() => void) | null,
        };
        queueMicrotask(() => {
          request.onupgradeneeded?.();
          request.onsuccess?.();
        });
        return request;
      },
    };
    upgradePortfolioDb(fakeDb as unknown as IDBDatabase);
    const { createIndexedDbRepository } = await import("../storage");
    const repo = createIndexedDbRepository();
    const snapshot = syntheticSnapshot();
    await repo.writeSnapshot(snapshot);
    await repo.writeBook(emptyBook(snapshot.id));
    expect(created).toEqual([STORE_SNAPSHOT, STORE_PLANNED, STORE_PLANS]);
    expect(await repo.readSnapshot()).toEqual(snapshot);
    await repo.clearAll();
    expect(await repo.readSnapshot()).toBeNull();
    expect(await repo.readPlans()).toEqual([]);
  });
});
