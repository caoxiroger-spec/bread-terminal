"use client";

import Link from "next/link";
import { CalendarDays, TrendingUp, Megaphone, ShieldAlert } from "lucide-react";
import type { XEventsResult } from "@/types";

interface Props {
  ticker: string;
  events?: XEventsResult | null;
}

const KNOWN = ["earnings", "upgrade", "rumor", "policy"] as const;
type KnownType = (typeof KNOWN)[number];

const icons: Record<KnownType, typeof CalendarDays> = {
  earnings: CalendarDays,
  upgrade: TrendingUp,
  rumor: Megaphone,
  policy: ShieldAlert,
};

const colors: Record<KnownType, string> = {
  earnings: "text-terminal-accent",
  upgrade: "text-terminal-positive",
  rumor: "text-terminal-warning",
  policy: "text-terminal-negative",
};

export default function EventsList({ ticker, events }: Props) {
  if (!events || !events.data_available || events.events.length === 0) {
    return (
      <div className="panel">
        <div className="panel-header">
          <span>Recent Events</span>
        </div>
        <div className="p-8 text-center text-xs text-terminal-muted">暂无检测到事件</div>
      </div>
    );
  }

  return (
    <div className="panel">
      <div className="panel-header">
        <span>Recent Events</span>
        <Link href={`/company/${ticker}/x`} className="text-xxs text-terminal-accent hover:underline">
          View All
        </Link>
      </div>
      <div className="p-4 space-y-3">
        {events.events.map((e, i) => {
          const type = (
            KNOWN.includes(e.event_type as KnownType) ? e.event_type : "rumor"
          ) as KnownType;
          const Icon = icons[type];
          return (
            <div key={e.post_id ?? `${e.title}-${i}`} className="flex gap-3">
              <div className={`mt-0.5 ${colors[type]}`}>
                <Icon className="w-4 h-4" />
              </div>
              <div>
                <div className="flex items-center gap-2">
                  <span className="text-xs font-semibold text-terminal-text">{e.title}</span>
                  <span className="text-xxs text-terminal-muted">
                    {e.posted_at ? String(e.posted_at).slice(0, 10) : ""}
                  </span>
                </div>
                {e.text && <p className="text-xs text-terminal-muted mt-0.5">{e.text}</p>}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
