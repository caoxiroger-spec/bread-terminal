import { emptyBook } from "../synthetic";
import type { ImportedSnapshot, PlannedBook, ScenarioPlan } from "../types";
import { evaluate, scopedIncrement, type ChartScope } from "./evaluate";
import { baselineIv } from "./iv";
import { listedOptions } from "./subjects";
import { addCalendarMonths, optionExpiryInstant, parseEastern, yearFractionMs } from "../eastern";

export interface CurvePoint {
  shock: number;
  spot: number | null;
  baselinePnl: number | null;
  adjustedPnl: number | null;
}

export interface AccountNavPoint {
  shock: number;
  spot: number | null;
  importedNav: number | null;
  afterTradeNav: number | null;
}

export interface GridCell {
  row: string;
  column: string;
  value: number | null;
}

function withTarget(plan: ScenarioPlan, symbol: string, spot: number): ScenarioPlan {
  const next = structuredClone(plan);
  const existing = next.underlyings.find((item) => item.symbol === symbol);
  if (existing) {
    existing.targetPrice = spot;
    existing.priceChange = null;
  } else {
    next.underlyings.push({
      symbol,
      targetPrice: spot,
      priceChange: null,
      dividendYield: 0,
      referencePrice: null,
      expiryPrices: {},
    });
  }
  return next;
}

function baselineSpot(snapshot: ImportedSnapshot, plan: ScenarioPlan, symbol: string): number | null {
  const equity = snapshot.positions.find((position) => position.kind === "equity" && position.symbol === symbol && position.mark != null);
  return equity?.mark ?? plan.underlyings.find((item) => item.symbol === symbol)?.referencePrice ?? null;
}

const SHOCKS = [-0.3, -0.2, -0.1, 0, 0.1, 0.2, 0.3];

function clearScenarioIv(plan: ScenarioPlan, ids: Set<string>): ScenarioPlan {
  const next = structuredClone(plan);
  next.legIv = next.legIv.filter((item) => !ids.has(item.positionId));
  return next;
}

/** 聚焦标的的价格切片。工作簿里的新腿和基准腿用同一套基准 IV、情景 IV。这不是路径比较。 */
export function spotCurve(
  snapshot: ImportedSnapshot,
  book: PlannedBook | null,
  plan: ScenarioPlan,
  symbol: string,
  scope: ChartScope = { kind: "portfolio" },
): CurvePoint[] {
  const spot = baselineSpot(snapshot, plan, symbol);
  const planned = book ?? emptyBook(snapshot.id, plan.id);
  const ids = new Set(listedOptions(snapshot, planned).filter((item) => item.symbol === symbol).map((item) => item.id));
  return SHOCKS.map((shock) => {
    if (spot == null) return { shock, spot: null, baselinePnl: null, adjustedPnl: null };
    const target = spot * (1 + shock);
    const shocked = withTarget(plan, symbol, target);
    const priceOnly = clearScenarioIv(shocked, ids);
    return {
      shock,
      spot: target,
      baselinePnl: scopedIncrement(evaluate(snapshot, planned, priceOnly), scope),
      adjustedPnl: scopedIncrement(evaluate(snapshot, planned, shocked), scope),
    };
  });
}

export function priceIvGrid(
  snapshot: ImportedSnapshot,
  book: PlannedBook | null,
  plan: ScenarioPlan,
  symbol: string,
  scope: ChartScope = { kind: "portfolio" },
): { columns: string[]; rows: GridCell[][] } {
  const spot = baselineSpot(snapshot, plan, symbol);
  const columns = ["IV ×0.8", "IV ×1", "IV ×1.25"];
  const factors = [0.8, 1, 1.25];
  const shocks = [-0.2, -0.1, 0, 0.1, 0.2];
  const start = parseEastern(plan.baselineDate, plan.baselineTime);
  const planned = book ?? emptyBook(snapshot.id, plan.id);
  const subjects = listedOptions(snapshot, planned).filter((item) => item.symbol === symbol);
  const ids = new Set(subjects.map((item) => item.id));
  const rows = shocks.map((shock) => {
    const label = `${shock >= 0 ? "+" : ""}${(shock * 100).toFixed(0)}%`;
    return factors.map((factor, index) => {
      if (spot == null) return { row: label, column: columns[index], value: null };
      const next = withTarget(plan, symbol, spot * (1 + shock));
      next.legIv = next.legIv.filter((item) => !ids.has(item.positionId));
      if (factor !== 1) {
        for (const subject of subjects) {
          const expiry = optionExpiryInstant(subject.expiry);
          const time = start == null || expiry == null ? 0 : Math.max(0, yearFractionMs(start, expiry));
          const resolved = baselineIv({
            position: subject.position,
            manualIv: subject.manualBaselineIv,
            spot,
            rate: plan.rate,
            dividendYield: plan.underlyings.find((item) => item.symbol === symbol)?.dividendYield ?? 0,
            timeYears: time,
            spotQuoteTime: snapshot.positions.find((item) => item.kind === "equity" && item.symbol === symbol)?.quoteTime ?? null,
          });
          if (resolved.iv == null || resolved.iv <= 0) continue;
          next.legIv.push({ positionId: subject.id, iv: resolved.iv * factor, source: "manual_assumption" });
        }
      }
      return { row: label, column: columns[index], value: scopedIncrement(evaluate(snapshot, planned, next), scope) };
    });
  });
  return { columns, rows };
}

export function priceTimeGrid(
  snapshot: ImportedSnapshot,
  book: PlannedBook | null,
  plan: ScenarioPlan,
  symbol: string,
  scope: ChartScope = { kind: "portfolio" },
): { columns: string[]; rows: GridCell[][] } {
  const spot = baselineSpot(snapshot, plan, symbol);
  const horizons = [0, 1, 2, 6];
  const columns = horizons.map((month) => (month === 0 ? "现在" : `${month} 个月`));
  const shocks = [-0.2, -0.1, 0, 0.1, 0.2];
  const rows = shocks.map((shock) => {
    const label = `${shock >= 0 ? "+" : ""}${(shock * 100).toFixed(0)}%`;
    return horizons.map((month, index) => {
      if (spot == null || !plan.baselineDate) return { row: label, column: columns[index], value: null };
      const next = withTarget(plan, symbol, spot * (1 + shock));
      next.scenarioDate = addCalendarMonths(plan.baselineDate, month);
      next.scenarioTime = plan.baselineTime;
      return { row: label, column: columns[index], value: scopedIncrement(evaluate(snapshot, book ?? emptyBook(snapshot.id, plan.id), next), scope) };
    });
  });
  return { columns, rows };
}

/** 当前标的价格变化时，整户情景模拟净值的对照线。空账本是「只看已导入」，含工作簿是「假设交易之后」。这不是单标的盈亏，也不把待核对差额算进去。 */
export function accountNavCurve(
  snapshot: ImportedSnapshot,
  book: PlannedBook | null,
  plan: ScenarioPlan,
  symbol: string,
): AccountNavPoint[] {
  const spot = baselineSpot(snapshot, plan, symbol);
  const importedBook = emptyBook(snapshot.id, plan.id);
  const planned = book ?? importedBook;
  return SHOCKS.map((shock) => {
    if (spot == null) return { shock, spot: null, importedNav: null, afterTradeNav: null };
    const target = spot * (1 + shock);
    const shocked = withTarget(plan, symbol, target);
    return {
      shock,
      spot: target,
      importedNav: evaluate(snapshot, importedBook, shocked).scenarioSimulatedNav,
      afterTradeNav: evaluate(snapshot, planned, shocked).scenarioSimulatedNav,
    };
  });
}
