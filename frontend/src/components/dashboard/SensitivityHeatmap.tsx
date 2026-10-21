"use client";

import { Fragment } from "react";
import type { SensitivityResult } from "@/types";

interface Props {
  result?: SensitivityResult | null;
  baseWacc?: number;
  baseTgr?: number;
}

function cellColor(v: number, min: number, max: number) {
  const t = (v - min) / (max - min || 1);
  const r = Math.round(255 * (1 - t));
  const g = Math.round(255 * t);
  return `rgba(${r}, ${g}, 100, 0.35)`;
}

function nearestIndex(arr: number[], target: number) {
  if (!arr.length) return -1;
  return arr.reduce(
    (bestIdx, v, i) => (Math.abs(v - target) < Math.abs(arr[bestIdx] - target) ? i : bestIdx),
    0
  );
}

export default function SensitivityHeatmap({ result, baseWacc, baseTgr }: Props) {
  if (!result || !result.grid || result.grid.length === 0) {
    return (
      <div className="panel">
        <div className="panel-header">
          <span>DCF Sensitivity (Base Case)</span>
        </div>
        <div className="p-8 text-center text-xs text-terminal-muted">敏感性数据不可用</div>
      </div>
    );
  }

  const cols = result.x_values;
  const rows = result.y_values;
  const values = result.grid;
  const flat = values.flat();
  const min = Math.min(...flat);
  const max = Math.max(...flat);
  const highlightRow = baseTgr != null ? nearestIndex(rows, baseTgr) : -1;
  const highlightCol = baseWacc != null ? nearestIndex(cols, baseWacc) : -1;

  return (
    <div className="panel">
      <div className="panel-header">
        <span>DCF Sensitivity (Base Case) - Intrinsic Value Per Share ({result.currency ?? "USD"})</span>
      </div>
      <div className="p-4 overflow-x-auto">
        <div className="min-w-[480px]">
          <div className="grid" style={{ gridTemplateColumns: `auto repeat(${cols.length}, 1fr)` }}>
            <div className="text-xxs text-terminal-muted px-2 py-1"></div>
            {cols.map((c) => (
              <div key={c} className="text-center text-xxs text-terminal-muted px-1 py-1">
                {(c * 100).toFixed(1)}%
              </div>
            ))}
            {rows.map((r, i) => (
              <Fragment key={r}>
                <div
                  key={`r-${r}`}
                  className="text-xxs text-terminal-muted px-2 py-1 flex items-center"
                >
                  {(r * 100).toFixed(1)}%
                </div>
                {cols.map((_, j) => {
                  const v = values[i][j];
                  const isBase = i === highlightRow && j === highlightCol;
                  return (
                    <div
                      key={`${i}-${j}`}
                      className={`m-0.5 rounded text-center text-xs font-semibold py-1.5 ${
                        isBase
                          ? "ring-2 ring-terminal-accent ring-offset-1 ring-offset-terminal-panel"
                          : ""
                      }`}
                      style={{ backgroundColor: cellColor(v, min, max), color: "#e6edf3" }}
                    >
                      {Math.round(v)}
                    </div>
                  );
                })}
              </Fragment>
            ))}
          </div>
          <div className="flex items-center justify-between text-xxs text-terminal-muted mt-3">
            <div className="flex items-center gap-1">
              <span className="w-3 h-3 rounded-sm" style={{ backgroundColor: cellColor(min, min, max) }} />
              <span>Lower valuation</span>
            </div>
            <div className="flex items-center gap-1">
              <span
                className="w-3 h-3 rounded-sm"
                style={{ backgroundColor: cellColor((min + max) / 2, min, max) }}
              />
              <span>Mid-range</span>
            </div>
            <div className="flex items-center gap-1">
              <span className="w-3 h-3 rounded-sm" style={{ backgroundColor: cellColor(max, min, max) }} />
              <span>Higher valuation</span>
            </div>
          </div>
          <div className="text-center text-xxs text-terminal-muted mt-1">
            WACC → | Terminal Growth ↓
          </div>
        </div>
      </div>
    </div>
  );
}
