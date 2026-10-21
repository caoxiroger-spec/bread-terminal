"use client";

import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Cell, ReferenceLine } from "recharts";
import { formatYiUsd } from "@/utils/format";

interface Props {
  data?: { name: string; value: number }[];
  currency?: string;
}

export function bridgeSteps(data: { name: string; value: number }[]) {
  let cumulative = 0;
  return data.filter((item) => !/share/i.test(item.name)).map((item) => {
    const total = /^(Enterprise Value|Equity Value)$/i.test(item.name);
    const start = total ? 0 : cumulative;
    const end = total ? item.value : cumulative + item.value;
    cumulative = end;
    return { ...item, span: [Math.min(start, end), Math.max(start, end)], color: total ? "#3b82f6" : item.value < 0 ? "#ef4444" : "#22c55e" };
  });
}

/** 把长英文标签按词拆行(最多 3 行),避免 X 轴标签互相重叠 */
function wrapLabel(label: string, maxChars = 10, maxLines = 3): string[] {
  const words = label.split(/\s+/).filter(Boolean);
  const lines: string[] = [];
  let cur = "";
  for (const w of words) {
    const next = cur ? `${cur} ${w}` : w;
    if (next.length <= maxChars) {
      cur = next;
    } else {
      if (cur) lines.push(cur);
      cur = w;
    }
    if (lines.length >= maxLines) break;
  }
  if (cur && lines.length < maxLines) lines.push(cur);
  return lines.slice(0, maxLines);
}

function WrapTick(props: { x?: number; y?: number; payload?: { value?: string } }) {
  const { x = 0, y = 0, payload } = props;
  const lines = wrapLabel(String(payload?.value ?? ""));
  return (
    <text x={x} y={y} dy={8} textAnchor="middle" fill="#8b98a5" fontSize={10}>
      {lines.map((l, i) => (
        <tspan key={`${i}-${l}`} x={x} dy={i === 0 ? 0 : 12}>
          {l}
        </tspan>
      ))}
    </text>
  );
}

export default function BridgeChart({ data, currency = "USD" }: Props) {
  // "Intrinsic / Share" 是每股价值(几十美元),与十亿级现金流条目共用一个
  // 刻度会把其他柱全部压扁,这里单独摘出来放在标题栏展示。
  const perShare = data?.find((d) => /share/i.test(d.name));
  const bars = bridgeSteps(data ?? []);

  if (!data || data.length === 0) {
    return (
      <div className="panel h-full flex flex-col">
        <div className="panel-header">
          <span>DCF Bridge (Base Case)</span>
        </div>
        <div className="p-8 text-center text-xs text-terminal-muted">DCF 桥接数据不可用</div>
      </div>
    );
  }

  return (
    <div className="panel h-full flex flex-col">
      <div className="panel-header flex items-center justify-between">
        <span>DCF Bridge ({currency} B)</span>
        {perShare && (
          <span className="text-xs font-semibold text-terminal-accent">
            {currency === "USD" ? "$" : currency + " "}{perShare.value.toFixed(2)} / share
          </span>
        )}
      </div>
      <div className="p-4 flex-1 min-h-0">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={bars} margin={{ top: 10, right: 10, left: 0, bottom: 10 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#1e2633" vertical={false} />
            <XAxis
              dataKey="name"
              tick={<WrapTick />}
              axisLine={{ stroke: "#1e2633" }}
              tickLine={false}
              interval={0}
              height={50}
            />
            <YAxis
              tick={{ fill: "#8b98a5", fontSize: 10 }}
              axisLine={false}
              tickLine={false}
              width={42}
              tickFormatter={(v: number) => (v / 1e9).toLocaleString("en-US", { maximumFractionDigits: 0 })}
            />
            <Tooltip
              contentStyle={{ backgroundColor: "#11161f", borderColor: "#1e2633", color: "#e6edf3" }}
              itemStyle={{ color: "#e6edf3" }}
              formatter={(_value, _name, item) => [formatYiUsd(item.payload.value, currency), "Value"]}
            />
            <ReferenceLine y={0} stroke="#1e2633" />
            <Bar dataKey="span" radius={[2, 2, 0, 0]} maxBarSize={56}>
              {bars.map((step, i) => (
                <Cell key={`c-${i}`} fill={step.color} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
