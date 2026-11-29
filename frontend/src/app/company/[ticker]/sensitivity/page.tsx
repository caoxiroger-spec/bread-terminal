"use client";

import { useParams } from "next/navigation";
import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "@/services/api";
import type { SensitivityResult, DcfDefaultAssumptions } from "@/types";
import { formatCurrency } from "@/utils/format";
import { buildSensitivityAssumptionsFromDefaults, modelContext } from "@/utils/dcf";

type AxisPair = "wacc_tg" | "growth_margin";

const axisConfigs: Record<AxisPair, {
  x_axis: string;
  y_axis: string;
  label: string;
  xTitle: string;
  yTitle: string;
  format: (value: number) => string;
}> = {
  wacc_tg: {
    x_axis: "wacc",
    y_axis: "terminal_growth",
    label: "WACC x Terminal Growth",
    xTitle: "WACC",
    yTitle: "Terminal Growth",
    format: (value) => `${(value * 100).toFixed(1)}%`,
  },
  growth_margin: {
    x_axis: "revenue_growth",
    y_axis: "ebit_margin",
    label: "Revenue Growth x EBIT Margin",
    xTitle: "Revenue Growth",
    yTitle: "EBIT Margin",
    format: (value) => `${(value * 100).toFixed(1)}%`,
  },
};

function around(center: number, step: number, count = 4): number[] {
  const start = center - step * Math.floor(count / 2);
  return Array.from({ length: count }, (_, index) => Number((start + step * index).toFixed(4)));
}

function safeRanges(defaults: DcfDefaultAssumptions, axis: AxisPair) {
  const base = defaults.assumptions?.base;
  if (!base) return null;
  if (axis === "wacc_tg") {
    return {
      x_range: around(Math.max(base.wacc, 0.02), 0.01).map((value) => Math.max(0.001, value)),
      y_range: around(base.tgr, 0.005),
    };
  }
  return {
    x_range: around(base.growth, 0.03),
    y_range: around(base.margin, 0.05),
  };
}

export default function SensitivityPage() {
  const { ticker } = useParams<{ ticker: string }>();
  const [axis, setAxis] = useState<AxisPair>("wacc_tg");
  const [grid, setGrid] = useState<SensitivityResult | null>(null);
  const [defaults, setDefaults] = useState<DcfDefaultAssumptions | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!ticker) return;
    let active = true;
    setDefaults(null);
    setGrid(null);
    setLoading(true);
    setError(null);
    api
      .get<DcfDefaultAssumptions>(`/dcf/default-assumptions?ticker=${encodeURIComponent(ticker)}`)
      .then((response) => {
        if (!active) return;
        setDefaults(response);
        if (!response.available || !response.assumptions?.base) {
          setGrid(null);
          setError(String(response.meta?.reason ?? "Actual DCF inputs are unavailable."));
        }
      })
      .catch((reason) => {
        if (!active) return;
        setDefaults(null);
        setGrid(null);
        setError(reason instanceof Error ? reason.message : "Unable to load actual DCF inputs.");
      })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [ticker]);

  useEffect(() => {
    if (!defaults?.available || !defaults.assumptions?.base || !ticker) return;
    let active = true;
    const calculate = async () => {
      setLoading(true);
      setError(null);
      try {
        const config = axisConfigs[axis];
        const assumptions = buildSensitivityAssumptionsFromDefaults(defaults);
        const ranges = safeRanges(defaults, axis);
        if (!assumptions || !ranges) throw new Error("Actual DCF inputs are unavailable.");
        const response = await api.post<SensitivityResult>("/dcf/sensitivity", {
          ticker,
          ...modelContext(defaults),
          x_axis: config.x_axis,
          y_axis: config.y_axis,
          assumptions,
          ...ranges,
        });
        if (active) setGrid(response);
      } catch (reason) {
        if (!active) return;
        setGrid(null);
        setError(reason instanceof Error ? reason.message : "Sensitivity calculation failed.");
      } finally {
        if (active) setLoading(false);
      }
    };
    void calculate();
    return () => { active = false; };
  }, [ticker, axis, defaults]);

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold">Sensitivity Analysis</h1>
        <Link href={`/company/${ticker}`} className="text-sm text-blue-400">Back to overview</Link>
      </div>

      <div className="panel">
        <div className="panel-header">Sensitivity dimensions</div>
        <label className="phone-period-picker">选择敏感性维度<select aria-label="手机敏感性维度" value={axis} onChange={event=>setAxis(event.target.value as AxisPair)}>{(Object.keys(axisConfigs) as AxisPair[]).map(key=><option key={key} value={key} disabled={defaults?.model_type === "HOLDING" && key === "growth_margin"}>{axisConfigs[key].label}</option>)}</select></label>
        <div className="desktop-dimensions flex flex-wrap gap-2 p-4">
          {(Object.keys(axisConfigs) as AxisPair[]).map((key) => (
            <button
              key={key}
              disabled={defaults?.model_type === "HOLDING" && key === "growth_margin"}
              onClick={() => setAxis(key)}
              className={`rounded-md px-3 py-1.5 text-sm transition-colors ${axis === key ? "bg-terminal-accent text-white" : "bg-terminal-border/30 text-terminal-muted hover:bg-terminal-border/50"}`}
            >
              {axisConfigs[key].label}
            </button>
          ))}
        </div>
      </div>

      {loading && <p className="text-terminal-muted">Calculating...</p>}
      {!loading && error && (
        <div className="panel border-amber-500/30 p-5 text-sm text-amber-300">
          Sensitivity is unavailable. {error} No placeholder values were inserted.
        </div>
      )}
      {grid && (
        <div className="panel overflow-x-auto">
          <div className="panel-header">{axisConfigs[axis].label} to intrinsic value per share</div>
          <p className="phone-matrix-hint">左右滑动查看完整矩阵；第一列保留维度，框线标示原始基准。</p><div className="phone-matrix-scroll" role="region" aria-label="敏感性矩阵" tabIndex={0}><table className="phone-matrix-table w-full text-sm">
            <thead>
              <tr className="border-b border-terminal-border">
                <th className="px-3 py-2 text-left text-terminal-muted">{axisConfigs[axis].yTitle} / {axisConfigs[axis].xTitle}</th>
                {grid.x_values.map((value) => <th key={value} className="px-3 py-2 text-right">{axisConfigs[axis].format(value)}</th>)}
              </tr>
            </thead>
            <tbody>
              {grid.grid.map((row, rowIndex) => (
                <tr key={rowIndex} className="border-b border-terminal-border/50 last:border-0">
                  <td className="px-3 py-2 font-medium text-terminal-muted">{axisConfigs[axis].format(grid.y_values[rowIndex])}</td>
                  {row.map((value, columnIndex) => {
                    const isBase = isBaseCell(grid, rowIndex, columnIndex);
                    return (
                      <td
                        key={columnIndex}
                        className="px-3 py-2 text-right"
                        style={{ backgroundColor: heatColor(value, grid), ...(isBase ? { outline: "2px solid rgba(59,130,246,0.7)", outlineOffset: "-1px" } : {}) }}
                      >
                        <span className={isBase ? "font-bold" : ""}>{formatCurrency(value, defaults?.currency)}</span>
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table></div>
          <div className="flex flex-wrap items-center gap-6 px-4 py-3 text-xs text-terminal-muted">
            <span>Base intrinsic: {grid.base_intrinsic !== undefined ? formatCurrency(grid.base_intrinsic, defaults?.currency) : "--"}</span>
            <span>Green: undervalued versus base</span>
            <span>Amber: near base</span>
            <span>Red: overvalued versus base</span>
          </div>
        </div>
      )}
    </div>
  );
}

function isBaseCell(grid: SensitivityResult, row: number, column: number): boolean {
  return row === Math.floor(grid.y_values.length / 2) && column === Math.floor(grid.x_values.length / 2);
}

function heatColor(value: number, grid: SensitivityResult): string {
  if (grid.base_intrinsic === undefined || grid.base_intrinsic === 0) return "transparent";
  const ratio = value / grid.base_intrinsic;
  if (ratio >= 1.3) return "rgba(34,197,94,0.40)";
  if (ratio >= 1.1) return "rgba(34,197,94,0.22)";
  if (ratio >= 0.9) return "rgba(245,158,11,0.15)";
  if (ratio >= 0.7) return "rgba(239,68,68,0.22)";
  return "rgba(239,68,68,0.40)";
}
