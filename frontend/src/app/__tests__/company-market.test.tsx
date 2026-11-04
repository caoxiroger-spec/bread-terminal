import type { ReactNode } from "react";
import { act, render, screen, cleanup } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import CompanyPage from "@/app/company/[ticker]/page";
import api from "@/services/api";
import type { MarketData } from "@/types";

const route = vi.hoisted(() => ({ ticker: "NVDA" }));
vi.mock("next/navigation", () => ({ useParams: () => route }));
vi.mock("@/components/WorkspaceGrid", () => ({ default: ({ children }: { children: ReactNode }) => <div>{children}</div> }));
vi.mock("@/utils/dcf", () => ({ buildDcfBodyFromDefaults: () => ({}) }));
vi.mock("@/services/api", () => {
  const api = { get: vi.fn(), post: vi.fn() };
  return { default: api, api };
});

const now = new Date("2026-10-30T14:00:00Z");
function live(extra: Partial<MarketData> = {}): MarketData {
  return { price: 100, currency: "USD", market_cap: 1000, ev: 1100,
    data_available: true, is_demo: false, source: { provider: "tencent" },
    market_time: "2026-10-30T13:55:00Z", ...extra };
}
let cached: MarketData;
let refresh: () => Promise<MarketData>;
async function settle() { await act(async () => { await Promise.resolve(); }); }

beforeEach(() => {
  vi.useFakeTimers(); vi.setSystemTime(now); route.ticker = "NVDA";
  cached = live(); refresh = async () => live();
  vi.mocked(api.get).mockReset().mockImplementation(async path => {
    if (path.includes("refresh=true")) return refresh();
    if (path.endsWith("/market")) return cached;
    if (path.includes("default-assumptions")) return {};
    return { ticker: route.ticker, name: route.ticker, currency: "USD" };
  });
  vi.mocked(api.post).mockReset().mockResolvedValue({ currency: "USD", base: { intrinsic_per_share: 150, upside: 999 }, price_comparison: { data_available: true } });
});
afterEach(() => { cleanup(); vi.useRealTimers(); });

describe("company overview quote trust", () => {
  it("shows provider and actual quote time, calculating upside from that quote", async () => {
    render(<CompanyPage />); await settle();
    expect(screen.getByText("真实报价")).toBeInTheDocument();
    expect(screen.getByText(/行情来源：tencent/)).toBeInTheDocument();
    expect(screen.getByText(/2026-10-30T13:55:00.000Z/)).toBeInTheDocument();
    expect(screen.getByText("+50.0%")).toBeInTheDocument();
    expect(screen.queryByText(/999/)).not.toBeInTheDocument();
  });
  it("labels initial mock and never displays its upside", async () => {
    vi.mocked(api.post).mockResolvedValue({ currency: "USD", base: { intrinsic_per_share: 150 }, price_comparison: { data_available: false } });
    cached = live({ is_demo: true, source: { provider: "mock" }, warning: "Demo fallback" });
    refresh = async () => cached;
    render(<CompanyPage />); await settle();
    expect(screen.getByText("模拟报价（不用于估值比较）")).toBeInTheDocument();
    expect(screen.getByText("不可用")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("Demo fallback");
    refresh = async () => live();
    await act(async () => { await vi.advanceTimersByTimeAsync(60_000); });
    expect(screen.getByText("+50.0%")).toBeInTheDocument();
  });
  it.each(["mock", "unavailable", "network"])("retains a real snapshot as stale after %s, then recovers", async failure => {
    refresh = async () => {
      if (failure === "network") throw new Error("offline");
      return live({ price: 999, is_demo: failure === "mock", data_available: failure !== "unavailable" });
    };
    render(<CompanyPage />); await settle();
    expect(screen.getByText("过期或未核验报价（仅供参考）")).toBeInTheDocument();
    expect(screen.getByText("不可用")).toBeInTheDocument();
    expect(screen.queryByText(/999/)).not.toBeInTheDocument();
    expect(screen.getByText(/13:55:00.000Z/)).toBeInTheDocument();
    refresh = async () => live({ price: 120, market_time: "2026-10-30T14:01:00Z" });
    await act(async () => { await vi.advanceTimersByTimeAsync(60_000); });
    expect(screen.getByText("真实报价")).toBeInTheDocument();
    expect(screen.getByText("+25.0%")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
  it.each([
    { market_time: "2026-10-28T13:00:00Z" },
    { market_time: undefined, last_updated: now.toISOString() },
    { market_time: "invalid" },
    { market_time: "2026-10-30T13:55:00" },
    { market_time: "2026-11-01T13:55:00Z" },
  ])("blocks old or unverifiable time: %j", async extra => {
    cached = live(extra); refresh = async () => cached;
    render(<CompanyPage />); await settle();
    expect(screen.getByText("过期或未核验报价（仅供参考）")).toBeInTheDocument();
    expect(screen.getByText("不可用")).toBeInTheDocument();
    expect(screen.queryByText("+50.0%")).not.toBeInTheDocument();
  });
  it("does not show numbers returned with data_available=false", async () => {
    cached = live({ data_available: false }); refresh = async () => cached;
    render(<CompanyPage />); await settle();
    expect(screen.getByText("行情不可用")).toBeInTheDocument();
    expect(screen.getByText("不可用")).toBeInTheDocument();
    expect(screen.queryByText(/1,100/)).not.toBeInTheDocument();
  });
  it("keeps the company visible if initial market loading fails and later recovers", async () => {
    vi.mocked(api.get).mockImplementation(async path => {
      if (path.includes("/market")) throw new Error("offline");
      return path.includes("default-assumptions") ? {} : { ticker: "NVDA", name: "NVDA" };
    });
    render(<CompanyPage />); await settle();
    expect(screen.getByRole("heading", { name: "NVDA" })).toBeInTheDocument();
    expect(screen.getByText("行情不可用")).toBeInTheDocument();
    vi.mocked(api.get).mockResolvedValue(live());
    await act(async () => { await vi.advanceTimersByTimeAsync(60_000); });
    expect(screen.getByText("真实报价")).toBeInTheDocument();
  });
  it("ignores a late market response after switching tickers", async () => {
    let finish!: (market: MarketData) => void;
    refresh = () => new Promise(resolve => { finish = resolve; });
    const view = render(<CompanyPage />); await settle();
    route.ticker = "AMD";
    cached = live({ price: 120 }); refresh = async () => cached;
    view.rerender(<CompanyPage />); await settle();
    expect(screen.getByText("+25.0%")).toBeInTheDocument();
    await act(async () => { finish(live({ is_demo: true, price: 999 })); });
    expect(screen.getByText("+25.0%")).toBeInTheDocument();
    expect(screen.getByText("真实报价")).toBeInTheDocument();
  });
  it("ages a mounted quote and suppresses comparisons across currencies", async () => {
    cached = live({ currency: "CNY" }); refresh = async () => cached;
    render(<CompanyPage />); await settle();
    expect(screen.getByText("真实报价")).toBeInTheDocument();
    expect(screen.getByText("不可用")).toBeInTheDocument();
    await act(async () => { await vi.advanceTimersByTimeAsync(24 * 3600_000); });
    expect(screen.getByText("过期或未核验报价（仅供参考）")).toBeInTheDocument();
  });
});
