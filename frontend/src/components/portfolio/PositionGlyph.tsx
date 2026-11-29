import type { LegResult } from "@/portfolio/model/evaluate";

export function instrumentKind(leg: Pick<LegResult, "kind" | "assetClass">): "股票" | "ETF" | "期权" {
  if (leg.kind === "option" || leg.assetClass === "option") return "期权";
  if (leg.assetClass === "etf") return "ETF";
  return "股票";
}

export function sideLabel(quantity: number): "多" | "空" | "平" {
  if (quantity > 0) return "多";
  if (quantity < 0) return "空";
  return "平";
}

export default function PositionGlyph({
  symbol,
  kind,
  assetClass,
  quantity,
  right,
}: {
  symbol: string;
  kind: "equity" | "option";
  assetClass: "stock" | "etf" | "option";
  quantity: number;
  right?: "call" | "put" | null;
}) {
  const letter = (symbol.trim().charAt(0) || "?").toUpperCase();
  const instrument = instrumentKind({ kind, assetClass });
  const side = sideLabel(quantity);
  const rightText = kind === "option" && right ? (right === "put" ? "Put" : "Call") : null;
  const label = [instrument, side, rightText].filter(Boolean).join(" ");
  const chip = instrument === "期权" ? "期" : instrument === "ETF" ? "ETF" : "股";
  return (
    <span className="pf-glyph" aria-label={label} title={label}>
      <span className="pf-glyph-badge" aria-hidden="true">{letter}</span>
      <span className="pf-glyph-marks" aria-hidden="true">
        <span className={`pf-glyph-chip ${instrument === "期权" ? "pf-glyph-opt" : "pf-glyph-eq"}`}>{chip}</span>
        <span className={`pf-glyph-chip ${side === "空" ? "pf-neg" : side === "多" ? "pf-pos" : ""}`}>{side}</span>
        {rightText ? <span className="pf-glyph-chip pf-glyph-right">{rightText}</span> : null}
      </span>
    </span>
  );
}
