import type { ImportedSnapshot, PlannedBook, ScenarioPlan } from "../types";
import { evaluate } from "./evaluate";
import { baselineIv } from "./iv";
import { addCalendarMonths, optionExpiryInstant, parseEastern, yearFractionMs } from "../eastern";

export interface CurvePoint {
  shock: number;
  spot: number | null;
  baselinePnl: number | null;
  adjustedPnl: number | null;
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

/** 聚焦标的的价格切片。其他标的保持方案里已经设置的假设。这不是路径比较。 */
export function spotCurve(snapshot: ImportedSnapshot, book: PlannedBook | null, plan: ScenarioPlan, symbol: string): CurvePoint[] {
  const spot = baselineSpot(snapshot, plan, symbol);
  const untouched: PlannedBook = {
    schemaVersion: 1,
    snapshotId: snapshot.id,
    activePlanId: plan.id,
    edits: [],
    newLegs: [],
  };
  return SHOCKS.map((shock) => {
    if (spot == null) return { shock, spot: null, baselinePnl: null, adjustedPnl: null };
    const target = spot * (1 + shock);
    const shocked = withTarget(plan, symbol, target);
    return {
      shock,
      spot: target,
      baselinePnl: evaluate(snapshot, untouched, shocked).scenarioIncrement,
      adjustedPnl: evaluate(snapshot, book, shocked).scenarioIncrement,
    };
  });
}

export function priceIvGrid(snapshot: ImportedSnapshot, book: PlannedBook | null, plan: ScenarioPlan, symbol: string): { columns: string[]; rows: GridCell[][] } {
  const spot = baselineSpot(snapshot, plan, symbol);
  const columns = ["IV ×0.8", "IV ×1", "IV ×1.25"];
  const factors = [0.8, 1, 1.25];
  const shocks = [-0.2, -0.1, 0, 0.1, 0.2];
  const start = parseEastern(plan.baselineDate, plan.baselineTime);
  const rows = shocks.map((shock) => {
    const label = `${shock >= 0 ? "+" : ""}${(shock * 100).toFixed(0)}%`;
    return factors.map((factor, index) => {
      if (spot == null) return { row: label, column: columns[index], value: null };
      const next = withTarget(plan, symbol, spot * (1 + shock));
      next.legIv = next.legIv.filter((item) => {
        const position = snapshot.positions.find((candidate) => candidate.id === item.positionId);
        return position?.symbol !== symbol;
      });
      if (factor !== 1) {
        for (const position of snapshot.positions) {
          if (position.kind !== "option" || position.symbol !== symbol) continue;
          const expiry = optionExpiryInstant(position.expiry);
          const time = start == null || expiry == null ? 0 : Math.max(0, yearFractionMs(start, expiry));
          const resolved = baselineIv({
            position,
            manualIv: null,
            spot,
            rate: plan.rate,
            dividendYield: plan.underlyings.find((item) => item.symbol === symbol)?.dividendYield ?? 0,
            timeYears: time,
            spotQuoteTime: snapshot.positions.find((item) => item.kind === "equity" && item.symbol === symbol)?.quoteTime ?? null,
          });
          if (resolved.iv == null) return { row: label, column: columns[index], value: null };
          next.legIv.push({ positionId: position.id, iv: resolved.iv * factor, source: "manual_assumption" });
        }
      }
      return { row: label, column: columns[index], value: evaluate(snapshot, book, next).scenarioIncrement };
    });
  });
  return { columns, rows };
}

export function priceTimeGrid(snapshot: ImportedSnapshot, book: PlannedBook | null, plan: ScenarioPlan, symbol: string): { columns: string[]; rows: GridCell[][] } {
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
      return { row: label, column: columns[index], value: evaluate(snapshot, book, next).scenarioIncrement };
    });
  });
  return { columns, rows };
}
