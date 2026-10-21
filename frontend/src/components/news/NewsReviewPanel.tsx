"use client";

import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { useStockNews } from "@/hooks/useStockNews";
import { ArticleMeta, ImportanceTag, NewsEmpty, NewsPanel, SummaryBasis } from "./NewsPrimitives";
import { companyPath, sortArticles } from "./newsUtils";
import type { NewsPanelProps } from "./types";

export default function NewsReviewPanel({ ticker }: NewsPanelProps) {
  const news = useStockNews(ticker);
  const articles = sortArticles(news.data?.articles || [], "important")
    .filter((article) => article.importance === "high" || article.importance === "medium");
  return <NewsPanel title="新闻估值核对" news={news}>
    <p className="text-xs leading-relaxed text-terminal-muted">高 / 中重要新闻线索，尚未核实估值影响；不会自动修改 DCF 假设。</p>
    {articles.length ? <ul className="divide-y divide-terminal-border">
      {articles.map((article) => <li key={article.id} className="space-y-2 py-3 first:pt-0">
        <div className="flex flex-wrap items-center gap-3"><ImportanceTag importance={article.importance} /><SummaryBasis basis={article.summary_basis} /></div>
        <h3 className="text-sm font-medium leading-relaxed">{article.title}</h3>
        <ArticleMeta article={article} />
        <p className="text-xs leading-relaxed text-terminal-muted"><span className="text-terminal-accent">估值关注：</span>{article.valuation_topics.length ? article.valuation_topics.join(" · ") : "暂无明确估值主题"}</p>
        <p className="text-xs leading-relaxed text-terminal-muted"><span className="text-terminal-warning">待核对：</span>{article.review_note || "未提供核对说明，请先核对原文与公司披露。"}</p>
      </li>)}
    </ul> : <NewsEmpty>近 7 天暂无高 / 中重要新闻</NewsEmpty>}
    {articles.length > 0 && <Link href={companyPath(ticker, "dcf")} className="inline-flex min-h-9 items-center gap-1 text-xs text-terminal-accent hover:underline">
      前往 DCF 人工核对<ArrowRight aria-hidden="true" className="h-3.5 w-3.5 shrink-0" />
    </Link>}
  </NewsPanel>;
}
