/** Map leftover top-level slugs onto the workbench (or the live AI page). */

const WORKBENCH_VIEWS: Record<string, string> = {
  dcf: "assumptions",
  financials: "financials",
  sensitivity: "scenarios",
  "scenario-matrix": "scenarios",
  scenario: "scenarios",
  "cross-check": "comparables",
  comparables: "comparables",
  export: "assumptions",
  news: "news",
  x: "news",
  "x-insights": "news",
  "management-discussion": "management",
  guidance: "management",
};

/**
 * Build a direct destination so leftover bookmarks do not bounce through
 * `/company/:ticker/...` and then the Next.js `redirects()` table.
 * `ai` stays on the live company AI page.
 */
export function fallbackRouteHref(slug: string[], ticker: string): string | null {
  const key = slug[0]?.toLowerCase() ?? "";
  if (!key) {
    return null;
  }
  const encoded = encodeURIComponent(ticker);
  if (key === "ai" || key === "ai-research") {
    return `/company/${encoded}/ai`;
  }
  const view = WORKBENCH_VIEWS[key];
  if (!view) {
    return null;
  }
  return `/?ticker=${encoded}&view=${encodeURIComponent(view)}`;
}
