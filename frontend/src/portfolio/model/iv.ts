import { intrinsicValue, priceEquityOption } from "./crr";
import type { IvSource, OptionPosition } from "../types";

const SKEW_MS = 15 * 60 * 1000;
const MAX_VOL = 5;

export interface IvQuote {
  iv: number | null;
  source: IvSource;
  note: string;
}

function parsedTime(value: string | null): number | null {
  if (value == null || value.trim() === "") return null;
  const parsed = Date.parse(value);
  return Number.isFinite(parsed) ? parsed : null;
}

export function inferAmericanIv(input: {
  right: "call" | "put";
  spot: number;
  strike: number;
  rate: number;
  dividendYield: number;
  timeYears: number;
  mark: number | null;
  markQuoteTime: string | null;
  spotQuoteTime: string | null;
}): { ok: true; iv: number } | { ok: false; reason: string } {
  if (input.mark == null || !Number.isFinite(input.mark)) return { ok: false, reason: "缺少报价，拒绝反推" };
  if (!(input.timeYears > 1e-8) || !(input.spot > 0) || !Number.isFinite(input.strike)) {
    return { ok: false, reason: "缺少可反推的价格或期限" };
  }
  const markTime = parsedTime(input.markQuoteTime);
  const spotTime = parsedTime(input.spotQuoteTime);
  if (markTime == null || spotTime == null) return { ok: false, reason: "报价时间未知，拒绝反推" };
  if (Math.abs(markTime - spotTime) > SKEW_MS) return { ok: false, reason: "报价时间不同步，拒绝反推" };
  const intrinsic = intrinsicValue(input.right, input.spot, input.strike);
  if (input.mark < intrinsic - 1e-8) return { ok: false, reason: "报价低于美式内在价值，拒绝反推" };
  const ceiling = priceEquityOption({
    right: input.right,
    spot: input.spot,
    strike: input.strike,
    rate: input.rate,
    dividendYield: input.dividendYield,
    volatility: MAX_VOL,
    timeYears: input.timeYears,
    steps: 80,
  }).price;
  if (input.mark > ceiling + 1e-6) return { ok: false, reason: "报价高于可计算波动率上限，拒绝反推" };
  let low = 1e-6;
  let high = MAX_VOL;
  let mid = 0.2;
  for (let i = 0; i < 50; i += 1) {
    mid = (low + high) / 2;
    const price = priceEquityOption({
      right: input.right,
      spot: input.spot,
      strike: input.strike,
      rate: input.rate,
      dividendYield: input.dividendYield,
      volatility: mid,
      timeYears: input.timeYears,
      steps: 80,
    }).price;
    if (price > input.mark) high = mid;
    else low = mid;
  }
  if (!Number.isFinite(mid) || mid <= 0) return { ok: false, reason: "反推没有得到有限 IV" };
  return { ok: true, iv: mid };
}

export function baselineIv(input: {
  position: OptionPosition | null;
  manualIv: number | null;
  spot: number | null;
  rate: number;
  dividendYield: number;
  timeYears: number;
  spotQuoteTime: string | null;
}): IvQuote {
  if (input.timeYears <= 1e-8) return { iv: null, source: "unavailable", note: "已到美东到期时点，按内在价值，不使用 IV" };
  if (input.position && input.position.ivSource === "broker" && input.position.iv != null && input.position.iv >= 0) {
    return { iv: input.position.iv, source: "broker", note: "券商" };
  }
  if (input.position && input.spot != null) {
    const inferred = inferAmericanIv({
      right: input.position.right,
      spot: input.spot,
      strike: input.position.strike,
      rate: input.rate,
      dividendYield: input.dividendYield,
      timeYears: input.timeYears,
      mark: input.position.mark,
      markQuoteTime: input.position.quoteTime,
      spotQuoteTime: input.spotQuoteTime,
    });
    if (inferred.ok) return { iv: inferred.iv, source: "inferred", note: "反推" };
    if (input.manualIv != null && input.manualIv >= 0) {
      return { iv: input.manualIv, source: "manual_assumption", note: `手动假设。${inferred.reason}` };
    }
    return { iv: null, source: "unavailable", note: inferred.reason };
  }
  if (input.manualIv != null && input.manualIv >= 0) {
    return { iv: input.manualIv, source: "manual_assumption", note: "手动假设" };
  }
  return { iv: null, source: "unavailable", note: "IV 缺失" };
}
