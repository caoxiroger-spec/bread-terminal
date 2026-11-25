"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { applyPreset } from "@/portfolio/model/presets";
import { createPlan, emptyBook, syntheticSnapshot } from "@/portfolio/synthetic";
import { exportBundle, exportSnapshot, getRepository, importBundleText, importSnapshotText, type PortfolioRepository } from "@/portfolio/storage";
import type { ImportedSnapshot, PlannedBook, ScenarioPlan } from "@/portfolio/types";

export function usePortfolio() {
  const repo = useMemo<PortfolioRepository>(() => getRepository(), []);
  const [snapshot, setSnapshot] = useState<ImportedSnapshot | null>(null);
  const [planned, setPlanned] = useState<PlannedBook | null>(null);
  const [plans, setPlans] = useState<ScenarioPlan[]>([]);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const ticket = useRef(0);

  const reload = useCallback(async () => {
    const current = ++ticket.current;
    const [nextSnapshot, nextPlanned, nextPlans] = await Promise.all([repo.readSnapshot(), repo.readPlanned(), repo.readPlans()]);
    if (current !== ticket.current) return;
    setSnapshot(nextSnapshot);
    setPlanned(nextPlanned);
    setPlans(nextPlans);
    setReady(true);
  }, [repo]);

  useEffect(() => {
    let alive = true;
    void reload().then(() => {
      if (!alive) return;
    }).catch((reason: unknown) => {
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
    setNotice("原始导入快照已替换。规划组合和已保存方案没有被这次导入覆盖。");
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
    setPlanned(result.value.planned);
    setPlans(result.value.plans);
    setError(null);
    setNotice("方案包已写入三份本地存储。");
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
    setPlanned(next);
    await repo.writePlanned(next);
  }, [repo]);

  const savePlan = useCallback(async (next: ScenarioPlan) => {
    setPlans((current) => current.some((plan) => plan.id === next.id) ? current.map((plan) => plan.id === next.id ? next : plan) : [...current, next]);
    await repo.writePlan(next);
  }, [repo]);

  const selectPlan = useCallback(async (id: string) => {
    if (!snapshot) return;
    const next = { ...(planned ?? emptyBook(snapshot.id)), activePlanId: id };
    await savePlanned(next);
  }, [planned, savePlanned, snapshot]);

  const ensureWorkingPlan = useCallback(async () => {
    if (!snapshot) return;
    const storedPlans = await repo.readPlans();
    const storedPlanned = await repo.readPlanned();
    let active = storedPlans.find((item) => item.id === (planned?.activePlanId ?? storedPlanned?.activePlanId))
      ?? storedPlans.find((item) => item.snapshotId === snapshot.id)
      ?? null;
    if (!active) {
      active = { ...createPlan(snapshot), id: `plan-${snapshot.id}` };
      await repo.writePlan(active);
      setPlans((current) => current.some((item) => item.id === active?.id) ? current : [...current, active as ScenarioPlan]);
    }
    if (!planned || planned.activePlanId !== active.id) {
      const next = { ...(planned ?? emptyBook(snapshot.id)), activePlanId: active.id };
      await repo.writePlanned(next);
      setPlanned(next);
    }
  }, [planned, plans, repo, snapshot]);

  const addPlan = useCallback(async () => {
    if (!snapshot) return;
    const next = createPlan(snapshot, `方案 ${plans.length + 1}`);
    await savePlan(next);
    await selectPlan(next.id);
  }, [plans.length, savePlan, selectPlan, snapshot]);

  const removePlan = useCallback(async (id: string) => {
    await repo.deletePlan(id);
    const rest = plans.filter((plan) => plan.id !== id);
    setPlans(rest);
    if (rest[0]) await selectPlan(rest[0].id);
  }, [plans, repo, selectPlan]);

  const restoreBaseline = useCallback(async () => {
    if (!snapshot) return;
    const active = plans.find((plan) => plan.id === planned?.activePlanId) ?? plans[0] ?? null;
    const reset = active ? applyPreset(active, "unchanged", snapshot).plan : null;
    const nextBook = emptyBook(snapshot.id, reset?.id ?? null);
    await repo.writePlanned(nextBook);
    setPlanned(nextBook);
    if (reset) await savePlan(reset);
    setNotice("已恢复基准：手动调仓已清空，当前方案的价格、时间和 IV 冲击已收回。原始导入快照没有改动。");
  }, [planned?.activePlanId, plans, repo, savePlan, snapshot]);

  const clearAll = useCallback(async () => {
    await repo.clearAll();
    setSnapshot(null);
    setPlanned(null);
    setPlans([]);
    setNotice("三份本地存储都已清空。");
  }, [repo]);

  return {
    repo,
    snapshot,
    planned,
    plans,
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
    removePlan,
    restoreBaseline,
    clearAll,
    exportSnapshotText: () => snapshot ? exportSnapshot(snapshot) : "",
    exportBundleText: () => snapshot ? exportBundle(snapshot, planned, plans) : "",
  };
}
