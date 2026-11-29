"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { BarChart3, RefreshCw, SlidersHorizontal } from "lucide-react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api } from "@/services/api";
import { getDefaultTicker, setDefaultTicker } from "@/utils/ticker";
import { buildDcfBodyFromDefaults } from "@/utils/dcf";
import { formatCurrency } from "@/utils/format";
import type { DCFResult, DcfDefaultAssumptions } from "@/types";

const BILLION = 1e9;

type AssumptionKey =
  | "base_revenue"
  | "base_ebit"
  | "base_da"
  | "base_capex"
  | "base_nwc_change"
  | "revenue_cagr"
  | "ebit_margin"
  | "tax_rate"
  | "wacc"
  | "terminal_growth"
  | "cash"
  | "investments"
  | "debt"
  | "minority_interest"
  | "diluted_shares";

type AssumptionRow = {
  key: AssumptionKey;
  label: string;
  suffix: string;
  step: string;
  min?: number;
  max?: number;
  value: number | null;
  note: string;
};

const MODEL_RATE_KEYS = new Set<AssumptionKey>([
  "revenue_cagr",
  "ebit_margin",
  "tax_rate",
  "wacc",
  "terminal_growth",
]);

const BASE_INPUT_KEYS = new Set<AssumptionKey>([
  "base_revenue",
  "base_ebit",
  "base_da",
  "base_capex",
  "base_nwc_change",
]);

const FIELD_META: Record<AssumptionKey, Omit<AssumptionRow, "key" | "value">> = {
  base_revenue: { label: "Base revenue", suffix: "$B", step: "0.1", min: 0, note: "Latest actual trailing revenue" },
  base_ebit: { label: "Base EBIT", suffix: "$B", step: "0.1", note: "Latest actual operating income" },
  base_da: { label: "D&A", suffix: "$B", step: "0.1", min: 0, note: "Latest actual depreciation and amortization" },
  base_capex: { label: "Capex", suffix: "$B", step: "0.1", min: 0, note: "Latest actual capital expenditure" },
  base_nwc_change: { label: "NWC change", suffix: "$B", step: "0.1", note: "Latest actual working-capital investment" },
  revenue_cagr: { label: "Revenue CAGR", suffix: "%", step: "0.1", min: -100, max: 100, note: "Forecast revenue growth; edit to override" },
  ebit_margin: { label: "EBIT margin", suffix: "%", step: "0.1", min: -100, max: 100, note: "Forecast operating margin" },
  tax_rate: { label: "Tax rate", suffix: "%", step: "0.1", min: 0, max: 100, note: "Model input; verify against the latest filing" },
  wacc: { label: "WACC", suffix: "%", step: "0.1", min: 0.1, max: 100, note: "Auto WACC from market inputs; editable" },
  terminal_growth: { label: "Terminal growth", suffix: "%", step: "0.1", min: -10, max: 20, note: "Long-term growth assumption" },
  cash: { label: "Cash", suffix: "$B", step: "0.1", min: 0, note: "Latest actual cash and equivalents" },
  investments: { label: "Investments", suffix: "$B", step: "0.1", min: 0, note: "Non-operating investments, if disclosed" },
  debt: { label: "Debt", suffix: "$B", step: "0.1", min: 0, note: "Latest actual interest-bearing debt" },
  minority_interest: { label: "Minority interest", suffix: "$B", step: "0.1", min: 0, note: "Non-controlling interest adjustment" },
  diluted_shares: { label: "Diluted shares", suffix: "B", step: "0.01", min: 0, note: "Latest diluted shares outstanding" },
};

function finite(value: unknown): number | null {
  if (value == null || value === "") return null;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function displayBillion(value: number | undefined): number | null {
  return value == null || !Number.isFinite(value) ? null : value / BILLION;
}

function toAssumptionRows(defaults: DcfDefaultAssumptions | null): AssumptionRow[] {
  const base = defaults?.assumptions?.base;
  if (!defaults?.available || !base) return [];

  const balance = defaults.balance_sheet;
  const actualRows: Array<[AssumptionKey, number | null]> = [
    ["base_revenue", base.rev],
    ["base_ebit", base.ebit],
    ["base_da", base.da],
    ["base_capex", base.capex],
    ["base_nwc_change", base.nwc],
    ["revenue_cagr", base.growth * 100],
    ["ebit_margin", base.margin * 100],
    ["tax_rate", base.tax_rate == null ? null : base.tax_rate * 100],
    ["wacc", base.wacc * 100],
    ["terminal_growth", base.tgr * 100],
    ["cash", displayBillion(balance?.cash)],
    ["investments", displayBillion(balance?.investments)],
    ["debt", displayBillion(balance?.debt)],
    ["minority_interest", displayBillion(balance?.minority_interest)],
    ["diluted_shares", displayBillion(base.shares)],
  ];

  return actualRows.map(([key, value]) => ({
    key, value: finite(value), ...FIELD_META[key],
    suffix: FIELD_META[key].suffix === "$B" ? `${defaults.currency ?? "USD"} B` : FIELD_META[key].suffix,
  }));
}

function buildForecastBody(
  ticker: string,
  defaults: DcfDefaultAssumptions,
  rows: AssumptionRow[],
) {
  const baseline = new Map(toAssumptionRows(defaults).map((row) => [row.key, row.value]));
  const values = new Map<AssumptionKey, number>();
  const overrides: Record<string, number> = {};
  rows.forEach((row) => {
    if (row.value != null && Number.isFinite(row.value)) values.set(row.key, row.value);
    if (BASE_INPUT_KEYS.has(row.key) || row.value == null || !Number.isFinite(row.value) || row.value === baseline.get(row.key)) return;
    overrides[row.key] = MODEL_RATE_KEYS.has(row.key) ? row.value / 100 : row.value * BILLION;
  });

  const baseBody = buildDcfBodyFromDefaults(ticker, defaults, overrides);
  if (!baseBody) return null;
  for (const key of Array.from(BASE_INPUT_KEYS)) {
    if (!values.has(key)) throw new Error(`Enter a valid ${FIELD_META[key].label.toLowerCase()}.`);
  }
  return {
    ...baseBody,
    forecast_years: defaults.forecast_years ?? 5,
    base_revenue: (values.get("base_revenue") ?? 0) * BILLION,
    base_ebit: (values.get("base_ebit") ?? 0) * BILLION,
    base_da: (values.get("base_da") ?? 0) * BILLION,
    base_capex: (values.get("base_capex") ?? 0) * BILLION,
    base_nwc_change: (values.get("base_nwc_change") ?? 0) * BILLION,
  };
}

function fmtNumber(value: number | null | undefined, digits = 1): string {
  return value == null || !Number.isFinite(value)
    ? "--"
    : value.toLocaleString("en-US", { maximumFractionDigits: digits });
}

function fmtPct(value: number | null | undefined, digits = 1): string {
  return value == null || !Number.isFinite(value) ? "--" : `${(value * 100).toFixed(digits)}%`;
}

export default function ForecastPage() {
  const router = useRouter();
  const [ticker, setTickerState] = useState("NVDA");
  const [defaults, setDefaults] = useState<DcfDefaultAssumptions | null>(null);
  const [rows, setRows] = useState<AssumptionRow[]>([]);
  const [dcf, setDcf] = useState<DCFResult | null>(null);
  const [calculatedBody, setCalculatedBody] = useState<ReturnType<typeof buildForecastBody>>(null);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const defaultsRequest = useRef(0);
  const calculationRequest = useRef(0);
  const loadedTicker = useRef<string | null>(null);
  const currentTicker = useRef(ticker);
  currentTicker.current = ticker.trim().toUpperCase();

  useEffect(() => {
    setTickerState(getDefaultTicker());
  }, []);

  const loadDefaults = async (symbol: string) => {
    const normalized = symbol.trim().toUpperCase();
    const requestId = ++defaultsRequest.current;
    calculationRequest.current += 1;
    loadedTicker.current = null;
    const current = () => defaultsRequest.current === requestId && currentTicker.current === normalized;
    setDefaults(null);
    setRows([]);
    setLoading(false);
    setBusy(Boolean(normalized));
    setError(null);
    setDcf(null);
    setCalculatedBody(null);
    if (!normalized) return;
    try {
      const response = await api.get<DcfDefaultAssumptions>(
        `/dcf/default-assumptions?ticker=${encodeURIComponent(normalized)}`,
      );
      if (!current()) return;
      loadedTicker.current = normalized;
      setDefaults(response);
      setRows(toAssumptionRows(response));
      if (!response.available || !response.assumptions?.base) {
        setError(String(response.meta?.reason ?? "Actual financial inputs are unavailable for this ticker."));
      }
    } catch (reason) {
      if (!current()) return;
      setDefaults(null);
      setRows([]);
      setError(reason instanceof Error ? reason.message : "Unable to load actual financial inputs.");
    } finally {
      if (current()) setBusy(false);
    }
  };

  useEffect(() => {
    void loadDefaults(ticker);
    return () => {
      defaultsRequest.current += 1;
      calculationRequest.current += 1;
      loadedTicker.current = null;
    };
    // Loading is intentionally tied to the selected symbol.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ticker]);

  const runForecast = async (symbol = ticker, currentRows = rows) => {
    const normalized = symbol.trim().toUpperCase();
    if (!defaults?.available || !normalized || loadedTicker.current !== normalized) return;
    const requestId = ++calculationRequest.current;
    const defaultVersion = defaultsRequest.current;
    const current = () => calculationRequest.current === requestId
      && defaultsRequest.current === defaultVersion && currentTicker.current === normalized;
    setLoading(true);
    setError(null);
    setDcf(null);
    setCalculatedBody(null);
    try {
      const body = buildForecastBody(normalized, defaults, currentRows);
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
      if (current()) setLoading(false);
    }
  };

  useEffect(() => {
    if (defaults?.available && rows.length > 0) void runForecast(ticker, rows);
    // Recalculate after a loaded row set changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rows, defaults]);

  const currentValues = useMemo(
    () => Object.fromEntries(rows.map((row) => [row.key, row.value])) as Record<string, number | null>,
    [rows],
  );
  const revenueCagr = currentValues.revenue_cagr == null ? null : currentValues.revenue_cagr / 100;
  const ebitMargin = currentValues.ebit_margin == null ? null : currentValues.ebit_margin / 100;
  const years = useMemo(() => Array.from({ length: dcf?.forecast_years ?? 0 }, (_, index) => index + 1), [dcf]);

  const modelValues = new Map(calculatedBody?.assumptions.map((item) => [item.key, item.value]) ?? []);
  let revenue = calculatedBody ? calculatedBody.base_revenue / BILLION : 0;
  const revenueSeries = calculatedBody ? years.map((year) => {
    const growth = modelValues.get(`revenue_growth_y${year}`) ?? modelValues.get("revenue_cagr") ?? modelValues.get("revenue_growth") ?? 0;
    revenue *= 1 + growth;
    return revenue;
  }) : [];
  const ebitSeries = revenueSeries.map((value, index) => {
    const margin = modelValues.get(`ebit_margin_y${index + 1}`) ?? modelValues.get("ebit_margin");
    return margin == null ? null : value * margin;
  });
  const fcff = (scenario?: { fcff_series?: Record<string, number> }) =>
    years.map((year) => scenario?.fcff_series?.[`y${year}`]);
  const chartData = years.map((year, index) => ({
    year: `Y${year}`,
    "Base FCFF": (fcff(dcf?.base)[index] ?? 0) / BILLION,
    "Bull FCFF": (fcff(dcf?.bull)[index] ?? 0) / BILLION,
    "Bear FCFF": (fcff(dcf?.bear)[index] ?? 0) / BILLION,
  }));

  const updateRow = (key: AssumptionKey, raw: string) => {
    calculationRequest.current += 1;
    setDcf(null);
    setCalculatedBody(null);
    setLoading(false);
    const value = raw.trim() === "" ? null : finite(raw);
    setRows((previous) => previous.map((row) => (row.key === key ? { ...row, value } : row)));
  };

  const onReset = () => {
    setDefaultTicker(ticker);
    void loadDefaults(ticker);
  };

  const [phoneYear, setPhoneYear] = useState(1);
  const selectedPhoneYear = Math.min(phoneYear, years.length || 1);
  const unavailable = !busy && (!defaults?.available || rows.length === 0);
  const currency = dcf?.currency ?? defaults?.currency ?? "USD";

  return (
    <div className="phone-page phone-forecast space-y-6 pr-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Forecast</h1>
          <p className="mt-1 text-sm text-terminal-muted">Edit actual-input DCF assumptions and rerun the forecast.</p>
        </div>
        <div className="flex items-center gap-2">
          <input
            value={ticker}
            onChange={(event) => setTickerState(event.target.value.toUpperCase())}
            onKeyDown={(event) => {
              if (event.key === "Enter") {
                setDefaultTicker(ticker);
                void loadDefaults(ticker);
              }
            }}
            className="input w-32"
            placeholder="Ticker"
            aria-label="Ticker"
          />
          <button onClick={() => void loadDefaults(ticker)} className="btn btn-outline inline-flex items-center gap-1.5">
            <RefreshCw className="h-4 w-4" /> Load
          </button>
          <button onClick={() => router.push(`/company/${ticker}`)} className="btn btn-primary">Open company</button>
        </div>
      </div>

      {(busy || error) && (
        <div className={`panel p-4 text-sm ${error && !busy ? "text-red-400" : "text-terminal-muted"}`}>
          {busy ? "Loading actual financial inputs..." : error}
        </div>
      )}

      {unavailable && (
        <div className="panel border-amber-500/30 p-5 text-sm text-amber-300">
          Forecast is unavailable because the required actual revenue, EBIT, D&A, Capex, working-capital, cash, debt, or share data could not be loaded. No placeholder values were inserted.
        </div>
      )}

      {rows.length > 0 && (
        <div className="panel">
          <div className="panel-header flex items-center gap-2"><SlidersHorizontal className="h-4 w-4" /> DCF assumptions</div>
          <div className="grid gap-3 p-4 sm:grid-cols-2 xl:grid-cols-3">
            {rows.map((row) => (
              <label key={row.key} className="space-y-1 rounded-md border border-terminal-border bg-terminal-bg/40 p-3">
                <div className="flex items-baseline justify-between gap-2">
                  <span className="text-sm font-medium text-terminal-text">{row.label}</span>
                  <span className="text-xs text-terminal-muted">{row.suffix}</span>
                </div>
                <input
                  inputMode="decimal"
                  type="number"
                  step={row.step}
                  min={row.min}
                  max={row.max}
                  value={row.value ?? ""}
                  onChange={(event) => updateRow(row.key, event.target.value)}
                  className="input w-full"
                />
                <div className="text-xs text-terminal-muted">{row.note}</div>
              </label>
            ))}
          </div>
          <div className="flex flex-wrap items-center gap-2 border-t border-terminal-border p-4">
            <button onClick={() => void runForecast()} disabled={loading || !defaults?.available} className="btn btn-primary inline-flex items-center gap-1.5 disabled:opacity-50">
              {loading ? <RefreshCw className="h-4 w-4 animate-spin" /> : <BarChart3 className="h-4 w-4" />} Recalculate
            </button>
            <button onClick={onReset} className="btn btn-outline">Reset actual inputs</button>
          </div>
        </div>
      )}

      {!loading && dcf && (
        <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
            <StatCard label="WACC" value={fmtPct(dcf.metrics?.wacc)} />
            <StatCard label="Terminal Growth" value={fmtPct(dcf.metrics?.terminal_growth)} />
            <StatCard label="Revenue CAGR" value={fmtPct(dcf.metrics?.revenue_cagr ?? revenueCagr)} />
            <StatCard label="EBIT Margin" value={fmtPct(dcf.metrics?.ebit_margin ?? ebitMargin)} />
            <StatCard label="Base Price" value={dcf.base?.intrinsic_per_share != null ? formatCurrency(dcf.base.intrinsic_per_share, currency) : "--"} />
          </div>

          <div className="panel overflow-x-auto">
            <div className="panel-header">Forecast output</div><label className="phone-period-picker">查看预测年<select aria-label="手机预测结果年份" value={selectedPhoneYear} onChange={event=>setPhoneYear(Number(event.target.value))}>{years.map(year=><option key={year} value={year}>Y{year}</option>)}</select></label>
            <table className="phone-period-table w-full text-sm">
              <thead>
                <tr className="border-b border-terminal-border text-left text-xs text-terminal-muted">
                  <th className="px-4 py-2">Metric</th>
                  {years.map((year) => <th key={year} data-mobile-hidden={year !== selectedPhoneYear ? "true" : undefined} className="px-4 py-2 text-right">Y{year}</th>)}
                </tr>
              </thead>
              <tbody>
                <ForecastRow phoneYear={selectedPhoneYear} label={`Revenue (${currency} B)`} values={revenueSeries} />
                <ForecastRow phoneYear={selectedPhoneYear} label={`EBIT (${currency} B)`} values={ebitSeries} />
                <ForecastRow phoneYear={selectedPhoneYear} label={`FCFF - Base (${currency} B)`} values={fcff(dcf.base).map((value) => value == null ? null : value / BILLION)} className="text-blue-400" />
                <ForecastRow phoneYear={selectedPhoneYear} label={`FCFF - Bull (${currency} B)`} values={fcff(dcf.bull).map((value) => value == null ? null : value / BILLION)} className="text-emerald-400" />
                <ForecastRow phoneYear={selectedPhoneYear} label={`FCFF - Bear (${currency} B)`} values={fcff(dcf.bear).map((value) => value == null ? null : value / BILLION)} className="text-red-400" />
              </tbody>
            </table>
          </div>

          <div className="panel">
            <div className="panel-header flex items-center gap-2"><BarChart3 className="h-4 w-4" /> FCFF comparison</div>
            <div className="h-72 p-4">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={chartData} margin={{ top: 5, right: 20, left: 0, bottom: 5 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                  <XAxis dataKey="year" stroke="rgba(255,255,255,0.35)" fontSize={12} />
                  <YAxis stroke="rgba(255,255,255,0.35)" fontSize={12} tickFormatter={(value) => `${value}B`} />
                  <Tooltip formatter={(value: number) => [`${fmtNumber(value, 2)}B`, "FCFF"]} contentStyle={{ background: "#0b0f17", border: "1px solid rgba(255,255,255,0.12)", fontSize: 12 }} />
                  <Legend />
                  <Line type="monotone" dataKey="Base FCFF" stroke="#60a5fa" strokeWidth={2} dot={false} />
                  <Line type="monotone" dataKey="Bull FCFF" stroke="#34d399" strokeWidth={2} dot={false} />
                  <Line type="monotone" dataKey="Bear FCFF" stroke="#f87171" strokeWidth={2} dot={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>
        </>
      )}
    </div>
  );
}

function ForecastRow({ label, values, phoneYear, className = "" }: { label: string; values: Array<number | null>; phoneYear: number; className?: string }) {
  return (
    <tr className="border-b border-terminal-border/50">
      <td className="px-4 py-2.5 text-terminal-muted">{label}</td>
      {values.map((value, index) => <td key={index} data-mobile-hidden={index + 1 !== phoneYear ? "true" : undefined} className={`px-4 py-2.5 text-right ${className}`}>{fmtNumber(value, 2)}</td>)}
    </tr>
  );
}

function StatCard({ label, value }: { label: string; value: string }) {
  return (
    <div className="panel p-4">
      <div className="text-xs text-terminal-muted">{label}</div>
      <div className="mt-1 text-lg font-bold text-terminal-text">{value}</div>
    </div>
  );
}
