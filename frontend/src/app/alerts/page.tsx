"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Bell, BellRing, Plus, Trash2, CheckCircle2 } from "lucide-react";
import { api } from "@/services/api";
import { STOCK_POOL } from "@/utils/stockPool";

interface AlertItem {
  id: string;
  ticker: string;
  condition: "above" | "below";
  target: number;
  note?: string | null;
  current_price?: number | null;
  triggered?: boolean;
}

function fmt(v: number | undefined, digits = 2) {
  if (v === undefined || v === null || Number.isNaN(v)) return "—";
  return v.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

export default function AlertsPage() {
  const router = useRouter();
  const [alerts, setAlerts] = useState<AlertItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [ticker, setTicker] = useState("NVDA");
  const [condition, setCondition] = useState<"above" | "below">("above");
  const [target, setTarget] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [checkError, setCheckError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const mounted = useRef(false);
  const checking = useRef(false);
  const mutating = useRef(false);
  const refreshQueued = useRef(false);
  const requestVersion = useRef(0);
  const pollTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const load = useCallback(async (): Promise<void> => {
    if (!mounted.current) return;
    if (checking.current || mutating.current) {
      refreshQueued.current = true;
      return;
    }
    if (pollTimer.current !== null) clearTimeout(pollTimer.current);
    pollTimer.current = null;
    checking.current = true;
    refreshQueued.current = false;
    const version = ++requestVersion.current;
    const current = () => mounted.current && version === requestVersion.current;
    setLoading(true);
    try {
      const data = await api.post<AlertItem[]>("/alerts/check", {});
      if (!current()) return;
      setAlerts(data);
      setCheckError(null);
    } catch (e) {
      if (current()) setCheckError(`Price check failed; keeping the last available data. ${(e as Error).message}`);
    } finally {
      checking.current = false;
      if (mounted.current) {
        setLoading(false);
        if (refreshQueued.current) void load();
        else pollTimer.current = setTimeout(() => void load(), 30000);
      }
    }
  }, []);

  useEffect(() => {
    mounted.current = true;
    void load();
    return () => {
      mounted.current = false;
      requestVersion.current += 1;
      if (pollTimer.current !== null) clearTimeout(pollTimer.current);
      pollTimer.current = null;
    };
  }, [load]);

  const changeAlerts = async (action: () => Promise<void>) => {
    if (mutating.current || !mounted.current) return;
    mutating.current = true;
    setSaving(true);
    setError(null);
    // A pre-mutation check must not restore a deleted alert or hide a new one.
    requestVersion.current += 1;
    refreshQueued.current = true;
    if (pollTimer.current !== null) clearTimeout(pollTimer.current);
    pollTimer.current = null;
    try {
      await action();
    } catch (reason) {
      if (mounted.current) setError(reason instanceof Error ? reason.message : "Unable to update alerts.");
    } finally {
      mutating.current = false;
      if (mounted.current) {
        setSaving(false);
        void load();
      }
    }
  };

  const add = async () => {
    const t = parseFloat(target);
    if (!ticker.trim() || !Number.isFinite(t) || t <= 0) {
      setError("Enter a ticker and a positive target price.");
      return;
    }
    await changeAlerts(async () => {
      const created = await api.post<AlertItem>("/alerts", {
        ticker: ticker.trim().toUpperCase(),
        condition,
        target: t,
        note: note.trim() || undefined,
      });
      if (!mounted.current) return;
      setAlerts((previous) => [created, ...previous.filter((item) => item.id !== created.id)]);
      setTarget("");
      setNote("");
    });
  };

  const remove = async (id: string) => {
    await changeAlerts(async () => {
      await api.delete(`/alerts/${id}`);
      if (mounted.current) setAlerts((previous) => previous.filter((item) => item.id !== id));
    });
  };

  const candidates = useMemo(
    () =>
      STOCK_POOL.filter(
        (s) =>
          s.ticker.toLowerCase().includes(ticker.toLowerCase()) ||
          s.name.toLowerCase().includes(ticker.toLowerCase())
      ).slice(0, 6),
    [ticker]
  );

  const triggeredCount = alerts.filter((a) => a.triggered).length;

  return (
    <div className="phone-page space-y-6 pr-4">
      <div>
        <h1 className="text-2xl font-bold">Alerts</h1>
        <p className="text-sm text-terminal-muted mt-1">
          价格预警 · 实时行情比对 · 后端持久化
          {alerts.length > 0 && ` · 已触发 ${triggeredCount}/${alerts.length}`}
        </p>
      </div>

      {(error || checkError) && <div role="alert" className="panel p-4 text-sm text-amber-300">{error || checkError}</div>}

      <div className="panel">
        <div className="panel-header flex items-center gap-2">
          <Bell className="w-4 h-4" /> 新建价格预警
        </div>
        <div className="p-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <div className="relative">
            <label htmlFor="alert-ticker" className="text-xxs text-terminal-muted block mb-1">股票</label>
            <input id="alert-ticker"
              value={ticker}
              onChange={(e) => setTicker(e.target.value.toUpperCase())}
              className="input w-full"
              placeholder="如 NVDA"
            />
            {candidates.length > 0 && (
              <div className="absolute top-full left-0 right-0 mt-1 rounded-md border border-terminal-border bg-terminal-panel shadow-xl z-10 overflow-hidden">
                {candidates.map((s) => (
                  <button
                    key={s.ticker}
                    onClick={() => setTicker(s.ticker)}
                    className="w-full flex justify-between px-3 py-1.5 text-left text-xs hover:bg-terminal-panelHover"
                  >
                    <span className="font-semibold">{s.ticker}</span>
                    <span className="text-terminal-muted">{s.name}</span>
                  </button>
                ))}
              </div>
            )}
          </div>
          <div>
            <label htmlFor="alert-condition" className="text-xxs text-terminal-muted block mb-1">条件</label>
            <select id="alert-condition"
              value={condition}
              onChange={(e) => setCondition(e.target.value as "above" | "below")}
              className="input w-full"
            >
              <option value="above">价格 ≥ 目标</option>
              <option value="below">价格 ≤ 目标</option>
            </select>
          </div>
          <div>
            <label htmlFor="alert-target" className="text-xxs text-terminal-muted block mb-1">目标价 ($)</label>
            <input id="alert-target" inputMode="decimal"
              type="number"
              value={target}
              onChange={(e) => setTarget(e.target.value)}
              className="input w-full"
              placeholder="如 1200"
            />
          </div>
          <div>
            <label htmlFor="alert-note" className="text-xxs text-terminal-muted block mb-1">备注</label>
            <input id="alert-note"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              className="input w-full"
              placeholder="可选"
            />
          </div>
          <div className="flex items-end">
            <button onClick={() => void add()} disabled={saving} className="btn btn-primary w-full inline-flex items-center justify-center gap-1.5 disabled:opacity-50">
              <Plus className="w-4 h-4" /> 添加
            </button>
          </div>
        </div>
      </div>

      <div className="panel">
        <div className="panel-header flex items-center gap-2">
          <BellRing className="w-4 h-4" /> 我的预警 ({alerts.length})
        </div>
        {loading && <div className="p-4 text-sm text-terminal-muted">检查行情中...</div>}
        {!loading && !error && !checkError && alerts.length === 0 && (
          <div className="p-6 text-center text-sm text-terminal-muted">
            暂无预警。添加一个预警，当价格达到目标时会高亮提醒。
          </div>
        )}
        <div className="divide-y divide-terminal-border/50">
          {alerts.map((a) => {
            const stock = STOCK_POOL.find((s) => s.ticker === a.ticker);
            return (
              <div key={a.id} className="phone-alert-card flex flex-wrap items-center gap-3 p-4">
                <button
                  onClick={() => router.push(`/company/${a.ticker}`)}
                  className="w-14 h-14 rounded-lg bg-terminal-accent/10 text-terminal-accent flex items-center justify-center text-sm font-bold hover:bg-terminal-accent/20"
                >
                  {a.ticker}
                </button>
                <div className="flex-1 min-w-[200px]">
                  <div className="text-sm font-semibold text-terminal-text">
                    {stock?.name ?? a.ticker}
                    {a.note && <span className="ml-2 text-xs font-normal text-terminal-muted">{a.note}</span>}
                  </div>
                  <div className="mt-1 text-xs text-terminal-muted">
                    条件: {a.condition === "above" ? "价格 ≥" : "价格 ≤"} ${fmt(a.target)}
                  </div>
                  <div className="mt-0.5 text-xs">
                    <span className="text-terminal-muted">
                      现价 {a.current_price != null ? `$${fmt(a.current_price)}` : "—"}
                    </span>
                  </div>
                </div>
                <div className="text-right">
                  {a.current_price == null ? (
                    <span className="text-xs text-amber-300">Price unavailable</span>
                  ) : a.triggered ? (
                    <span className="inline-flex items-center gap-1.5 rounded-md bg-emerald-500/15 px-3 py-1.5 text-xs font-medium text-emerald-400">
                      <CheckCircle2 className="w-3.5 h-3.5" /> 已触发
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1.5 rounded-md bg-terminal-border/20 px-3 py-1.5 text-xs text-terminal-muted">
                      <Bell className="w-3.5 h-3.5" /> 监控中
                    </span>
                  )}
                </div>
                <button
                  onClick={() => void remove(a.id)}
                  disabled={saving}
                  aria-label={`Remove alert for ${a.ticker}`}
                  className="p-2 rounded-md text-terminal-muted hover:text-red-400 hover:bg-red-500/10 disabled:opacity-50"
                >
                  <Trash2 className="w-4 h-4" /><span className="phone-only">删除预警</span>
                </button>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
