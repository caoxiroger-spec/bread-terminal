"use client";

import { useEffect, useRef, useState } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import { api } from "@/services/api";
import type { DCFResult, DcfDefaultAssumptions } from "@/types";
import { formatPct, formatYiUsd, formatCurrency } from "@/utils/format";
import ValuationCards from "@/components/dashboard/ValuationCards";
import {
  buildDcfBodyFromRows,
  defaultRowsFromDefaults,
  getDefaultValue,
} from "@/utils/dcf";
import AssumptionsTable, {
  type AssumptionRow,
  defaultAssumptionRows,
} from "@/components/dashboard/AssumptionsTable";

const TOP_KEYS = ["terminal_growth"];

export default function DCFPage() {
  const { ticker } = useParams<{ ticker: string }>();
  const [dcf, setDcf] = useState<DCFResult | null>(null);
  const [defaults, setDefaults] = useState<DcfDefaultAssumptions | null>(null);
  const [defaultsLoading, setDefaultsLoading] = useState(false);
  const [dcfLoading, setDcfLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [edits, setEdits] = useState<Record<string, number>>({});
  const [rows, setRows] = useState<AssumptionRow[]>(defaultAssumptionRows);
  const [waccMode, setWaccMode] = useState<"auto" | "manual">("auto");
  const [waccManualPct, setWaccManualPct] = useState<number | null>(null);
  const [calculatedBody, setCalculatedBody] = useState<ReturnType<typeof buildDcfBodyFromRows>>(null);
  const assumptionsPanel = useRef<HTMLDivElement>(null);
  const defaultsRequest = useRef(0);
  const calculationRequest = useRef(0);
  const currentTicker = useRef(ticker);
  currentTicker.current = ticker;

  const invalidateCalculation = () => {
    calculationRequest.current += 1;
    setDcf(null);
    setCalculatedBody(null);
    setDcfLoading(false);
  };

  const calculate = async (
    currentDefaults: DcfDefaultAssumptions | null = defaults,
    currentEdits: Record<string, number> = edits,
    currentRows: AssumptionRow[] = rows,
    mode: "auto" | "manual" = waccMode,
    manualPct: number | null = waccManualPct,
  ) => {
    const requestId = ++calculationRequest.current;
    const current = () => calculationRequest.current === requestId && currentTicker.current === ticker;
    setDcf(null);
    setCalculatedBody(null);
    if (!currentDefaults?.available || !currentDefaults.assumptions?.base || !ticker) {
      setError("Actual DCF inputs are unavailable for this ticker.");
      setDcfLoading(false);
      return;
    }
    setDcfLoading(true);
    setError(null);
    try {
      const overrides: Record<string, number> = {};
      for (const key of TOP_KEYS) {
        const value = currentEdits[key] ?? getDefaultValue(currentDefaults, key);
        if (value !== undefined) overrides[key] = value;
      }
      const autoWacc = currentDefaults.assumptions.base.wacc;
      if (mode === "manual") {
        if (manualPct == null || !Number.isFinite(manualPct)) {
          throw new Error("Enter a valid manual WACC before calculating.");
        }
        overrides.wacc_mode = 1;
        overrides.wacc_manual = manualPct / 100;
      } else {
        overrides.wacc_mode = 0;
        overrides.wacc = autoWacc;
      }
      const body = buildDcfBodyFromRows(ticker, currentDefaults, currentRows, overrides, currentDefaults.forecast_years ?? 5);
      if (!body) throw new Error("Actual DCF inputs are unavailable for this ticker.");
      const response = await api.post<DCFResult>("/dcf/calculate", body);
      if (current()) {
        setDcf(response);
        setCalculatedBody(body);
      }
    } catch (reason) {
      if (!current()) return;
      setDcf(null);
      setError(reason instanceof Error ? reason.message : "DCF calculation failed.");
    } finally {
      if (current()) setDcfLoading(false);
    }
  };

  const loadDefaults = async (symbol: string) => {
    const requestId = ++defaultsRequest.current;
    const current = () => defaultsRequest.current === requestId && currentTicker.current === symbol;
    invalidateCalculation();
    setDefaults(null);
    setRows([]);
    setDefaultsLoading(true);
    setDcf(null);
    setError(null);
    setEdits({});
    setWaccMode("auto");
    setWaccManualPct(null);
    try {
      const response = await api.get<DcfDefaultAssumptions>(
        `/dcf/default-assumptions?ticker=${encodeURIComponent(symbol)}`,
      );
      if (!current()) return;
      setDefaults(response);
      const available = Boolean(response.available && response.assumptions?.base);
      const nextRows = available ? defaultRowsFromDefaults(response) : [];
      setRows(nextRows);
      setWaccManualPct(response.assumptions?.base?.wacc != null ? response.assumptions.base.wacc * 100 : null);
      if (!available) {
        setError(String(response.meta?.reason ?? "Actual DCF inputs are unavailable for this ticker."));
        return;
      }
      const initialEdits: Record<string, number> = {};
      TOP_KEYS.forEach((key) => {
        const value = getDefaultValue(response, key);
        if (value !== undefined) initialEdits[key] = value;
      });
      setEdits(initialEdits);
      await calculate(response, initialEdits, nextRows, "auto", response.assumptions?.base?.wacc != null ? response.assumptions.base.wacc * 100 : null);
    } catch (reason) {
      if (!current()) return;
      setDefaults(null);
      setRows([]);
      setError(reason instanceof Error ? reason.message : "Unable to load actual DCF inputs.");
    } finally {
      if (current()) setDefaultsLoading(false);
    }
  };

  useEffect(() => {
    if (ticker) void loadDefaults(ticker);
    return () => {
      defaultsRequest.current += 1;
      calculationRequest.current += 1;
    };
    // Defaults are reloaded whenever the route ticker changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ticker]);

  if (defaultsLoading) return <div className="text-terminal-muted">Loading actual DCF inputs...</div>;

  const modelWacc = waccMode === "manual"
    ? waccManualPct
    : dcf?.wacc_detail?.wacc != null
      ? dcf.wacc_detail.wacc * 100
      : defaults?.assumptions?.base?.wacc != null
        ? defaults.assumptions.base.wacc * 100
        : null;
  const modelTerminalGrowth = edits.terminal_growth != null
    ? edits.terminal_growth * 100
    : defaults?.assumptions?.base?.tgr != null
      ? defaults.assumptions.base.tgr * 100
      : null;
  const ready = Boolean(defaults?.available && defaults.assumptions?.base);
  const currency = dcf?.currency ?? defaults?.currency ?? "USD";
  const comparablePrice = dcf?.price_comparison?.data_available === true;
  const makeCase = (key: "bear" | "base" | "bull", label: string, color: string) => ({
    label,
    price: dcf?.[key]?.intrinsic_per_share ?? null,
    upside: comparablePrice ? dcf?.[key]?.upside ?? null : null,
    color,
  });
  const exportModel = () => {
    if (!calculatedBody) return;
    const values = {
      ...Object.fromEntries(calculatedBody.assumptions.map((item) => [item.key, item.value])),
      base_revenue: calculatedBody.base_revenue,
      base_ebit: calculatedBody.base_ebit,
      base_da: calculatedBody.base_da,
      base_capex: calculatedBody.base_capex,
      base_nwc_change: calculatedBody.base_nwc_change,
      forecast_years: calculatedBody.forecast_years,
    };
    window.open(`/company/${encodeURIComponent(ticker)}/export?assumptions=${encodeURIComponent(JSON.stringify(values))}`, "_blank");
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold">DCF Model</h1>
        <Link href={`/company/${ticker}`} className="text-sm text-blue-400">Back to overview</Link>
      </div>

      {error && !dcf && <div className="panel border-amber-500/30 p-4 text-sm text-amber-300">DCF is unavailable. {error} No placeholder values were inserted.</div>}

      {dcf && calculatedBody && <ValuationCards
        currency={currency}
        cases={{ bear: makeCase("bear", "Bear", "#ff6b6b"), base: makeCase("base", "Base", "#4ea1ff"), bull: makeCase("bull", "Bull", "#39d98a") }}
        currentPrice={comparablePrice ? dcf?.price_comparison?.valuation_price ?? null : null}
        probabilityWeighted={dcf.probability_weighted_intrinsic ?? null}
        modelSummary={{
          wacc: dcf.metrics?.wacc != null ? dcf.metrics.wacc * 100 : null,
          terminalGrowth: dcf.metrics?.terminal_growth != null ? dcf.metrics.terminal_growth * 100 : null,
          evEbitda: dcf.metrics?.ev_ebitda ?? null,
          fcfYield: dcf.metrics?.fcff_yield ?? null,
          valid: dcf.checks?.dcf_valid ?? dcf.checks?.valid ?? false,
        }}
        onViewModel={() => assumptionsPanel.current?.scrollIntoView({ behavior: "smooth", block: "start" })}
        onExportExcel={exportModel}
      />}

      <div className="grid gap-6 lg:grid-cols-2">
        <div className="panel" ref={assumptionsPanel}>
          <div className="panel-header">Assumptions</div>
          <div className="space-y-4 p-4">
            <div className="rounded border border-terminal-border/60 p-3">
              <div className="mb-2 flex items-center justify-between">
                <span className="text-sm font-semibold text-terminal-text">WACC</span>
                <div className="flex gap-1">
                  {(["auto", "manual"] as const).map((mode) => <button key={mode} onClick={() => { invalidateCalculation(); setWaccMode(mode); }} disabled={!ready} className={`rounded px-2 py-0.5 text-xs transition-colors ${waccMode === mode ? "bg-terminal-accent text-white" : "bg-terminal-border/30 text-terminal-muted"} disabled:opacity-50`}>{mode === "auto" ? "Auto" : "Manual"}</button>)}
                </div>
              </div>
              {waccMode === "auto" ? (
                <p className="text-xs text-terminal-muted">Auto WACC from CAPM and capital structure: {dcf?.wacc_detail ? formatPct(dcf.wacc_detail.wacc_calculated) : modelWacc != null ? `${modelWacc.toFixed(2)}%` : "--"}</p>
              ) : (
                <div className="flex items-center gap-2">
                  <input type="number" step="0.1" value={waccManualPct ?? ""} onChange={(event) => { invalidateCalculation(); setWaccManualPct(event.target.value === "" ? null : Number(event.target.value)); }} disabled={!ready} className="w-28 rounded border border-terminal-border bg-terminal-bg px-2 py-1 text-right text-sm disabled:opacity-50" aria-label="Manual WACC percent" />
                  <span className="text-xs text-terminal-muted">%</span>
                </div>
              )}
            </div>

            <div className="flex items-center justify-between">
              <label htmlFor="dcf-terminal-growth" className="text-sm text-terminal-muted">Terminal Growth (%)</label>
              <input id="dcf-terminal-growth" inputMode="decimal" type="number" step="0.1" value={edits.terminal_growth != null ? (edits.terminal_growth * 100).toFixed(1) : ""} onChange={(event) => { invalidateCalculation(); const pct = event.target.value === "" ? NaN : Number(event.target.value); const next = { ...edits }; if (Number.isFinite(pct)) next.terminal_growth = pct / 100; else delete next.terminal_growth; setEdits(next); }} disabled={!ready} className="w-32 rounded border border-terminal-border bg-terminal-bg px-2 py-1 text-right text-sm text-terminal-text disabled:opacity-50" />
            </div>

            {ready && <AssumptionsTable rows={rows} wacc={modelWacc} terminalGrowth={modelTerminalGrowth} onRowsChange={(nextRows) => { setRows(nextRows); void calculate(defaults, edits, nextRows); }} />}

            <button onClick={() => void calculate()} disabled={dcfLoading || !ready} className="btn btn-primary w-full disabled:opacity-50">{dcfLoading ? "Calculating..." : "Recalculate DCF"}</button>
            {error && dcf && <p className="text-xs text-red-400">{error}</p>}
          </div>
        </div>

        <div className="panel">
          <div className="panel-header">DCF Bridge</div>
          <div className="p-4">
            {dcf?.bridge ? <div className="space-y-1">{dcf.bridge.map((step, index) => <div key={index} className="flex items-center justify-between rounded border border-terminal-border/50 px-3 py-1.5 text-sm"><span className="text-terminal-muted">{step.label}</span><span className="font-medium">{/share/i.test(step.label) ? formatCurrency(step.value, currency) : formatYiUsd(step.value, currency)}</span></div>)}</div> : <p className="text-terminal-muted">Data unavailable</p>}
            <div className="mt-2 px-1 text-xs text-terminal-muted">Unit: {currency}</div>
          </div>
        </div>
      </div>

      <div className="panel">
        <div className="panel-header">WACC detail</div>
        <div className="p-4">
          {dcf?.wacc_detail ? <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <WaccField label="Mode" value={dcf.wacc_detail.mode === "manual" ? "Manual" : "Auto"} />
            <WaccField label="WACC" value={formatPct(dcf.wacc_detail.wacc)} highlight={dcf.wacc_detail.is_override} />
            <WaccField label="Calculated WACC" value={formatPct(dcf.wacc_detail.wacc_calculated)} />
            <WaccField label="Equity weight" value={formatPct(dcf.wacc_detail.weight_equity)} />
            <WaccField label="Debt weight" value={formatPct(dcf.wacc_detail.weight_debt)} />
            <WaccField label="Cost of equity" value={formatPct(dcf.wacc_detail.cost_of_equity)} />
            <WaccField label="After-tax debt cost" value={formatPct(dcf.wacc_detail.cost_of_debt_after_tax)} />
            <WaccField label="Beta / ERP" value={`${dcf.wacc_detail.beta?.toFixed(2)} / ${formatPct(dcf.wacc_detail.erp)}`} />
          </div> : <p className="text-terminal-muted">Data unavailable</p>}
        </div>
      </div>
    </div>
  );
}

function WaccField({ label, value, highlight = false }: { label: string; value: string; highlight?: boolean }) {
  return <div className="rounded border border-terminal-border/50 p-2"><div className="text-xs text-terminal-muted">{label}</div><div className={`text-sm font-semibold ${highlight ? "text-amber-400" : "text-terminal-text"}`}>{value}</div></div>;
}
