import { addCalendarMonths, optionExpiryInstant, parseEastern, yearFractionMs } from "../eastern";
import type { ImportedSnapshot, PlannedBook, ScenarioPlan } from "../types";
import { baselineIv } from "./iv";
import { listedOptions } from "./subjects";

export type PresetId =
  | "unchanged"
  | "price-10"
  | "price+10"
  | "price-20"
  | "price+20"
  | "price-30"
  | "price+30"
  | "months-1"
  | "months-2"
  | "months-6"
  | "months-12"
  | "iv-down"
  | "iv-up";

export const PRESETS: Array<{ id: PresetId; label: string }> = [
  { id: "unchanged", label: "不变" },
  { id: "price-10", label: "价格 -10%" },
  { id: "price+10", label: "价格 +10%" },
  { id: "price-20", label: "价格 -20%" },
  { id: "price+20", label: "价格 +20%" },
  { id: "price-30", label: "价格 -30%" },
  { id: "price+30", label: "价格 +30%" },
  { id: "months-1", label: "1 个月" },
  { id: "months-2", label: "2 个月" },
  { id: "months-6", label: "6 个月" },
  { id: "months-12", label: "12 个月" },
  { id: "iv-down", label: "IV -5点" },
  { id: "iv-up", label: "IV +5点" },
];

function priceOf(preset: PresetId): number | null {
  if (preset === "price-10") return -0.1;
  if (preset === "price+10") return 0.1;
  if (preset === "price-20") return -0.2;
  if (preset === "price+20") return 0.2;
  if (preset === "price-30") return -0.3;
  if (preset === "price+30") return 0.3;
  return null;
}

function monthsOf(preset: PresetId): number | null {
  if (preset === "months-1") return 1;
  if (preset === "months-2") return 2;
  if (preset === "months-6") return 6;
  if (preset === "months-12") return 12;
  return null;
}

function spotOf(snapshot: ImportedSnapshot, plan: ScenarioPlan, symbol: string): number | null {
  const equity = snapshot.positions.find((position) => position.kind === "equity" && position.symbol === symbol && position.mark != null);
  if (equity?.mark != null) return equity.mark;
  return plan.underlyings.find((item) => item.symbol === symbol)?.referencePrice ?? null;
}

/** 预设只改情景参数，不填写成交价，也不碰原始快照。book 用来把新腿的基准 IV 算进情景冲击。 */
export function applyPreset(plan: ScenarioPlan, preset: PresetId, snapshot: ImportedSnapshot, book: PlannedBook | null = null): { plan: ScenarioPlan; notes: string[] } {
  const notes = ["预设只生成可编辑的模拟方案，不会填写模拟成交价，也不会虚构可成交价。"];
  const next: ScenarioPlan = structuredClone(plan);
  if (preset === "unchanged") {
    next.scenarioDate = next.baselineDate;
    next.scenarioTime = next.baselineTime;
    next.underlyings = next.underlyings.map((item) => ({ ...item, targetPrice: null, priceChange: 0 }));
    next.legIv = [];
    next.stress = [];
    notes.push("价格、时间和 IV 冲击已恢复为不变。");
    return { plan: next, notes };
  }
  const shock = priceOf(preset);
  if (shock != null) {
    next.underlyings = next.underlyings.map((item) => ({ ...item, targetPrice: null, priceChange: shock }));
    notes.push("涨跌幅作用在每个标的自己的价格上。杠杆 ETF 不会按指数涨幅乘倍数。");
    return { plan: next, notes };
  }
  const months = monthsOf(preset);
  if (months != null) {
    if (!next.baselineDate) {
      notes.push("还没有模型基准日期，无法平移情景日。");
      return { plan: next, notes };
    }
    next.scenarioDate = addCalendarMonths(next.baselineDate, months);
    notes.push(`情景日改为模型基准日之后 ${months} 个月，时钟仍是美东 ${next.scenarioTime}。`);
    return { plan: next, notes };
  }
  const points = preset === "iv-down" ? -0.05 : 0.05;
  const start = parseEastern(next.baselineDate, next.baselineTime);
  next.legIv = next.legIv.filter((item) => item.source !== "manual_assumption");
  for (const subject of listedOptions(snapshot, book)) {
    const expiry = optionExpiryInstant(subject.expiry);
    const time = start == null || expiry == null ? 0 : Math.max(0, yearFractionMs(start, expiry));
    const dividend = next.underlyings.find((item) => item.symbol === subject.symbol)?.dividendYield ?? 0;
    const resolved = baselineIv({
      position: subject.position,
      manualIv: subject.manualBaselineIv,
      spot: spotOf(snapshot, next, subject.symbol),
      rate: next.rate,
      dividendYield: dividend,
      timeYears: time,
      spotQuoteTime: snapshot.positions.find((item) => item.kind === "equity" && item.symbol === subject.symbol)?.quoteTime ?? null,
    });
    if (resolved.iv == null) {
      notes.push(`${subject.symbol} ${subject.expiry} 的基准 IV 缺失，预设不虚构波动率，也不把情景冲击写回基准。`);
      continue;
    }
    const iv = resolved.iv + points;
    if (iv <= 0) {
      notes.push(`${subject.symbol} ${subject.expiry} 下调后 IV 不是正数，这条没有写入。`);
      continue;
    }
    next.legIv.push({ positionId: subject.id, iv, source: "manual_assumption" });
  }
  notes.push(points < 0 ? "IV 下调 5 个百分点，并标成手动假设。" : "IV 上调 5 个百分点，并标成手动假设。");
  return { plan: next, notes };
}
