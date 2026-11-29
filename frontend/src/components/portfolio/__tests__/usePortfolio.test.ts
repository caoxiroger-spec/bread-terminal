import { beforeEach, describe, expect, it } from "vitest";
import { act, renderHook } from "@testing-library/react";
import { usePortfolio } from "@/components/portfolio/usePortfolio";
import { createMemoryRepository, setRepositoryFactory } from "@/portfolio/storage";
import type { PortfolioRepository } from "@/portfolio/storage";
import type { PlannedBook, ScenarioPlan } from "@/portfolio/types";

function book(planId: string, snapshotId = "snap"): PlannedBook {
  return { schemaVersion: 1, planId, snapshotId, edits: [], newLegs: [], trades: [] };
}

function plan(id: string, name = id): ScenarioPlan {
  return {
    schemaVersion: 1,
    id,
    name,
    snapshotId: "snap",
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
  it("rolls books back and surfaces an error when writeBook fails", async () => {
    const existing = book("plan-a");
    await repo.writeBook(existing);
    repo.writeBook = async () => {
      throw new Error("IndexedDB 写入失败");
    };

    const { result } = renderHook(() => usePortfolio());
    await act(async () => { await result.current.reload(); });

    const next = { ...existing, snapshotId: "snap-2" };
    await act(async () => {
      await expect(result.current.savePlanned(next)).rejects.toThrow("IndexedDB 写入失败");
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
    let firstSave: Promise<void> = Promise.resolve();
    await act(async () => {
      firstSave = result.current.savePlanned(first);
    });
    await act(async () => {
      await result.current.savePlanned(second);
    });
    await act(async () => {
      release(new Error("first write failed"));
      await firstSave.catch(() => undefined);
    });

    expect(result.current.books.map((item) => item.planId)).toEqual(["plan-b"]);
    expect(result.current.error).toBe("first write failed");
    expect(await repo.readBooks()).toEqual([second]);
  });

  it("rolls plans back when writePlan fails", async () => {
    const existing = plan("plan-a", "原方案");
    await repo.writePlan(existing);
    repo.writePlan = async () => {
      throw new Error("方案写入失败");
    };

    const { result } = renderHook(() => usePortfolio());
    await act(async () => { await result.current.reload(); });

    const next = { ...existing, name: "新名称" };
    await act(async () => {
      await expect(result.current.savePlan(next)).rejects.toThrow("方案写入失败");
    });

    expect(result.current.plans).toEqual([existing]);
    expect(result.current.error).toBe("方案写入失败");
  });
});
