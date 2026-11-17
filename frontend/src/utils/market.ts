import type { MarketData } from "@/types";

// Conservative display policy, not an exchange-session calendar. A close older
// than 24h remains visible as a historical quote, but cannot drive upside.
export const MAX_QUOTE_AGE_MS = 24 * 60 * 60 * 1000;

export function isRealMarket(market: MarketData | null): boolean {
  return !!market && market.data_available === true && !market.is_demo
    && market.source?.provider !== "mock"
    && typeof market.price === "number" && Number.isFinite(market.price) && market.price > 0;
}

export function quoteTime(market: MarketData | null): number | null {
  // Require a timezone: never guess the provider's timezone or use last_updated
  // (which is the HTTP/cache fetch time).
  const value = market?.market_time;
  if (!value || !/(Z|[+-]\d{2}:?\d{2})$/i.test(value)) return null;
  const time = Date.parse(value);
  return Number.isFinite(time) ? time : null;
}

export function marketStatus(market: MarketData | null, refreshError?: string | null, now = Date.now()) {
  if (market?.is_demo || market?.source?.provider === "mock") return "demo";
  if (!isRealMarket(market)) return "unavailable";
  const time = quoteTime(market);
  if (refreshError || time === null || time > now + 60_000 || now - time > MAX_QUOTE_AGE_MS) return "stale";
  return "real";
}

export const marketLabels = {
  real: "真实报价", demo: "模拟报价（不用于估值比较）",
  stale: "过期或未核验报价（仅供参考）", unavailable: "行情不可用",
};
