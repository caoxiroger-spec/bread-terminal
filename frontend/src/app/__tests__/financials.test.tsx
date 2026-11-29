import type { AnchorHTMLAttributes } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, screen, within } from "@testing-library/react";
import FinancialsPage from "@/app/company/[ticker]/financials/page";
import type { FinancialData } from "@/types";
import { click, deferred, mount } from "./regression-helpers";

const { api, route } = vi.hoisted(() => ({
  api: { get: vi.fn<(url: string) => Promise<unknown>>() },
  route: { ticker: "NVDA" },
}));
vi.mock("@/services/api", () => ({ api }));
vi.mock("next/navigation", () => ({ useParams: () => route }));
vi.mock("next/link", () => ({ default: (props: AnchorHTMLAttributes<HTMLAnchorElement>) => <a {...props} /> }));

const history = (currency = "USD", revenue = 100): FinancialData[] => [{
  period: "FY25", fiscal_year: 2025, statement_type: "income", currency, unit: "100 million", is_actual: true,
  data: { period: "FY25", fiscal_year: 2025, Revenue: revenue, Margin: 0.25, EPS: 2.5, Missing: null, Zero: 0 },
  source: {
    provider: "excel_workbook", source_type: "user_workbook", workbook_name: "DCF_local.xlsx",
    last_modified: "2026-09-08T08:07:02+00:00", is_live: false,
    statements: { income: {
      sheet: "Income", currency, unit: "100 million",
      field_units: { Margin: "percent", EPS: `${currency}/share` },
      excluded_forecast_periods: ["FY26E"], missing_formula_cells: { FY25: { Missing: "B9" } },
    } },
  },
}];

beforeEach(() => { vi.resetAllMocks(); route.ticker = "NVDA"; });

describe("Financial statements", () => {
  it("shows workbook provenance, currency, units, missing cells and percentages without fabricated zeroes", async () => {
    api.get.mockResolvedValue(history("CNY"));
    await mount(<FinancialsPage />);
    expect(screen.getByText(/DCF_local.xlsx/)).toBeInTheDocument();
    expect(screen.getByText("2026-09-08T08:07:02+00:00")).toBeInTheDocument();
    expect(screen.getByText(/CNY.*100 million/)).toBeInTheDocument();
    expect(screen.getByText(/SEC/)).toHaveTextContent("FY26E");
    expect(screen.getByText("25.00%")).toBeInTheDocument();
    expect(screen.getByText("EPS (CNY/share)")).toBeInTheDocument();
    expect(screen.getByText("Missing").closest("tr")).toHaveTextContent("\u2014");
    expect(within(screen.getByText("Zero").closest("tr")!).getByRole("cell")).toHaveTextContent(/^0$/);
    expect(screen.getByTitle(/B9/)).toHaveTextContent("\u2014");
    expect(screen.getAllByText("\u8be5\u62a5\u8868\u6570\u636e\u4e0d\u53ef\u7528\u3002")).toHaveLength(2);
  });

  it("includes metrics appearing only in later periods and labels forecasts separately", async () => {
    api.get.mockResolvedValue([...history(), { ...history()[0], period: "FY26E", is_actual: false, data: { Later: 12 } }]);
    await mount(<FinancialsPage />);
    expect(screen.getByText("Later")).toBeInTheDocument();
    expect(screen.getByText("\u5386\u53f2/\u5b9e\u9645")).toBeInTheDocument();
    expect(screen.getByText("\u9884\u6d4b")).toBeInTheDocument();
  });

  it.each(["resolve", "reject"] as const)("ignores an old ticker request that later %ss", async (outcome) => {
    const old = deferred<unknown>();
    const fresh = deferred<unknown>();
    api.get.mockReturnValueOnce(old.promise).mockReturnValueOnce(fresh.promise);
    const view = await mount(<FinancialsPage />);
    route.ticker = "PDD";
    await act(async () => { view.rerender(<FinancialsPage />); });
    await act(async () => {
      if (outcome === "resolve") old.resolve(history("USD", 999));
      else old.reject(new Error("stale failure"));
    });
    expect(screen.getByRole("status")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    await act(async () => { fresh.resolve(history("CNY", 123)); });
    expect(screen.getByText("123")).toBeInTheDocument();
    expect(screen.queryByText("999")).not.toBeInTheDocument();
    expect(screen.getByText(/CNY.*100 million/)).toBeInTheDocument();
  });

  it("clears old data immediately on ticker change and permits retry after failure", async () => {
    const pending = deferred<unknown>();
    api.get.mockResolvedValueOnce(history()).mockReturnValueOnce(pending.promise).mockResolvedValueOnce(history("CNY", 321));
    const view = await mount(<FinancialsPage />);
    route.ticker = "PDD";
    await act(async () => { view.rerender(<FinancialsPage />); });
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    await act(async () => { pending.reject(new Error("offline")); });
    expect(screen.getByRole("alert")).toHaveTextContent("offline");
    await click(screen.getByRole("button", { name: "Refresh financial statements" }));
    expect(api.get).toHaveBeenLastCalledWith("/company/PDD/financials?refresh=true");
    expect(screen.getByText("321")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("renders an empty response as unavailable, without blank tables", async () => {
    api.get.mockResolvedValue([]);
    await mount(<FinancialsPage />);
    expect(screen.getByText("\u8d22\u52a1\u6570\u636e\u4e0d\u53ef\u7528\u3002")).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("ignores a response after unmount", async () => {
    const pending = deferred<unknown>();
    api.get.mockReturnValueOnce(pending.promise);
    const view = await mount(<FinancialsPage />);
    view.unmount();
    await act(async () => { pending.resolve(history()); });
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    expect(api.get).toHaveBeenCalledTimes(1);
  });
});

it("switches phone reporting periods while preserving both full desktop columns", async()=>{
 api.get.mockResolvedValue([...history(),{...history()[0],period:"FY26E",is_actual:false,data:{Revenue:125}}]);
 await mount(<FinancialsPage/>);
 const control=screen.getByRole("combobox",{name:/手机报表期间/});
 const historical=screen.getByText("100").closest("td")!;
 const forecast=screen.getByText("125").closest("td")!;
 expect(historical).not.toHaveAttribute("data-mobile-hidden");expect(forecast).toHaveAttribute("data-mobile-hidden","true");
 fireEvent.change(control,{target:{value:"FY26E"}});
 expect(historical).toHaveAttribute("data-mobile-hidden","true");expect(forecast).not.toHaveAttribute("data-mobile-hidden");
 expect(historical).toHaveTextContent("100");expect(forecast).toHaveTextContent("125");
});
