"use client";

import { useStockNews } from "@/hooks/useStockNews";
import { ArticleMeta, NewsPanel } from "./NewsPrimitives";
import { sortArticles } from "./newsUtils";
import type { NewsPanelProps } from "./types";

export default function NewsEventsPanel({ ticker }: NewsPanelProps) {
  const news = useStockNews(ticker);
  const articles = sortArticles(news.data?.articles || [], "latest").slice(0, 5);
  return <NewsPanel title="最新新闻" news={news}>
    <ol className="divide-y divide-terminal-border">
      {articles.map((article) => <li key={article.id} className="space-y-1 py-3 first:pt-0">
        <h3 className="text-sm font-medium leading-relaxed">{article.title}</h3>
        <ArticleMeta article={article} />
      </li>)}
    </ol>
  </NewsPanel>;
}
