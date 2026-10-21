"use client";

interface Props {
  data?: Record<string, string | number> | null;
}

export default function MarketData({ data }: Props) {
  const entries = data ? Object.entries(data) : [];
  return (
    <div className="panel">
      <div className="panel-header">
        <span>Market Data</span>
      </div>
      {entries.length === 0 ? (
        <div className="p-4 text-xs text-terminal-muted">Market data unavailable.</div>
      ) : (
        <div className="p-3 grid grid-cols-2 gap-x-4 gap-y-2">
          {entries.map(([key, value]) => (
            <div key={key} className="flex justify-between text-xs py-1 border-b border-terminal-border/50 last:border-0">
              <span className="text-terminal-muted">{key}</span>
              <span className="font-semibold text-terminal-text">{value}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
