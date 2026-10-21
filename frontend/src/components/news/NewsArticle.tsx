import type { StockNewsArticle } from "./types";
import { articleKeyPoints, categoryLabel, sameNewsText } from "./newsUtils";
import { ArticleMeta, ImportanceTag, SummaryBasis } from "./NewsPrimitives";

export default function NewsArticle({ article }: { article: StockNewsArticle }) {
  const points = articleKeyPoints(article);
  const summary = article.summary.trim();
  const duplicatesPoints = sameNewsText(summary, article.key_points.join(" "))
    || sameNewsText(summary, points.join(" "));
  const hasSummary = summary && !sameNewsText(summary, article.title) && !duplicatesPoints;
  return <article className="min-w-0 space-y-3 border-b border-terminal-border py-5 last:border-0" aria-label={article.title}>
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
      <ImportanceTag importance={article.importance} />
      <span className="text-xs text-terminal-muted">{categoryLabel(article.category)}</span>
      <SummaryBasis basis={article.summary_basis} />
    </div>
    <h2 className="text-base font-semibold leading-relaxed">{article.title}</h2>
    <ArticleMeta article={article} />
    {hasSummary && <div className="space-y-1 text-sm leading-relaxed">
      <h3 className="text-xs font-medium text-terminal-muted">{article.summary_basis === "feed_excerpt" ? `${article.source || "新闻源"} 来源摘要` : "标题提炼摘要"}</h3>
      <p>{summary}</p>
    </div>}
    <div className="border-l-2 border-terminal-border pl-3">
      <h3 className="mb-1 text-xs font-medium text-terminal-muted">{article.summary_basis === "headline" ? "标题提炼要点" : "来源摘要要点"}</h3>
      {points.length ? <ul className="list-disc space-y-1 pl-4 text-sm leading-relaxed">
        {points.map((point) => <li key={point}>{point}</li>)}
      </ul> : <p className="text-xs leading-relaxed text-terminal-muted">
        {article.summary_basis === "headline" ? "仅有标题，暂无可独立列示的要点；请核对原文。" : "暂无独立要点，请核对来源摘要与原文。"}
      </p>}
    </div>
    {(article.valuation_topics.length > 0 || article.review_note) && <div className="space-y-1 text-xs leading-relaxed text-terminal-muted">
      {article.valuation_topics.length > 0 && <p><span className="text-terminal-accent">估值关注：</span>{article.valuation_topics.join(" · ")}</p>}
      {article.review_note && <p><span className="text-terminal-warning">待核对：</span>{article.review_note}</p>}
    </div>}
  </article>;
}
