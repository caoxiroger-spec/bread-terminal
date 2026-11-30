import type { AnchorHTMLAttributes } from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import CorporateBondsRoute from "../bonds/page";
import Sidebar from "@/components/layout/Sidebar";

const nav = vi.hoisted(() => ({ pathname: "/bonds", search: new URLSearchParams("ticker=NVDA") }));
vi.mock("next/navigation", () => ({
  usePathname: () => nav.pathname,
  useSearchParams: () => nav.search,
  useRouter: () => ({ push: vi.fn() }),
}));
vi.mock("next/link", () => ({ default: (props: AnchorHTMLAttributes<HTMLAnchorElement>) => <a {...props} /> }));
vi.mock("recharts", () => ({
  ResponsiveContainer: ({ children }: { children: unknown }) => <div>{children as never}</div>,
  LineChart: ({ children, data }: { children: unknown; data: { yield_pa_percent: number }[] }) => <div data-testid="yield-curve">{data.length} points{children as never}</div>,
  Line: () => null,
  XAxis: () => null,
  YAxis: () => null,
  Tooltip: () => null,
}));

const snapshot = {
  universe: { source: "workbook_catalog", note: "关注列表为空，因此观察宇宙使用现有 12 个工作簿公司", tickers: ["AAPL", "ARM", "NVDA"] },
  summary: { issuers: 3, bonds: 1, with_price: 1, with_official_yield: 1, issuers_without_verified_bonds: 1 },
  limitations: ["本页数据只供观察，不自动改写假设基础条件中的整体融资成本 Kd，也不保存工作簿。"],
  refresh: { status: "idle" },
  last_checked_at: "2026-11-25T04:00:00+00:00",
  retrieved_at: "2026-11-25T04:00:00+00:00",
  issuers: [
    {
      ticker: "NVDA",
      stock_name: "NVIDIA Corporation",
      bonds: [{
        isin: "US67066GAF19",
        cusip: "67066GAF1",
        name: "NVIDIA Corp. 2,85% 20/30",
        ticker: "NVDA",
        issuer_name: "NVIDIA Corp.",
        issuer_kind: "parent",
        relationship: "与关注股票同一上市主体",
        currency: "USD",
        coupon_percent: 2.85,
        coupon_type: "固定（每年2次）",
        maturity: "2030-04-01",
        clean_price: 91.98,
        dirty_price: 92.4154,
        price_unit: "每100面值",
        yield_pa_percent: 5.5843,
        yield_label: "交易所按最新净价计算的年收益率（yieldPa）",
        yield_disclaimer: "该值来自法兰克福交易所债券数据表官方计算，不是票息。",
        quote_time: "2026-11-24T08:00:30+01:00",
        retrieved_at: "2026-11-25T04:00:00+00:00",
        source_url: "https://live.deutsche-boerse.com/bond/us67066gaf19-nvidia-corp-2-85-20-30",
        price_source_url: "https://api.live.deutsche-boerse.com/v1/data/price_information/single?isin=US67066GAF19&mic=XFRA",
        gaps: [],
      }],
    },
    { ticker: "ARM", stock_name: "Arm Holdings plc", bonds: [], issuer_gap: "未找到可核验且能匹配 ARM 发行人的公司债券" },
  ],
  curves: [],
};

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

function mockFetch(payload = snapshot) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (url.includes("/api/bonds/refresh") && init?.method === "POST") {
      return { ok: true, json: async () => ({ status: "started", model_write: false }) } as Response;
    }
    return { ok: true, json: async () => payload } as Response;
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

describe("corporate bonds page", () => {
  it("exposes a dedicated sidebar entry", () => {
    nav.pathname = "/bonds";
    render(<Sidebar />);
    expect(screen.getByRole("link", { name: "公司债券" })).toHaveAttribute("href", "/bonds");
    expect(screen.getByRole("link", { name: "存储产业" })).toHaveAttribute("href", "/storage");
    expect(screen.getByRole("link", { name: "假设基础条件" })).toBeInTheDocument();
  });

  it("renders official price, yield distinct from coupon, units and source times", async () => {
    mockFetch();
    render(<CorporateBondsRoute />);
    expect((await screen.findAllByText("NVIDIA Corp. 2,85% 20/30")).length).toBeGreaterThan(0);
    expect(screen.getByText("US67066GAF19")).toBeInTheDocument();
    expect(screen.getAllByText(/2\.85%/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/5\.5843%/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/每100面值/).length).toBeGreaterThan(0);
    expect(screen.getByText("不是票息", { exact: false })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "债券原文页" })).toHaveAttribute("href", expect.stringContaining("deutsche-boerse.com"));
    expect(screen.getByText(/报价\/成交时间/)).toBeInTheDocument();
    expect(screen.getAllByText(/采集时间/).length).toBeGreaterThan(0);
    expect(screen.getByText(/未找到可核验且能匹配 ARM/)).toBeInTheDocument();
    expect(screen.getByText(/关注列表为空/)).toBeInTheDocument();
    expect(screen.getByText(/不自动改写/)).toBeInTheDocument();
  });

  it("filters by issuer and posts a manual refresh without treating it as a model write", async () => {
    const fetchMock = mockFetch();
    render(<CorporateBondsRoute />);
    await screen.findAllByText("NVIDIA Corp. 2,85% 20/30");
    fireEvent.change(screen.getByLabelText("按发行人筛选"), { target: { value: "ARM" } });
    expect(screen.queryAllByText("NVIDIA Corp. 2,85% 20/30")).toHaveLength(0);
    fireEvent.change(screen.getByLabelText("按发行人筛选"), { target: { value: "NVDA" } });
    expect(screen.getAllByText("NVIDIA Corp. 2,85% 20/30").length).toBeGreaterThan(0);
    expect(fetchMock).toHaveBeenCalledWith("/api/bonds", { cache: "no-store" });
    expect(fetchMock.mock.calls.every((call) => !String(call[0]).includes("refresh=true"))).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "手动刷新公开源" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/api/bonds/refresh", { method: "POST" }));
    expect(fetchMock.mock.calls.every((call) => !String(call[0]).includes("refresh=true"))).toBe(true);
    expect(fetchMock.mock.calls.every((call) => !String(call[0]).includes("/api/workbooks/") || !String(call[1]?.method || "").includes("PUT"))).toBe(true);
  });

  it("does not invent a yield curve when there are too few official points", async () => {
    mockFetch();
    render(<CorporateBondsRoute />);
    await screen.findAllByText("NVIDIA Corp. 2,85% 20/30");
    expect(screen.getByText(/不绘制曲线，也不编造插值/)).toBeInTheDocument();
    expect(screen.queryByTestId("yield-curve")).not.toBeInTheDocument();
  });
});

it("supports explicit touch selection and preserves all thirteen mobile bond fields", async () => {
 const data = structuredClone(snapshot);
 const second = {...data.issuers[0].bonds[0], isin:"SYNTHETIC-SECOND", name:"Synthetic second bond", clean_price:88.5};
 const issuer = data.issuers[0];
 if (issuer.issuer_gap !== undefined) throw new Error("Expected synthetic bond issuer");
 issuer.bonds.push(second);
 mockFetch(data); render(<CorporateBondsRoute/>);
 const first = await screen.findByRole("button", {name:"查看债券 US67066GAF19 详情"});
 const other = screen.getByRole("button", {name:"查看债券 SYNTHETIC-SECOND 详情"});
 expect(first).toHaveAttribute("aria-pressed", "true");
 const row=other.closest("tr")!;
 expect(Array.from(row.querySelectorAll("td")).map(td=>td.getAttribute("data-label"))).toEqual(["股票","发行人","关系","债券名称","ISIN","币种","票息","到期日","净价（每100面值）","交易所年收益率","报价时间","采集时间","缺口"]);
 fireEvent.click(other);
 expect(other).toHaveAttribute("aria-pressed", "true");
 expect(first).toHaveAttribute("aria-pressed", "false");
 expect(document.getElementById("bond-detail")).toHaveTextContent("Synthetic second bond");
 expect(document.getElementById("bond-detail")).toHaveTextContent("净价 88.50");
});
