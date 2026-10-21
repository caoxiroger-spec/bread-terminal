"use client";

import { useEffect, useMemo, useState } from "react";
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from "recharts";
import api from "@/services/api";
import { normalizeMarket } from "@/utils/dcf";
import type { MarketData as MarketDataT } from "@/types";

interface PricePoint {
  date: string;
  close: number;
}

interface PriceHistory {
  ticker: string;
  range: string;
  currency?: string;
  data_available: boolean;
  points: PricePoint[];
  message?: string | null;
}

interface Props {
  ticker: string;
  history?: PriceHistory | null;
  range: string;
  onRange: (r: string) => void;
}

const PERIODS = ["1M", "3M", "1Y", "5Y", "YTD"];

export default function PriceChart({ ticker, history, range, onRange }: Props) {
  const points = history?.data_available ? history.points : [];
  const [livePrice, setLivePrice] = useState<number | null>(null);
  const [lastUpdated, setLastUpdated] = useState<number | null>(null);

  // 实时更新:每 30s 拉取腾讯实时行情(本环境唯一稳定可用的真实源,不限流),覆盖最新点使末端跳动
  useEffect(() => {
    if (!ticker) return;
    let alive = true;
    const fetchLive = async () => {
      try {
        const m = normalizeMarket(await api.get<MarketDataT>(`/company/${ticker}/market`));
        if (alive && m?.price != null) {
          setLivePrice(m.price);
          setLastUpdated(Date.now());
        }
      } catch {
        /* 实时行情不可用则保留上一次的值 */
      }
    };
    fetchLive();
    const id = setInterval(fetchLive, 30000);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, [ticker]);

  // 用实时价覆盖最后一点,使曲线末端实时跳动
  const series = useMemo(() => {
    if (points.length === 0) return [];
    if (livePrice == null) return points;
    return points.map((p, i) => (i === points.length - 1 ? { ...p, close: livePrice } : p));
  }, [points, livePrice]);

  const data = useMemo(() => {
    if (series.length === 0) return [];
    return series.map((p) => ({
      date: p.date.slice(5), // MM-DD
      price: Number(p.close.toFixed(2)),
    }));
  }, [series]);

  const latest = series.length ? series[series.length - 1].close : livePrice ?? null;
  const first = series.length ? series[0].close : null;
  const changePct = first && latest ? ((latest / first - 1) * 100).toFixed(2) : null;
  const displayPrice = livePrice ?? latest;

  return (
    <div className="panel">
      <div className="panel-header">
        <span className="flex items-center gap-2">
          Price Performance ({ticker})
          <span className="flex items-center gap-1">
            <span className="relative flex h-2 w-2">
              <span className="absolute inline-flex h-2 w-2 rounded-full bg-terminal-positive opacity-75 animate-ping" />
              <span className="relative inline-flex h-2 w-2 rounded-full bg-terminal-positive" />
            </span>
            <span className="text-xxs text-terminal-positive">Live</span>
          </span>
        </span>
        <div className="flex items-center gap-1">
          {PERIODS.map((p) => (
            <button
              key={p}
              onClick={() => onRange(p)}
              className={`px-2 py-0.5 rounded text-xxs font-semibold ${
                p === range ? "bg-terminal-accent text-white" : "text-terminal-muted hover:text-terminal-text"
              }`}
            >
              {p}
            </button>
          ))}
        </div>
      </div>

      {series.length > 0 ? (
        <>
          <div className="px-4 pt-2 text-xs text-terminal-muted flex items-center justify-between">
            <span>相对区间起点 {changePct != null ? `${changePct}%` : ""}</span>
            <span>
              实时 $
              {displayPrice?.toLocaleString("en-US", { maximumFractionDigits: 2 })}
              {lastUpdated ? ` · ${new Date(lastUpdated).toLocaleTimeString()}` : ""}
            </span>
          </div>
          <div className="p-4 h-64">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={data} margin={{ top: 10, right: 10, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e2633" vertical={false} />
                <XAxis
                  dataKey="date"
                  tick={{ fill: "#8b98a5", fontSize: 10 }}
                  axisLine={false}
                  tickLine={false}
                  minTickGap={40}
                />
                <YAxis
                  tick={{ fill: "#8b98a5", fontSize: 10 }}
                  axisLine={false}
                  tickLine={false}
                  tickFormatter={(v: number) => `$${v.toFixed(0)}`}
                />
                <Tooltip
                  contentStyle={{ backgroundColor: "#11161f", borderColor: "#1e2633", color: "#e6edf3" }}
                  itemStyle={{ color: "#e6edf3" }}
                  formatter={(v: number) => [`$${v.toFixed(2)}`, "股价"]}
                />
                <Line
                  type="monotone"
                  dataKey="price"
                  name={`${ticker} 股价`}
                  stroke="#22c55e"
                  strokeWidth={2}
                  dot={false}
                  isAnimationActive={false}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </>
      ) : livePrice != null ? (
        <div className="p-8 text-center">
          <div className="text-2xl font-bold text-terminal-text">
            ${livePrice.toLocaleString("en-US", { maximumFractionDigits: 2 })}
          </div>
          <div className="text-xs text-terminal-muted mt-1">
            实时行情(腾讯) · {lastUpdated ? new Date(lastUpdated).toLocaleTimeString() : ""} · 历史走势源暂不可用
          </div>
        </div>
      ) : (
        <div className="p-8 text-center text-xs text-terminal-muted">
          价格数据不可用{history?.message ? `:${history.message}` : ""}
        </div>
      )}
    </div>
  );
}
