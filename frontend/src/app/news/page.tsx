"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { ExternalLink, RefreshCw } from "lucide-react";
import api from "@/services/api";
import { getDefaultTicker } from "@/utils/ticker";
import { formatTimestamp } from "@/utils/format";

interface MacroItem { id: string; title: string; summary?: string; source?: string; url?: string; published_at?: string; tag?: string }
interface MacroPayload { items: MacroItem[]; data_available: boolean; provider?: string; message?: string }

export default function NewsPage() {
  const [ticker, setTicker] = useState("NVDA");
  const [macro, setMacro] = useState<MacroPayload | null>(null);
  const [refresh, setRefresh] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  useEffect(() => setTicker(getDefaultTicker()), []);
  useEffect(() => {
    let active = true;
    setLoading(true);
    setError("");
    api.get<MacroPayload>(`/news/macro?limit=30&refresh=${refresh > 0}`)
      .then((result) => { if (active) setMacro(result); })
      .catch(() => { if (active) setError("新闻刷新失败，已有内容保留。请稍后重试。"); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [refresh]);
  return <div className="phone-page phone-news space-y-4 pr-4">
    <header className="flex flex-wrap items-center justify-between gap-3">
      <h1 className="text-xl font-semibold">宏观与市场新闻</h1>
      <div className="flex items-center gap-4">
        <Link href={`/company/${encodeURIComponent(ticker)}/news`} className="text-sm text-terminal-accent">{ticker} 股票新闻</Link>
        <button title="刷新新闻" aria-label="刷新新闻" disabled={loading} onClick={() => setRefresh((n) => n + 1)} className="btn btn-outline p-2"><RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} /></button>
      </div>
    </header>
    {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
    {loading && !macro && <p role="status" className="text-sm text-terminal-muted">新闻加载中...</p>}
    {!loading && !macro?.data_available && <p className="py-8 text-sm text-terminal-muted">{macro?.message ?? "暂无可用新闻"}</p>}
    <section className="divide-y divide-terminal-border">
      {macro?.items.map((item) => <article key={item.id} className="py-4">
        <div className="mb-2 flex flex-wrap gap-3 text-xs text-terminal-muted"><span>{item.tag}</span><span>{item.source}</span><time>{item.published_at ? formatTimestamp(item.published_at) : "发布时间未提供"}</time></div>
        <h2 className="text-sm font-semibold"><a href={item.url} target="_blank" rel="noreferrer" className="hover:text-terminal-accent">{item.title}<ExternalLink className="ml-2 inline h-3 w-3" /></a></h2>
        {item.summary && <p className="mt-2 text-sm leading-relaxed text-terminal-muted">{item.summary}</p>}
      </article>)}
    </section>
  </div>;
}
