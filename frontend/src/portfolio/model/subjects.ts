import type { ImportedSnapshot, NewLeg, OptionPosition, PlannedBook } from "../types";

export interface ListedOption {
  id: string;
  symbol: string;
  expiry: string;
  position: OptionPosition;
  /** 用户的基准 IV。情景冲击不放在这里。 */
  manualBaselineIv: number | null;
}

function optionFromNew(leg: NewLeg): OptionPosition | null {
  if (leg.kind !== "option" || leg.right == null || leg.strike == null || leg.expiry == null) return null;
  return {
    id: leg.id,
    symbol: leg.symbol,
    description: leg.description,
    currency: "USD",
    quantity: leg.quantity,
    averageCost: leg.fillPrice,
    mark: null,
    marketValue: null,
    unrealizedPnl: null,
    quoteTime: null,
    kind: "option",
    right: leg.right,
    strike: leg.strike,
    expiry: leg.expiry,
    multiplier: leg.multiplier,
    multiplierSource: leg.multiplier == null ? "missing" : "user",
    premium: leg.fillPrice,
    iv: null,
    ivSource: "unavailable",
  };
}

/** 快照期权和新腿。基准 IV 只取券商、可反推报价，或用户单独保存的基准假设。 */
export function listedOptions(snapshot: ImportedSnapshot, book: PlannedBook | null): ListedOption[] {
  const listed: ListedOption[] = [];
  for (const position of snapshot.positions) {
    if (position.kind !== "option") continue;
    const edit = book?.edits.find((item) => item.positionId === position.id);
    listed.push({
      id: position.id,
      symbol: position.symbol,
      expiry: position.expiry,
      position,
      manualBaselineIv: edit?.manualBaselineIv ?? null,
    });
  }
  for (const leg of book?.newLegs ?? []) {
    const position = optionFromNew(leg);
    if (!position || leg.expiry == null) continue;
    listed.push({
      id: leg.id,
      symbol: leg.symbol,
      expiry: leg.expiry,
      position,
      manualBaselineIv: leg.iv,
    });
  }
  return listed;
}
