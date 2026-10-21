"use client";

import { PieChart, Pie, Cell, ResponsiveContainer, Tooltip } from "recharts";

const data = [
  { name: "Positive", value: 68, color: "#22c55e" },
  { name: "Neutral", value: 21, color: "#8b98a5" },
  { name: "Negative", value: 11, color: "#ef4444" },
];

const topics = [
  { label: "Blackwell Demand", count: 284 },
  { label: "Data Center CapEx", count: 198 },
  { label: "China Export Rules", count: 156 },
  { label: "Rubin Architecture", count: 129 },
  { label: "Gross Margin", count: 97 },
];

export default function SentimentDonut() {
  return (
    <div className="panel">
      <div className="panel-header">
        <div className="flex items-center gap-2">
          <span>X Insights (24h)</span>
          <span className="flex items-center gap-1 text-xxs text-terminal-positive">
            <span className="w-1.5 h-1.5 rounded-full bg-terminal-positive animate-pulse" />
            Live
          </span>
        </div>
      </div>
      <div className="p-4">
        <div className="flex items-center gap-4">
          <div className="w-28 h-28 shrink-0">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={data}
                  dataKey="value"
                  innerRadius={32}
                  outerRadius={50}
                  paddingAngle={2}
                  stroke="none"
                >
                  {data.map((d, i) => (
                    <Cell key={i} fill={d.color} />
                  ))}
                </Pie>
                <Tooltip
                  contentStyle={{ backgroundColor: "#11161f", borderColor: "#1e2633", color: "#e6edf3" }}
                  itemStyle={{ color: "#e6edf3" }}
                  formatter={(v: number, n: string) => [`${v}%`, n]}
                />
              </PieChart>
            </ResponsiveContainer>
          </div>
          <div>
            <div className="text-xs text-terminal-muted uppercase tracking-wider">Total Posts</div>
            <div className="text-2xl font-bold text-terminal-text">1,256</div>
            <div className="mt-1 space-y-0.5">
              {data.map((d) => (
                <div key={d.name} className="flex items-center gap-2 text-xs">
                  <span className="w-2 h-2 rounded-full" style={{ backgroundColor: d.color }} />
                  <span className="text-terminal-muted">{d.name}</span>
                  <span className="font-semibold text-terminal-text ml-auto">{d.value}%</span>
                </div>
              ))}
            </div>
          </div>
        </div>

        <div className="mt-4 pt-4 border-t border-terminal-border">
          <div className="label-muted mb-2">Top Topics</div>
          <div className="space-y-1.5">
            {topics.map((t, i) => (
              <div key={t.label} className="flex items-center justify-between text-xs">
                <span className="text-terminal-text">
                  {i + 1}. {t.label}
                </span>
                <span className="font-semibold text-terminal-muted">{t.count}</span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
