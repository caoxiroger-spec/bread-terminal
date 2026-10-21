"use client";

import { Star, CheckCircle2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "@/services/api";
import type { CompanyProfile, EarningsInfo } from "@/types";

interface Props {
  company: CompanyProfile;
  market: {
    price?: number | null;
    change_percent?: number | null;
    market_cap?: number | null;
    enterprise_value?: number | null;
    fifty_two_week_high?: number | null;
    fifty_two_week_low?: number | null;
  };
  lastEarnings?: string;
  earningsResult?: "Beat" | "Miss" | "Meet" | null;
  earnings?: EarningsInfo | null;
}

function fmtCurrency(n?: number | null, digits = 2) {
  if (n == null) return "--";
  return n.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}
function fmtPct(n?: number | null) {
  if (n == null) return "--";
  const sign = n > 0 ? "+" : "";
  return `${sign}${n.toFixed(2)}%`;
}
function fmtCompact(n?: number | null) {
  if (n == null) return "--";
  if (Math.abs(n) >= 1e12) return `${(n / 1e12).toFixed(2)}T`;
  if (Math.abs(n) >= 1e9) return `${(n / 1e9).toFixed(2)}B`;
  if (Math.abs(n) >= 1e6) return `${(n / 1e6).toFixed(2)}M`;
  return n.toFixed(2);
}

export default function CompanyHeader({ company, market, lastEarnings, earningsResult, earnings }: Props) {
  const [watching, setWatching] = useState(false);
  const [watchlistKnown, setWatchlistKnown] = useState(false);
  const [watchlistBusy, setWatchlistBusy] = useState(true);
  const [watchlistError, setWatchlistError] = useState<string | null>(null);
  const watchlistRequest = useRef(0);
  const watchlistOperation = useRef<number | null>(null);
  const currentTicker = useRef(company.ticker);
  currentTicker.current = company.ticker;

  const loadWatchlist = async () => {
    const symbol = company.ticker;
    const requestId = ++watchlistRequest.current;
    watchlistOperation.current = requestId;
    const current = () => watchlistRequest.current === requestId && currentTicker.current === symbol;
    setWatchlistBusy(true);
    setWatchlistError(null);
    setWatchlistKnown(false);
    setWatching(false);
    try {
      const items = await api.get<Array<{ ticker: string }>>("/watchlist");
      if (!current()) return;
      setWatching(items.some((item) => item.ticker.toUpperCase() === symbol.toUpperCase()));
      setWatchlistKnown(true);
    } catch (reason) {
      if (current()) setWatchlistError(reason instanceof Error ? reason.message : "Unable to load watchlist.");
    } finally {
      if (current()) {
        watchlistOperation.current = null;
        setWatchlistBusy(false);
      }
    }
  };

  useEffect(() => {
    void loadWatchlist();
    return () => {
      watchlistRequest.current += 1;
      watchlistOperation.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [company.ticker]);

  const toggleWatchlist = async () => {
    if (watchlistOperation.current !== null) return;
    if (!watchlistKnown) {
      await loadWatchlist();
      return;
    }
    const symbol = company.ticker;
    const requestId = ++watchlistRequest.current;
    const nextWatching = !watching;
    watchlistOperation.current = requestId;
    const current = () => watchlistRequest.current === requestId && currentTicker.current === symbol;
    setWatchlistBusy(true);
    setWatchlistError(null);
    try {
      if (nextWatching) await api.post("/watchlist", { ticker: symbol });
      else await api.delete(`/watchlist/${encodeURIComponent(symbol)}`);
      if (!current()) return;
      setWatching(nextWatching);
      window.dispatchEvent(new CustomEvent("bread:watchlist", { detail: { ticker: symbol, watching: nextWatching } }));
    } catch (reason) {
      if (current()) setWatchlistError(reason instanceof Error ? reason.message : "Unable to update watchlist.");
    } finally {
      if (current()) {
        watchlistOperation.current = null;
        setWatchlistBusy(false);
      }
    }
  };

  const price = market.price ?? company.price ?? null;
  const change = market.change_percent ?? company.change_percent ?? null;
  const up = change == null ? null : change >= 0;

  const resultConfig =
    earningsResult === "Beat"
      ? { cls: "value-positive", icon: <CheckCircle2 className="w-3 h-3" />, label: "Beat" }
      : earningsResult === "Miss"
      ? { cls: "value-negative", icon: null, label: "Miss" }
      : earningsResult === "Meet"
      ? { cls: "text-terminal-muted", icon: null, label: "Meet" }
      : null;

  return (
    <div className="panel p-4">
      <div className="flex flex-col lg:flex-row lg:items-center gap-4 justify-between">
        <div className="flex items-start gap-3">
          <div className="w-12 h-12 rounded-lg bg-[#76b900] flex items-center justify-center text-white font-bold text-lg shrink-0">
            {company.ticker.slice(0, 2)}
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-lg font-bold text-terminal-text">{company.name}</h1>
              <button
                type="button"
                onClick={() => void toggleWatchlist()}
                disabled={watchlistBusy}
                aria-pressed={watching}
                aria-label={!watchlistKnown ? "Retry watchlist status" : watching ? "Remove from watchlist" : "Add to watchlist"}
                title={watchlistBusy ? "Updating watchlist..." : !watchlistKnown ? "Retry watchlist status" : watching ? "Remove from watchlist" : "Add to watchlist"}
                className={`${watching ? "text-amber-400" : "text-terminal-muted"} hover:text-terminal-accent disabled:opacity-50`}
              >
                <Star className="w-4 h-4" fill={watching ? "currentColor" : "none"} />
              </button>
            </div>
            {watchlistError && <p role="alert" className="mt-1 text-xs text-red-400">{watchlistError}</p>}
            <div className="flex items-center gap-2 text-xs text-terminal-muted mt-0.5">
              <span className="font-semibold text-terminal-text">{company.ticker}</span>
              <span>•</span>
              <span>{company.exchange ?? "NASDAQ"}</span>
              {company.industry && (
                <>
                  <span>•</span>
                  <span>{company.industry}</span>
                </>
              )}
              {company.sector && (
                <>
                  <span>•</span>
                  <span>{company.sector}</span>
                </>
              )}
            </div>
          </div>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 lg:gap-8">
          <div>
            <div className="label-muted">Current Price</div>
            <div className="text-lg font-bold text-terminal-text">
              {price == null ? "--" : `$${fmtCurrency(price, 2)}`}
            </div>
            <div className={`text-xs font-semibold ${up === false ? "value-negative" : "value-positive"}`}>
              {fmtPct(change)}
            </div>
          </div>
          <div>
            <div className="label-muted">Market Cap</div>
            <div className="text-lg font-bold text-terminal-text">{fmtCompact(market.market_cap ?? company.market_cap)}</div>
          </div>
          <div>
            <div className="label-muted">Enterprise Value</div>
            <div className="text-lg font-bold text-terminal-text">{fmtCompact(market.enterprise_value ?? company.enterprise_value)}</div>
          </div>
          <div>
            <div className="label-muted">Last Earnings</div>
            <div className="text-lg font-bold text-terminal-text">{lastEarnings ?? "--"}</div>
            {lastEarnings && resultConfig ? (
              <div className={`flex items-center gap-1 text-xs ${resultConfig.cls}`}>
                {resultConfig.icon} {resultConfig.label}
              </div>
            ) : lastEarnings ? (
              <div className="text-xs text-terminal-muted">已发布</div>
            ) : (
              <div className="text-xs text-terminal-muted">数据不可用</div>
            )}
            {earnings?.is_demo && (
              <div className="mt-1 text-xxs text-amber-300" title={earnings.warning ?? "Demo earnings source"}>
                Demo source
              </div>
            )}
            {earnings?.last && (
              <div className="mt-1 space-y-0.5 text-xxs">
                {earnings.last.reported_eps != null && earnings.last.eps_estimate != null && (
                  <div className="text-terminal-muted">
                    EPS {earnings.last.reported_eps.toFixed(2)}{" "}
                    <span className="opacity-70">vs {earnings.last.eps_estimate.toFixed(2)}</span>
                  </div>
                )}
                {earnings.last.surprise_pct != null && (
                  <div
                    className={
                      earnings.last.surprise_pct >= 0 ? "value-positive" : "value-negative"
                    }
                  >
                    {earnings.last.surprise_pct > 0 ? "+" : ""}
                    {earnings.last.surprise_pct.toFixed(2)}% surprise
                  </div>
                )}
                {earnings.last.revenue_actual != null && (
                  <div className="text-terminal-muted">
                    Rev {fmtCompact(earnings.last.revenue_actual)}
                  </div>
                )}
                {earnings.next?.date && (
                  <div className="text-terminal-muted">
                    Next: {earnings.next.date}
                    {earnings.next.eps_estimate != null
                      ? ` · EPS est ${earnings.next.eps_estimate.toFixed(2)}`
                      : ""}
                  </div>
                )}
              </div>
            )}
          </div>
        </div>

        {(() => {
          const low = market.fifty_two_week_low ?? company.fifty_two_week_low;
          const high = market.fifty_two_week_high ?? company.fifty_two_week_high;
          const pct = price != null && low != null && high != null && high > low
            ? Math.min(100, Math.max(0, ((price - low) / (high - low)) * 100))
            : 50;
          return (
            <div className="hidden xl:block w-48">
              <div className="flex justify-between text-xxs text-terminal-muted mb-1">
                <span>52W Range</span>
              </div>
              <div className="h-1.5 bg-terminal-border rounded-full overflow-hidden relative">
                <div className="h-full bg-terminal-accent" style={{ width: `${pct}%` }} />
                <div
                  className="absolute top-1/2 -translate-y-1/2 w-1.5 h-1.5 bg-white rounded-full border border-terminal-accent"
                  style={{ left: `${pct}%` }}
                />
              </div>
              <div className="flex justify-between text-xxs text-terminal-muted mt-1">
                <span>${fmtCurrency(low, 2)}</span>
                <span>${fmtCurrency(high, 2)}</span>
              </div>
            </div>
          );
        })()}
      </div>
    </div>
  );
}
