"use client";

import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { Filter, RotateCcw, TrendingDown, TrendingUp } from "lucide-react";
import { usePreferences } from "@/hooks/usePreferences";
import { api } from "@/services/api";
import { STOCK_POOL } from "@/utils/stockPool";
import { setDefaultTicker } from "@/utils/ticker";
import type { MarketData } from "@/types";

function fmt(value: number | undefined, digits = 2) {
  const number = Number(value);
  return value == null || Number.isNaN(number)
    ? "—"
    : number.toLocaleString("en-US", {
        minimumFractionDigits: digits,
        maximumFractionDigits: digits,
      });
}
interface Quote {
  ticker: string;
  name: string;
  sector: string;
  industry: string;
  exchange: string;
  price?: number;
  change?: number;
  marketCap?: number;
  pe?: number;
  fcfYield?: number;
  evEbitda?: number;
  loading: boolean;
  error?: boolean;
}

export default function ScreenerPage() {
  const { show_change } = usePreferences();
  const router = useRouter();
  const [quotes, setQuotes] = useState<Record<string, Quote>>({});
  const [loading, setLoading] = useState(true);
  const [sector, setSector] = useState("all");
  const [minCap, setMinCap] = useState("");
  const [maxCap, setMaxCap] = useState("");
  const [minChange, setMinChange] = useState("");
  const [maxChange, setMaxChange] = useState("");
  const [maxPe, setMaxPe] = useState("");
  const [minYield, setMinYield] = useState("");
  useEffect(() => {
    let active = true;
    (async () => {
      const next: Record<string, Quote> = {};
      await Promise.all(
        STOCK_POOL.map(async (stock) => {
          next[stock.ticker] = { ...stock, loading: true };
          try {
            const market = await api.get<MarketData>(`/company/${stock.ticker}/market`);
            if (market.is_demo || market.data_available === false)
              throw new Error("Live quote unavailable");
            next[stock.ticker] = {
              ...next[stock.ticker],
              price: market.price,
              change: market.change_percent,
              marketCap: market.market_cap,
              pe: market.pe_ratio,
              fcfYield: market.fcf_yield,
              evEbitda: market.ev_ebitda,
              loading: false,
            };
          } catch {
            next[stock.ticker] = { ...next[stock.ticker], loading: false, error: true };
          }
          if (active)
            setQuotes((previous) => ({ ...previous, [stock.ticker]: next[stock.ticker] }));
        }),
      );
      if (active) {
        setQuotes(next);
        setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, []);
  const sectors = useMemo(
    () => Array.from(new Set(STOCK_POOL.map((stock) => stock.sector))).sort(),
    [],
  );
  const filtered = useMemo(() => {
    const minCapValue = minCap ? Number(minCap) * 1e9 : null;
    const maxCapValue = maxCap ? Number(maxCap) * 1e9 : null;
    const minChangeValue = minChange ? Number(minChange) : null;
    const maxChangeValue = maxChange ? Number(maxChange) : null;
    const maxPeValue = maxPe ? Number(maxPe) : null;
    const minYieldValue = minYield ? Number(minYield) / 100 : null;
    return STOCK_POOL.map((stock) => quotes[stock.ticker])
      .filter((quote): quote is Quote => Boolean(quote) && !quote.error)
      .filter((quote) => sector === "all" || quote.sector === sector)
      .filter((quote) => minCapValue == null || (quote.marketCap ?? 0) >= minCapValue)
      .filter((quote) => maxCapValue == null || (quote.marketCap ?? 0) <= maxCapValue)
      .filter((quote) => minChangeValue == null || (quote.change ?? 0) >= minChangeValue)
      .filter((quote) => maxChangeValue == null || (quote.change ?? 0) <= maxChangeValue)
      .filter(
        (quote) =>
          maxPeValue == null ||
          ((quote.pe ?? Infinity) > 0 && (quote.pe ?? Infinity) <= maxPeValue),
      )
      .filter(
        (quote) =>
          minYieldValue == null ||
          (quote.fcfYield != null &&
            Number.isFinite(Number(quote.fcfYield)) &&
            Number(quote.fcfYield) >= minYieldValue),
      );
  }, [quotes, sector, minCap, maxCap, minChange, maxChange, maxPe, minYield]);
  const reset = () => {
    setSector("all");
    setMinCap("");
    setMaxCap("");
    setMinChange("");
    setMaxChange("");
    setMaxPe("");
    setMinYield("");
  };
  const openCompany = (ticker: string) => {
    setDefaultTicker(ticker);
    router.push(`/company/${ticker}`);
  };
  const inputClass = "input w-full";
  const labelClass = "text-xxs text-terminal-muted block mb-1";
  const fields = [
    { label: "Min market cap (B$)", value: minCap, set: setMinCap, placeholder: "e.g. 100" },
    { label: "Max market cap (B$)", value: maxCap, set: setMaxCap, placeholder: "e.g. 2000" },
    { label: "Min change (%)", value: minChange, set: setMinChange, placeholder: "e.g. -2" },
    { label: "Max change (%)", value: maxChange, set: setMaxChange, placeholder: "e.g. 10" },
    { label: "Max P/E", value: maxPe, set: setMaxPe, placeholder: "e.g. 40" },
    { label: "Min FCF yield (%)", value: minYield, set: setMinYield, placeholder: "e.g. 3" },
  ];
  return (
    <div className="phone-page space-y-6 pr-4">
      <div>
        <h1 className="text-2xl font-bold">Stock Screener</h1>
        <p className="mt-1 text-sm text-terminal-muted">
          Filter stocks by sector, size, momentum, valuation, and cash-flow yield.
        </p>
      </div>
      <details open className="panel phone-filter">
        <summary className="panel-header flex items-center gap-2">
          <Filter className="h-4 w-4" /> 筛选条件 / Filter criteria
        </summary>
        <div className="grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-7">
          <div>
            <label htmlFor="screener-sector" className={labelClass}>
              Sector
            </label>
            <select
              id="screener-sector"
              value={sector}
              onChange={(event) => setSector(event.target.value)}
              className={inputClass}
            >
              <option value="all">All sectors</option>
              {sectors.map((item) => (
                <option key={item} value={item}>
                  {item}
                </option>
              ))}
            </select>
          </div>
          {fields.map((field) => (
            <div key={field.label}>
              <label htmlFor={`filter-${field.label}`} className={labelClass}>
                {field.label}
              </label>
              <input
                id={`filter-${field.label}`}
                inputMode="decimal"
                type="number"
                value={field.value}
                onChange={(event) => field.set(event.target.value)}
                placeholder={field.placeholder}
                className={inputClass}
              />
            </div>
          ))}
        </div>
        <div className="flex items-center justify-between px-4 pb-4">
          <span className="text-xs text-terminal-muted">
            Matches {loading ? "—" : filtered.length} / {STOCK_POOL.length}
          </span>
          <button
            onClick={reset}
            className={
              "inline-flex items-center gap-1.5 rounded-md border " +
              "border-terminal-border px-3 py-1.5 text-xs text-terminal-text " +
              "hover:bg-terminal-panelHover"
            }
          >
            <RotateCcw className="h-3.5 w-3.5" /> Reset
          </button>
        </div>
      </details>
      <div id="screener-results" className="panel overflow-x-auto">
        <div className="panel-header">Results</div>
        <table className="phone-records w-full text-sm">
          <thead>
            <tr className="border-b border-terminal-border text-left text-xs text-terminal-muted">
              <th className="px-4 py-2">Ticker</th>
              <th className="px-4 py-2">Company</th>
              <th className="px-4 py-2">Industry</th>
              <th className="px-4 py-2 text-right">Price</th>
              {show_change && <th className="px-4 py-2 text-right">Change</th>}
              <th className="px-4 py-2 text-right">Market cap</th>
              <th className="px-4 py-2 text-right">P/E</th>
              <th className="px-4 py-2 text-right">EV/EBITDA</th>
              <th className="px-4 py-2 text-right">FCF yield</th>
            </tr>
          </thead>
          <tbody>
            {filtered.map((quote) => {
              const up = (quote.change ?? 0) >= 0;
              const cap = Number(quote.marketCap);
              return (
                <tr
                  key={quote.ticker}
                  onClick={() => openCompany(quote.ticker)}
                  className="cursor-pointer border-b border-terminal-border/50 hover:bg-terminal-panelHover"
                >
                  <td data-label="股票" className="px-4 py-2.5 font-bold text-terminal-accent">
                    <button
                      type="button"
                      className="phone-record-open"
                      aria-label={`打开 ${quote.ticker} 公司研究`}
                      onClick={(event) => {
                        event.stopPropagation();
                        openCompany(quote.ticker);
                      }}
                    >
                      {quote.ticker}
                      <span>查看研究 →</span>
                    </button>
                  </td>
                  <td data-label="公司" className="px-4 py-2.5">
                    {quote.name}
                  </td>
                  <td data-label="行业" className="px-4 py-2.5 text-xs text-terminal-muted">
                    {quote.industry}
                  </td>
                  <td data-label="现价" className="px-4 py-2.5 text-right">
                    {quote.loading ? "—" : `$${fmt(quote.price)}`}
                  </td>
                  {show_change && (
                    <td data-label="今日涨跌" className="px-4 py-2.5 text-right">
                      <span
                        className={`inline-flex items-center gap-1 ${up ? "value-positive" : "value-negative"}`}
                      >
                        {up ? (
                          <TrendingUp className="h-3 w-3" />
                        ) : (
                          <TrendingDown className="h-3 w-3" />
                        )}
                        {fmt(quote.change)}%
                      </span>
                    </td>
                  )}
                  <td data-label="市值" className="px-4 py-2.5 text-right">
                    {Number.isNaN(cap)
                      ? "—"
                      : cap >= 1e12
                        ? `$${(cap / 1e12).toFixed(2)}T`
                        : cap >= 1e9
                          ? `$${(cap / 1e9).toFixed(1)}B`
                          : "—"}
                  </td>
                  <td data-label="P/E" className="px-4 py-2.5 text-right">
                    {quote.pe ? `${fmt(quote.pe)}x` : "—"}
                  </td>
                  <td data-label="EV/EBITDA" className="px-4 py-2.5 text-right">
                    {quote.evEbitda ? `${fmt(quote.evEbitda)}x` : "—"}
                  </td>
                  <td data-label="FCF Yield" className="px-4 py-2.5 text-right">
                    {quote.fcfYield != null && Number.isFinite(Number(quote.fcfYield))
                      ? `${fmt(Number(quote.fcfYield) * 100)}%`
                      : "—"}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        {loading && <div className="p-4 text-sm text-terminal-muted">Loading market data...</div>}
        {!loading && filtered.length === 0 && (
          <div className="p-4 text-sm text-terminal-muted">
            No stocks match these criteria. Try widening the filters.
          </div>
        )}
      </div>
    </div>
  );
}
