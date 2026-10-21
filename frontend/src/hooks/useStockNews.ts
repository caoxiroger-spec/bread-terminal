"use client";

import { useCallback, useEffect, useMemo, useSyncExternalStore } from "react";
import api from "@/services/api";
import { normalizeNewsTicker } from "@/components/news/newsUtils";
import type { NewsDays, StockNewsResponse } from "@/components/news/types";

interface NewsSnapshot {
  data: StockNewsResponse | null;
  error: string | null;
  pending: boolean;
  refreshing: boolean;
}

interface NewsEntry {
  ticker: string;
  days: NewsDays;
  snapshot: NewsSnapshot;
  listeners: Set<() => void>;
  requestId: number;
  inFlight: Promise<void> | null;
  updatedAt: number;
  lastUsedAt: number;
}

const INITIAL: NewsSnapshot = { data: null, error: null, pending: false, refreshing: false };
const CACHE_TTL = 60_000;
const UNUSED_TTL = 5 * 60_000;
const entries = new Map<string, NewsEntry>();

function getEntry(ticker: string, days: NewsDays): NewsEntry {
  const key = JSON.stringify([ticker, days, 30]);
  const now = Date.now();
  entries.forEach((entry, cachedKey) => {
    if (!entry.listeners.size && !entry.inFlight && now - entry.lastUsedAt > UNUSED_TTL) {
      entries.delete(cachedKey);
    }
  });
  let entry = entries.get(key);
  if (!entry) {
    entry = {
      ticker, days, snapshot: INITIAL, listeners: new Set(), requestId: 0,
      inFlight: null, updatedAt: 0, lastUsedAt: now,
    };
    entries.set(key, entry);
  }
  entry.lastUsedAt = now;
  return entry;
}

function publish(entry: NewsEntry, snapshot: NewsSnapshot) {
  entry.snapshot = snapshot;
  entry.listeners.forEach((listener) => listener());
}

function load(entry: NewsEntry, refresh = false): Promise<void> {
  if (!entry.ticker) return Promise.resolve();
  // A refresh supersedes an initial fetch; simultaneous refreshes share one request.
  if (entry.inFlight && (!refresh || entry.snapshot.refreshing)) return entry.inFlight;
  if (!refresh && entry.updatedAt && Date.now() - entry.updatedAt < CACHE_TTL) {
    return Promise.resolve();
  }
  const requestId = ++entry.requestId;
  publish(entry, { ...entry.snapshot, error: null, pending: true, refreshing: refresh });

  const request = (async () => {
    try {
      const data = await api.get<StockNewsResponse>(
        `/company/${encodeURIComponent(entry.ticker)}/news?refresh=${refresh}&days=${entry.days}&limit=30`,
      );
      if (entry.requestId !== requestId) return;
      if (normalizeNewsTicker(data?.ticker || "") !== entry.ticker) {
        throw new Error("新闻响应的股票代码不匹配，请重试");
      }
      if (!Array.isArray(data.articles) || !Array.isArray(data.highlights) || !Array.isArray(data.sources)) {
        throw new Error("新闻数据格式不完整，请重试");
      }
      entry.updatedAt = Date.now();
      publish(entry, { data, error: null, pending: false, refreshing: false });
    } catch (error) {
      if (entry.requestId !== requestId) return;
      publish(entry, {
        ...entry.snapshot,
        error: error instanceof Error ? error.message : "新闻请求失败，请重试",
        pending: false,
        refreshing: false,
      });
    } finally {
      if (entry.requestId === requestId) {
        entry.inFlight = null;
        entry.lastUsedAt = Date.now();
      }
    }
  })();
  entry.inFlight = request;
  return request;
}

/** Shared by all news panels. A new key reads its own snapshot on the first render. */
export function useStockNews(ticker: string, { days = 7 }: { days?: NewsDays } = {}) {
  const normalizedTicker = normalizeNewsTicker(ticker);
  const entry = useMemo(() => getEntry(normalizedTicker, days), [normalizedTicker, days]);
  const subscribe = useCallback((listener: () => void) => {
    entry.listeners.add(listener);
    return () => {
      entry.listeners.delete(listener);
      entry.lastUsedAt = Date.now();
    };
  }, [entry]);
  const getSnapshot = useCallback(() => entry.snapshot, [entry]);
  const snapshot = useSyncExternalStore(subscribe, getSnapshot, () => INITIAL);

  useEffect(() => { void load(entry); }, [entry]);
  const refresh = useCallback(() => load(entry, true), [entry]);

  return {
    ticker: normalizedTicker,
    days,
    data: snapshot.data,
    error: snapshot.error,
    loading: Boolean(normalizedTicker) && !snapshot.data && (snapshot.pending || !snapshot.error),
    refreshing: snapshot.refreshing,
    fetching: snapshot.pending,
    refresh,
  };
}

export type StockNewsState = ReturnType<typeof useStockNews>;
