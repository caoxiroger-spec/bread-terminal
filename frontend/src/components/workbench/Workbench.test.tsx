import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, cleanup } from "@testing-library/react";
import Workbench from "./Workbench";
import { Cases, Workbook } from "./types";

const navigation = vi.hoisted(() => ({params: new URLSearchParams("ticker=NVDA&view=assumptions"), push: vi.fn()}));
vi.mock("next/navigation", () => ({useSearchParams: () => navigation.params, useRouter: () => ({push: navigation.push})}));
vi.mock("@/components/news/StockNewsPage", () => ({default: () => <div>News</div>}));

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
  it("recalculates only the edited case and persists the value plus rationale", async () => {
    const first = render(<Workbench/>);
    await waitFor(() => expect(screen.getByTestId("valuation-base").textContent).toBe("200"));
    fireEvent.change(screen.getByRole("textbox", {name: "Base B5 FY27 收入增长率"}), {target: {value: "50"}});
    fireEvent.change(screen.getByRole("textbox", {name: "Base B5 原因"}), {target: {value: "Revised after official filing"}});
    await waitFor(() => expect(screen.getByTestId("valuation-base").textContent).toBe("500"));
    expect(screen.getByTestId("valuation-bear").textContent).toBe("200");
    expect(screen.getByTestId("valuation-bull").textContent).toBe("200");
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
    await waitFor(() => expect(screen.getByTestId("valuation-bull").textContent).toBe("900"));
    fireEvent.click(screen.getByRole("button", {name: "恢复 bull B5"}));
    await waitFor(() => expect(screen.getByTestId("valuation-bull").textContent).toBe("200"));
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
