import type { NewsImportance, StockNewsArticle, StockNewsResponse } from "./types";

export const importanceLabels: Record<NewsImportance, string> = {
  high: "高重要", medium: "中重要", low: "低重要",
};
const importanceRank: Record<NewsImportance, number> = { high: 3, medium: 2, low: 1 };
const categoryLabels: Record<string, string> = {
  earnings: "财报业绩", financials: "财务数据", guidance: "业绩指引",
  analyst: "分析师观点", analyst_rating: "评级调整", rating: "评级调整",
  product: "产品动态", products: "产品动态", business: "经营动态",
  regulation: "监管政策", regulatory: "监管政策", policy: "政策动态",
  macro: "宏观经济", market: "市场动态", markets: "市场动态",
  mna: "并购重组", capital: "资本运作", management: "管理层动态",
  legal: "法律诉讼", other: "其他新闻", general: "综合新闻",
};

export function categoryLabel(category: string) {
  return categoryLabels[category] || category || "未分类";
}

export function normalizeNewsTicker(ticker: string) {
  return ticker.trim().toUpperCase().replace(/^BRK[-_]B$/, "BRK.B");
}

export function companyPath(ticker: string, section = "news") {
  return `/company/${encodeURIComponent(normalizeNewsTicker(ticker))}${section ? `/${section}` : ""}`;
}

export function dateValue(value: string | null) {
  const parsed = value ? Date.parse(value) : NaN;
  return Number.isFinite(parsed) ? parsed : 0;
}

export function formatNewsDate(value: string | null) {
  if (!value || !Number.isFinite(Date.parse(value))) return "日期未提供";
  return new Intl.DateTimeFormat("zh-CN", {
    timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", hour12: false,
  }).format(new Date(value));
}

export function sortArticles(articles: StockNewsArticle[], sort: "latest" | "important") {
  return [...articles].sort((a, b) => {
    const importance = sort === "important" ? importanceRank[b.importance] - importanceRank[a.importance] : 0;
    return importance || dateValue(b.published_at) - dateValue(a.published_at) || a.id.localeCompare(b.id);
  });
}

export function safeNewsUrl(value: string) {
  try {
    const url = new URL(value);
    return ["https:", "http:"].includes(url.protocol) ? url.href : null;
  } catch {
    return null;
  }
}

function comparableText(value: string) {
  return value.toLowerCase().replace(new RegExp("[\\s\\p{P}\\p{S}]", "gu"), "");
}

export function sameNewsText(left: string, right: string) {
  return comparableText(left) === comparableText(right);
}

// Never relabel the headline itself as an independent key point.
export function articleKeyPoints(article: StockNewsArticle) {
  const seen = new Set([comparableText(article.title)]);
  return article.key_points.filter((text) => {
    const key = comparableText(text);
    if (!key || seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

export function newsHighlights(data: StockNewsResponse) {
  const seen = new Set<string>();
  return sortArticles(data.articles, "important").flatMap((article) => {
    const candidates = [
      ...data.highlights.filter((item) => item.article_id === article.id).map((item) => item.text),
      ...articleKeyPoints(article),
      article.summary,
    ];
    const text = candidates.find((candidate) => candidate.trim()
      && !sameNewsText(candidate, article.title) && !seen.has(comparableText(candidate)));
    if (!text) return [];
    seen.add(comparableText(text));
    return [{ article, text }];
  }).slice(0, 4);
}
