"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { applyPreset } from "@/portfolio/model/presets";
import { createPlan, emptyBook, syntheticSnapshot } from "@/portfolio/synthetic";
import { exportBundle, exportSnapshot, getRepository, importBundleText, importSnapshotText, type PortfolioRepository } from "@/portfolio/storage";
import type { ImportedSnapshot, PlannedBook, ScenarioPlan } from "@/portfolio/types";
import { newId } from "@/portfolio/money";

export function usePortfolio() {
  const repo = useMemo<PortfolioRepository>(() => getRepository(), []);
  const [snapshot, setSnapshot] = useState<ImportedSnapshot | null>(null);
  const [books, setBooks] = useState<PlannedBook[]>([]);
  const [plans, setPlans] = useState<ScenarioPlan[]>([]);
  const [activePlanId, setActivePlanId] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const ticket = useRef(0);
  const planned = books.find((book) => book.planId === activePlanId) ?? null;

  const reload = useCallback(async () => {
    const current = ++ticket.current;
    const [nextSnapshot, nextBooks, nextPlans, nextActive] = await Promise.all([
      repo.readSnapshot(), repo.readBooks(), repo.readPlans(), repo.readActivePlanId(),
    ]);
    if (current !== ticket.current) return;
    setSnapshot(nextSnapshot);
    setBooks(nextBooks);
    setPlans(nextPlans);
    setActivePlanId(nextActive);
    setReady(true);
  }, [repo]);

  useEffect(() => {
    let alive = true;
    void reload().catch((reason: unknown) => {
      if (!alive) return;
      setError(reason instanceof Error ? reason.message : "本机持仓读取失败");
      setReady(true);
    });
    return () => {
      alive = false;
    };
  }, [reload]);

  const importSnapshot = useCallback(async (text: string) => {
    const current = ++ticket.current;
    const result = await importSnapshotText(repo, text);
    if (current !== ticket.current) return false;
    if (!result.ok) {
      setError(result.errors.join("\n"));
      return false;
    }
    setSnapshot(result.value);
    setError(null);
    const warnings = result.value.warnings ?? [];
    setNotice(warnings.length
      ? `原始导入快照已替换。${warnings.join(" ")}`
      : "原始导入快照已替换。规划组合和已保存方案没有被这次导入覆盖。");
    return true;
  }, [repo]);

  const importBundle = useCallback(async (text: string) => {
    const current = ++ticket.current;
    const result = await importBundleText(repo, text);
    if (current !== ticket.current) return false;
    if (!result.ok) {
      setError(result.errors.join("\n"));
      return false;
    }
    setSnapshot(result.value.snapshot);
    setBooks(result.value.books);
    setPlans(result.value.plans);
    setActivePlanId(result.value.activePlanId);
    setError(null);
    setNotice("方案包已写入三份本地存储。每个方案仍使用自己的仓位。");
    return true;
  }, [repo]);

  const loadSynthetic = useCallback(async () => {
    const current = ++ticket.current;
    const sample = syntheticSnapshot();
    await repo.writeSnapshot(sample);
    if (current !== ticket.current) return;
    setSnapshot(sample);
    setReady(true);
    setError(null);
    setNotice("已载入合成示例。这不是真实账户，也没有连接券商。");
  }, [repo]);

  const savePlanned = useCallback(async (next: PlannedBook) => {
    let previous: PlannedBook | undefined;
    let existed = false;
    setBooks((current) => {
      const found = current.find((book) => book.planId === next.planId);
      existed = found !== undefined;
      previous = found;
      return found
        ? current.map((book) => book.planId === next.planId ? next : book)
        : [...current, next];
    });
    try {
      await repo.writeBook(next);
      setError(null);
    } catch (reason) {
      setBooks((current) => {
        const currentBook = current.find((book) => book.planId === next.planId);
        if (currentBook !== next) return current;
        if (existed) {
          return current.map((book) => book === next ? previous as PlannedBook : book);
        }
        return current.filter((book) => book !== next);
      });
      setError(reason instanceof Error ? reason.message : "持仓规划保存失败");
      throw reason;
    }
  }, [repo]);

  const savePlan = useCallback(async (next: ScenarioPlan) => {
    let previous: ScenarioPlan | undefined;
    let existed = false;
    setPlans((current) => {
      const found = current.find((plan) => plan.id === next.id);
      existed = found !== undefined;
      previous = found;
      return found
        ? current.map((plan) => plan.id === next.id ? next : plan)
        : [...current, next];
    });
    try {
      await repo.writePlan(next);
      setError(null);
    } catch (reason) {
      setPlans((current) => {
        const currentPlan = current.find((plan) => plan.id === next.id);
        if (currentPlan !== next) return current;
        if (existed) {
          return current.map((plan) => plan === next ? previous as ScenarioPlan : plan);
        }
        return current.filter((plan) => plan !== next);
      });
      setError(reason instanceof Error ? reason.message : "方案保存失败");
      throw reason;
    }
  }, [repo]);

  const selectPlan = useCallback(async (id: string | null) => {
    const next = id || null;
    await repo.writeActivePlanId(next);
    setActivePlanId(next);
  }, [repo]);

  const ensureWorkingPlan = useCallback(async () => {
    if (!snapshot) return;
    const storedPlans = plans.length ? plans : await repo.readPlans();
    const storedBooks = books.length ? books : await repo.readBooks();
    let active = storedPlans.find((item) => item.id === activePlanId) ?? storedPlans.find((item) => item.snapshotId === snapshot.id) ?? null;
    if (!active) {
      active = { ...createPlan(snapshot), id: `plan-${snapshot.id}` };
      await repo.writePlan(active);
      setPlans((current) => current.some((item) => item.id === active?.id) ? current : [...current, active as ScenarioPlan]);
    }
    if (!storedBooks.some((book) => book.planId === active?.id)) {
      const created = emptyBook(snapshot.id, active.id);
      await repo.writeBook(created);
      setBooks((current) => current.some((book) => book.planId === created.planId) ? current : [...current, created]);
    }
    if (activePlanId !== active.id) {
      await repo.writeActivePlanId(active.id);
      setActivePlanId(active.id);
    }
  }, [activePlanId, books, plans, repo, snapshot]);

  const addPlan = useCallback(async () => {
    if (!snapshot) return;
    const next = createPlan(snapshot, `方案 ${plans.length + 1}`);
    const book = emptyBook(snapshot.id, next.id);
    await savePlan(next);
    await savePlanned(book);
    await selectPlan(next.id);
  }, [plans.length, savePlan, savePlanned, selectPlan, snapshot]);

  const copyPlan = useCallback(async (id: string) => {
    const source = plans.find((plan) => plan.id === id);
    if (!source || !snapshot) return;
    const copyId = newId("plan");
    const next = { ...structuredClone(source), id: copyId, name: `${source.name} 副本` };
    const sourceBook = books.find((book) => book.planId === id) ?? emptyBook(snapshot.id, id);
    const book = { ...structuredClone(sourceBook), planId: copyId };
    await savePlan(next);
    await savePlanned(book);
    await selectPlan(copyId);
  }, [books, plans, savePlan, savePlanned, selectPlan, snapshot]);

  const removePlan = useCallback(async (id: string) => {
    await repo.deletePlan(id);
    const rest = plans.filter((plan) => plan.id !== id);
    setPlans(rest);
    setBooks((current) => current.filter((book) => book.planId !== id));
    if (rest[0]) await selectPlan(rest[0].id);
    else await selectPlan("");
  }, [plans, repo, selectPlan]);

  const restoreBaseline = useCallback(async () => {
    if (!snapshot || !activePlanId) return;
    const active = plans.find((plan) => plan.id === activePlanId);
    const nextBook = emptyBook(snapshot.id, activePlanId);
    await savePlanned(nextBook);
    if (active) await savePlan(applyPreset(active, "unchanged", snapshot).plan);
    setNotice("已恢复当前方案的基准调仓和价格冲击。其他方案和原始导入快照没有改动。");
  }, [activePlanId, plans, savePlan, savePlanned, snapshot]);

  const clearAll = useCallback(async () => {
    await repo.clearAll();
    setSnapshot(null);
    setBooks([]);
    setPlans([]);
    setActivePlanId(null);
    setNotice("三份本地存储都已清空。");
  }, [repo]);

  return {
    repo,
    snapshot,
    planned,
    books,
    plans,
    activePlanId,
    ready,
    error,
    notice,
    setError,
    reload,
    importSnapshot,
    importBundle,
    loadSynthetic,
    savePlanned,
    savePlan,
    selectPlan,
    ensureWorkingPlan,
    addPlan,
    copyPlan,
    removePlan,
    restoreBaseline,
    clearAll,
    exportSnapshotText: () => snapshot ? exportSnapshot(snapshot) : "",
    exportBundleText: () => snapshot ? exportBundle(snapshot, books, plans, activePlanId) : "",
  };
}
