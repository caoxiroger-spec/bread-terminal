import type { ImportedSnapshot, MultiplierSource, OptionPosition, Position } from "./types";

/** 小数输入的中间态。0. 不能当成空值写回，否则输入框会被清掉。 */
export function decimalDraft(text: string): { accept: boolean; value: number | null; complete: boolean } {
  if (text.trim() === "") return { accept: true, value: null, complete: true };
  if (!/^[+-]?\d*\.?\d*(?:[eE][+-]?\d*)?$/.test(text)) return { accept: false, value: null, complete: false };
  if (text.endsWith(".") || /[eE][+-]?$/.test(text)) return { accept: true, value: null, complete: false };
  if (/^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$/.test(text)) {
    const value = Number(text);
    return Number.isFinite(value) ? { accept: true, value, complete: true } : { accept: false, value: null, complete: false };
  }
  return { accept: true, value: null, complete: false };
}

/** 离开输入框时再解析。半截的 0. 在输入过程中不能当成空值。 */
export function commitDecimal(text: string, range?: { min?: number; max?: number }): { ok: true; value: number | null } | { ok: false } {
  const trimmed = text.trim();
  if (trimmed === "") return { ok: true, value: null };
  const draft = decimalDraft(trimmed);
  let value: number | null = null;
  if (draft.complete && draft.value != null) value = draft.value;
  else if (draft.accept && /\d\.$/.test(trimmed)) {
    const head = Number(trimmed.slice(0, -1));
    if (!Number.isFinite(head)) return { ok: false };
    value = head;
  } else return { ok: false };
  if (value == null || !Number.isFinite(value)) return { ok: false };
  if (range?.min != null && value < range.min) return { ok: false };
  if (range?.max != null && value > range.max) return { ok: false };
  return { ok: true, value };
}

export function asFinite(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

export function cleanNumber(value: number | null | undefined): number | null {
  return value != null && Number.isFinite(value) ? value : null;
}

export function roundTrip(value: number, digits = 8): number {
  const factor = 10 ** digits;
  return Math.round(value * factor) / factor;
}

export interface MultiplierView {
  value: number | null;
  source: MultiplierSource;
  note: string;
}

/**
 * 期权乘数只来自快照、市值反推或用户输入。
 * 三者都没有时保持缺失，绝不填 100。
 */
export function viewMultiplier(position: OptionPosition, override: number | null): MultiplierView {
  if (override != null && Number.isFinite(override) && override > 0) {
    return { value: override, source: "user", note: "用户输入" };
  }
  if (position.multiplier != null && position.multiplier > 0 && position.multiplierSource) {
    return { value: position.multiplier, source: position.multiplierSource, note: multiplierSourceNote(position.multiplierSource) };
  }
  const mark = position.mark;
  const marketValue = position.marketValue;
  if (mark != null && marketValue != null && position.quantity !== 0 && mark * position.quantity !== 0) {
    const inferred = marketValue / (mark * position.quantity);
    if (Number.isFinite(inferred) && inferred > 0) {
      return {
        value: inferred,
        source: "inferred_from_market_value",
        note: "由市值÷(标记价×数量)推断，不是交易所标准乘数",
      };
    }
  }
  return { value: null, source: "missing", note: "乘数缺失。不会默认写成 100。" };
}

export function multiplierSourceNote(source: string): string {
  if (source === "snapshot") return "快照载明";
  if (source === "inferred_from_market_value") return "快照来源：由市值推断";
  if (source === "user") return "用户输入";
  if (source === "missing") return "乘数缺失。不会默认写成 100。";
  return `原始来源：${source}`;
}

export function signedMarketValue(position: Position): number | null {
  if (position.kind === "unrecognized") {
    return position.marketValue != null && Number.isFinite(position.marketValue) ? position.marketValue : null;
  }
  if (position.marketValue != null && Number.isFinite(position.marketValue)) return position.marketValue;
  if (position.mark == null || !Number.isFinite(position.mark)) return null;
  if (position.kind === "equity") return position.mark * position.quantity;
  const multiplier = viewMultiplier(position, null).value;
  if (multiplier == null) return null;
  return position.mark * position.quantity * multiplier;
}

export interface ResidualView {
  positionValue: number | null;
  residual: number | null;
  complete: boolean;
}

/** 净值 − 持仓净市值 − 现金。缺任何一项就不凑数，也不改现金。 */
export function reconciliationResidual(snapshot: ImportedSnapshot): ResidualView {
  const cash = snapshot.account.cash;
  const nav = snapshot.account.netLiquidation;
  let sum = 0;
  for (const position of snapshot.positions) {
    const value = signedMarketValue(position);
    if (value == null) return { positionValue: null, residual: null, complete: false };
    sum += value;
  }
  if (cash == null || nav == null) return { positionValue: sum, residual: null, complete: false };
  return { positionValue: sum, residual: nav - (sum + cash), complete: true };
}

export function formatMoney(value: number | null | undefined, currency = "USD"): string {
  if (value == null || !Number.isFinite(value)) return "未知";
  const symbol = currency === "USD" ? "$" : currency === "CNY" ? "¥" : "";
  return `${symbol}${value.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export function formatQuantity(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return "未知";
  return value.toLocaleString("en-US", { maximumFractionDigits: 4 });
}

export function formatQuoteTime(value: string | null | undefined): string {
  if (value == null || value.trim() === "") return "未知";
  return value;
}

export function formatTimestamp(value: string | null | undefined): string {
  if (value == null || value.trim() === "") return "未知";
  return value;
}

export function directionLabel(quantity: number): string {
  if (quantity > 0) return "买入/多";
  if (quantity < 0) return "卖出/空";
  return "平";
}

export function newId(prefix: string): string {
  const cryptoRef = globalThis.crypto;
  const random = cryptoRef && "randomUUID" in cryptoRef ? cryptoRef.randomUUID() : `${Date.now()}-${Math.random().toString(16).slice(2)}`;
  return `${prefix}-${random}`;
}
