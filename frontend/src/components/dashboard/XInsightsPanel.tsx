"use client";

import { useStockNews } from "@/hooks/useStockNews";
import { ArticleMeta, NewsPanel, SummaryBasis } from "@/components/news/NewsPrimitives";
import { newsHighlights, sortArticles } from "@/components/news/newsUtils";
import type { NewsPanelProps } from "@/components/news/types";

export default function XInsightsPanel({ ticker }: NewsPanelProps) {
  const news = useStockNews(ticker);
  const highlights = news.data ? newsHighlights(news.data) : [];
  const headlines = sortArticles(news.data?.articles || [], "important").slice(0, 4);
  return <NewsPanel title="股票新闻要点" news={news}>
    {highlights.length > 0 ? <ul className="divide-y divide-terminal-border">
      {highlights.map(({ article, text }) => <li key={article.id} className="space-y-1 py-3 first:pt-0">
        <SummaryBasis basis={article.summary_basis} />
        <p className="text-sm leading-relaxed">{text}</p>
        <ArticleMeta article={article} />
      </li>)}
    </ul> : <>
      <p className="text-xs text-terminal-muted">暂无独立要点，以下为新闻标题线索。</p>
      <ul className="divide-y divide-terminal-border">
        {headlines.map((article) => <li key={article.id} className="space-y-1 py-3 first:pt-0">
          <SummaryBasis basis={article.summary_basis} />
          <p className="text-sm leading-relaxed">{article.title}</p>
          <ArticleMeta article={article} />
        </li>)}
      </ul>
    </>}
  </NewsPanel>;
}
