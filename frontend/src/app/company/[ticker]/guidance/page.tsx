"use client";

import { useParams } from "next/navigation";
import Link from "next/link";
import { useEffect, useState } from "react";
import { ExternalLink, Mic, Video, Newspaper } from "lucide-react";
import { api } from "@/services/api";

interface GuidanceItem {
  title: string;
  url: string;
  kind: string;
  date?: string;
}

interface GuidanceSection {
  key: string;
  title: string;
  description?: string;
  items: GuidanceItem[];
}

interface GuidanceResult {
  ticker: string;
  company_name?: string;
  data_available: boolean;
  is_demo?: boolean;
  note?: string;
  sections: GuidanceSection[];
}

const KIND_META: Record<string, { icon: React.ReactNode; cls: string }> = {
  guidance: { icon: <Newspaper className="w-4 h-4" />, cls: "bg-blue-500/15 text-blue-300 border-blue-500/30" },
  earnings_call: { icon: <Mic className="w-4 h-4" />, cls: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30" },
  interview: { icon: <Video className="w-4 h-4" />, cls: "bg-purple-500/15 text-purple-300 border-purple-500/30" },
};

const KIND_LABEL: Record<string, string> = {
  guidance: "指引/业绩",
  earnings_call: "电话会",
  interview: "访谈",
};

export default function GuidancePage() {
  const { ticker } = useParams<{ ticker: string }>();
  const [data, setData] = useState<GuidanceResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    (async () => {
      setLoading(true);
      try {
        const res = await api.get<GuidanceResult>(`/company/${ticker}/guidance`);
        setData(res);
      } catch {
        setError("管理层指引数据加载失败");
      } finally {
        setLoading(false);
      }
    })();
  }, [ticker]);

  return (
    <div className="phone-guidance space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">管理层指引数据</h1>
          <p className="text-sm text-terminal-muted">
            {data?.company_name ? `${data.company_name} (${ticker}) · ` : `${ticker} · `}
            电话会录音 · 管理层访谈 · 官方指引材料
          </p>
        </div>
        <Link href={`/company/${ticker}`} className="text-sm text-blue-400">
          ← 返回概览
        </Link>
      </div>

      {loading && <p className="text-terminal-muted">加载中...</p>}
      {error && <p className="text-red-400">{error}</p>}

      {data?.note && (
        <div className="rounded-md border border-amber-500/40 bg-amber-500/10 px-4 py-2 text-sm text-amber-300">
          {data.note}
        </div>
      )}

      {!loading && !error && data && (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          {data.sections
            .filter((s) => s.items.length > 0)
            .map((section) => (
              <div
                key={section.key}
                className={`panel ${section.key === "earnings_calls" ? "lg:col-span-2" : ""}`}
              >
                <div className="panel-header">{section.title}</div>
                {section.description && (
                  <div className="px-4 pt-3 text-xs text-terminal-muted">{section.description}</div>
                )}
                <div className="divide-y divide-terminal-border/50">
                  {section.items.map((it, idx) => {
                    const meta = KIND_META[it.kind] ?? KIND_META.interview;
                    const label = KIND_LABEL[it.kind] ?? "";
                    return (
                      <a
                        key={idx}
                        href={it.url}
                        target="_blank"
                        rel="noreferrer"
                        className="flex items-center gap-3 p-4 transition-colors hover:bg-terminal-bg/50"
                      >
                        <span
                          className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-md border ${meta.cls}`}
                        >
                          {meta.icon}
                        </span>
                        <span className="min-w-0 flex-1">
                          <span className="block text-sm font-medium text-terminal-fg">{it.title}</span>
                          {it.date && <span className="text-xs text-terminal-muted">{it.date}</span>}
                        </span>
                        {label && (
                          <span
                            className={`phone-guidance-kind rounded border px-1.5 py-0.5 text-xxs ${meta.cls}`}
                          >
                            {label}
                          </span>
                        )}
                        <ExternalLink className="h-4 w-4 shrink-0 text-terminal-muted" />
                      </a>
                    );
                  })}
                </div>
              </div>
            ))}
        </div>
      )}
    </div>
  );
}
