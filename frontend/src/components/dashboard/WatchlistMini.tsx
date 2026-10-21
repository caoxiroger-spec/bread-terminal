"use client";

import Link from "next/link";
import { ArrowDownRight, ArrowUpRight, Newspaper } from "lucide-react";

interface Stock {
  ticker: string;
  price: number | null;
  dcf: number | null;
  upside: number | null;
  wacc: number | null;
  xSentiment?: string;
}

interface Props {
  stocks?: Stock[];
  selected?: string;
  onSelect?: (ticker: string) => void;
}

const defaultStocks: Stock[] = [
  { ticker: "NVDA", price: null, dcf: null, upside: null, wacc: null, xSentiment: "--" },
  { ticker: "AVGO", price: null, dcf: null, upside: null, wacc: null, xSentiment: "--" },
  { ticker: "AMD", price: null, dcf: null, upside: null, wacc: null, xSentiment: "--" },
  { ticker: "MU", price: null, dcf: null, upside: null, wacc: null, xSentiment: "--" },
  { ticker: "TSM", price: null, dcf: null, upside: null, wacc: null, xSentiment: "--" },
];

function hasNumber(value: number | null | undefined): value is number {
  return value != null && Number.isFinite(value);
}

export default function WatchlistMini({ stocks = defaultStocks, selected, onSelect }: Props) {
  return (
    <div className="panel">
      <div className="panel-header">
        <span>My Watchlist</span>
        <Link href="/watchlist" className="text-xxs text-terminal-accent hover:underline">
          View All
        </Link>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-xs">
          <thead>
            <tr className="border-b border-terminal-border text-terminal-muted">
              <th className="text-left px-4 py-2 font-medium">Ticker</th>
              <th className="text-right px-2 py-2 font-medium">Price</th>
              <th className="text-right px-2 py-2 font-medium">DCF (Base)</th>
              <th className="text-right px-2 py-2 font-medium">Upside</th>
              <th className="text-right px-2 py-2 font-medium">WACC</th>
              <th className="text-right px-2 py-2 font-medium">新闻</th>
            </tr>
          </thead>
          <tbody>
            {stocks.map((stock) => {
              const upside = stock.upside;
              const hasUpside = hasNumber(upside);
              const isUp = hasUpside && upside >= 0;
              return (
                <tr
                  key={stock.ticker}
                  onClick={() => onSelect?.(stock.ticker)}
                  className={[
                    "border-b border-terminal-border/50 cursor-pointer transition-colors",
                    selected === stock.ticker ? "bg-terminal-accent/10" : "hover:bg-terminal-bg/50",
                  ].join(" ")}
                >
                  <td className="px-4 py-2 font-bold text-terminal-text">{stock.ticker}</td>
                  <td className="text-right px-2 py-2 text-terminal-muted">
                    {hasNumber(stock.price) ? `$${stock.price.toFixed(2)}` : "--"}
                  </td>
                  <td className="text-right px-2 py-2 text-terminal-muted">
                    {hasNumber(stock.dcf) ? `$${stock.dcf.toFixed(2)}` : "--"}
                  </td>
                  <td className="text-right px-2 py-2">
                    <span className={hasUpside ? isUp ? "value-positive" : "value-negative" : "text-terminal-muted"}>
                      {hasUpside && (isUp ? <ArrowUpRight className="inline w-3 h-3" /> : <ArrowDownRight className="inline w-3 h-3" />)}
                      {hasUpside ? `${upside.toFixed(1)}%` : "--"}
                    </span>
                  </td>
                  <td className="text-right px-2 py-2 text-terminal-muted">
                    {hasNumber(stock.wacc) ? `${stock.wacc.toFixed(1)}%` : "--"}
                  </td>
                  <td className="text-right px-2 py-2"><Link href={`/company/${encodeURIComponent(stock.ticker)}/news`} onClick={(e) => e.stopPropagation()} title={`${stock.ticker} 股票新闻`} aria-label={`${stock.ticker} 股票新闻`} className="inline-flex p-1 text-terminal-accent"><Newspaper className="h-4 w-4" /></Link></td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
