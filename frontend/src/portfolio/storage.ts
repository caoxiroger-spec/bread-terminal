import type { ImportedSnapshot, PlannedBook, PlannerBundle, ScenarioPlan, TradeFill } from "./types";
import { validateBundleJson, validateSnapshotJson, type Validation } from "./validate";

export const DB_NAME = "bread-terminal-portfolio";
export const DB_VERSION = 2;
export const STORE_SNAPSHOT = "snapshot";
export const STORE_PLANNED = "plannedPortfolio";
export const STORE_PLANS = "scenarioPlans";

const SNAPSHOT_KEY = "current";
const ACTIVE_KEY = "__active__";
const LEGACY_BOOK_KEY = "current";
const LEGACY_ARCHIVE_KEY = "legacy-current";
export const UNTRACEABLE_RAW_NOTE = "原始文本不可追溯。结构化字段来自旧版本已保存的记录，不是逐字恢复。";

const RESERVED_BOOK_KEYS = new Set([LEGACY_BOOK_KEY, LEGACY_ARCHIVE_KEY, ACTIVE_KEY]);

export interface PortfolioRepository {
  readSnapshot(): Promise<ImportedSnapshot | null>;
  writeSnapshot(snapshot: ImportedSnapshot): Promise<void>;
  readBooks(): Promise<PlannedBook[]>;
  readBook(planId: string): Promise<PlannedBook | null>;
  writeBook(book: PlannedBook): Promise<void>;
  deleteBook(planId: string): Promise<void>;
  readActivePlanId(): Promise<string | null>;
  writeActivePlanId(id: string | null): Promise<void>;
  readPlans(): Promise<ScenarioPlan[]>;
  writePlan(plan: ScenarioPlan): Promise<void>;
  deletePlan(id: string): Promise<void>;
  replaceAll(bundle: PlannerBundle): Promise<void>;
  clearAll(): Promise<void>;
}

function clone<T>(value: T): T {
  return structuredClone(value);
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** 把旧的单份 current 调仓复制成某个方案自己的仓位，不删除原文。 */
export function migrateLegacyBook(value: unknown): PlannedBook | null {
  if (!isRecord(value) || !Array.isArray(value.edits) || typeof value.snapshotId !== "string") return null;
  if (typeof value.planId === "string" && value.planId) {
    return {
      schemaVersion: 1,
      planId: value.planId,
      snapshotId: value.snapshotId,
      edits: value.edits as PlannedBook["edits"],
      newLegs: Array.isArray(value.newLegs) ? value.newLegs as PlannedBook["newLegs"] : [],
      trades: Array.isArray(value.trades) ? value.trades as TradeFill[] : [],
    };
  }
  const planId = typeof value.activePlanId === "string" && value.activePlanId ? value.activePlanId : "legacy-plan";
  return {
    schemaVersion: 1,
    planId,
    snapshotId: value.snapshotId,
    edits: value.edits as PlannedBook["edits"],
    newLegs: Array.isArray(value.newLegs) ? value.newLegs as PlannedBook["newLegs"] : [],
    trades: Array.isArray(value.trades) ? value.trades as TradeFill[] : [],
  };
}

export function normalizeStoredSnapshot(value: unknown): ImportedSnapshot | null {
  if (!isRecord(value) || value.recordType !== "broker-snapshot") return null;
  if (typeof value.rawPayload === "string" && Array.isArray(value.warnings)) return value as unknown as ImportedSnapshot;
  const traceable = typeof value.rawPayload === "string";
  const warnings = Array.isArray(value.warnings) ? value.warnings.filter((item): item is string => typeof item === "string") : [];
  const account = isRecord(value.account) ? { ...value.account } : {};
  const numberLiterals = isRecord(account.numberLiterals) ? { ...account.numberLiterals } : {};
  const unparsed = isRecord(account.unparsed) ? { ...account.unparsed } : {};
  for (const field of ["netLiquidation", "cash", "buyingPower", "availableFunds", "excessLiquidity", "margin", "equityWithLoanValue", "grossPositionValue", "initialMargin", "maintenanceMargin", "dividends", "leverage"]) {
    const raw = account[field];
    if (typeof raw !== "string") continue;
    const trimmed = raw.trim();
    if (/^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$/.test(trimmed) && Number.isFinite(Number(trimmed))) {
      numberLiterals[field] = raw;
      account[field] = Number(trimmed);
    } else {
      unparsed[field] = raw;
      account[field] = null;
    }
  }
  account.numberLiterals = numberLiterals;
  account.unparsed = unparsed;
  account.extra = isRecord(account.extra) ? account.extra : {};
  return {
    ...(value as unknown as ImportedSnapshot),
    schemaVersion: 1,
    recordType: "broker-snapshot",
    id: typeof value.id === "string" ? value.id : "",
    rawPayload: traceable ? value.rawPayload as string : null,
    rawPayloadTraceable: traceable,
    migrationNote: traceable ? (typeof value.migrationNote === "string" ? value.migrationNote : undefined) : (typeof value.migrationNote === "string" ? value.migrationNote : UNTRACEABLE_RAW_NOTE),
    account: account as unknown as ImportedSnapshot["account"],
    positions: Array.isArray(value.positions) ? value.positions as ImportedSnapshot["positions"] : [],
    warnings,
  };
}

/** 幂等迁移。已有方案键和 __active__ 不被旧 current 覆盖，原始记录只归档不删除。 */
export function migrateV1Records(transaction: IDBTransaction): void {
  if (transaction.db.objectStoreNames.contains(STORE_SNAPSHOT)) {
    const snapshots = transaction.objectStore(STORE_SNAPSHOT);
    const current = snapshots.get(SNAPSHOT_KEY);
    current.onsuccess = () => {
      const value = current.result as unknown;
      if (!isRecord(value)) return;
      const archived = snapshots.get(LEGACY_ARCHIVE_KEY);
      archived.onsuccess = () => {
        if (archived.result == null && typeof value.rawPayload !== "string") snapshots.put(value, LEGACY_ARCHIVE_KEY);
        if (typeof value.rawPayload === "string" && Array.isArray(value.warnings)) return;
        const normalized = normalizeStoredSnapshot(value);
        if (!normalized) return;
        snapshots.put({ ...value, ...normalized }, SNAPSHOT_KEY);
      };
    };
  }
  if (!transaction.db.objectStoreNames.contains(STORE_PLANNED)) return;
  const books = transaction.objectStore(STORE_PLANNED);
  const current = books.get(LEGACY_BOOK_KEY);
  current.onsuccess = () => {
    const legacy = current.result as unknown;
    const migrated = migrateLegacyBook(legacy);
    const archive = books.get(LEGACY_ARCHIVE_KEY);
    archive.onsuccess = () => {
      if (archive.result == null && isRecord(legacy) && typeof legacy.planId !== "string") books.put(legacy, LEGACY_ARCHIVE_KEY);
      if (!migrated || !isRecord(legacy) || typeof legacy.planId === "string") {
        return;
      }
      const existing = books.get(migrated.planId);
      existing.onsuccess = () => {
        if (existing.result == null) books.put(migrated, migrated.planId);
        const active = books.get(ACTIVE_KEY);
        active.onsuccess = () => {
          if (!isRecord(active.result) && typeof legacy.activePlanId === "string" && legacy.activePlanId) {
            books.put({ activePlanId: legacy.activePlanId }, ACTIVE_KEY);
          }
        };
      };
    };
  };
}

export function upgradePortfolioDb(db: IDBDatabase, transaction?: IDBTransaction | null, oldVersion = 0): void {
  for (const name of [STORE_SNAPSHOT, STORE_PLANNED, STORE_PLANS]) {
    if (!db.objectStoreNames.contains(name)) db.createObjectStore(name);
  }
  if (!transaction || oldVersion < 1 || oldVersion >= DB_VERSION) return;
  migrateV1Records(transaction);
}

export function createMemoryRepository(): PortfolioRepository {
  let snapshot: ImportedSnapshot | null = null;
  let activePlanId: string | null = null;
  const books = new Map<string, PlannedBook>();
  const plans = new Map<string, ScenarioPlan>();
  return {
    async readSnapshot() {
      return snapshot ? normalizeStoredSnapshot(clone(snapshot)) : null;
    },
    async writeSnapshot(next) {
      snapshot = clone(next);
    },
    async readBooks() {
      return Array.from(books.values()).map((book) => clone(book));
    },
    async readBook(planId) {
      const book = books.get(planId);
      return book ? clone(book) : null;
    },
    async writeBook(book) {
      books.set(book.planId, clone(book));
    },
    async deleteBook(planId) {
      books.delete(planId);
    },
    async readActivePlanId() {
      return activePlanId;
    },
    async writeActivePlanId(id) {
      activePlanId = id;
    },
    async readPlans() {
      return Array.from(plans.values()).map((plan) => clone(plan));
    },
    async writePlan(plan) {
      plans.set(plan.id, clone(plan));
    },
    async deletePlan(id) {
      plans.delete(id);
      books.delete(id);
      if (activePlanId === id) activePlanId = null;
    },
    async replaceAll(bundle) {
      snapshot = clone(bundle.snapshot);
      books.clear();
      for (const book of bundle.books) books.set(book.planId, clone(book));
      plans.clear();
      for (const plan of bundle.plans) plans.set(plan.id, clone(plan));
      activePlanId = bundle.activePlanId;
    },
    async clearAll() {
      snapshot = null;
      books.clear();
      plans.clear();
      activePlanId = null;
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
  opened.onupgradeneeded = (event) => upgradePortfolioDb(opened.result, opened.transaction, event?.oldVersion ?? 0);
  return request(opened);
}

function finish(tx: IDBTransaction, db: IDBDatabase): Promise<void> {
  return new Promise((resolve, reject) => {
    const close = () => {
      if (typeof db.close === "function") db.close();
    };
    tx.oncomplete = () => {
      close();
      resolve();
    };
    tx.onerror = () => {
      close();
      reject(tx.error ?? new Error("IndexedDB 事务失败"));
    };
    tx.onabort = () => {
      close();
      reject(tx.error ?? new Error("IndexedDB 事务已中止"));
    };
  });
}

function officialBooks(keys: IDBValidKey[], values: unknown[]): PlannedBook[] {
  const books: PlannedBook[] = [];
  keys.forEach((key, index) => {
    if (typeof key !== "string" || RESERVED_BOOK_KEYS.has(key)) return;
    const value = values[index];
    if (!isRecord(value) || value.planId !== key) return;
    const book = migrateLegacyBook(value);
    if (book) books.push(book);
  });
  return books;
}

export function createIndexedDbRepository(): PortfolioRepository {
  return {
    async readSnapshot() {
      const db = await openDb();
      const tx = db.transaction(STORE_SNAPSHOT, "readonly");
      const value = await request(tx.objectStore(STORE_SNAPSHOT).get(SNAPSHOT_KEY));
      await finish(tx, db);
      return normalizeStoredSnapshot(value);
    },
    async writeSnapshot(snapshot) {
      const db = await openDb();
      const tx = db.transaction(STORE_SNAPSHOT, "readwrite");
      tx.objectStore(STORE_SNAPSHOT).put(snapshot, SNAPSHOT_KEY);
      await finish(tx, db);
    },
    async readBooks() {
      const db = await openDb();
      const tx = db.transaction(STORE_PLANNED, "readonly");
      const store = tx.objectStore(STORE_PLANNED);
      const keys = await request(store.getAllKeys());
      const values = await request(store.getAll());
      await finish(tx, db);
      return officialBooks(keys, (values as unknown[]) ?? []);
    },
    async readBook(planId) {
      const db = await openDb();
      const tx = db.transaction(STORE_PLANNED, "readonly");
      const value = await request(tx.objectStore(STORE_PLANNED).get(planId));
      await finish(tx, db);
      return migrateLegacyBook(value);
    },
    async writeBook(book) {
      const db = await openDb();
      const tx = db.transaction(STORE_PLANNED, "readwrite");
      tx.objectStore(STORE_PLANNED).put(book, book.planId);
      await finish(tx, db);
    },
    async deleteBook(planId) {
      const db = await openDb();
      const tx = db.transaction(STORE_PLANNED, "readwrite");
      tx.objectStore(STORE_PLANNED).delete(planId);
      await finish(tx, db);
    },
    async readActivePlanId() {
      const db = await openDb();
      const tx = db.transaction(STORE_PLANNED, "readonly");
      const value = await request(tx.objectStore(STORE_PLANNED).get(ACTIVE_KEY));
      await finish(tx, db);
      return isRecord(value) && typeof value.activePlanId === "string" ? value.activePlanId : null;
    },
    async writeActivePlanId(id) {
      const db = await openDb();
      const tx = db.transaction(STORE_PLANNED, "readwrite");
      if (id) tx.objectStore(STORE_PLANNED).put({ activePlanId: id }, ACTIVE_KEY);
      else tx.objectStore(STORE_PLANNED).delete(ACTIVE_KEY);
      await finish(tx, db);
    },
    async readPlans() {
      const db = await openDb();
      const tx = db.transaction(STORE_PLANS, "readonly");
      const value = await request(tx.objectStore(STORE_PLANS).getAll());
      await finish(tx, db);
      return (value as ScenarioPlan[]) ?? [];
    },
    async writePlan(plan) {
      const db = await openDb();
      const tx = db.transaction(STORE_PLANS, "readwrite");
      tx.objectStore(STORE_PLANS).put(plan, plan.id);
      await finish(tx, db);
    },
    async deletePlan(id) {
      const db = await openDb();
      const tx = db.transaction([STORE_PLANS, STORE_PLANNED], "readwrite");
      tx.objectStore(STORE_PLANS).delete(id);
      tx.objectStore(STORE_PLANNED).delete(id);
      await finish(tx, db);
    },
    async replaceAll(bundle) {
      const db = await openDb();
      const tx = db.transaction([STORE_SNAPSHOT, STORE_PLANNED, STORE_PLANS], "readwrite");
      tx.objectStore(STORE_SNAPSHOT).put(bundle.snapshot, SNAPSHOT_KEY);
      tx.objectStore(STORE_PLANNED).clear();
      for (const book of bundle.books) tx.objectStore(STORE_PLANNED).put(book, book.planId);
      if (bundle.activePlanId) tx.objectStore(STORE_PLANNED).put({ activePlanId: bundle.activePlanId }, ACTIVE_KEY);
      tx.objectStore(STORE_PLANS).clear();
      for (const plan of bundle.plans) tx.objectStore(STORE_PLANS).put(plan, plan.id);
      await finish(tx, db);
    },
    async clearAll() {
      const db = await openDb();
      const tx = db.transaction([STORE_SNAPSHOT, STORE_PLANNED, STORE_PLANS], "readwrite");
      tx.objectStore(STORE_SNAPSHOT).clear();
      tx.objectStore(STORE_PLANNED).clear();
      tx.objectStore(STORE_PLANS).clear();
      await finish(tx, db);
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
  if (typeof snapshot.rawPayload === "string") return snapshot.rawPayload;
  return JSON.stringify({
    migration: UNTRACEABLE_RAW_NOTE,
    id: snapshot.id,
    account: snapshot.account,
    positions: snapshot.positions,
  });
}

export function exportBundle(snapshot: ImportedSnapshot, books: PlannedBook[], plans: ScenarioPlan[], activePlanId: string | null): string {
  const bundle: PlannerBundle = { schemaVersion: 1, recordType: "planner-bundle", snapshot, books, plans, activePlanId };
  return JSON.stringify(bundle);
}
