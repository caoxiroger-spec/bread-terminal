"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Search, Bell, Settings, Menu, X } from "lucide-react";
import api from "@/services/api";
import { usePolling, type PollingTick } from "@/hooks/usePolling";
import { setDefaultTicker } from "@/utils/ticker";
import type { SearchResult } from "@/types";

type IndexItem = { symbol: string; name: string; price?: number; change_percent?: number; available?: boolean };
export default function TopBar() {
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SearchResult[]>([]);
  const [loading, setLoading] = useState(false);
  const [open, setOpen] = useState(false);
  const [selected, setSelected] = useState(0);
  const [error, setError] = useState("");
  const [indices, setIndices] = useState<IndexItem[]>([]);
  const [alert, setAlert] = useState<{ticker: string; text: string; view: string} | null>(null);
  const [unread, setUnread] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const box = useRef<HTMLDivElement>(null);
  const readSeen = (key: string) => (
    typeof window === "undefined" ? 0 : Number(window.localStorage.getItem(key) || 0)
  );
  const seen = useRef({
    price: readSeen("bread.price-event-seen"),
    news: readSeen("bread.news-event-seen"),
    alerts: readSeen("bread.alert-event-seen"),
  });
  const money = (value: number | null | undefined) => (
    value == null || !Number.isFinite(Number(value)) ? "—" : Number(value).toFixed(2)
  );
  const loadNotifications = useCallback(async ({ isStale }: PollingTick) => {
    try {
      const data = await api.get<{
        prices: {id: number; ticker: string; price: number; valuation_price: number | null;
          base: number | null; quote_currency: string; currency: string}[];
        news: {id: number; ticker: string; title: string}[];
        alerts: {id: number; ticker: string; condition: string; target: number;
          current_price: number | null; quote_currency?: string}[];
      }>("/system/notifications");
      if (isStale()) return;
      const prices = data.prices ?? [];
      const news = data.news ?? [];
      const alerts = data.alerts ?? [];
      const newPrices = prices.filter((row) => row.id > seen.current.price);
      const newNews = news.filter((row) => row.id > seen.current.news);
      const newAlerts = alerts.filter((row) => row.id > seen.current.alerts);
      setUnread((n) => n + newPrices.length + newNews.length + newAlerts.length);
      if (newAlerts.length) {
        const row = newAlerts[0];
        const cmp = row.condition === "above" ? "≥" : "≤";
        const price = money(row.current_price);
        const target = money(row.target);
        const unit = row.quote_currency || "";
        setAlert({
          ticker: row.ticker,
          text: `价格预警触发：现价 ${price} ${unit} ${cmp} 目标 ${target}`,
          view: "pool",
        });
      } else if (newPrices.length) {
        const row = newPrices[0];
        const fx = row.quote_currency !== row.currency ? "折合" : "";
        const price = money(row.valuation_price);
        const base = money(row.base);
        setAlert({
          ticker: row.ticker,
          text: `市价${fx} ${price} ${row.currency} 低于已保存 Base ${base} ${row.currency}`,
          view: "pool",
        });
      } else if (newNews.length) {
        const row = newNews[0];
        setAlert({ticker: row.ticker, text: `待评估重要信息：${row.title}`, view: "news"});
      }
      if (prices.length) seen.current.price = Math.max(seen.current.price, ...prices.map((row) => row.id));
      if (news.length) seen.current.news = Math.max(seen.current.news, ...news.map((row) => row.id));
      if (alerts.length) seen.current.alerts = Math.max(seen.current.alerts, ...alerts.map((row) => row.id));
      if (typeof window !== "undefined") {
        window.localStorage.setItem("bread.price-event-seen", String(seen.current.price));
        window.localStorage.setItem("bread.news-event-seen", String(seen.current.news));
        window.localStorage.setItem("bread.alert-event-seen", String(seen.current.alerts));
      }
    } catch {
      /* Monitoring failure must not interrupt navigation. */
    }
  }, []);
  usePolling(loadNotifications, 30_000, true);
  const loadIndices = useCallback(async () => {
    try {
      const data = await api.get<{indices: IndexItem[]}>("/market/indices");
      setIndices(data.indices || []);
    } catch {
      /* Index strip stays on the last successful payload. */
    }
  }, []);
  usePolling(loadIndices, 60_000, true);
  useEffect(() => {
    let active = true;
    setResults([]); setSelected(0); setError("");
    if (!query.trim()) { setLoading(false); return; }
    setLoading(true);
    const timer = setTimeout(() => {
      api.get<SearchResult[]>(`/company/search?q=${encodeURIComponent(query.trim())}`)
        .then((data) => { if (active) setResults(data); })
        .catch((e: Error) => { if (active) setError(e.message); })
        .finally(() => { if (active) setLoading(false); });
    }, 250);
    return () => { active = false; clearTimeout(timer); };
  }, [query]);
  useEffect(() => {
    const click = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const keys = (e: KeyboardEvent) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); input.current?.focus(); setOpen(true); } };
    document.addEventListener("mousedown", click);
    document.addEventListener("keydown", keys);
    return () => { document.removeEventListener("mousedown", click); document.removeEventListener("keydown", keys); };
  }, []);
  const go = (ticker: string) => {
    setDefaultTicker(ticker); setOpen(false); setQuery("");
    router.push(`/?ticker=${encodeURIComponent(ticker)}`);
  };
  return <header className="terminal-topbar">
    <button className="icon-button mobile-only" title="Open navigation" aria-label="打开全部导航" aria-controls="bread-navigation" onClick={() => window.dispatchEvent(new Event("bread:menu"))}><Menu size={18}/></button>
    <div className="company-search" ref={box}>
      <Search size={15} />
      <input ref={input} aria-label="Search company or ticker" role="combobox" aria-expanded={open && !!query} aria-controls="company-results" aria-autocomplete="list" value={query} placeholder="Search company, ticker..." onChange={(e) => { setQuery(e.target.value); setOpen(true); }} onFocus={() => setOpen(true)} onKeyDown={(e) => {
        if (e.key === "Escape") setOpen(false);
        if (e.key === "ArrowDown") { e.preventDefault(); setSelected((v) => Math.min(v + 1, results.length - 1)); }
        if (e.key === "ArrowUp") { e.preventDefault(); setSelected((v) => Math.max(0, v - 1)); }
        if (e.key === "Enter" && query.trim()) { e.preventDefault(); go(results[selected]?.ticker || query.trim().toUpperCase()); }
      }}/>
      {query && <button title="Clear search" onClick={() => setQuery("")}><X size={13}/></button>}
      {open && query && <div id="company-results" className="search-results" role="listbox">
        {loading && <div className="search-message">Searching...</div>}
        {error && <div className="search-message value-negative">{error}</div>}
        {!loading && !error && !results.length && <div className="search-message">No matching companies</div>}
        {results.slice(0, 8).map((result, index) => <button role="option" aria-selected={index === selected} className={index === selected ? "selected" : ""} key={result.ticker} onClick={() => go(result.ticker)}><strong>{result.ticker}</strong><span>{result.name}</span><small>{result.exchange}</small></button>)}
      </div>}
    </div>
    <div className="market-strip">{indices.slice(0,4).map((item) => <div key={item.symbol}><strong>{item.name}</strong><span>{item.price == null ? "--" : Number(item.price).toLocaleString("en-US", {maximumFractionDigits:2})}</span><span className={(item.change_percent ?? 0) >= 0 ? "value-positive" : "value-negative"}>{item.change_percent == null ? "--" : `${item.change_percent >= 0 ? "+" : ""}${Number(item.change_percent).toFixed(2)}%`}</span></div>)}</div>
    <div className="topbar-actions">
      <Link href="/?view=pool" className="icon-button" title={`预警${unread ? ` · ${unread} 条新信息` : ""}`} onClick={() => {setUnread(0); setAlert(null);}}><Bell size={16}/>{unread > 0 && <sup>{unread}</sup>}</Link>
      <Link href="/settings" className="icon-button" title="Data sources"><Settings size={16}/></Link>
      <Link href="/settings/preferences" className="profile-button" title="Preferences">INV</Link>
    </div>
    {alert && <div className="bread-alert-toast" role="alert"><Link href={`/?ticker=${encodeURIComponent(alert.ticker)}&view=${alert.view}`} onClick={() => setAlert(null)}><strong>{alert.ticker}</strong> {alert.text}</Link><button className="icon-button" title="关闭提示" onClick={() => setAlert(null)}><X size={14}/></button></div>}
  </header>;
}
