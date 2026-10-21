"use client";

import { ArrowDownRight, ArrowUpRight } from "lucide-react";

interface Case {
  label: string;
  price?: number | null;
  upside?: number | null;
  color: string;
}

interface Props {
  currency?: string;
  cases: {
    bear: Case;
    base: Case;
    bull: Case;
  };
  currentPrice?: number | null;
  probabilityWeighted?: number | null;
  modelSummary?: {
    wacc?: number | null;
    terminalGrowth?: number | null;
    evEbitda?: number | null;
    fcfYield?: number | null;
    valid?: boolean;
  };
  onViewModel?: () => void;
  onExportExcel?: () => void;
}

function fmtCurrency(n?: number | null, currency = "USD") {
  if (n == null) return "--";
  return `${currency === "USD" ? "$" : currency + " "}${n.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}
function fmtPct(n?: number | null) {
  if (n == null) return "--";
  const sign = n > 0 ? "+" : "";
  return `${sign}${n.toFixed(1)}%`;
}

export default function ValuationCards({
  currency = "USD",
  cases,
  currentPrice,
  probabilityWeighted,
  modelSummary,
  onViewModel,
  onExportExcel,
}: Props) {
  const list = [cases.bear, cases.base, cases.bull];
  const baseUpside = cases.base.upside;
  const modelValid = modelSummary?.valid === true && cases.base.price != null;
  const recommendation = !modelValid
    ? "Unavailable"
    : baseUpside != null && baseUpside >= 20
      ? "Buy"
      : baseUpside != null && baseUpside >= 0
        ? "Watch"
        : "Avoid";
  const recommendationClass = recommendation === "Buy"
    ? "value-positive"
    : recommendation === "Avoid"
      ? "value-negative"
      : "text-terminal-muted";

  return (
    <div className="panel h-full flex flex-col">
      <div className="panel-header cursor-move select-none" data-drag title="按住标题栏拖动面板">
        <span>DCF Valuation (FCFF)</span>
      </div>
      <div className="p-4 flex-1 overflow-auto">
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 mb-4">
          {list.map((c) => (
            <div
              key={c.label}
              className="rounded-lg p-3 border border-terminal-border bg-terminal-bg min-w-0"
            >
              <div className="text-xxs uppercase tracking-wider text-terminal-muted mb-1">{c.label} Case</div>
              <div className="text-lg sm:text-xl font-bold truncate" style={{ color: c.color }}>
                {fmtCurrency(c.price, currency)}
              </div>
              <div className={`flex items-center gap-1 text-xs mt-1 ${c.upside == null ? "text-terminal-muted" : c.upside >= 0 ? "value-positive" : "value-negative"}`}>
                {c.upside != null && (c.upside >= 0 ? <ArrowUpRight className="w-3 h-3 flex-shrink-0" /> : <ArrowDownRight className="w-3 h-3 flex-shrink-0" />)}
                {fmtPct(c.upside)} {c.upside == null ? "" : c.upside >= 0 ? "upside" : "downside"}
              </div>
            </div>
          ))}
        </div>

        <div className="grid grid-cols-2 gap-4 text-xs mb-4">
          <div className="panel p-3">
            <div className="label-muted mb-1">Current Price</div>
            <div className="font-bold text-terminal-text">{fmtCurrency(currentPrice, currency)}</div>
          </div>
          <div className="panel p-3">
            <div className="label-muted mb-1">Upside (Base)</div>
            <div className={`font-bold ${cases.base.upside == null ? "text-terminal-muted" : cases.base.upside >= 0 ? "value-positive" : "value-negative"}`}>
              {fmtPct(cases.base.upside)}
            </div>
          </div>
        </div>

        <div className="flex items-center justify-between mb-4 p-3 rounded-lg bg-terminal-bg border border-terminal-border">
          <div>
            <div className="label-muted">Probability Weighted Value</div>
            <div className="text-base font-bold text-terminal-text">{fmtCurrency(probabilityWeighted, currency)}</div>
          </div>
          <div className="text-right">
            <div className="label-muted">Recommendation</div>
            <div className={`text-sm font-bold ${recommendationClass}`}>{recommendation}</div>
          </div>
        </div>

        <div className="grid grid-cols-2 gap-3 mb-4 text-xs">
          <div className="rounded-lg border border-terminal-border bg-terminal-bg p-3">
            <div className="label-muted mb-1">WACC / g</div>
            <div className="font-semibold text-terminal-text">
              {modelSummary?.wacc != null ? `${modelSummary.wacc.toFixed(2)}%` : "--"}
              <span className="text-terminal-muted"> / </span>
              {modelSummary?.terminalGrowth != null ? `${modelSummary.terminalGrowth.toFixed(2)}%` : "--"}
            </div>
          </div>
          <div className="rounded-lg border border-terminal-border bg-terminal-bg p-3">
            <div className="label-muted mb-1">Model Health</div>
            <div className={`font-semibold ${modelSummary?.valid === false ? "value-negative" : modelSummary?.valid === true ? "value-positive" : "text-terminal-muted"}`}>
              {modelSummary?.valid === false ? "Needs review" : modelSummary?.valid === true ? "Valid" : "Unavailable"}
            </div>
          </div>
          <div className="rounded-lg border border-terminal-border bg-terminal-bg p-3">
            <div className="label-muted mb-1">EV / EBITDA</div>
            <div className="font-semibold text-terminal-text">
              {modelSummary?.evEbitda != null ? `${modelSummary.evEbitda.toFixed(2)}x` : "--"}
            </div>
          </div>
          <div className="rounded-lg border border-terminal-border bg-terminal-bg p-3">
            <div className="label-muted mb-1">FCF Yield</div>
            <div className="font-semibold text-terminal-text">
              {modelSummary?.fcfYield != null ? `${(modelSummary.fcfYield * 100).toFixed(2)}%` : "--"}
            </div>
          </div>
        </div>

        <div className="flex gap-2">
          <button className="btn btn-primary flex-1" onClick={onViewModel}>
            View DCF Model
          </button>
          <button className="btn btn-outline flex-1" onClick={onExportExcel}>
            Export Excel
          </button>
        </div>
      </div>
    </div>
  );
}
