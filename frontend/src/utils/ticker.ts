/** 默认 ticker 记忆：侧边栏功能页基于最近查看的公司跳转 */

const KEY = "terminal.default.ticker";
const FALLBACK = "NVDA";

export function getDefaultTicker(): string {
  if (typeof window === "undefined") return FALLBACK;
  try {
    return localStorage.getItem(KEY) || FALLBACK;
  } catch {
    return FALLBACK;
  }
}

export function setDefaultTicker(ticker: string): void {
  try {
    localStorage.setItem(KEY, ticker.toUpperCase());
    window.dispatchEvent(new CustomEvent("bread:ticker", { detail: ticker.toUpperCase() }));
  } catch {
    // ignore
  }
}
