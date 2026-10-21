import { StrictMode } from "react";
import { act, fireEvent, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import api from "@/services/api";
import { useStockNews } from "@/hooks/useStockNews";
import XInsightsPanel from "@/components/dashboard/XInsightsPanel";
import Sidebar from "@/components/layout/Sidebar";
import LegacyXPage from "@/app/company/[ticker]/x/page";
import NewsEventsPanel from "../NewsEventsPanel";
import NewsReviewPanel from "../NewsReviewPanel";
import StockNewsPage from "../StockNewsPage";
import NewsArticle from "../NewsArticle";
import { articleKeyPoints, companyPath, newsHighlights, safeNewsUrl } from "../newsUtils";
import type { StockNewsArticle, StockNewsResponse } from "../types";

const navigation = vi.hoisted(() => ({ pathname: "/company/BRK%2EB/news", redirect: vi.fn() }));
vi.mock("next/navigation", () => ({ usePathname: () => navigation.pathname, useSearchParams: () => new URLSearchParams("ticker=BRK.B&view=news"), redirect: navigation.redirect }));
vi.mock("@/services/api", () => {
  const api = { get: vi.fn() };
  return { default: api, api };
});

const get = vi.mocked(api.get);
let sequence = 0;
const symbol = () => `NEWS_TEST_${++sequence}`;

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason: Error) => void;
  const promise = new Promise<T>((done, fail) => { resolve = done; reject = fail; });
  return { promise, resolve, reject };
}

function article(overrides: Partial<StockNewsArticle> = {}): StockNewsArticle {
  return {
    id: "earnings", title: "季度业绩发布", url: "https://example.com/earnings", source: "Yahoo Finance",
    published_at: "2026-09-08T08:00:00Z", summary: "公司披露季度收入增长，利润率变动仍需核对。",
    summary_basis: "feed_excerpt", key_points: ["季度收入增长，待核对实际增幅。"],
    category: "earnings", importance: "high", valuation_topics: ["收入增长", "利润率"],
    review_note: "结合正式财报核对收入与利润率假设。", ...overrides,
  };
}

function response(ticker: string, articles = [article()], overrides: Partial<StockNewsResponse> = {}): StockNewsResponse {
  return {
    ticker, company_name: `${ticker} 公司`, data_available: articles.length > 0, articles,
    highlights: articles.map((item) => ({ article_id: item.id, text: item.key_points[0] || item.title,
      source: item.source, url: item.url, published_at: item.published_at })),
    retrieved_at: "2026-09-09T02:00:00Z", latest_published_at: articles[0]?.published_at || null,
    message: null, stale: false, sources: [{ name: "Yahoo Finance", status: "ok", count: articles.length }],
    summary_method: "extractive", ...overrides,
  };
}

function Panels({ ticker }: { ticker: string }) {
  return <><XInsightsPanel ticker={ticker} /><NewsReviewPanel ticker={ticker} /><NewsEventsPanel ticker={ticker} /></>;
}

beforeEach(() => {
  get.mockReset();
  navigation.redirect.mockReset();
});

describe("shared stock news requests", () => {
  it("canonicalizes Berkshire aliases for requests, shared cache, validation and links", async () => {
    const pending = deferred<StockNewsResponse>();
    get.mockReturnValueOnce(pending.promise);
    const first = renderHook(() => useStockNews(" brk_b "));
    const second = renderHook(() => useStockNews("BRK-B"));
    const third = renderHook(() => useStockNews("BRK.B"));
    expect(get).toHaveBeenCalledTimes(1);
    expect(get).toHaveBeenCalledWith("/company/BRK.B/news?refresh=false&days=7&limit=30");
    await act(async () => pending.resolve(response("BRK.B")));
    [first, second, third].forEach((hook) => {
      expect(hook.result.current.ticker).toBe("BRK.B");
      expect(hook.result.current.data?.ticker).toBe("BRK.B");
      expect(hook.result.current.error).toBeNull();
    });
    expect(companyPath("BRK_B")).toBe("/company/BRK.B/news");
    expect(companyPath("BRK-B", "dcf")).toBe("/company/BRK.B/dcf");
  });

  it("deduplicates three real panels, including StrictMode effect replay", async () => {
    const ticker = symbol();
    const pending = deferred<StockNewsResponse>();
    get.mockReturnValue(pending.promise);
    render(<StrictMode><Panels ticker={ticker} /></StrictMode>);
    expect(get).toHaveBeenCalledTimes(1);
    expect(get).toHaveBeenCalledWith(`/company/${ticker}/news?refresh=false&days=7&limit=30`);
    await act(async () => pending.resolve(response(ticker)));
    expect(screen.getAllByText("查看股票新闻（1 条）")).toHaveLength(3);
    expect(screen.getByRole("link", { name: "前往 DCF 人工核对" })).toHaveAttribute("href", `/company/${ticker}/dcf`);
    expect(screen.queryByRole("button", { name: /Apply|应用/ })).not.toBeInTheDocument();
  });

  it("clears the previous ticker synchronously and ignores a late old response", async () => {
    const first = symbol();
    const second = symbol();
    const oldRequest = deferred<StockNewsResponse>();
    const newRequest = deferred<StockNewsResponse>();
    get.mockReturnValueOnce(oldRequest.promise).mockReturnValueOnce(newRequest.promise);
    const hook = renderHook(({ ticker }) => useStockNews(ticker), { initialProps: { ticker: first } });
    hook.rerender({ ticker: second });
    expect(hook.result.current.data).toBeNull();
    await act(async () => newRequest.resolve(response(second)));
    await act(async () => oldRequest.resolve(response(first)));
    expect(hook.result.current.data?.ticker).toBe(second);
    const third = symbol();
    get.mockReturnValueOnce(new Promise(() => {}));
    hook.rerender({ ticker: third });
    expect(hook.result.current.data).toBeNull();
    expect(hook.result.current.loading).toBe(true);
  });

  it("suppresses a late rejection from another ticker", async () => {
    const first = symbol();
    const second = symbol();
    const pending = deferred<StockNewsResponse>();
    get.mockReturnValueOnce(pending.promise).mockResolvedValueOnce(response(second));
    const hook = renderHook(({ ticker }) => useStockNews(ticker), { initialProps: { ticker: first } });
    hook.rerender({ ticker: second });
    await waitFor(() => expect(hook.result.current.data?.ticker).toBe(second));
    await act(async () => pending.reject(new Error("旧股票请求失败")));
    expect(hook.result.current.error).toBeNull();
  });

  it("lets refresh supersede initial loading and deduplicates concurrent refreshes", async () => {
    const ticker = symbol();
    const initial = deferred<StockNewsResponse>();
    const fresh = deferred<StockNewsResponse>();
    get.mockReturnValueOnce(initial.promise).mockReturnValueOnce(fresh.promise);
    const hook = renderHook(() => useStockNews(ticker));
    act(() => { void hook.result.current.refresh(); void hook.result.current.refresh(); });
    expect(get).toHaveBeenCalledTimes(2);
    expect(get).toHaveBeenLastCalledWith(`/company/${ticker}/news?refresh=true&days=7&limit=30`);
    await act(async () => fresh.resolve(response(ticker, [article({ title: "刷新结果" })])));
    await act(async () => initial.resolve(response(ticker, [article({ title: "旧结果" })])));
    expect(hook.result.current.data?.articles[0].title).toBe("刷新结果");
    expect(hook.result.current.refreshing).toBe(false);
  });

  it("retains shared results on refresh failure and allows a successful retry", async () => {
    const ticker = symbol();
    const refresh = deferred<StockNewsResponse>();
    get.mockResolvedValueOnce(response(ticker)).mockReturnValueOnce(refresh.promise);
    render(<Panels ticker={ticker} />);
    await screen.findByText("前往 DCF 人工核对");
    fireEvent.click(screen.getAllByRole("button", { name: "刷新新闻" })[0]);
    expect(screen.getAllByRole("button", { name: "正在刷新新闻" })).toHaveLength(3);
    screen.getAllByRole("button", { name: "正在刷新新闻" }).forEach((button) => expect(button).toBeDisabled());
    expect(screen.getAllByText("季度业绩发布")).toHaveLength(2);
    await act(async () => refresh.reject(new Error("新闻源暂时不可用")));
    expect(screen.getAllByRole("alert")).toHaveLength(3);
    expect(screen.getAllByText(/更新失败，保留上次结果/)).toHaveLength(3);
    get.mockResolvedValueOnce(response(ticker, [article({ title: "恢复后的新闻" })]));
    fireEvent.click(screen.getAllByRole("button", { name: "刷新新闻" })[1]);
    await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
    expect(screen.getAllByText("恢复后的新闻")).toHaveLength(2);
    expect(get).toHaveBeenCalledTimes(3);
  });

  it("rejects a response for the wrong ticker instead of rendering it", async () => {
    get.mockResolvedValueOnce(response("WRONG"));
    render(<NewsEventsPanel ticker={symbol()} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("股票代码不匹配");
    expect(screen.queryByText("季度业绩发布")).not.toBeInTheDocument();
  });

  it("normalizes tickers, reuses fresh cache and does not fetch an empty selection", async () => {
    const ticker = symbol();
    get.mockResolvedValueOnce(response(ticker));
    const hook = renderHook(() => useStockNews(` ${ticker.toLowerCase()} `));
    await waitFor(() => expect(hook.result.current.data?.ticker).toBe(ticker));
    hook.unmount();
    const cached = renderHook(() => useStockNews(ticker));
    expect(cached.result.current.data?.ticker).toBe(ticker);
    const empty = renderHook(() => useStockNews(" "));
    expect(empty.result.current.loading).toBe(false);
    await act(async () => empty.result.current.refresh());
    expect(get).toHaveBeenCalledTimes(1);
  });
});

describe("news workspace interactions", () => {
  it("sorts and combines category/search filters without more requests", async () => {
    const ticker = symbol();
    const older = article({ id: "older", title: "重要季度财报", published_at: "2026-09-07T08:00:00Z" });
    const recent = article({ id: "recent", title: "最新产品发布", category: "product", importance: "low", source: "Google News RSS", published_at: "2026-09-09T08:00:00Z" });
    get.mockResolvedValueOnce(response(ticker, [older, recent]));
    render(<StockNewsPage ticker={ticker} />);
    await screen.findByRole("article", { name: recent.title });
    expect(screen.getAllByRole("article")[0]).toHaveAccessibleName(recent.title);
    fireEvent.change(screen.getByLabelText("排序"), { target: { value: "important" } });
    expect(screen.getAllByRole("article")[0]).toHaveAccessibleName(older.title);
    fireEvent.change(screen.getByLabelText("分类"), { target: { value: "product" } });
    expect(screen.getAllByRole("article")).toHaveLength(1);
    fireEvent.change(screen.getByLabelText("搜索新闻"), { target: { value: "不匹配" } });
    expect(screen.queryAllByRole("article")).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "清除筛选" }));
    expect(screen.getAllByRole("article")).toHaveLength(2);
    fireEvent.change(screen.getByLabelText("搜索新闻"), { target: { value: "yahoo 利润率" } });
    expect(screen.getAllByRole("article")[0]).toHaveAccessibleName(older.title);
    fireEvent.click(screen.getByRole("button", { name: "清空搜索" }));
    expect(screen.getByLabelText("搜索新闻")).toHaveValue("");
    expect(get).toHaveBeenCalledTimes(1);
    expect(screen.getByText(/未读取新闻全文/)).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /阅读原文/ })[0]).toHaveAttribute("rel", "noopener noreferrer");
    expect(screen.getByText("2026/09/09 10:00")).toBeInTheDocument();
  });

  it("isolates 7/30 day responses and refreshes the currently selected range", async () => {
    const ticker = symbol();
    const seven = deferred<StockNewsResponse>();
    const thirty = deferred<StockNewsResponse>();
    get.mockReturnValueOnce(seven.promise).mockReturnValueOnce(thirty.promise);
    render(<StockNewsPage ticker={ticker} />);
    fireEvent.click(screen.getByRole("radio", { name: "近 30 天" }));
    expect(get).toHaveBeenLastCalledWith(`/company/${ticker}/news?refresh=false&days=30&limit=30`);
    await act(async () => thirty.resolve(response(ticker, [article({ title: "三十天结果" })])));
    await act(async () => seven.resolve(response(ticker, [article({ title: "七天旧结果" })])));
    expect(screen.getByRole("article")).toHaveAccessibleName("三十天结果");
    expect(screen.queryByText("七天旧结果")).not.toBeInTheDocument();
    get.mockResolvedValueOnce(response(ticker));
    fireEvent.click(screen.getByRole("button", { name: "刷新新闻" }));
    await screen.findByRole("article", { name: "季度业绩发布" });
    expect(get).toHaveBeenLastCalledWith(`/company/${ticker}/news?refresh=true&days=30&limit=30`);
  });

  it("resets filters and removes visible old news when switching stocks", async () => {
    const first = symbol();
    const second = symbol();
    get.mockResolvedValueOnce(response(first));
    const page = render(<StockNewsPage ticker={first} />);
    await screen.findByRole("article");
    fireEvent.change(screen.getByLabelText("搜索新闻"), { target: { value: "财报" } });
    const pending = deferred<StockNewsResponse>();
    get.mockReturnValueOnce(pending.promise);
    page.rerender(<StockNewsPage ticker={second} />);
    expect(screen.getByLabelText("搜索新闻")).toHaveValue("");
    expect(screen.queryByText(`${first} 公司`)).not.toBeInTheDocument();
    expect(screen.queryByRole("article")).not.toBeInTheDocument();
    await act(async () => pending.resolve(response(second, [article({ title: "新股票新闻" })])));
    expect(screen.getByRole("article")).toHaveAccessibleName("新股票新闻");
  });

  it("distinguishes initial error, successful empty data, stale data and source failures", async () => {
    const ticker = symbol();
    get.mockRejectedValueOnce(new Error("HTTP 503"));
    render(<StockNewsPage ticker={ticker} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("HTTP 503");
    expect(screen.queryByText(/暂无可用新闻/)).not.toBeInTheDocument();
    get.mockResolvedValueOnce(response(ticker, [], { stale: true, message: "部分来源暂时不可用", sources: [
      { name: "Yahoo Finance", status: "error", count: 0 }, { name: "RSS", status: "empty", count: 0 },
    ] }));
    fireEvent.click(screen.getByRole("button", { name: "刷新新闻" }));
    await screen.findByText("近 7 天暂无可用新闻");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.getByText(/当前为缓存新闻/)).toBeInTheDocument();
    expect(screen.getByText("Yahoo Finance · 获取失败")).toBeInTheDocument();
    expect(screen.getByText("RSS · 暂无新闻")).toBeInTheDocument();
  });

  it("never relabels an identical headline as a key point and separately labels Yahoo excerpts", () => {
    const headline = article({ title: "仅标题新闻", summary: "仅标题新闻", summary_basis: "headline", key_points: ["仅标题新闻！", " 仅标题新闻 "] });
    const view = render(<NewsArticle article={headline} />);
    expect(articleKeyPoints(headline)).toEqual([]);
    expect(screen.getAllByText("仅标题新闻")).toHaveLength(1);
    expect(screen.getByText(/仅有标题，暂无可独立列示的要点/)).toBeInTheDocument();
    expect(newsHighlights(response("TEST", [headline]))).toEqual([]);
    view.rerender(<NewsArticle article={article()} />);
    expect(screen.getByText("Yahoo Finance 来源摘要")).toBeInTheDocument();
    expect(screen.getByText("季度收入增长，待核对实际增幅。")).toBeInTheDocument();
    expect(safeNewsUrl("javascript:alert(1)")).toBeNull();
    expect(safeNewsUrl("/relative")).toBeNull();
  });

  it("limits events to five latest articles and review to high/medium importance", async () => {
    const ticker = symbol();
    const articles = Array.from({ length: 6 }, (_, i) => article({ id: String(i), title: `新闻 ${i}`,
      published_at: `2026-09-0${i + 1}T08:00:00Z`, importance: i === 0 ? "high" : i === 1 ? "medium" : "low" }));
    get.mockResolvedValueOnce(response(ticker, articles));
    render(<Panels ticker={ticker} />);
    const events = within(screen.getByRole("region", { name: "最新新闻" }));
    await events.findByText("新闻 5");
    expect(events.queryByText("新闻 0")).not.toBeInTheDocument();
    expect(events.getAllByRole("heading", { level: 3 })).toHaveLength(5);
    const review = within(screen.getByRole("region", { name: "新闻估值核对" }));
    expect(review.getAllByRole("heading", { level: 3 })).toHaveLength(2);
    expect(review.queryByText("新闻 2")).not.toBeInTheDocument();
    expect(review.getAllByText(/收入增长 · 利润率/)).toHaveLength(2);
  });

  it("renders joined summary/key points once while keeping independent source excerpts", () => {
    const points = ["收入增长需核对基数。", "利润率变化需结合财报。"];
    const news = article({ key_points: points, summary: " 收入增长需核对基数！\n利润率变化需结合财报。 " });
    const view = render(<NewsArticle article={news} />);
    expect(screen.getByText(points[0])).toBeInTheDocument();
    expect(screen.getByText(points[1])).toBeInTheDocument();
    expect(screen.queryByText("Yahoo Finance 来源摘要")).not.toBeInTheDocument();
    expect(screen.getAllByRole("listitem")).toHaveLength(2);
    view.rerender(<NewsArticle article={{ ...news, summary: "独立的来源摘要内容。" }} />);
    expect(screen.getByText("Yahoo Finance 来源摘要")).toBeInTheDocument();
    expect(screen.getByText("独立的来源摘要内容。")).toBeInTheDocument();
    expect(screen.getAllByRole("listitem")).toHaveLength(2);
  });
});

describe("news navigation", () => {
  it("redirects the legacy X route to stock news", () => {
    LegacyXPage({ params: { ticker: "brk.b" } });
    expect(navigation.redirect).toHaveBeenCalledWith("/company/BRK.B/news");
    expect(get).not.toHaveBeenCalled();
  });

  it("merges news and forecast into the selected workbook workspace", () => {
    navigation.pathname = "/company/BRK%2EB/news";
    render(<Sidebar />);
    expect(screen.getByRole("link", { name: "新闻与讨论" })).toHaveAttribute("href", "/?ticker=BRK.B&view=news");
    expect(screen.getByRole("link", { name: "财务与预测" })).toHaveAttribute("href", "/?ticker=BRK.B&view=financials");
    expect(screen.queryByRole("link", { name: "Forecast" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "News" })).not.toBeInTheDocument();
  });
});
