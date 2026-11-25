import type { ImportedSnapshot, PlannedBook, PlannerBundle, ScenarioPlan } from "./types";
import { validateBundleJson, validateSnapshotJson, type Validation } from "./validate";

export const DB_NAME = "bread-terminal-portfolio";
export const DB_VERSION = 1;
export const STORE_SNAPSHOT = "snapshot";
export const STORE_PLANNED = "plannedPortfolio";
export const STORE_PLANS = "scenarioPlans";

const SNAPSHOT_KEY = "current";
const PLANNED_KEY = "current";

export interface PortfolioRepository {
  readSnapshot(): Promise<ImportedSnapshot | null>;
  writeSnapshot(snapshot: ImportedSnapshot): Promise<void>;
  readPlanned(): Promise<PlannedBook | null>;
  writePlanned(book: PlannedBook): Promise<void>;
  readPlans(): Promise<ScenarioPlan[]>;
  writePlan(plan: ScenarioPlan): Promise<void>;
  deletePlan(id: string): Promise<void>;
  replaceAll(bundle: { snapshot: ImportedSnapshot; planned: PlannedBook | null; plans: ScenarioPlan[] }): Promise<void>;
  clearAll(): Promise<void>;
}

function clone<T>(value: T): T {
  return structuredClone(value);
}

export function upgradePortfolioDb(db: IDBDatabase): void {
  for (const name of [STORE_SNAPSHOT, STORE_PLANNED, STORE_PLANS]) {
    if (!db.objectStoreNames.contains(name)) db.createObjectStore(name);
  }
}

export function createMemoryRepository(): PortfolioRepository {
  let snapshot: ImportedSnapshot | null = null;
  let planned: PlannedBook | null = null;
  const plans = new Map<string, ScenarioPlan>();
  return {
    async readSnapshot() {
      return snapshot ? clone(snapshot) : null;
    },
    async writeSnapshot(next) {
      snapshot = clone(next);
    },
    async readPlanned() {
      return planned ? clone(planned) : null;
    },
    async writePlanned(next) {
      planned = clone(next);
    },
    async readPlans() {
      return Array.from(plans.values()).map((plan) => clone(plan));
    },
    async writePlan(plan) {
      plans.set(plan.id, clone(plan));
    },
    async deletePlan(id) {
      plans.delete(id);
    },
    async replaceAll(bundle) {
      snapshot = clone(bundle.snapshot);
      planned = bundle.planned ? clone(bundle.planned) : null;
      plans.clear();
      for (const plan of bundle.plans) plans.set(plan.id, clone(plan));
    },
    async clearAll() {
      snapshot = null;
      planned = null;
      plans.clear();
    },
  };
}

function request<T>(req: IDBRequest<T>): Promise<T> {
  return new Promise((resolve, reject) => {
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error ?? new Error("IndexedDB 请求失败"));
  });
}

function openDb(): Promise<IDBDatabase> {
  if (typeof indexedDB === "undefined") return Promise.reject(new Error("当前环境没有 IndexedDB"));
  const opened = indexedDB.open(DB_NAME, DB_VERSION);
  opened.onupgradeneeded = () => upgradePortfolioDb(opened.result);
  return request(opened);
}

function finish(tx: IDBTransaction): Promise<void> {
  return new Promise((resolve, reject) => {
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error ?? new Error("IndexedDB 事务失败"));
    tx.onabort = () => reject(tx.error ?? new Error("IndexedDB 事务已中止"));
  });
}

export function createIndexedDbRepository(): PortfolioRepository {
  return {
    async readSnapshot() {
      const db = await openDb();
      const tx = db.transaction(STORE_SNAPSHOT, "readonly");
      const value = await request(tx.objectStore(STORE_SNAPSHOT).get(SNAPSHOT_KEY));
      await finish(tx);
      return (value as ImportedSnapshot | undefined) ?? null;
    },
    async writeSnapshot(snapshot) {
      const db = await openDb();
      const tx = db.transaction(STORE_SNAPSHOT, "readwrite");
      tx.objectStore(STORE_SNAPSHOT).put(snapshot, SNAPSHOT_KEY);
      await finish(tx);
    },
    async readPlanned() {
      const db = await openDb();
      const tx = db.transaction(STORE_PLANNED, "readonly");
      const value = await request(tx.objectStore(STORE_PLANNED).get(PLANNED_KEY));
      await finish(tx);
      return (value as PlannedBook | undefined) ?? null;
    },
    async writePlanned(book) {
      const db = await openDb();
      const tx = db.transaction(STORE_PLANNED, "readwrite");
      tx.objectStore(STORE_PLANNED).put(book, PLANNED_KEY);
      await finish(tx);
    },
    async readPlans() {
      const db = await openDb();
      const tx = db.transaction(STORE_PLANS, "readonly");
      const value = await request(tx.objectStore(STORE_PLANS).getAll());
      await finish(tx);
      return (value as ScenarioPlan[]) ?? [];
    },
    async writePlan(plan) {
      const db = await openDb();
      const tx = db.transaction(STORE_PLANS, "readwrite");
      tx.objectStore(STORE_PLANS).put(plan, plan.id);
      await finish(tx);
    },
    async deletePlan(id) {
      const db = await openDb();
      const tx = db.transaction(STORE_PLANS, "readwrite");
      tx.objectStore(STORE_PLANS).delete(id);
      await finish(tx);
    },
    async replaceAll(bundle) {
      const db = await openDb();
      const tx = db.transaction([STORE_SNAPSHOT, STORE_PLANNED, STORE_PLANS], "readwrite");
      tx.objectStore(STORE_SNAPSHOT).put(bundle.snapshot, SNAPSHOT_KEY);
      if (bundle.planned) tx.objectStore(STORE_PLANNED).put(bundle.planned, PLANNED_KEY);
      else tx.objectStore(STORE_PLANNED).delete(PLANNED_KEY);
      tx.objectStore(STORE_PLANS).clear();
      for (const plan of bundle.plans) tx.objectStore(STORE_PLANS).put(plan, plan.id);
      await finish(tx);
    },
    async clearAll() {
      const db = await openDb();
      const tx = db.transaction([STORE_SNAPSHOT, STORE_PLANNED, STORE_PLANS], "readwrite");
      tx.objectStore(STORE_SNAPSHOT).clear();
      tx.objectStore(STORE_PLANNED).clear();
      tx.objectStore(STORE_PLANS).clear();
      await finish(tx);
    },
  };
}

let factory: () => PortfolioRepository = createIndexedDbRepository;
let singleton: PortfolioRepository | null = null;

export function setRepositoryFactory(next: () => PortfolioRepository): void {
  factory = next;
  singleton = null;
}

export function resetRepositorySingleton(): void {
  singleton = null;
}

export function getRepository(): PortfolioRepository {
  if (!singleton) singleton = factory();
  return singleton;
}

export async function importSnapshotText(repo: PortfolioRepository, text: string): Promise<Validation<ImportedSnapshot>> {
  const validated = validateSnapshotJson(text);
  if (!validated.ok) return validated;
  await repo.writeSnapshot(validated.value);
  return validated;
}

export async function importBundleText(repo: PortfolioRepository, text: string): Promise<Validation<PlannerBundle>> {
  const validated = validateBundleJson(text);
  if (!validated.ok) return validated;
  await repo.replaceAll(validated.value);
  return validated;
}

export function exportSnapshot(snapshot: ImportedSnapshot): string {
  return JSON.stringify(snapshot, null, 2);
}

export function exportBundle(snapshot: ImportedSnapshot, planned: PlannedBook | null, plans: ScenarioPlan[]): string {
  const bundle: PlannerBundle = { schemaVersion: 1, recordType: "planner-bundle", snapshot, planned, plans };
  return JSON.stringify(bundle, null, 2);
}
