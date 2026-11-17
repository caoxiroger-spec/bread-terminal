import type { ReactNode } from "react";
import { act, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import CompanyPage from "@/app/company/[ticker]/page";
import api from "@/services/api";
import { formatCurrency } from "@/utils/format";
import type { DCFResult, ScenarioResult } from "@/types";

const route = vi.hoisted(() => ({ ticker: "NVDA", marketCurrency: "CNY" }));
vi.mock("next/navigation", () => ({ useParams: () => ({ ticker: route.ticker }) }));
vi.mock("@/hooks/useCompany", () => ({
  useCompany: (ticker: string) => ({ company: { ticker, name: ticker }, market: { price: 300, currency: route.marketCurrency, data_available: true, source: { provider: "tencent" }, market_time: new Date().toISOString() }, loading: false, error: null }),
}));
vi.mock("@/components/WorkspaceGrid", () => ({ default: ({ children }: { children: ReactNode }) => <div>{children}</div> }));
vi.mock("@/utils/dcf", () => ({ buildDcfBodyFromDefaults: (ticker: string) => ({ ticker }) }));
vi.mock("@/services/api", () => {
  const api = { get: vi.fn(), post: vi.fn() };
  return { default: api, api };
});

const get = vi.mocked(api.get);
const post = vi.mocked(api.post);

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (error: Error) => void;
  const promise = new Promise<T>((done, fail) => { resolve = done; reject = fail; });
  return { promise, resolve, reject };
}

function result(ticker: string, value = 100, upside: number | null = 25, comparable = true): DCFResult {
  const scenario = { intrinsic_per_share: value, upside } as ScenarioResult;
  return {
    ticker, currency: "CNY", forecast_years: 5, bear: scenario, base: scenario, bull: scenario,
    price_comparison: { data_available: comparable, reason: comparable ? null : "模型与报价币种不可直接比较" },
  };
}

beforeEach(() => {
  route.ticker = "NVDA";
  route.marketCurrency = "CNY";
  get.mockReset();
  post.mockReset();
});

describe("company overview DCF isolation", () => {
  it("does not calculate after defaults resolve for an abandoned ticker", async () => {
    const oldDefaults = deferred<unknown>();
    get.mockReturnValueOnce(oldDefaults.promise).mockResolvedValueOnce({});
    post.mockResolvedValueOnce(result("PDD", 200));
    const page = render(<CompanyPage />);
    route.ticker = "PDD";
    page.rerender(<CompanyPage />);
    await screen.findAllByText(formatCurrency(200, "CNY"));
    await act(async () => oldDefaults.resolve({}));
    expect(post).toHaveBeenCalledTimes(1);
    expect(post).toHaveBeenCalledWith("/dcf/calculate", { ticker: "PDD" });
  });

  it("clears DCF immediately on selection and ignores an old calculation", async () => {
    const late = deferred<DCFResult>();
    const current = deferred<DCFResult>();
    get.mockResolvedValue({});
    post.mockReturnValueOnce(late.promise).mockReturnValueOnce(current.promise);
    const page = render(<CompanyPage />);
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
    route.ticker = "PDD";
    page.rerender(<CompanyPage />);
    expect(screen.getByText("计算中...")).toBeInTheDocument();
    expect(screen.queryByText("Base Upside / Downside")).not.toBeInTheDocument();
    await waitFor(() => expect(post).toHaveBeenCalledTimes(2));
    await act(async () => current.resolve(result("PDD", 200)));
    await act(async () => late.resolve(result("NVDA", 100)));
    expect(screen.getAllByText(formatCurrency(200, "CNY"))).toHaveLength(3);
    expect(screen.queryByText(formatCurrency(100, "CNY"))).not.toBeInTheDocument();
    route.ticker = "AMD";
    post.mockReturnValueOnce(new Promise(() => {}));
    page.rerender(<CompanyPage />);
    expect(screen.queryByText(formatCurrency(200, "CNY"))).not.toBeInTheDocument();
  });

  it("does not let an abandoned request failure clear the current DCF", async () => {
    const old = deferred<DCFResult>();
    get.mockResolvedValue({});
    post.mockReturnValueOnce(old.promise).mockResolvedValueOnce(result("PDD", 200));
    const page = render(<CompanyPage />);
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
    route.ticker = "PDD";
    page.rerender(<CompanyPage />);
    await screen.findAllByText(formatCurrency(200, "CNY"));
    await act(async () => old.reject(new Error("旧请求失败")));
    expect(screen.getAllByText(formatCurrency(200, "CNY"))).toHaveLength(3);
    expect(screen.queryByText(/DCF 数据不可用/)).not.toBeInTheDocument();
  });

  it.each([
    { upside: 25, comparable: false },
  ])("uses model currency and marks noncomparable upside unavailable: %j", async ({ upside, comparable }) => {
    route.marketCurrency = "USD";
    get.mockResolvedValue({});
    post.mockResolvedValueOnce(result("NVDA", 300, upside, comparable));
    render(<CompanyPage />);
    expect(await screen.findByText("不可用")).toBeInTheDocument();
    expect(screen.getAllByText(formatCurrency(300, "CNY"))).toHaveLength(3);
    expect(screen.queryByText(/^[+]?0(\.0+)?%$/)).not.toBeInTheDocument();
    if (!comparable) expect(screen.getByText("模型与报价币种不可直接比较")).toBeInTheDocument();
  });

  it("preserves a genuine zero upside", async () => {
    get.mockResolvedValue({});
    post.mockResolvedValueOnce(result("NVDA", 300, 0));
    render(<CompanyPage />);
    expect(await screen.findByText(/^[+]?0(\.0+)?%$/)).toBeInTheDocument();
    expect(screen.queryByText("不可用")).not.toBeInTheDocument();
  });
});

