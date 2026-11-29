import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, cleanup } from "@testing-library/react";
import Workbench from "./Workbench";
import { Cases, Workbook } from "./types";

const navigation = vi.hoisted(() => ({params: new URLSearchParams("ticker=NVDA&view=assumptions"), push: vi.fn()}));
vi.mock("next/navigation", () => ({useSearchParams: () => navigation.params, useRouter: () => ({push: navigation.push})}));
vi.mock("@/components/news/StockNewsPage", () => ({default: () => <div>News</div>}));
vi.mock("./Panels", () => ({
  PoolPanel: () => null,
  RatiosPanel: () => <div>Ratios</div>,
  ComparablesPanel: () => null,
  FilingsPanel: () => <div>Filings</div>,
  ManagementPanel: () => null,
  OpinionsPanel: () => null,
}));

let document: Workbook;
const clone = <T,>(data: T): T => JSON.parse(JSON.stringify(data));
const makeDocument = (): Workbook => ({ticker: "NVDA", revision: 0, updated_at: null, cases: {bear: {}, base: {}, bull: {}}, workbook_name: "DCF_NVDA.xlsx", source_conflicts: [], source_fingerprint_current: "test-source",
  sheets: [{name: "摘要", rows: 2, columns: 2}, {name: "假设", rows: 5, columns: 4}],
  cells: [{key: "假设!B5", sheet: "假设", address: "B5", row: 5, column: 2, raw: .2, formula: null, format: "0.0%", label: "FY27 收入增长率", reason: "Original source", evidence: "Original evidence", editable: true}]
});

beforeEach(() => {
  cleanup(); document = makeDocument(); navigation.params = new URLSearchParams("ticker=NVDA&view=assumptions");
  navigation.push.mockReset();
  vi.stubGlobal("fetch", vi.fn(async (input, options) => {
    const url = String(input), body = options?.body ? JSON.parse(String(options.body)) : undefined;
    let data: unknown;
    if (url.endsWith("/calculate")) {
      const cases = body.cases as Cases;
      data = {milliseconds: 5, cases: Object.fromEntries(["bear", "base", "bull"].map(name => {
        const value = cases[name as keyof Cases]["假设!B5"]?.value ?? .2;
        return [name, {valid: true, errors: [], unresolved: [], ratios: [], values: {"假设!B5": value}, metrics: {intrinsic: value * 1000}}];
      }))};
    } else if (url.includes("/quote?")) data = {price: 100, valuation_price: 100, currency: "USD", data_available: true};
    else if (url.endsWith("/api/workbooks")) data = [{ticker: "NVDA", currency: "USD"}, {ticker: "MSFT", currency: "USD"}];
    else if (options?.method === "PUT") {document = {...document, revision: document.revision + 1, cases: body.cases, updated_at: new Date().toISOString()}; data = document;}
    else data = document;
    return {ok: true, json: async () => clone(data)} as Response;
  }));
});

describe("native workbook user workflows", () => {
  it("offers every research view in the phone selector and labels every scenario edit card", async () => {
    render(<Workbench/>);
    const control = await screen.findByRole("combobox", {name: "手机研究功能"});
    expect(control.querySelectorAll("option")).toHaveLength(11);
    expect(control).toHaveValue("assumptions");
    await screen.findByRole("textbox", {name: "Base B5 FY27 收入增长率"});
    for (const scenario of ["Bear", "Base", "Bull"]) {
      expect(screen.getByRole("textbox", {name: `${scenario} B5 FY27 收入增长率`}).closest("td")).toHaveAttribute("data-label", scenario);
    }
    fireEvent.change(control, {target: {value: "foundation"}});
    expect(navigation.push).toHaveBeenCalledWith("/?ticker=NVDA&view=foundation");
  });
  it("recalculates only the edited case and persists the value plus rationale", async () => {
    const first = render(<Workbench/>);
    await waitFor(() => expect(screen.getByTestId("valuation-base").textContent).toBe("200.00"));
    fireEvent.change(screen.getByRole("textbox", {name: "Base B5 FY27 收入增长率"}), {target: {value: "50"}});
    fireEvent.change(screen.getByRole("textbox", {name: "Base B5 原因"}), {target: {value: "Revised after official filing"}});
    await waitFor(() => expect(screen.getByTestId("valuation-base").textContent).toBe("500.00"));
    expect(screen.getByTestId("valuation-bear").textContent).toBe("200.00");
    expect(screen.getByTestId("valuation-bull").textContent).toBe("200.00");
    expect(screen.getByRole("button", {name: "导出原模型"})).toBeDisabled();
    fireEvent.click(screen.getByRole("button", {name: "保存修订"}));
    await waitFor(() => expect(screen.getByRole("button", {name: "保存修订"})).toBeDisabled());
    expect(document.cases.base["假设!B5"]).toEqual({value: .5, reason: "Revised after official filing", source: "manual"});
    first.unmount(); render(<Workbench/>);
    await waitFor(() => expect(screen.getByRole("textbox", {name: "Base B5 原因"})).toHaveValue("Revised after official filing"));
    expect(screen.getByRole("textbox", {name: "Base B5 FY27 收入增长率"})).toHaveValue("50");
  });
  it("keeps invalid partial text out of the model and restores original inputs", async () => {
    render(<Workbench/>);
    const input = await screen.findByRole("textbox", {name: "Bull B5 FY27 收入增长率"});
    fireEvent.change(input, {target: {value: "-"}}); fireEvent.blur(input);
    expect(input).toHaveValue("20");
    fireEvent.change(input, {target: {value: "90"}});
    await waitFor(() => expect(screen.getByTestId("valuation-bull").textContent).toBe("900.00"));
    fireEvent.click(screen.getByRole("button", {name: "恢复 bull B5"}));
    await waitFor(() => expect(screen.getByTestId("valuation-bull").textContent).toBe("200.00"));
  });
  it("shows original evidence and blocks silent navigation away from unsaved changes", async () => {
    render(<Workbench/>);
    const input = await screen.findByRole("textbox", {name: "Base B5 FY27 收入增长率"});
    expect(screen.getByText("Original evidence")).toBeInTheDocument();
    fireEvent.change(input, {target: {value: "30"}});
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    fireEvent.change(screen.getByRole("combobox", {name: "股票池"}), {target: {value: "MSFT"}});
    expect(navigation.push).not.toHaveBeenCalled();
    expect(confirm).toHaveBeenCalled(); confirm.mockRestore();
  });
});

describe("financials and forecast grid display", () => {
  const financialDocument = (): Workbook => ({
    ticker: "NVDA", revision: 0, updated_at: null, cases: {bear: {}, base: {}, bull: {}},
    workbook_name: "DCF_NVDA.xlsx", source_conflicts: [], source_fingerprint_current: "test-source",
    sheets: [
      {name: "摘要", rows: 1, columns: 1},
      {name: "假设", rows: 5, columns: 4},
      {name: "利润表", rows: 4, columns: 3},
    ],
    cells: [
      {key: "假设!B5", sheet: "假设", address: "B5", row: 5, column: 2, raw: .2, formula: null, format: "0.0%", label: "FY27 收入增长率", reason: "Original source", evidence: "Original evidence", editable: true},
      {key: "利润表!A3", sheet: "利润表", address: "A3", row: 3, column: 1, raw: "财年", formula: null, format: "General", label: "财年", reason: "", evidence: "", editable: false},
      {key: "利润表!B3", sheet: "利润表", address: "B3", row: 3, column: 2, raw: "FY22", formula: null, format: "General", label: "财年", reason: "", evidence: "", editable: false},
      {key: "利润表!C3", sheet: "利润表", address: "C3", row: 3, column: 3, raw: "FY27E", formula: null, format: "General", label: "财年", reason: "", evidence: "", editable: false},
      {key: "利润表!A4", sheet: "利润表", address: "A4", row: 4, column: 1, raw: "营业收入", formula: null, format: "General", label: "营业收入", reason: "", evidence: "", editable: false},
      {key: "利润表!B4", sheet: "利润表", address: "B4", row: 4, column: 2, raw: 269.14, formula: null, format: "#,##0;(#,##0)", label: "营业收入", reason: "", evidence: "", editable: true},
      {key: "利润表!C4", sheet: "利润表", address: "C4", row: 4, column: 3, raw: "=B4*10", formula: "=B4*10", format: "#,##0;(#,##0)", label: "营业收入", reason: "", evidence: "", editable: false},
    ],
  });

  beforeEach(() => {
    document = financialDocument();
    navigation.params = new URLSearchParams("ticker=NVDA&view=financials");
    vi.stubGlobal("fetch", vi.fn(async (input, options) => {
      const url = String(input), body = options?.body ? JSON.parse(String(options.body)) : undefined;
      let data: unknown;
      if (url.endsWith("/calculate")) {
        const cases = body.cases as Cases;
        const actual = cases.base["利润表!B4"]?.value ?? 269.14;
        const forecast = 3778.915;
        data = {milliseconds: 5, cases: Object.fromEntries(["bear", "base", "bull"].map(name => [name, {
          valid: true, errors: [], unresolved: [], ratios: [],
          values: {"利润表!B4": actual, "利润表!C4": forecast},
          metrics: {intrinsic: 200},
        }]))};
      } else if (url.includes("/quote?")) data = {price: 100, valuation_price: 100, currency: "USD", data_available: true};
      else if (url.endsWith("/api/workbooks")) data = [{ticker: "NVDA", currency: "USD"}];
      else data = document;
      return {ok: true, json: async () => JSON.parse(JSON.stringify(data))} as Response;
    }));
  });

  it("shows two-decimal historical inputs and forecast figures, and does not save on focus or blur", async () => {
    render(<Workbench/>);
    const forecast = await screen.findByText("3,778.92");
    const input = screen.getByRole("textbox", {name: "利润表!B4"});
    expect(input).toHaveValue("269.14");
    expect(forecast).toBeInTheDocument();
    expect(screen.getByRole("table", {name: "利润表"})).toHaveTextContent("FY22");
    expect(screen.getByRole("table", {name: "利润表"})).toHaveTextContent("FY27E");
    expect(screen.getByRole("table", {name: "利润表"}).className).toMatch(/financialGrid/);
    expect(screen.getByRole("button", {name: "编辑 利润表!B4 理由"})).toBeInTheDocument();
    fireEvent.focus(input);
    expect(input).toHaveValue("269.14");
    fireEvent.blur(input);
    expect(input).toHaveValue("269.14");
    expect(screen.getByText("原始模型")).toBeInTheDocument();
    expect(screen.getByRole("button", {name: "保存修订"})).toBeDisabled();
  });

  it("switches the phone data column without removing desktop columns or writing model data", async () => {
    render(<Workbench/>);
    const input = await screen.findByRole("textbox", {name: "利润表!B4"});
    const forecast = await screen.findByText("3,778.92");
    const selector = screen.getByRole("combobox", {name: "手机查看期间"});
    expect(selector.querySelectorAll("option")).toHaveLength(2);
    expect(input.closest("td")).not.toHaveAttribute("data-mobile-hidden");
    expect(forecast.closest("td")).toHaveAttribute("data-mobile-hidden", "true");
    fireEvent.change(selector, {target: {value: "2"}});
    expect(input.closest("td")).toHaveAttribute("data-mobile-hidden", "true");
    expect(forecast.closest("td")).not.toHaveAttribute("data-mobile-hidden");
    expect(screen.getByRole("table", {name: "利润表"}).querySelectorAll("tr")[3].children).toHaveLength(3);
    expect(screen.getByRole("button", {name: "保存修订"})).toBeDisabled();
    fireEvent.change(selector, {target: {value: "1"}});
    expect(input).toHaveValue("269.14");
  });

  it("saves a historical amount only after a real edit", async () => {
    render(<Workbench/>);
    await screen.findByText("3,778.92");
    const input = screen.getByRole("textbox", {name: "利润表!B4"});
    fireEvent.focus(input);
    fireEvent.change(input, {target: {value: "270"}});
    fireEvent.blur(input);
    expect(input).toHaveValue("270.00");
    expect(screen.getByText("未保存")).toBeInTheDocument();
  });
});
