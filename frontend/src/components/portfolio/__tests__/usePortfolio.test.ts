import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, renderHook } from "@testing-library/react";
import { usePortfolio } from "@/components/portfolio/usePortfolio";
import { createMemoryRepository, setRepositoryFactory } from "@/portfolio/storage";
import type { PortfolioRepository } from "@/portfolio/storage";
import type { PlannedBook, ScenarioPlan } from "@/portfolio/types";
import { syntheticSnapshot } from "@/portfolio/synthetic";

function book(planId: string, snapshotId = "snap"): PlannedBook {
  return { schemaVersion: 1, planId, snapshotId, edits: [], newLegs: [], trades: [] };
}

function plan(id: string, name = id, snapshotId = "snap"): ScenarioPlan {
  return {
    schemaVersion: 1,
    id,
    name,
    snapshotId,
    baselineDate: "2024-01-01",
    baselineTime: "09:30",
    scenarioDate: "2024-01-02",
    scenarioTime: "16:00",
    rate: 0.05,
    underlyings: [],
    legIv: [],
    stress: [],
    focusedSymbol: null,
    pathAssumption: "linear_price_v1",
  };
}

let repo: PortfolioRepository;

beforeEach(() => {
  repo = createMemoryRepository();
  setRepositoryFactory(() => repo);
});

describe("usePortfolio persistence rollback", () => {
  it("returns false, does not throw, and restores an existing book on write failure", async () => {
    const existing = book("plan-a");
    await repo.writeBook(existing);
    // Synchronous throw: setState updaters may not have run yet.
    repo.writeBook = (() => {
      throw new Error("IndexedDB 写入失败");
    }) as PortfolioRepository["writeBook"];

    const { result } = renderHook(() => usePortfolio());
    await act(async () => { await result.current.reload(); });

    const next = { ...existing, snapshotId: "snap-2" };
    await act(async () => {
      await expect(result.current.savePlanned(next)).resolves.toBe(false);
    });

    expect(result.current.books).toEqual([existing]);
    expect(result.current.error).toBe("IndexedDB 写入失败");
  });

  it("does not overwrite a concurrent book edit when an older save fails", async () => {
    let release!: (reason?: Error) => void;
    const blocked = new Promise<void>((_, reject) => {
      release = (reason) => reject(reason ?? new Error("first write failed"));
    });
    const originalWrite = repo.writeBook.bind(repo);
    repo.writeBook = async (next) => {
      if (next.planId === "plan-a") {
        await blocked;
      }
      await originalWrite(next);
    };

    const { result } = renderHook(() => usePortfolio());
    await act(async () => { await result.current.reload(); });

    const first = book("plan-a");
    const second = book("plan-b");
    let firstSave: Promise<boolean> = Promise.resolve(true);
    await act(async () => {
      firstSave = result.current.savePlanned(first);
    });
    await act(async () => {
      await expect(result.current.savePlanned(second)).resolves.toBe(true);
    });
    await act(async () => {
      release(new Error("first write failed"));
      await expect(firstSave).resolves.toBe(false);
    });

    expect(result.current.books.map((item) => item.planId)).toEqual(["plan-b"]);
    expect(result.current.error).toBe("first write failed");
    expect(await repo.readBooks()).toEqual([second]);
  });

  it("returns false, does not throw, and restores an existing plan on write failure", async () => {
    const existing = plan("plan-a", "原方案");
    await repo.writePlan(existing);
    repo.writePlan = (() => {
      throw new Error("方案写入失败");
    }) as PortfolioRepository["writePlan"];

    const { result } = renderHook(() => usePortfolio());
    await act(async () => { await result.current.reload(); });

    const next = { ...existing, name: "新名称" };
    await act(async () => {
      await expect(result.current.savePlan(next)).resolves.toBe(false);
    });

    expect(result.current.plans).toEqual([existing]);
    expect(result.current.error).toBe("方案写入失败");
  });

  it("does not write the book or select a plan when addPlan's savePlan fails", async () => {
    const sample = syntheticSnapshot();
    await repo.writeSnapshot(sample);
    const writeBook = vi.fn(repo.writeBook.bind(repo));
    const writeActive = vi.fn(repo.writeActivePlanId.bind(repo));
    repo.writeBook = writeBook;
    repo.writeActivePlanId = writeActive;
    repo.writePlan = (() => {
      throw new Error("方案写入失败");
    }) as PortfolioRepository["writePlan"];

    const { result } = renderHook(() => usePortfolio());
    await act(async () => { await result.current.reload(); });

    await act(async () => { await result.current.addPlan(); });

    expect(writeBook).not.toHaveBeenCalled();
    expect(writeActive).not.toHaveBeenCalled();
    expect(result.current.plans).toEqual([]);
    expect(result.current.activePlanId).toBeNull();
    expect(result.current.error).toBe("方案写入失败");
    expect(result.current.notice).toBeNull();
  });

  it("does not write the copied book or select it when copyPlan's savePlan fails", async () => {
    const sample = syntheticSnapshot();
    const sourcePlan = plan("plan-a", "原方案", sample.id);
    const sourceBook = book("plan-a", sample.id);
    await repo.writeSnapshot(sample);
    await repo.writePlan(sourcePlan);
    await repo.writeBook(sourceBook);
    await repo.writeActivePlanId(sourcePlan.id);
    const writeBook = vi.fn(repo.writeBook.bind(repo));
    const writeActive = vi.fn(repo.writeActivePlanId.bind(repo));
    repo.writeBook = writeBook;
    repo.writeActivePlanId = writeActive;
    repo.writePlan = (() => {
      throw new Error("方案写入失败");
    }) as PortfolioRepository["writePlan"];

    const { result } = renderHook(() => usePortfolio());
    await act(async () => { await result.current.reload(); });

    await act(async () => { await result.current.copyPlan(sourcePlan.id); });

    expect(writeBook).not.toHaveBeenCalled();
    expect(writeActive).not.toHaveBeenCalled();
    expect(result.current.plans).toEqual([sourcePlan]);
    expect(result.current.books).toEqual([sourceBook]);
    expect(result.current.activePlanId).toBe(sourcePlan.id);
    expect(result.current.error).toBe("方案写入失败");
  });

  it("does not rewrite the plan or show success when restoreBaseline's book save fails", async () => {
    const sample = syntheticSnapshot();
    const existingPlan = plan("plan-a", "原方案", sample.id);
    const existingBook = book("plan-a", sample.id);
    await repo.writeSnapshot(sample);
    await repo.writePlan(existingPlan);
    await repo.writeBook(existingBook);
    await repo.writeActivePlanId(existingPlan.id);
    const writePlan = vi.fn(repo.writePlan.bind(repo));
    repo.writePlan = writePlan;
    repo.writeBook = (() => {
      throw new Error("IndexedDB 写入失败");
    }) as PortfolioRepository["writeBook"];

    const { result } = renderHook(() => usePortfolio());
    await act(async () => { await result.current.reload(); });

    await act(async () => { await result.current.restoreBaseline(); });

    expect(writePlan).not.toHaveBeenCalled();
    expect(result.current.books).toEqual([existingBook]);
    expect(result.current.plans).toEqual([existingPlan]);
    expect(result.current.error).toBe("IndexedDB 写入失败");
    expect(result.current.notice).toBeNull();
  });
});
