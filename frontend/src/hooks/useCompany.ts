"use client";

import { useCallback, useEffect, useState } from "react";
import { isRealMarket } from "@/utils/market";
import api from "@/services/api";
import type { Company, DCFResult, MarketData, SearchResult } from "@/types";

export function useSearch() {
  const [results, setResults] = useState<SearchResult[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const search = useCallback(async (query: string) => {
    if (!query.trim()) return;
    setLoading(true);
    setError(null);
    try {
      const data = await api.get<SearchResult[]>(`/company/search?q=${encodeURIComponent(query)}`);
      setResults(data);
    } catch (e) {
      setError((e as Error).message);
      setResults([]);
    } finally {
      setLoading(false);
    }
  }, []);

  return { results, loading, error, search };
}

export function useCompany(ticker: string | undefined) {
  const [company, setCompany] = useState<Company | null>(null);
  const [market, setMarket] = useState<MarketData | null>(null);
  const [dcf, setDcf] = useState<DCFResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [marketError, setMarketError] = useState<string | null>(null);

  useEffect(() => {
    setCompany(null);
    setMarket(null);
    setDcf(null);
    setMarketError(null);
    setError(null);
    if (!ticker) return;
    let active = true;
    let refreshing = false;
    const refresh = async () => {
      if (refreshing) return;
      refreshing = true;
      try {
        const fresh = await api.get<MarketData>(`/company/${ticker}/market?refresh=true`);
        if (!active) return;
        const valid = isRealMarket(fresh);
        setMarketError(valid ? null : fresh.warning || "刷新未取得真实行情");
        // Preserve the last real snapshot and its original quote time. A demo
        // fallback may be shown only when no real snapshot has been obtained.
        setMarket(previous => !valid && isRealMarket(previous) ? previous : fresh);
      } catch {
        if (active) setMarketError("行情刷新失败，保留的报价仅供参考");
      } finally {
        refreshing = false;
      }
    };
    setLoading(true);
    api.get<Company>(`/company/${ticker}`)
      .then(comp => { if (active) setCompany(comp); })
      .catch(e => { if (active) setError((e as Error).message); })
      .finally(() => { if (active) setLoading(false); });
    (async () => {
      try {
        const cached = await api.get<MarketData>(`/company/${ticker}/market`);
        if (active) setMarket(cached);
      } catch {
        if (active) setMarketError("行情加载失败");
      }
      if (active) void refresh();
    })();
    // Retry failures and allow recovery without remounting the company page.
    const timer = setInterval(() => void refresh(), 60_000);
    return () => { active = false; clearInterval(timer); };
  }, [ticker]);

  return { company, market, marketError, dcf, setDcf, loading, error };
}
