import { newId } from "../money";
import type { ImportedSnapshot, NewLeg, OptionPosition, PlannedBook, ScenarioPlan, TradeFill } from "../types";

export interface IdentityChange {
  symbol: string;
  right: "call" | "put";
  strike: number;
  expiry: string;
  quantity: number;
  quoteMultiplier: number | null;
  deliverable: number | null;
}

/** 改合约身份先平掉原腿，再挂一条未填成交价的新腿。没有平仓价就不改。 */
export function replaceSnapshotContract(
  book: PlannedBook,
  position: OptionPosition,
  next: IdentityChange,
  closeFill: number | null,
  fee: number,
): { book: PlannedBook; applied: boolean; message: string } {
  const same = next.symbol === position.symbol && next.right === position.right && next.strike === position.strike && next.expiry === position.expiry;
  if (same) return { book, applied: false, message: "合约身份没有变化。" };
  if (closeFill == null) {
    return { book, applied: false, message: "未输入平仓成交价，合约身份未改。历史盈亏仍保留，不会靠改字段抹掉。" };
  }
  const edits = book.edits.filter((edit) => edit.positionId !== position.id);
  edits.push({
    positionId: position.id,
    quantity: 0,
    fillPrice: closeFill,
    fee,
    multiplierOverride: null,
    deliverableOverride: null,
  });
  const opened: NewLeg = {
    id: newId("leg"),
    kind: "option",
    assetClass: "option",
    symbol: next.symbol,
    description: `${next.symbol} 身份变更后的新腿`,
    quantity: next.quantity,
    fillPrice: null,
    fee: 0,
    right: next.right,
    strike: next.strike,
    expiry: next.expiry,
    multiplier: next.quoteMultiplier,
    deliverable: next.deliverable,
    iv: null,
  };
  const trades: TradeFill[] = [
    ...book.trades.filter((trade) => trade.positionId !== position.id),
    { id: newId("trade"), positionId: position.id, quantityBefore: position.quantity, quantityAfter: 0, fillPrice: closeFill, fee },
  ];
  return {
    book: { ...book, edits, newLegs: [...book.newLegs, opened], trades },
    applied: true,
    message: "原腿按成交假设平仓，新合约另开一腿。新腿没有成交价，需要另填，不会沿用旧权利金。",
  };
}

export type TemplateId =
  | "hold"
  | "reduce-stock"
  | "stock-to-far-call"
  | "bull-call-spread"
  | "partial-covered-call"
  | "diagonal"
  | "buyback-put"
  | "reduce-put"
  | "roll-put"
  | "protective-put";

export const TEMPLATES: Array<{ id: TemplateId; label: string }> = [
  { id: "hold", label: "保持" },
  { id: "reduce-stock", label: "减正股" },
  { id: "stock-to-far-call", label: "远期Call替正股" },
  { id: "bull-call-spread", label: "牛市Call价差" },
  { id: "partial-covered-call", label: "部分备兑Call" },
  { id: "diagonal", label: "对角价差" },
  { id: "buyback-put", label: "买回Put" },
  { id: "reduce-put", label: "减少Put" },
  { id: "roll-put", label: "滚Put" },
  { id: "protective-put", label: "保护Put" },
];

function blankOption(symbol: string, right: "call" | "put", quantity: number, description: string): NewLeg {
  return {
    id: newId("leg"),
    kind: "option",
    assetClass: "option",
    symbol,
    description,
    quantity,
    fillPrice: null,
    fee: 0,
    right,
    strike: null,
    expiry: null,
    multiplier: null,
    deliverable: null,
    iv: null,
  };
}

function equityOf(snapshot: ImportedSnapshot, symbol: string) {
  const found = snapshot.positions.find((position) => position.kind === "equity" && position.symbol === symbol);
  return found?.kind === "equity" ? found : undefined;
}

function shortPuts(snapshot: ImportedSnapshot, symbol: string) {
  return snapshot.positions.filter((position): position is Extract<typeof position, { kind: "option" }> => position.kind === "option" && position.symbol === symbol && position.right === "put" && position.quantity < 0);
}

/** 模板只生成可编辑的腿。成交价和 IV 留空，不从标记价抄可成交价。 */
export function applyTemplate(snapshot: ImportedSnapshot, book: PlannedBook, template: TemplateId, symbol: string): { book: PlannedBook; notes: string[] } {
  const notes = ["模板生成的腿仍可编辑。没有真实报价时成交价和 IV 留空，不会虚构可成交价。"];
  if (template === "hold") {
    notes.push(`${symbol} 保持现有数量，没有新增交易。`);
    return { book, notes };
  }
  const equity = equityOf(snapshot, symbol);
  if (template === "reduce-stock") {
    if (!equity) {
      notes.push(`${symbol} 没有正股，减仓未生成。`);
      return { book, notes };
    }
    const quantity = equity.quantity / 2;
    const edits = book.edits.filter((edit) => edit.positionId !== equity.id);
    edits.push({ positionId: equity.id, quantity, fillPrice: null, fee: 0, multiplierOverride: null, deliverableOverride: null });
    notes.push("正股数量减半只是草稿。成交价空着，所以调仓还不会执行。");
    return { book: { ...book, edits }, notes };
  }
  if (template === "stock-to-far-call") {
    const edits = equity ? book.edits.filter((edit) => edit.positionId !== equity.id) : book.edits.slice();
    if (equity) edits.push({ positionId: equity.id, quantity: 0, fillPrice: null, fee: 0, multiplierOverride: null, deliverableOverride: null });
    const leg = blankOption(symbol, "call", Math.max(equity?.quantity ?? 1, 1), `${symbol} 远期认购替代`);
    notes.push("正股平仓和远期认购都还没有成交价。");
    return { book: { ...book, edits, newLegs: [...book.newLegs, leg] }, notes };
  }
  if (template === "bull-call-spread") {
    const long = blankOption(symbol, "call", 1, `${symbol} 牛市价差多头`);
    const short = blankOption(symbol, "call", -1, `${symbol} 牛市价差空头`);
    notes.push("两条认购的行权价、到期日、乘数和成交价都留空。");
    return { book: { ...book, newLegs: [...book.newLegs, long, short] }, notes };
  }
  if (template === "partial-covered-call") {
    const leg = blankOption(symbol, "call", -1, `${symbol} 部分备兑认购`);
    notes.push("只生成一张空头认购草稿，不按持仓自动配成完全备兑，也不填权利金。");
    return { book: { ...book, newLegs: [...book.newLegs, leg] }, notes };
  }
  if (template === "diagonal") {
    const near = blankOption(symbol, "call", -1, `${symbol} 对角近月空头`);
    const far = blankOption(symbol, "call", 1, `${symbol} 对角远月多头`);
    notes.push("近月和远月都要手填到期日与成交价。指派近月不会自动行权远月。");
    return { book: { ...book, newLegs: [...book.newLegs, near, far] }, notes };
  }
  const puts = shortPuts(snapshot, symbol);
  if (template === "buyback-put" || template === "reduce-put" || template === "roll-put") {
    if (puts.length === 0) {
      notes.push(`${symbol} 没有空头认沽，没有虚构买回价格。`);
      return { book, notes };
    }
    const edits = book.edits.filter((edit) => !puts.some((put) => put.id === edit.positionId));
    for (const put of puts) {
      const quantity = template === "reduce-put" ? put.quantity / 2 : 0;
      edits.push({ positionId: put.id, quantity, fillPrice: null, fee: 0, multiplierOverride: null, deliverableOverride: null });
    }
    const newLegs = template === "roll-put"
      ? [...book.newLegs, blankOption(symbol, "put", puts.reduce((sum, put) => sum + put.quantity, 0), `${symbol} 滚动后的认沽`)]
      : book.newLegs;
    notes.push(template === "roll-put" ? "旧空头认沽的平仓价和新认沽的成交价都留空。" : "买回或减少的成交价留空，调仓尚未执行。");
    return { book: { ...book, edits, newLegs }, notes };
  }
  const leg = blankOption(symbol, "put", 1, `${symbol} 保护认沽`);
  notes.push("保护认沽的行权价、乘数、IV 和成交价都留空。");
  return { book: { ...book, newLegs: [...book.newLegs, leg] }, notes };
}

export function setSymbolTarget(plan: ScenarioPlan, symbol: string, targetPrice: number | null): ScenarioPlan {
  const existing = plan.underlyings.find((item) => item.symbol === symbol);
  const next = existing
    ? { ...existing, targetPrice, priceChange: null }
    : { symbol, targetPrice, priceChange: null, dividendYield: 0, referencePrice: null, expiryPrices: {} };
  return { ...plan, underlyings: [...plan.underlyings.filter((item) => item.symbol !== symbol), next], focusedSymbol: symbol };
}
