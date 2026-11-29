"use client";

import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { TrendingUp, TrendingDown, Activity } from "lucide-react";
import { usePreferences } from "@/hooks/usePreferences";
import { api } from "@/services/api";
import { STOCK_POOL } from "@/utils/stockPool";
import { setDefaultTicker } from "@/utils/ticker";
import type { MarketData } from "@/types";

const DEFAULT_INDICES: { name: string; value: string; change: string; up: boolean }[] = [];

function fmt(v: number | undefined, digits = 2) {
  const n = Number(v);
  if (v === undefined || v === null || Number.isNaN(n)) return "—";
  return n.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

function fmtCompact(v: number | undefined) {
  const n = Number(v);
  if (v === undefined || v === null || Number.isNaN(n)) return "—";
  const abs = Math.abs(n);
  if (abs >= 1e12) return `$${(n / 1e12).toFixed(2)}T`;
  if (abs >= 1e9) return `$${(n / 1e9).toFixed(2)}B`;
  if (abs >= 1e6) return `$${(n / 1e6).toFixed(2)}M`;
  return `$${n.toFixed(0)}`;
}

interface Quote {
  ticker: string;
  name: string;
  sector: string;
  price?: number;
  change?: number;
  marketCap?: number;
  loading: boolean;
  error?: boolean;
}

interface IndexItem {
  symbol: string;
  name: string;
  region?: string;
  price?: number;
  change?: number;
  change_percent?: number;
  available?: boolean;
}
interface IndicesPayload {
  indices: IndexItem[];
  data_available?: boolean;
}

function fmtPrice(v: number | undefined): string {
  if (v === undefined || v === null || Number.isNaN(Number(v))) return "—";
  return Number(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}
function fmtChange(pct: number | undefined): string {
  if (pct === undefined || pct === null || Number.isNaN(Number(pct))) return "—";
  const n = Number(pct);
  return `${n >= 0 ? "+" : ""}${n.toFixed(2)}%`;
}

export default function MarketsPage() {
  const { show_change } = usePreferences();
  const router = useRouter();
  const [quotes, setQuotes] = useState<Record<string, Quote>>({});
  const [indices, setIndices] = useState<IndexItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [query, setQuery] = useState("");

  useEffect(() => {
    let alive = true;
    (async () => {
      setLoading(true);
      const next: Record<string, Quote> = {};
      await Promise.all([
        ...STOCK_POOL.map(async (s) => {
          next[s.ticker] = { ticker: s.ticker, name: s.name, sector: s.sector, loading: true };
          try {
            const m = await api.get<MarketData>(`/company/${s.ticker}/market`);
            if (m.is_demo || m.data_available === false) throw new Error("Live quote unavailable");
            next[s.ticker] = {
              ...next[s.ticker],
              price: m.price,
              change: m.change_percent,
              marketCap: m.market_cap,
              loading: false,
            };
          } catch {
            next[s.ticker] = { ...next[s.ticker], loading: false, error: true };
          }
          if (alive) setQuotes((previous) => ({ ...previous, [s.ticker]: next[s.ticker] }));
        }),
        (async () => {
          try {
            const r = await api.get<IndicesPayload>("/market/indices");
            if (alive) setIndices(r.indices || []);
          } catch {
            if (alive) setIndices([]);
          }
        })(),
      ]);
      if (alive) setQuotes(next);
      if (alive) setLoading(false);
    })();
    return () => {
      alive = false;
    };
  }, []);

  const list = useMemo(() => STOCK_POOL.map((s) => quotes[s.ticker]).filter(Boolean), [quotes]);

  const sectors = useMemo(() => {
    const map: Record<string, { count: number; changes: number[]; caps: number[] }> = {};
    for (const q of list) {
      if (q.change == null || q.error) continue;
      const sec = q.sector || "Other";
      map[sec] = map[sec] ?? { count: 0, changes: [], caps: [] };
      map[sec].count += 1;
      map[sec].changes.push(q.change);
      if (q.marketCap) map[sec].caps.push(q.marketCap);
    }
    return Object.entries(map)
      .map(([name, d]) => ({
        name,
        count: d.count,
        avg: d.changes.reduce((a, b) => a + b, 0) / d.changes.length,
        cap: d.caps.reduce((a, b) => a + b, 0),
      }))
      .sort((a, b) => b.cap - a.cap);
  }, [list]);

  const advancers = list.filter((q) => !q.error && (q.change ?? 0) > 0).length;
  const decliners = list.filter((q) => !q.error && (q.change ?? 0) < 0).length;

  const go = (ticker: string) => {
    setDefaultTicker(ticker);
    router.push(`/company/${ticker}`);
  };

  return (
    <div className="phone-page space-y-6 pr-4">
      <div>
        <h1 className="text-2xl font-bold">Markets</h1>
        <p className="text-sm text-terminal-muted mt-1">市场概览 · 指数与个股实时行情（数据源缓存）</p>
      </div>

      {/* 指数 */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {indices.length === 0 && (
          <div className="panel p-4 text-sm text-terminal-muted">指数数据加载中...</div>
        )}
        {indices.map((idx) => (
          <div key={idx.symbol} className="panel p-4">
            <div className="text-xs text-terminal-muted">{idx.name}</div>
            <div className="mt-1 text-2xl font-bold text-terminal-text">{fmtPrice(idx.price)}</div>
            <div className={`text-xs font-medium ${(idx.change ?? 0) >= 0 ? "value-positive" : "value-negative"}`}>{fmtChange(idx.change_percent)}</div>
          </div>
        ))}
      </div>

      {/* 涨跌统计 */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-3">
        <div className="panel p-4 flex items-center gap-3">
          <Activity className="w-5 h-5 text-terminal-accent" />
          <div>
            <div className="text-xs text-terminal-muted">股票池</div>
            <div className="text-xl font-bold">{list.length} 只</div>
          </div>
        </div>
        <div className="panel p-4 flex items-center gap-3">
          <TrendingUp className="w-5 h-5 text-emerald-400" />
          <div>
            <div className="text-xs text-terminal-muted">上涨</div>
            <div className="text-xl font-bold value-positive">{advancers}</div>
          </div>
        </div>
        <div className="panel p-4 flex items-center gap-3">
          <TrendingDown className="w-5 h-5 text-red-400" />
          <div>
            <div className="text-xs text-terminal-muted">下跌</div>
            <div className="text-xl font-bold value-negative">{decliners}</div>
          </div>
        </div>
      </div>

      {/* 板块表现 */}
      <div className="panel">
        <div className="panel-header">板块表现</div>
        <div className="p-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {sectors.map((s) => (
            <div key={s.name} className="rounded-lg border border-terminal-border bg-terminal-bg/50 p-3">
              <div className="flex items-center justify-between">
                <span className="text-sm font-semibold">{s.name}</span>
                <span className="text-xs text-terminal-muted">{s.count} 只</span>
              </div>
              <div className="mt-2 flex items-center justify-between">
                <span className={`text-lg font-bold ${s.avg >= 0 ? "value-positive" : "value-negative"}`}>
                  {s.avg >= 0 ? "+" : ""}{s.avg.toFixed(2)}%
                </span>
                <span className="text-xs text-terminal-muted">市值 {fmtCompact(s.cap)}</span>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* 个股行情 */}
      <div className="panel overflow-x-auto">
        <div className="panel-header">全部行情</div><label className="phone-search">查找股票 / 公司 / 板块<input type="search" value={query} onChange={event => setQuery(event.target.value)} placeholder="输入股票代码或公司名" /></label>
        <table className="phone-records w-full text-sm">
          <thead>
            <tr className="border-b border-terminal-border text-left text-xs text-terminal-muted">
              <th className="px-4 py-2">Ticker</th>
              <th className="px-4 py-2">公司</th>
              <th className="px-4 py-2">板块</th>
              <th className="px-4 py-2 text-right">现价</th>
              {show_change && <th className="px-4 py-2 text-right">今日涨跌</th>}
              <th className="px-4 py-2 text-right">市值</th>
            </tr>
          </thead>
          <tbody>
            {list.filter(q => `${q.ticker} ${q.name} ${q.sector}`.toLowerCase().includes(query.trim().toLowerCase())).map((q) => {
              const up = (q.change ?? 0) >= 0;
              return (
                <tr
                  key={q.ticker}
                  onClick={() => go(q.ticker)}
                  className="border-b border-terminal-border/50 last:border-0 hover:bg-terminal-panelHover cursor-pointer"
                >
                  <td data-label="股票" className="px-4 py-2.5 font-bold text-terminal-accent"><button type="button" className="phone-record-open" aria-label={`打开 ${q.ticker} 公司研究`} onClick={(event) => {event.stopPropagation(); go(q.ticker);}}>{q.ticker}<span>查看研究 →</span></button></td>
                  <td data-label="公司" className="px-4 py-2.5 text-terminal-text">{q.name}</td>
                  <td data-label="板块" className="px-4 py-2.5 text-xs text-terminal-muted">{q.sector}</td>
                  <td data-label="现价" className="px-4 py-2.5 text-right">{q.loading ? "…" : q.error ? "—" : `$${fmt(q.price)}`}</td>
                  {show_change && (<td data-label="今日涨跌" className="px-4 py-2.5 text-right">
                    {q.loading ? "…" : q.error ? "—" : (
                      <span className={`${up ? "value-positive" : "value-negative"}`}>
                        {up ? "+" : ""}{fmt(q.change)}%
                      </span>
                    )}
                  </td>)}
                  <td data-label="市值" className="px-4 py-2.5 text-right">{q.loading ? "…" : fmtCompact(q.marketCap)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
        {loading && <div className="p-4 text-sm text-terminal-muted">加载行情中...</div>}
      </div>
    </div>
  );
}
