import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, screen } from "@testing-library/react";
import MarketsPage from "@/app/markets/page";
import ScreenerPage from "@/app/screener/page";
import WatchlistPage from "@/app/watchlist/page";
import { change, click, deferred, mount } from "./regression-helpers";

const { api, stockPool } = vi.hoisted(() => ({
  api: {
    get: vi.fn<(url: string) => Promise<unknown>>(),
    post: vi.fn<(url: string, body?: unknown) => Promise<unknown>>(),
    delete: vi.fn<(url: string) => Promise<unknown>>(),
  },
  stockPool: [
    { ticker: "NVDA", name: "NVIDIA", sector: "Tech", industry: "Chips", exchange: "NASDAQ" },
    { ticker: "MSFT", name: "Microsoft", sector: "Tech", industry: "Software", exchange: "NASDAQ" },
    { ticker: "EMPTY", name: "Missing", sector: "Tech", industry: "Software", exchange: "NASDAQ" },
  ],
}));
vi.mock("@/services/api", () => ({ api }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("@/utils/ticker", () => ({ setDefaultTicker: vi.fn() }));
vi.mock("@/utils/stockPool", () => ({ STOCK_POOL: stockPool, DEFAULT_WATCHLIST: ["NVDA", "MSFT"] }));

beforeEach(() => { vi.resetAllMocks(); });

describe("Screener percentages", () => {
  it("displays ratios as percentages and compares filters in the same units", async () => {
    api.get.mockImplementation(async (url) => url.includes("/NVDA/")
      ? { fcf_yield: 0.03 } : url.includes("/MSFT/") ? { fcf_yield: 0 } : {});
    await mount(<ScreenerPage />);

    expect(screen.getByText("3.00%")).toBeInTheDocument();
    expect(screen.getByText("0.00%")).toBeInTheDocument();
    await change(screen.getByPlaceholderText("e.g. 3"), "3");
    expect(screen.getByText("NVIDIA")).toBeInTheDocument();
    expect(screen.queryByText("Microsoft")).not.toBeInTheDocument();
    await change(screen.getByPlaceholderText("e.g. 3"), "0");
    expect(screen.getByText("Microsoft")).toBeInTheDocument();
    expect(screen.queryByText("Missing")).not.toBeInTheDocument();
    await click(screen.getByRole("button", { name: "Reset" }));
    expect(screen.getByText("Missing")).toBeInTheDocument();
  });

  it("excludes non-finite yields even when the minimum is zero", async () => {
    api.get.mockImplementation(async (url) => ({ fcf_yield: url.includes("/NVDA/") ? NaN : Infinity }));
    await mount(<ScreenerPage />);
    await change(screen.getByPlaceholderText("e.g. 3"), "0");
    expect(screen.getByText(/No stocks match/)).toBeInTheDocument();
  });
});

describe("Persisted watchlist", () => {
  it("distinguishes loading from an empty list without requesting default stock quotes", async () => {
    const pending = deferred<unknown>();
    api.get.mockReturnValue(pending.promise);
    await mount(<WatchlistPage />);
    expect(screen.getByText("Loading watchlist...")).toBeInTheDocument();
    expect(screen.queryByText("Watchlist is empty.")).not.toBeInTheDocument();
    await act(async () => { pending.resolve([]); });
    expect(screen.getByText("Watchlist is empty.")).toBeInTheDocument();
    expect(api.get).toHaveBeenCalledTimes(1);
    expect(api.get).toHaveBeenCalledWith("/watchlist");
    expect(screen.queryByText("NVIDIA")).not.toBeInTheDocument();
  });

  it("does not insert default stocks after an initial load failure", async () => {
    api.get.mockRejectedValue(new Error("offline"));
    await mount(<WatchlistPage />);
    expect(screen.getByRole("alert")).toHaveTextContent("offline");
    expect(screen.queryByText("Watchlist is empty.")).not.toBeInTheDocument();
    expect(screen.queryByText("NVIDIA")).not.toBeInTheDocument();
    expect(api.get).toHaveBeenCalledTimes(1);
  });

  it.each([false, true])("keeps the final deletion empty when reload fails: %s", async (failReload) => {
    let deleted = false;
    api.get.mockImplementation(async (url) => {
      if (url !== "/watchlist") return { price: 100 };
      if (deleted && failReload) throw new Error("reload offline");
      return deleted ? [] : [stockPool[0]];
    });
    api.delete.mockImplementation(async () => { deleted = true; return {}; });
    await mount(<WatchlistPage />);
    await click(screen.getByTitle("\u79fb\u9664"));
    expect(api.delete).toHaveBeenCalledTimes(1);
    expect(api.delete).toHaveBeenCalledWith("/watchlist/NVDA");
    expect(screen.queryByText("NVIDIA")).not.toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    if (failReload) expect(screen.getByRole("alert")).toHaveTextContent("reload offline");
    else expect(screen.getByText("Watchlist is empty.")).toBeInTheDocument();
  });

  it("retains existing stocks when an add succeeds but the list refresh fails", async () => {
    let failReload = false;
    api.get.mockImplementation(async (url) => {
      if (url !== "/watchlist") return { price: 100 };
      if (failReload) throw new Error("offline");
      return [stockPool[0]];
    });
    api.post.mockImplementation(async () => { failReload = true; return {}; });
    await mount(<WatchlistPage />);
    await click(screen.getByRole("button", { name: "\u6dfb\u52a0\u80a1\u7968" }));
    await click(screen.getByText("Microsoft"));
    expect(api.post).toHaveBeenCalledWith("/watchlist", { ticker: "MSFT" });
    expect(screen.getByRole("alert")).toHaveTextContent("offline");
    expect(screen.getByText("NVIDIA")).toBeInTheDocument();
  });
});

describe("phone-oriented list controls", () => {
 it("labels every screener field and keeps filters directly operable", async () => {
  api.get.mockResolvedValue({price:100, fcf_yield:.03});
  await mount(<ScreenerPage/>);
  expect(screen.getByLabelText("Min FCF yield (%)")).toHaveAttribute("inputmode", "decimal");
  expect(screen.getByLabelText("Sector")).toBeInTheDocument();
  const row=screen.getByRole("button", {name:"打开 NVDA 公司研究"}).closest("tr")!;
  expect(Array.from(row.querySelectorAll("td")).map(td=>td.getAttribute("data-label"))).toEqual(["股票","公司","行业","现价","今日涨跌","市值","P/E","EV/EBITDA","FCF Yield"]);
  expect(document.querySelector("details.phone-filter")).toHaveAttribute("open");
 });
 it("gives watchlist cards named navigation and remove controls without hover", async () => {
  api.get.mockImplementation(async url=> url==="/watchlist" ? [stockPool[0]] : {price:100});
  await mount(<WatchlistPage/>);
  const row=screen.getByRole("button", {name:"打开 NVDA 公司研究"}).closest("tr")!;
  expect(row.querySelectorAll("td[data-label]")).toHaveLength(9);
  expect(screen.getByRole("button", {name:"移除 NVDA"})).toHaveTextContent("移除");
 });
 it("lets a phone reader find one market quote without scrolling every record", async () => {
  api.get.mockImplementation(async url => url==="/market/indices" ? {indices:[]} : {price:100});
  await mount(<MarketsPage/>);
  expect(screen.getByRole("button", {name:"打开 NVDA 公司研究"})).toBeInTheDocument();
  await change(screen.getByRole("searchbox"), "Microsoft");
  expect(screen.queryByRole("button", {name:"打开 NVDA 公司研究"})).not.toBeInTheDocument();
  expect(screen.getByRole("button", {name:"打开 MSFT 公司研究"}).closest("tr")!.querySelectorAll("td[data-label]")).toHaveLength(6);
 });
});
