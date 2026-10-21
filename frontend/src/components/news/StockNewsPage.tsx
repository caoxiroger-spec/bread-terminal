"use client";

import Link from "next/link";
import { useId, useMemo, useState } from "react";
import { ArrowLeft, ArrowRight, Newspaper, Search, X } from "lucide-react";
import { useStockNews } from "@/hooks/useStockNews";
import NewsArticle from "./NewsArticle";
import { NewsBasisNotice, NewsDate, NewsEmpty, NewsRefreshButton, NewsSourceStatus, NewsStatus } from "./NewsPrimitives";
import { categoryLabel, companyPath, normalizeNewsTicker, sortArticles } from "./newsUtils";
import type { NewsDays, NewsPanelProps } from "./types";
import styles from "./news.module.css";

export default function StockNewsPage({ ticker }: NewsPanelProps) {
  const symbol = normalizeNewsTicker(ticker);
  return <NewsWorkspace key={symbol} ticker={symbol} />;
}

function NewsWorkspace({ ticker }: NewsPanelProps) {
  const [days, setDays] = useState<NewsDays>(7);
  const [sort, setSort] = useState<"latest" | "important">("latest");
  const [category, setCategory] = useState("");
  const [query, setQuery] = useState("");
  const id = useId();
  const news = useStockNews(ticker, { days });
  const articles = useMemo(() => news.data?.data_available ? news.data.articles : [], [news.data]);
  const categories = useMemo(() => Array.from(new Set(articles.map((article) => article.category))).sort(), [articles]);
  const filtered = useMemo(() => {
    const terms = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
    return sortArticles(articles.filter((article) => {
      if (category && article.category !== category) return false;
      const text = [article.title, article.source, article.summary, categoryLabel(article.category),
        ...article.key_points, ...article.valuation_topics, article.review_note].join(" ").toLowerCase();
      return terms.every((term) => text.includes(term));
    }), sort);
  }, [articles, category, query, sort]);
  const resetFilters = () => { setCategory(""); setQuery(""); };
  const control = "min-w-0 rounded border border-terminal-border bg-terminal-panel px-3 py-2 text-sm text-terminal-text";

  return <div className={`${styles.surface} mx-auto max-w-7xl space-y-5`}>
    <header className="space-y-3 border-b border-terminal-border pb-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Link href={companyPath(ticker, "")} className="inline-flex min-h-9 items-center gap-1 text-xs text-terminal-muted hover:text-terminal-text">
          <ArrowLeft aria-hidden="true" className="h-3.5 w-3.5" />公司概览
        </Link>
        <Link href={companyPath(ticker, "dcf")} className="inline-flex min-h-9 items-center gap-1 text-xs text-terminal-accent hover:underline">
          DCF 人工核对<ArrowRight aria-hidden="true" className="h-3.5 w-3.5" />
        </Link>
      </div>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 space-y-1">
          <h1 className="flex items-center gap-2 text-2xl font-semibold"><Newspaper aria-hidden="true" className="h-6 w-6 shrink-0 text-terminal-accent" />股票新闻</h1>
          <p className="text-sm text-terminal-muted"><span className="font-semibold text-terminal-text">{ticker}</span>{news.data?.company_name ? ` · ${news.data.company_name}` : ""}</p>
        </div>
        <NewsRefreshButton news={news} />
      </div>
      <NewsBasisNotice />
    </header>

    <div className="flex flex-wrap items-end gap-3">
      <fieldset className="min-w-0 shrink-0">
        <legend className="mb-1.5 text-xs text-terminal-muted">时间范围</legend>
        <div className="inline-flex overflow-hidden rounded border border-terminal-border">
          {([7, 30] as const).map((value) => <label key={value} className="relative cursor-pointer">
            <input type="radio" name={`${id}-days`} value={value} checked={days === value}
              onChange={() => { setDays(value); setCategory(""); }} className="peer sr-only" />
            <span className="flex h-10 w-20 items-center justify-center text-sm text-terminal-muted peer-checked:bg-terminal-accent/15 peer-checked:text-terminal-accent peer-focus-visible:outline peer-focus-visible:outline-2 peer-focus-visible:-outline-offset-4 peer-focus-visible:outline-terminal-accent">近 {value} 天</span>
          </label>)}
        </div>
      </fieldset>
      <div className="flex w-full min-w-0 flex-wrap gap-3 sm:w-auto sm:flex-1">
        <div className="flex min-w-0 flex-1 flex-col gap-1.5 text-xs text-terminal-muted">
          <label htmlFor={`${id}-sort`}>排序</label>
          <select id={`${id}-sort`} value={sort} onChange={(event) => setSort(event.target.value as typeof sort)} className={control}>
            <option value="latest">最新优先</option><option value="important">重点优先</option>
          </select>
        </div>
        <div className="flex min-w-0 flex-1 flex-col gap-1.5 text-xs text-terminal-muted">
          <label htmlFor={`${id}-category`}>分类</label>
          <select id={`${id}-category`} value={category} onChange={(event) => setCategory(event.target.value)} className={control}>
            <option value="">全部分类</option>
            {categories.filter(Boolean).map((value) => <option key={value} value={value}>{categoryLabel(value)}</option>)}
            {category && !categories.includes(category) && <option value={category}>{categoryLabel(category)}</option>}
          </select>
        </div>
      </div>
      <div className="w-full min-w-0 sm:w-72">
        <label htmlFor={`${id}-search`} className="mb-1.5 block text-xs text-terminal-muted">搜索新闻</label>
        <div className="relative">
          <Search aria-hidden="true" className="pointer-events-none absolute left-3 top-3 h-4 w-4 text-terminal-muted" />
          <input id={`${id}-search`} type="search" value={query} onChange={(event) => setQuery(event.target.value)}
            className={`${control} h-10 w-full pl-9 pr-10`} />
          {query && <button type="button" onClick={() => setQuery("")} aria-label="清空搜索" title="清空搜索"
            className="absolute right-1 top-0.5 inline-flex h-9 w-9 items-center justify-center rounded text-terminal-muted hover:text-terminal-text">
            <X aria-hidden="true" className="h-4 w-4" />
          </button>}
        </div>
      </div>
    </div>

    <NewsStatus news={news} />
    <section aria-label="X 中文讨论接入状态" className="border-y border-terminal-border py-3 text-sm text-terminal-muted">
      <h2 className="mb-2 font-semibold text-terminal-text">X 中文讨论 · 未接通</h2>
      <p>目前没有取得可用的 X 数据访问凭据，无法核验最新讨论或热度排名；下方新闻不作为 X 讨论替代。</p>
      <p className="mt-2">已找到候选免费服务 <a href="https://www.xfluxapi.com/docs/limits" target="_blank" rel="noreferrer" className="text-terminal-accent">XFlux</a>（服务商标注每月 1,000 次调用，需注册领取密钥）；尚未完成真实帖子访问验证。</p>
    </section>
    {news.data && <section aria-label="新闻数据来源" className="space-y-2 border-y border-terminal-border py-3">
      <div className="flex flex-wrap justify-between gap-2 text-xs text-terminal-muted">
        <p role="status">显示 {filtered.length} / {articles.length} 条 · 近 {days} 天 · 最多返回 30 条</p>
        <span>摘录式摘要 · 时间为北京时间</span>
      </div>
      <NewsSourceStatus data={news.data} />
      <div className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-terminal-muted">
        <span>获取时间：<NewsDate value={news.data.retrieved_at} /></span>
        <span>最新发布：<NewsDate value={news.data.latest_published_at} /></span>
      </div>
    </section>}
    <section aria-label="新闻列表" aria-busy={news.fetching}>
      {filtered.map((article) => <NewsArticle key={article.id} article={article} />)}
      {news.data && !articles.length && <NewsEmpty>近 {days} 天暂无可用新闻</NewsEmpty>}
      {articles.length > 0 && !filtered.length && <>
        <NewsEmpty>没有符合当前分类或搜索条件的新闻</NewsEmpty>
        <button type="button" onClick={resetFilters} className="btn btn-outline">清除筛选</button>
      </>}
    </section>
  </div>;
}
