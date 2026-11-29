"use client";

import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { Plus, X, Star, TrendingUp, TrendingDown } from "lucide-react";
import { usePreferences } from "@/hooks/usePreferences";
import { api } from "@/services/api";
import { STOCK_POOL } from "@/utils/stockPool";
import { setDefaultTicker } from "@/utils/ticker";
import type { MarketData } from "@/types";

interface WatchItem {
  ticker: string;
  name: string;
  exchange?: string | null;
  sector?: string | null;
  industry?: string | null;
  sort_order?: number;
}

interface WatchRow extends WatchItem {
  price?: number;
  change?: number;
  marketCap?: number;
  pe?: number;
  evEbitda?: number;
  fcfYield?: number;
  loading: boolean;
  error?: string;
}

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

export default function WatchlistPage() {
  const { show_change } = usePreferences();
  const router = useRouter();
  const [items, setItems] = useState<WatchItem[]>([]);
  const [rows, setRows] = useState<Record<string, WatchRow>>({});
  const [addMode, setAddMode] = useState(false);
  const [addQuery, setAddQuery] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const load = async () => {
    setLoading(true);
    try {
      setError(null);
      const data = await api.get<WatchItem[]>("/watchlist");
      setItems(data);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  useEffect(() => {
    if (items.length === 0) {
      setRows({});
      return;
    }
    let alive = true;
    (async () => {
      const next: Record<string, WatchRow> = {};
      await Promise.all(
        items.map(async (item) => {
          next[item.ticker] = { ...item, loading: true };
          try {
            const m = await api.get<MarketData>(`/company/${item.ticker}/market`);
            next[item.ticker] = {
              ...next[item.ticker],
              price: m.price,
              change: m.change_percent,
              marketCap: m.market_cap,
              pe: m.pe_ratio,
              evEbitda: m.ev_ebitda,
              fcfYield: m.fcf_yield,
              loading: false,
            };
          } catch (e) {
            next[item.ticker] = { ...next[item.ticker], loading: false, error: (e as Error).message };
          }
        })
      );
      if (alive) setRows(next);
    })();
    return () => {
      alive = false;
    };
  }, [items]);

  const add = async (ticker: string) => {
    const t = ticker.toUpperCase().trim();
    if (!t) return;
    if (items.some((i) => i.ticker === t)) {
      setAddMode(false);
      setAddQuery("");
      return;
    }
    try {
      await api.post("/watchlist", { ticker: t });
      setAddMode(false);
      setAddQuery("");
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to add stock.");
    }
  };

  const remove = async (ticker: string) => {
    try {
      await api.delete(`/watchlist/${encodeURIComponent(ticker)}`);
      setItems((previous) => previous.filter((item) => item.ticker !== ticker));
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to remove stock.");
    }
  };

  const candidates = useMemo(
    () =>
      STOCK_POOL.filter(
        (s) =>
          s.ticker.toLowerCase().includes(addQuery.toLowerCase()) ||
          s.name.toLowerCase().includes(addQuery.toLowerCase())
      ),
    [addQuery]
  );

  return (
    <div className="phone-page space-y-6 pr-4">
      <div className="phone-page-heading flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold">My Watchlist</h1>
          <p className="text-sm text-terminal-muted mt-1">
            自选股实时行情，已接入后端持久化。
          </p>
        </div>
        <button
          onClick={() => setAddMode((v) => !v)}
          className="inline-flex items-center gap-2 rounded-md bg-terminal-accent px-3 py-2 text-xs font-medium text-white hover:opacity-90"
        >
          <Plus className="w-4 h-4" /> 添加股票
        </button>
      </div>

      {error && <div role="alert" className="panel p-4 text-sm text-amber-300">{error}</div>}

      {addMode && (
        <div className="panel p-4">
          <div className="text-xs font-semibold text-terminal-text mb-2">从股票池添加</div>
          <input
            autoFocus
            aria-label="搜索要添加的股票"
            value={addQuery}
            onChange={(e) => setAddQuery(e.target.value)}
            placeholder="输入 ticker 或公司名..."
            className="input w-full max-w-sm"
          />
          <div className="mt-3 grid gap-1 max-h-72 overflow-y-auto">
            {candidates.map((s) => (
              <button
                key={s.ticker}
                onClick={() => void add(s.ticker)}
                className="flex items-center justify-between rounded-md px-3 py-2 text-left text-sm hover:bg-terminal-panelHover"
              >
                <span className="font-semibold">{s.ticker}</span>
                <span className="text-terminal-muted flex-1 ml-3 truncate">{s.name}</span>
                <span className="text-xs text-terminal-muted">{s.exchange}</span>
              </button>
            ))}
          </div>
        </div>
      )}

      <div className="panel overflow-x-auto">
        <div className="panel-header flex items-center justify-between">
          <span className="flex items-center gap-2">
            <Star className="w-4 h-4 text-amber-400" /> 自选列表 ({items.length})
          </span>
        </div>
        {loading && <div className="p-4 text-sm text-terminal-muted">Loading watchlist...</div>}
        {!loading && !error && items.length === 0 && <div className="p-4 text-sm text-terminal-muted">Watchlist is empty.</div>}
        {items.length > 0 && (
          <table className="phone-records w-full text-sm">
            <thead>
              <tr className="border-b border-terminal-border text-left text-xs text-terminal-muted">
                <th className="px-4 py-2">Ticker</th>
                <th className="px-4 py-2">公司</th>
                <th className="px-4 py-2 text-right">现价</th>
                {show_change && <th className="px-4 py-2 text-right">今日涨跌</th>}
                <th className="px-4 py-2 text-right">市值</th>
                <th className="px-4 py-2 text-right">P/E</th>
                <th className="px-4 py-2 text-right">EV/EBITDA</th>
                <th className="px-4 py-2 text-right">FCF Yield</th>
                <th className="px-4 py-2"></th>
              </tr>
            </thead>
            <tbody>
              {items.map((item) => {
                const r = rows[item.ticker];
                const up = (r?.change ?? 0) >= 0;
                return (
                  <tr
                    key={item.ticker}
                    onClick={() => {
                      setDefaultTicker(item.ticker);
                      router.push(`/company/${item.ticker}`);
                    }}
                    className="border-b border-terminal-border/50 last:border-0 hover:bg-terminal-panelHover cursor-pointer"
                  >
                    <td data-label="股票" className="px-4 py-3 font-bold text-terminal-accent"><button type="button" className="phone-record-open" aria-label={`打开 ${item.ticker} 公司研究`} onClick={(event) => {event.stopPropagation(); setDefaultTicker(item.ticker); router.push(`/company/${item.ticker}`);}}>{item.ticker}<span>查看研究 →</span></button></td>
                    <td data-label="公司 / 交易所" className="px-4 py-3">
                      <div className="text-terminal-text">{r?.name ?? item.name}</div>
                      <div className="text-xs text-terminal-muted">{r?.exchange ?? item.exchange ?? "—"}</div>
                    </td>
                    <td data-label="现价" className="px-4 py-3 text-right font-medium">
                      {r?.loading ? "…" : r?.error ? "—" : `$${fmt(r?.price)}`}
                    </td>
                    {show_change && (<td data-label="今日涨跌" className="px-4 py-3 text-right">
                      {r?.loading ? "…" : r?.error ? "—" : (
                        <span className={`inline-flex items-center gap-1 ${up ? "value-positive" : "value-negative"}`}>
                          {up ? <TrendingUp className="w-3 h-3" /> : <TrendingDown className="w-3 h-3" />}
                          {fmt(r?.change)}%
                        </span>
                      )}
                    </td>)}
                    <td data-label="市值" className="px-4 py-3 text-right">{r?.loading ? "…" : fmtCompact(r?.marketCap)}</td>
                    <td data-label="P/E" className="px-4 py-3 text-right">{r?.loading ? "…" : r?.pe ? `${fmt(r.pe)}x` : "—"}</td>
                    <td data-label="EV/EBITDA" className="px-4 py-3 text-right">{r?.loading ? "…" : r?.evEbitda ? `${fmt(r.evEbitda)}x` : "—"}</td>
                    <td data-label="FCF Yield" className="px-4 py-3 text-right">{r?.loading ? "…" : r?.fcfYield ? `${fmt(r.fcfYield)}%` : "—"}</td>
                    <td data-label="操作" className="px-4 py-3 text-right">
                      <button
                        onClick={(e) => {
                          e.stopPropagation();
                          void remove(item.ticker);
                        }}
                        className="p-1 rounded text-terminal-muted hover:text-red-400 hover:bg-red-500/10"
                        title="移除" aria-label={`移除 ${item.ticker}`}
                      >
                        <X className="w-3.5 h-3.5" /><span className="phone-only">移除</span>
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
