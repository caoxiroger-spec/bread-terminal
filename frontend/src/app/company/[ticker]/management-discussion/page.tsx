"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { ExternalLink, FileText, Mic, Newspaper, Video } from "lucide-react";
import { api } from "@/services/api";

type DiscussionItem = { title: string; url: string; source?: string; date?: string; form?: string };
type DiscussionSection = { key: string; title: string; description?: string; items: DiscussionItem[] };
type DiscussionResult = { ticker: string; company_name?: string; data_available: boolean; retrieved_at?: string; sections: DiscussionSection[] };

const icons = { management_guidance: Newspaper, interviews: Video, related_news: Newspaper, sec_filings: FileText };

export default function ManagementDiscussionPage() {
  const { ticker } = useParams<{ ticker: string }>();
  const [data, setData] = useState<DiscussionResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setData(null); setError(null);
    api.get<DiscussionResult>(`/company/${ticker}/management-discussion`).then(setData).catch(() => setError("管理层讨论数据加载失败"));
  }, [ticker]);

  return (
    <div className="phone-management space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div><p className="text-xs uppercase tracking-widest text-terminal-muted">Management Discussion</p><h1 className="mt-1 text-2xl font-bold">管理层讨论</h1><p className="mt-1 text-sm text-terminal-muted">{data?.company_name || ticker} · 预期、访谈、电话会、披露与相关新闻</p></div>
        <Link href={`/company/${ticker}`} className="text-sm text-blue-400 hover:underline">返回概览</Link>
      </div>
      {error && <div className="panel p-4 text-sm text-red-400">{error}</div>}
      {!data && !error && <div className="panel p-4 text-sm text-terminal-muted">正在加载公开来源...</div>}
      {data && <>
        <div className="flex flex-wrap items-center gap-2 text-xs text-terminal-muted"><span className="rounded border border-emerald-500/30 bg-emerald-500/10 px-2 py-1 text-emerald-300">真实公开来源</span><span>官方 IR · SEC EDGAR · Google News RSS</span>{data.retrieved_at && <span>更新于 {new Date(data.retrieved_at).toLocaleString()}</span>}</div>
        <div className="grid gap-4 lg:grid-cols-2">
          {data.sections.map((section) => { const Icon = icons[section.key as keyof typeof icons] || Mic; return <section className="panel" key={section.key}>
            <div className="panel-header flex items-center gap-2"><Icon className="h-4 w-4 text-terminal-accent" />{section.title}<span className="ml-auto text-xs text-terminal-muted">{section.items.length}</span></div>
            {section.description && <p className="px-4 pt-3 text-xs text-terminal-muted">{section.description}</p>}
            <div className="divide-y divide-terminal-border/50">{section.items.length === 0 && <p className="p-4 text-sm text-terminal-muted">暂无可用条目</p>}{section.items.map((item, index) => <a key={`${item.url}-${index}`} href={item.url} target="_blank" rel="noreferrer" className="flex items-start gap-3 p-4 hover:bg-terminal-bg/50"><span className="min-w-0 flex-1"><span className="block text-sm font-medium text-terminal-fg">{item.title}</span><span className="mt-1 block text-xs text-terminal-muted">{[item.source, item.form, item.date].filter(Boolean).join(" · ")}</span></span><ExternalLink className="mt-0.5 h-4 w-4 shrink-0 text-terminal-muted" /></a>)}</div>
          </section>; })}
        </div>
      </>}
    </div>
  );
}
