"use client";

import { useState } from "react";
import Link from "next/link";
import api from "@/services/api";
import type { XImpactsResult } from "@/types";

interface Props {
  ticker: string;
  impacts?: XImpactsResult | null;
}

type ImpactType = NonNullable<XImpactsResult["impacts"]>[number];

export default function ImpactList({ ticker, impacts }: Props) {
  const [applied, setApplied] = useState<string[]>([]);

  const apply = async (postId: string, impact: ImpactType["impact"]) => {
    try {
      await api.post(`/company/${ticker}/x/apply-impact`, { impact });
      setApplied((s) => [...s, postId]);
    } catch {
      // ignore
    }
  };

  if (!impacts || !impacts.data_available || impacts.impacts.length === 0) {
    return (
      <div className="panel">
        <div className="panel-header">
          <span>AI DCF Impact Analysis</span>
        </div>
        <div className="p-8 text-center text-xs text-terminal-muted">暂无 DCF 影响建议</div>
      </div>
    );
  }

  return (
    <div className="panel">
      <div className="panel-header">
        <span>AI DCF Impact Analysis</span>
        <Link href={`/company/${ticker}/x`} className="text-xxs text-terminal-accent hover:underline">
          View All
        </Link>
      </div>
      <div className="p-4 space-y-3">
        {impacts.impacts.map((imp, idx) => {
          const pid = imp.post_id ?? `imp-${idx}`;
          const text = imp.text ?? "";
          const ass = imp.impact?.assumptions ?? [];
          const firstDir = ass[0]?.direction;
          const sentiment =
            firstDir === "up" ? "Positive" : firstDir === "down" ? "Negative" : "Neutral";
          const metrics = ass
            .map((a) => `${a.assumption} ${a.direction === "up" ? "↑" : "↓"}${a.suggested_delta ?? ""}`)
            .join("  ");
          const probability = ass[0]?.probability ?? "—";
          const done = applied.includes(pid);
          return (
            <div key={pid} className="p-3 rounded-lg border border-terminal-border bg-terminal-bg">
              <div className="flex items-start justify-between gap-2 mb-1">
                <div className="font-semibold text-sm text-terminal-text">{text}</div>
                <span
                  className={`text-xxs px-1.5 py-0.5 rounded font-semibold whitespace-nowrap ${
                    sentiment === "Positive"
                      ? "bg-terminal-positive/10 text-terminal-positive"
                      : sentiment === "Negative"
                      ? "bg-terminal-negative/10 text-terminal-negative"
                      : "bg-terminal-muted/10 text-terminal-muted"
                  }`}
                >
                  {sentiment}
                </span>
              </div>
              <div className="flex items-center justify-between text-xs mt-2">
                <span className="text-terminal-text font-medium">{metrics}</span>
                <span className="text-terminal-muted">Prob: {probability}</span>
              </div>
              <button
                onClick={() => apply(pid, imp.impact)}
                disabled={done}
                className={`mt-2 w-full btn py-1 text-xxs ${
                  done ? "btn-outline" : "btn-primary"
                }`}
              >
                {done ? "✓ 已应用" : "Apply"}
              </button>
            </div>
          );
        })}
      </div>
    </div>
  );
}
