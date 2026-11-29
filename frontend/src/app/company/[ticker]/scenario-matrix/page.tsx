"use client";

import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import { api } from "@/services/api";
import type { DcfDefaultAssumptions, ScenarioMatrixResult } from "@/types";
import { buildDcfBodyFromDefaults } from "@/utils/dcf";
import { formatCurrency } from "@/utils/format";

type DimensionKey = "revenue_growth_values" | "ebit_margin_values" | "wacc_values";
type ProbabilityKey = "growth_probabilities" | "margin_probabilities" | "wacc_probabilities";

type Dimensions = {
  revenue_growth_values: number[];
  ebit_margin_values: number[];
  wacc_values: number[];
  growth_probabilities: number[];
  margin_probabilities: number[];
  wacc_probabilities: number[];
};

const defaultDimensions: Dimensions = {
  revenue_growth_values: [0.03, 0.08, 0.15],
  ebit_margin_values: [0.12, 0.20, 0.30],
  wacc_values: [0.08, 0.09, 0.11],
  growth_probabilities: [0.3, 0.5, 0.2],
  margin_probabilities: [0.3, 0.5, 0.2],
  wacc_probabilities: [0.3, 0.5, 0.2],
};

function around(center: number, step: number): number[] {
  return [center - step, center, center + step].map((value) => Number(value.toFixed(4)));
}

function makeDimensions(defaults: DcfDefaultAssumptions): Dimensions {
  const base = defaults.assumptions?.base;
  if (!base) return defaultDimensions;
  const minimumWacc = Math.max(base.tgr + 0.01, 0.02);
  const wacc = around(Math.max(base.wacc, minimumWacc), 0.02).map((value) => Math.max(value, minimumWacc));
  return {
    revenue_growth_values: around(base.growth, 0.05),
    ebit_margin_values: around(base.margin, 0.08),
    wacc_values: wacc,
    growth_probabilities: [0.3, 0.5, 0.2],
    margin_probabilities: [0.3, 0.5, 0.2],
    wacc_probabilities: [0.3, 0.5, 0.2],
  };
}

function pct(value: number): string {
  return `${(value * 100).toFixed(1)}%`;
}

export default function ScenarioMatrixPage() {
  const { ticker } = useParams<{ ticker: string }>();
  const [defaults, setDefaults] = useState<DcfDefaultAssumptions | null>(null);
  const [dimensions, setDimensions] = useState<Dimensions>(defaultDimensions);
  const [result, setResult] = useState<ScenarioMatrixResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const currencyText = (value?: number | null) => formatCurrency(value, defaults?.currency);

  useEffect(() => {
    if (!ticker) return;
    setLoading(true);
    setError(null);
    api
      .get<DcfDefaultAssumptions>(`/dcf/default-assumptions?ticker=${encodeURIComponent(ticker)}`)
      .then((response) => {
        setDefaults(response);
        if (response.available && response.assumptions?.base) {
          setDimensions(makeDimensions(response));
        } else {
          setResult(null);
          setError(String(response.meta?.reason ?? "Actual DCF inputs are unavailable."));
        }
      })
      .catch((reason) => {
        setDefaults(null);
        setResult(null);
        setError(reason instanceof Error ? reason.message : "Unable to load actual DCF inputs.");
      })
      .finally(() => setLoading(false));
  }, [ticker]);

  const run = async () => {
    if (!ticker || !defaults?.available || !defaults.assumptions?.base) return;
    setLoading(true);
    setError(null);
    try {
      const body = buildDcfBodyFromDefaults(ticker, defaults);
      if (!body) throw new Error("Actual DCF inputs are unavailable.");
      const sums = [dimensions.growth_probabilities, dimensions.margin_probabilities, dimensions.wacc_probabilities]
        .map((values) => values.reduce((sum, value) => sum + value, 0));
      if (sums.some((sum) => sum <= 0)) throw new Error("Each probability set must have a positive total.");
      const response = await api.post<ScenarioMatrixResult>("/dcf/scenario-matrix", {
        ...body,
        ...dimensions,
      });
      setResult(response);
    } catch (reason) {
      setResult(null);
      setError(reason instanceof Error ? reason.message : "Scenario matrix calculation failed.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (defaults?.available && defaults.assumptions?.base) void run();
    // Recalculate once actual defaults arrive; manual edits use the button.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [defaults]);

  const updateDimension = (key: DimensionKey | ProbabilityKey, index: number, raw: string) => {
    const parsed = Number(raw);
    if (!Number.isFinite(parsed)) return;
    const value = key.endsWith("probabilities") ? parsed : parsed / 100;
    setDimensions((previous) => ({
      ...previous,
      [key]: previous[key].map((item, itemIndex) => itemIndex === index ? value : item),
    }));
  };

  const ready = Boolean(defaults?.available && defaults.assumptions?.base);

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold">Scenario Matrix</h1>
        <Link href={`/company/${ticker}`} className="text-sm text-blue-400">Back to overview</Link>
      </div>
      <p className="text-sm text-terminal-muted">Scan Revenue Growth, EBIT Margin, and WACC together using the selected company&apos;s actual DCF base inputs.</p>

      {!loading && error && (
        <div className="panel border-amber-500/30 p-5 text-sm text-amber-300">
          Scenario matrix is unavailable. {error} No placeholder values were inserted.
        </div>
      )}

      <div className="panel">
        <div className="panel-header">Dimensions and probabilities</div>
        <div className="grid grid-cols-1 gap-4 p-4 md:grid-cols-3">
          {([
            ["revenue_growth_values", "growth_probabilities", "Revenue Growth"],
            ["ebit_margin_values", "margin_probabilities", "EBIT Margin"],
            ["wacc_values", "wacc_probabilities", "WACC"],
          ] as Array<[DimensionKey, ProbabilityKey, string]>).map(([valueKey, probabilityKey, label]) => (
            <div key={valueKey} className="rounded border border-terminal-border p-3">
              <div className="mb-2 text-sm font-semibold">{label}</div>
              <div className="space-y-2">
                {[0, 1, 2].map((index) => (
                  <div key={index} className="phone-scenario-entry flex items-center gap-2 text-xs">
                    <span className="w-12 text-terminal-muted">{["Low", "Base", "High"][index]}</span>
                    <input
                      type="number"
                      step="0.1"
                      value={(dimensions[valueKey][index] * 100).toFixed(1)}
                      onChange={(event) => updateDimension(valueKey, index, event.target.value)}
                      disabled={!ready}
                      className="w-24 rounded border border-terminal-border bg-terminal-bg px-2 py-1 text-sm disabled:opacity-50"
                      aria-label={`${label} ${["low", "base", "high"][index]}`}
                    />
                    <span className="text-terminal-muted">%</span>
                    <input
                      type="number"
                      step="0.05"
                      min={0}
                      max={1}
                      value={dimensions[probabilityKey][index]}
                      onChange={(event) => updateDimension(probabilityKey, index, event.target.value)}
                      disabled={!ready}
                      className="w-20 rounded border border-terminal-border bg-terminal-bg px-2 py-1 text-sm disabled:opacity-50"
                      aria-label={`${label} ${["low", "base", "high"][index]} probability`}
                    />
                    <span className="text-terminal-muted">prob.</span>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
        <div className="px-4 pb-4">
          <button onClick={() => void run()} disabled={loading || !ready} className="btn btn-primary disabled:opacity-50">
            {loading ? "Calculating..." : "Recalculate matrix"}
          </button>
        </div>
      </div>

      {result && (
        <>
          <div className="grid grid-cols-2 gap-4 md:grid-cols-6">
            <Stat label="Combinations" value={String(result.total_combinations)} />
            <Stat label="Minimum" value={result.stats?.min !== undefined ? currencyText(result.stats.min) : "--"} />
            <Stat label="P25" value={result.stats?.p25 !== undefined ? currencyText(result.stats.p25) : "--"} />
            <Stat label="Median" value={result.stats?.median !== undefined ? currencyText(result.stats.median) : "--"} />
            <Stat label="P75" value={result.stats?.p75 !== undefined ? currencyText(result.stats.p75) : "--"} />
            <Stat label="Maximum" value={result.stats?.max !== undefined ? currencyText(result.stats.max) : "--"} />
          </div>

          {result.probability_weighted_intrinsic && (
            <div className="panel">
              <div className="panel-header">Probability-weighted intrinsic value</div>
              <div className="p-4">
                <div className="text-3xl font-bold text-terminal-accent">{currencyText(result.probability_weighted_intrinsic.value)}</div>
                <div className="mt-3 grid grid-cols-1 gap-2 md:grid-cols-3">
                  {Object.entries(result.probability_weighted_intrinsic.weights).map(([key, weight]) => (
                    <div key={key} className="rounded border border-terminal-border/50 p-2 text-xs">
                      <div className="mb-1 font-semibold">{key}</div>
                      {weight.values.map((value, index) => (
                        <div key={index} className="flex justify-between"><span>{pct(value)}</span><span className="text-terminal-muted">{(weight.probabilities[index] * 100).toFixed(0)}%</span></div>
                      ))}
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}

          <MatrixHeatmap result={result} currency={defaults?.currency} />
        </>
      )}
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return <div className="panel"><div className="panel-header">{label}</div><div className="p-4 text-xl font-bold text-terminal-text">{value}</div></div>;
}

function MatrixHeatmap({ result, currency }: { result: ScenarioMatrixResult; currency?: string }) {
  const growthValues = result.dimensions.revenue_growth ?? [];
  const marginValues = result.dimensions.ebit_margin ?? [];
  const waccValues = result.dimensions.wacc ?? [];
  const baseWacc = waccValues[Math.floor(waccValues.length / 2)];
  const values = result.combinations.filter((combination) => Math.abs(combination.wacc - baseWacc) < 1e-9);
  const cells: Record<string, Record<string, number>> = {};
  let min = Infinity;
  let max = -Infinity;
  values.forEach((combination) => {
    if (combination.intrinsic_per_share == null) return;
    cells[combination.ebit_margin] = cells[combination.ebit_margin] || {};
    cells[combination.ebit_margin][combination.revenue_growth] = combination.intrinsic_per_share;
    min = Math.min(min, combination.intrinsic_per_share);
    max = Math.max(max, combination.intrinsic_per_share);
  });

  return (
    <div className="panel overflow-x-auto">
      <div className="panel-header">Intrinsic value per share: EBIT Margin x Revenue Growth at WACC {pct(baseWacc)}</div>
      <p className="phone-matrix-hint">左右滑动查看增长率与利润率的全部组合；当前固定中间 WACC。</p><div className="phone-matrix-scroll" role="region" aria-label="情景估值矩阵" tabIndex={0}><table className="phone-matrix-table w-full text-sm">
        <thead><tr className="border-b border-terminal-border"><th className="px-3 py-2 text-left text-terminal-muted">EBIT Margin / Growth</th>{growthValues.map((value) => <th key={value} className="px-3 py-2 text-right">{pct(value)}</th>)}</tr></thead>
        <tbody>
          {marginValues.map((margin) => <tr key={margin} className="border-b border-terminal-border/50 last:border-0"><td className="px-3 py-2 font-medium text-terminal-muted">{pct(margin)}</td>{growthValues.map((growth) => { const value = cells[margin]?.[growth]; return <td key={growth} className="px-3 py-2 text-right" style={{ backgroundColor: value !== undefined ? matrixColor(value, min, max) : "transparent" }}>{value !== undefined ? formatCurrency(value, currency) : "--"}</td>; })}</tr>)}
        </tbody>
      </table></div>
    </div>
  );
}

function matrixColor(value: number, min: number, max: number): string {
  if (!Number.isFinite(min) || !Number.isFinite(max) || min === max) return "rgba(59,130,246,0.15)";
  const ratio = (value - min) / (max - min);
  if (ratio >= 0.75) return "rgba(34,197,94,0.35)";
  if (ratio >= 0.5) return "rgba(34,197,94,0.2)";
  if (ratio >= 0.25) return "rgba(245,158,11,0.2)";
  return "rgba(239,68,68,0.35)";
}
