import type { AnchorHTMLAttributes } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, screen, within } from "@testing-library/react";
import DCFPage from "@/app/company/[ticker]/dcf/page";
import ForecastPage from "@/app/forecast/page";
import type { DCFCalculateRequest } from "@/types";
import * as dcfUtils from "@/utils/dcf";
import { change, click, dcfResult, deferred, modelDefaults, mount } from "./regression-helpers";

const { api, route } = vi.hoisted(() => ({
  api: {
    get: vi.fn<(url: string) => Promise<unknown>>(),
    post: vi.fn<(url: string, body: DCFCalculateRequest) => Promise<unknown>>(),
  },
  route: { ticker: "NVDA" },
}));
vi.mock("@/services/api", () => ({ api }));
vi.mock("next/navigation", () => ({ useParams: () => route, useRouter: () => ({ push: vi.fn() }) }));
vi.mock("next/link", () => ({ default: (props: AnchorHTMLAttributes<HTMLAnchorElement>) => <a {...props} /> }));
vi.mock("@/utils/ticker", () => ({ getDefaultTicker: () => "NVDA", setDefaultTicker: vi.fn() }));
// Chart layout is outside this suite; the real page, table, cards and DCF utilities run.
vi.mock("recharts", () => ({
  ResponsiveContainer: () => null, LineChart: () => null, Line: () => null,
  CartesianGrid: () => null, XAxis: () => null, YAxis: () => null,
  Tooltip: () => null, Legend: () => null,
}));

const sentBody = () => api.post.mock.calls[api.post.mock.calls.length - 1][1];
const assumption = (key: string) => sentBody().assumptions.find((item) => item.key === key);
const growthCurve = () => sentBody().assumptions.filter((item) => /^revenue_growth_y/.test(item.key)).map((item) => item.value);
const numberInput = (label: string) => screen.getByRole("spinbutton", { name: new RegExp(`^${label}`) });

beforeEach(() => {
  vi.resetAllMocks();
  route.ticker = "NVDA";
  api.get.mockResolvedValue(modelDefaults());
  api.post.mockImplementation(async (_url, body) => dcfResult("RESULT", 100, body.forecast_years));
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

describe("Forecast submitted inputs", () => {
  it("submits only changed scalars and retains the Excel growth curve and base tax", async () => {
    const build = vi.spyOn(dcfUtils, "buildDcfBodyFromDefaults");
    await mount(<ForecastPage />);
    expect(build.mock.calls[0][2]).toEqual({});
    expect(assumption("tax_rate")?.value).toBe(0.25);
    expect(numberInput("Tax rate")).toHaveValue(25);
    expect(growthCurve()).toEqual([0.1, 0.09, 0.08, 0.07, 0.06]);
    const row = screen.getByText("Revenue (USD B)").closest("tr")!;
    expect(within(row).getAllByRole("cell")[2]).toHaveTextContent("119.9");

    await change(numberInput("WACC"), "10");
    expect(build.mock.calls[build.mock.calls.length - 1][2]).toEqual({ wacc: 0.1 });
    expect(assumption("wacc")?.value).toBe(0.1);
    expect(growthCurve()).toEqual([0.1, 0.09, 0.08, 0.07, 0.06]);
    await change(numberInput("Base revenue"), "120");
    expect(sentBody().base_revenue).toBe(120e9);
    expect(build.mock.calls[build.mock.calls.length - 1][2]).toEqual({ wacc: 0.1 });
  });

  it("replaces yearly overrides on explicit scalar edits and restores the curve on revert", async () => {
    await mount(<ForecastPage />);
    await change(numberInput("Revenue CAGR"), "40");
    expect(assumption("revenue_cagr")?.value).toBe(0.4);
    expect(growthCurve()).toEqual([]);
    await change(numberInput("EBIT margin"), "50");
    await change(numberInput("Tax rate"), "10");
    expect(assumption("ebit_margin")?.value).toBe(0.5);
    expect(assumption("tax_rate")?.value).toBe(0.1);
    expect(sentBody().assumptions.filter((item) => /^(ebit_margin|tax_rate)_y/.test(item.key))).toEqual([]);
    expect(new Set(sentBody().assumptions.map((item) => item.key)).size).toBe(sentBody().assumptions.length);
    await change(numberInput("Revenue CAGR"), "10");
    expect(growthCurve()).toEqual([0.1, 0.09, 0.08, 0.07, 0.06]);
  });

  it("retains canonical model context and source metadata without mutating defaults", async () => {
    const input = modelDefaults({
      forecast_years: 7, model_type: "HOLDING", currency: "CNY",
      dcf_request: {
        model_type: "HOLDING", forecast_years: 7, discount_convention: "year_end",
        assumptions: [
          { key: "revenue_growth_y1", value: 0.33, source: "excel" },
          { key: "revenue_growth_y2", value: 0.22, source: "excel" },
          { key: "tax_rate", value: 0.25, source: "excel" },
          { key: "wacc", value: 0.09, source: "excel" },
        ],
      },
    });
    const original = JSON.stringify(input);
    api.get.mockResolvedValue(input);
    api.post.mockResolvedValue({ ...dcfResult("CNY", 100, 7), currency: "CNY" });
    await mount(<ForecastPage />);
    await change(numberInput("WACC"), "11");
    expect(sentBody()).toMatchObject({ model_type: "HOLDING", discount_convention: "year_end", currency: "CNY", forecast_years: 7 });
    expect(growthCurve()).toEqual([0.33, 0.22]);
    expect(assumption("tax_rate")).toMatchObject({ value: 0.25, source: "excel" });
    expect(JSON.stringify(input)).toBe(original);
    expect(screen.getByText("Revenue (CNY B)")).toBeInTheDocument();
    expect(screen.queryByText("$100.00")).not.toBeInTheDocument();
  });

  it("does not silently turn a cleared required base input into zero", async () => {
    await mount(<ForecastPage />);
    const before = api.post.mock.calls.length;
    await change(numberInput("Base revenue"), "");
    expect(api.post).toHaveBeenCalledTimes(before);
    expect(screen.getByText("Enter a valid base revenue.")).toBeInTheDocument();
  });
});

describe("Forecast request ordering", () => {
  it("does not mix old ticker defaults with the new ticker and honors the forecast horizon", async () => {
    const old = deferred<unknown>();
    const fresh = deferred<unknown>();
    api.get.mockImplementation((url) => url.includes("NVDA") ? old.promise : fresh.promise);
    api.post.mockImplementation(async (_url, body) => dcfResult("CURRENT", 321, body.forecast_years));
    await mount(<ForecastPage />);
    await change(screen.getByRole("textbox", { name: "Ticker" }), "MSFT");
    await act(async () => { fresh.resolve(modelDefaults({ forecast_years: 8 })); });
    expect(screen.getByText("$321.00")).toBeInTheDocument();
    await act(async () => { old.resolve(modelDefaults()); });
    expect(api.post).toHaveBeenCalledTimes(1);
    expect(sentBody()).toMatchObject({ ticker: "MSFT", forecast_years: 8 });
  });

  it("keeps the latest calculation when responses arrive backwards and defaults to five years", async () => {
    const old = deferred<unknown>();
    const fresh = deferred<unknown>();
    api.post.mockResolvedValueOnce(dcfResult()).mockReturnValueOnce(old.promise).mockReturnValueOnce(fresh.promise);
    await mount(<ForecastPage />);
    expect(sentBody().forecast_years).toBe(5);
    await change(numberInput("Base revenue"), "110");
    await change(numberInput("Base revenue"), "120");
    expect(api.post).toHaveBeenCalledTimes(3);
    await act(async () => { fresh.resolve(dcfResult("NEW", 222)); });
    await act(async () => { old.resolve(dcfResult("OLD", 111)); });
    expect(screen.getByText("$222.00")).toBeInTheDocument();
    expect(screen.queryByText("$111.00")).not.toBeInTheDocument();
  });

  it("invalidates pending calculations and clears loading when the ticker is cleared", async () => {
    const pending = deferred<unknown>();
    api.post.mockReturnValue(pending.promise);
    await mount(<ForecastPage />);
    await change(screen.getByRole("textbox", { name: "Ticker" }), "");
    await act(async () => { pending.resolve(dcfResult("STALE", 999)); });
    expect(screen.queryByText("$999.00")).not.toBeInTheDocument();
    expect(screen.queryByText("Loading actual financial inputs...")).not.toBeInTheDocument();
  });

  it("ignores an old calculation during same-ticker reload without clearing new loading", async () => {
    const old = deferred<unknown>();
    const fresh = deferred<unknown>();
    api.post.mockReturnValueOnce(old.promise).mockReturnValueOnce(fresh.promise);
    await mount(<ForecastPage />);
    await click(screen.getByRole("button", { name: "Load" }));
    await act(async () => { old.resolve(dcfResult("OLD", 111)); });
    expect(screen.queryByText("$111.00")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Recalculate/ })).toBeDisabled();
    await act(async () => { fresh.resolve(dcfResult("NEW", 222)); });
    expect(screen.getByText("$222.00")).toBeInTheDocument();
  });
});

describe("DCF page lifecycle", () => {
  it("accepts only the current ticker defaults and uses defaults.forecast_years", async () => {
    const old = deferred<unknown>();
    const fresh = deferred<unknown>();
    api.get.mockImplementation((url) => url.includes("NVDA") ? old.promise : fresh.promise);
    api.post.mockImplementation(async (_url, body) => dcfResult(`${body.ticker} CURRENT`));
    const view = await mount(<DCFPage />);
    route.ticker = "MSFT";
    await act(async () => { view.rerender(<DCFPage />); });
    await act(async () => { fresh.resolve(modelDefaults({ forecast_years: 7 })); });
    expect(screen.getByText("MSFT CURRENT")).toBeInTheDocument();
    await act(async () => { old.resolve(modelDefaults()); });
    expect(api.post).toHaveBeenCalledTimes(1);
    expect(sentBody()).toMatchObject({ ticker: "MSFT", forecast_years: 7 });
  });

  it("keeps the latest edited result when an older request rejects", async () => {
    const old = deferred<unknown>();
    const fresh = deferred<unknown>();
    api.post.mockResolvedValueOnce(dcfResult("INITIAL")).mockReturnValueOnce(old.promise).mockReturnValueOnce(fresh.promise);
    await mount(<DCFPage />);
    expect(sentBody().forecast_years).toBe(5);
    const input = screen.getAllByRole("textbox")[0];
    await change(input, "11%");
    await act(async () => { fireEvent.blur(input); });
    await change(input, "12%");
    await act(async () => { fireEvent.blur(input); });
    expect(api.post).toHaveBeenCalledTimes(3);
    await act(async () => { fresh.resolve(dcfResult("NEWEST")); });
    await act(async () => { old.reject(new Error("stale error")); });
    expect(screen.getByText("NEWEST")).toBeInTheDocument();
    expect(screen.queryByText(/stale error/)).not.toBeInTheDocument();
  });

  it("invalidates a pending result when WACC mode changes", async () => {
    const pending = deferred<unknown>();
    api.post.mockResolvedValueOnce(dcfResult()).mockReturnValueOnce(pending.promise);
    await mount(<DCFPage />);
    await click(screen.getByRole("button", { name: "Recalculate DCF" }));
    await click(screen.getByRole("button", { name: "Manual" }));
    await act(async () => { pending.resolve(dcfResult("STALE")); });
    expect(screen.queryByText("STALE")).not.toBeInTheDocument();
  });

  it("uses model currency, suppresses incompatible quotes, and exports the calculated snapshot", async () => {
    api.get.mockResolvedValue(modelDefaults({ currency: "CNY", quote_currency: "USD", current_price: 90, forecast_years: 7 }));
    api.post.mockResolvedValue({ ...dcfResult("CNY BRIDGE", 100, 7), currency: "CNY", checks: { dcf_valid: true } });
    const open = vi.spyOn(window, "open").mockReturnValue(null);
    const originalScroll = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "scrollIntoView");
    const scroll = vi.fn();
    Object.defineProperty(HTMLElement.prototype, "scrollIntoView", { configurable: true, value: scroll });
    try {
      await mount(<DCFPage />);
      expect(screen.getByText("CNY 100.00")).toBeInTheDocument();
      expect(screen.queryByText("$100.00")).not.toBeInTheDocument();
      expect(screen.queryByText("CNY 90.00")).not.toBeInTheDocument();
      expect(screen.getByText("Unit: CNY")).toBeInTheDocument();
      await click(screen.getByRole("button", { name: "View DCF Model" }));
      expect(scroll).toHaveBeenCalledTimes(1);
      await click(screen.getByRole("button", { name: "Export Excel" }));
      const url = new URL(String(open.mock.calls[0][0]), "http://localhost");
      const values = JSON.parse(url.searchParams.get("assumptions")!);
      expect(values).toMatchObject({ forecast_years: 7, base_revenue: 100e9, wacc: 0.09 });
    } finally {
      if (originalScroll) Object.defineProperty(HTMLElement.prototype, "scrollIntoView", originalScroll);
      else Reflect.deleteProperty(HTMLElement.prototype, "scrollIntoView");
    }
  });

  it("does not calculate after unmounting with pending defaults", async () => {
    const pending = deferred<unknown>();
    api.get.mockReturnValue(pending.promise);
    const view = await mount(<DCFPage />);
    view.unmount();
    await act(async () => { pending.resolve(modelDefaults()); });
    expect(api.post).not.toHaveBeenCalled();
  });
});

it("switches phone forecast years without recalculating or dropping the other annual results",async()=>{
 await mount(<ForecastPage/>);
 const row=screen.getByText("Revenue (USD B)").closest("tr")!;
 const columns=within(row).getAllByRole("cell");
 expect(columns[1]).not.toHaveAttribute("data-mobile-hidden");expect(columns[2]).toHaveAttribute("data-mobile-hidden","true");
 const calls=api.post.mock.calls.length;
 await change(screen.getByRole("combobox",{name:"手机预测结果年份"}),"2");
 expect(columns[1]).toHaveAttribute("data-mobile-hidden","true");expect(columns[2]).not.toHaveAttribute("data-mobile-hidden");
 expect(columns[2]).toHaveTextContent("119.9");expect(api.post).toHaveBeenCalledTimes(calls);
});
