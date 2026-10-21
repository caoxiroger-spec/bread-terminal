export type NewsDays = 7 | 30;
export type NewsImportance = "high" | "medium" | "low";
export type NewsSummaryBasis = "feed_excerpt" | "headline";

export interface StockNewsArticle {
  id: string;
  title: string;
  url: string;
  source: string;
  published_at: string | null;
  summary: string;
  summary_basis: NewsSummaryBasis;
  key_points: string[];
  category: string;
  importance: NewsImportance;
  valuation_topics: string[];
  review_note: string;
}

export interface StockNewsHighlight {
  article_id: string;
  text: string;
  source: string;
  url: string;
  published_at: string | null;
}

export interface StockNewsSource {
  name: string;
  status: "ok" | "empty" | "error";
  count: number;
}

export interface StockNewsResponse {
  ticker: string;
  company_name: string;
  data_available: boolean;
  articles: StockNewsArticle[];
  highlights: StockNewsHighlight[];
  retrieved_at: string | null;
  latest_published_at: string | null;
  message: string | null;
  stale: boolean;
  sources: StockNewsSource[];
  summary_method: "extractive";
}

export interface NewsPanelProps {
  ticker: string;
}
