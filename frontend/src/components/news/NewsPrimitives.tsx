"use client";

import type { ReactNode } from "react";
import Link from "next/link";
import { AlertCircle, ArrowRight, ExternalLink, Loader2, Newspaper, RefreshCw } from "lucide-react";
import type { StockNewsState } from "@/hooks/useStockNews";
import type { NewsImportance, NewsSummaryBasis, StockNewsArticle, StockNewsResponse } from "./types";
import { companyPath, formatNewsDate, importanceLabels, safeNewsUrl } from "./newsUtils";
import styles from "./news.module.css";

export function SummaryBasis({ basis }: { basis: NewsSummaryBasis }) {
  return <span className={`text-xs ${basis === "feed_excerpt" ? "text-emerald-300" : "text-terminal-warning"}`}>
    {basis === "feed_excerpt" ? "来源摘要提炼" : "标题提炼"}
  </span>;
}

export function NewsBasisNotice({ compact = false }: { compact?: boolean }) {
  return <p className="text-xs leading-relaxed text-terminal-muted">
    {compact
      ? "仅据标题 / 来源摘要提炼，未读取全文。"
      : "摘要与要点仅依据新闻标题或来源提供的摘要进行摘录提炼，未读取新闻全文；标题提炼不代表全文结论。"}
  </p>;
}

export function ImportanceTag({ importance }: { importance: NewsImportance }) {
  const color = importance === "high" ? "text-terminal-warning" : importance === "medium" ? "text-terminal-accent" : "text-terminal-muted";
  return <span className={`shrink-0 text-xs font-medium ${color}`}>{importanceLabels[importance]}</span>;
}

export function NewsRefreshButton({ news }: { news: StockNewsState }) {
  return <button
    type="button"
    onClick={() => { void news.refresh(); }}
    disabled={news.refreshing || !news.ticker}
    aria-label={news.refreshing ? "正在刷新新闻" : "刷新新闻"}
    title={news.refreshing ? "正在刷新新闻" : "刷新新闻"}
    className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded border border-terminal-border text-terminal-muted hover:bg-terminal-panelHover hover:text-terminal-text"
  ><RefreshCw aria-hidden="true" className={`h-4 w-4 ${news.refreshing ? "animate-spin" : ""}`} /></button>;
}

export function NewsDate({ value }: { value: string | null }) {
  const valid = value && Number.isFinite(Date.parse(value));
  return <time dateTime={valid ? value : undefined} title={valid ? `${formatNewsDate(value)} 北京时间` : undefined}>{formatNewsDate(value)}</time>;
}

export function OriginalLink({ url, title }: { url: string; title: string }) {
  const href = safeNewsUrl(url);
  if (!href) return <span className="text-xs text-terminal-muted">原文链接不可用</span>;
  return <a href={href} target="_blank" rel="noopener noreferrer" aria-label={`阅读原文：${title}（新窗口）`}
    className="inline-flex min-h-8 items-center gap-1 text-xs text-terminal-accent hover:underline">
    原文<ExternalLink aria-hidden="true" className="h-3 w-3 shrink-0" />
  </a>;
}

export function ArticleMeta({ article }: { article: StockNewsArticle }) {
  return <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-terminal-muted">
    <span>{article.source || "来源未提供"}</span>
    <NewsDate value={article.published_at} />
    <OriginalLink url={article.url} title={article.title} />
  </div>;
}

export function NewsSourceStatus({ data }: { data: StockNewsResponse }) {
  return <ul aria-label="新闻源状态" className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-terminal-muted">
    {data.sources.map((source, index) => <li key={`${source.name}-${index}`} className="inline-flex items-center gap-1.5">
      <span aria-hidden="true" className={`h-1.5 w-1.5 shrink-0 rounded-full ${source.status === "ok" ? "bg-terminal-positive" : source.status === "error" ? "bg-terminal-negative" : "bg-terminal-muted"}`} />
      <span>{source.name} · {source.status === "ok" ? `${source.count} 条` : source.status === "error" ? "获取失败" : "暂无新闻"}</span>
    </li>)}
    {!data.sources.length && <li>来源状态未提供</li>}
  </ul>;
}

export function NewsStatus({ news }: { news: StockNewsState }) {
  return <div className="space-y-2 text-xs leading-relaxed">
    {!news.ticker && <p role="status" className="text-terminal-muted">请选择股票</p>}
    {(news.loading || news.fetching) && <p role="status" className="flex items-center gap-2 text-terminal-muted">
      <Loader2 aria-hidden="true" className="h-3.5 w-3.5 shrink-0 animate-spin" />
      {news.refreshing ? "正在刷新新闻" : news.data ? "正在更新新闻" : "正在加载新闻"}
    </p>}
    {news.error && <div role="alert" className="flex items-start gap-2 text-terminal-negative">
      <AlertCircle aria-hidden="true" className="mt-0.5 h-3.5 w-3.5 shrink-0" />
      <span>{news.data ? "更新失败，保留上次结果。" : "新闻加载失败。"}{news.error}</span>
    </div>}
    {news.data?.stale && <p role="status" className="text-terminal-warning">当前为缓存新闻，可能不是最新数据。</p>}
    {news.data?.message && <p className="text-terminal-muted">{news.data.message}</p>}
  </div>;
}

export function NewsEmpty({ children = "所选时间范围内暂无可用新闻" }: { children?: ReactNode }) {
  return <p role="status" className="py-6 text-sm text-terminal-muted">{children}</p>;
}

export function NewsPanel({ title, news, children, emptyText }: {
  title: string;
  news: StockNewsState;
  children: ReactNode;
  emptyText?: string;
}) {
  const available = news.data?.data_available && news.data.articles.length > 0;
  return <section aria-label={title} className={`${styles.surface} panel flex h-full min-h-0 flex-col`}>
    <header className="flex flex-wrap items-center justify-between gap-2 border-b border-terminal-border px-4 py-2">
      <h2 className="flex items-center gap-2 text-sm font-semibold"><Newspaper aria-hidden="true" className="h-4 w-4 shrink-0 text-terminal-accent" />{title}</h2>
      <NewsRefreshButton news={news} />
    </header>
    <div className="min-h-0 flex-1 space-y-3 overflow-auto p-4" aria-busy={news.fetching}>
      <div className="flex flex-wrap justify-between gap-2 text-xs text-terminal-muted"><span>{news.ticker || "未选股票"}</span><span>近 7 天</span></div>
      <NewsBasisNotice compact />
      <NewsStatus news={news} />
      {available ? children : news.data && !news.loading ? <NewsEmpty>{emptyText || "近 7 天暂无可用新闻"}</NewsEmpty> : null}
    </div>
    {news.ticker && <footer className="space-y-2 border-t border-terminal-border px-4 py-3">
      {news.data && <NewsSourceStatus data={news.data} />}
      <Link href={companyPath(news.ticker)} className="flex min-h-8 flex-wrap items-center justify-between gap-2 text-xs text-terminal-accent hover:underline">
        <span>查看股票新闻{news.data ? `（${news.data.data_available ? news.data.articles.length : 0} 条）` : ""}</span><ArrowRight aria-hidden="true" className="h-3.5 w-3.5 shrink-0" />
      </Link>
    </footer>}
  </section>;
}
