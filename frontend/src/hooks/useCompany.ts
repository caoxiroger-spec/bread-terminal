"use client";

import { useCallback, useEffect, useState } from "react";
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

  useEffect(() => {
    if (!ticker) return;
    let active = true;
    (async () => {
      setLoading(true);
      setError(null);
      try {
        const [comp, mkt] = await Promise.all([
          api.get<Company>(`/company/${ticker}`),
          api.get<MarketData>(`/company/${ticker}/market`),
        ]);
        if (!active) return;
        setCompany(comp);
        setMarket(mkt);
        // Stale-while-revalidate: 先用缓存快显首屏,再强制刷新最新行情
        // (绕过后端 30s 行情缓存),几秒内价格更新为实时数据。
        api
          .get<MarketData>(`/company/${ticker}/market?refresh=true`)
          .then((fresh) => {
            if (active && fresh?.data_available !== false) setMarket(fresh);
          })
          .catch(() => {});
      } catch (e) {
        if (active) setError((e as Error).message);
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [ticker]);

  return { company, market, dcf, setDcf, loading, error };
}
