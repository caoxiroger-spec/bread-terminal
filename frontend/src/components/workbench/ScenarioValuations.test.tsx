import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import ScenarioValuations from "./ScenarioValuations";
import { Cases, Workbook, Calculation } from "./types";
afterEach(cleanup);
const cases: Cases = {bear: {}, base: {}, bull: {}};
const document = {revision: 4, cells: [{key: "假设!B5", raw: .75, editable: true}]} as Workbook;
const calculationFor = (values: number[]): Calculation => {
  const result = (index: number): Calculation["cases"]["base"] => ({valid: true, values: {}, ratios: [], errors: [], unresolved: [], metrics: {intrinsic: values[index]}});
  return {milliseconds: 1, cases: {bear: result(0), base: result(1), bull: result(2)}};
};
const calculation = calculationFor([189.10556125405031, 189.10556125405031, 189.10556125405031]);
const props = {document, cases, calculation, calculating: false, currency: "USD", quote: {price: 155.38}, quoteAt: "11:00", quoteError: "", comparablePrice: 155.38, onConfigure: vi.fn()};
describe("transparent scenario valuation cards", () => {
  it("warns even for saved revisions and shows two decimals without changing raw values", () => {
    render(<ScenarioValuations {...props} />);
    expect(screen.getByTestId("scenario-status")).toHaveTextContent("尚未设置差异");
    for (const name of ["bear", "base", "bull"]) {
      const card = screen.getByTestId(`valuation-${name}`);
      expect(card).toHaveTextContent("189.11");
      expect(card.title).toContain("189.10556125405031");
    }
    expect(screen.getAllByText("相对市价 21.71%")).toHaveLength(3);
    fireEvent.click(screen.getByRole("button", {name: "设置三情景假设"}));
    expect(props.onConfigure).toHaveBeenCalledOnce();
    expect(calculation.cases.base.metrics.intrinsic).toBe(189.10556125405031);
  });
  it("does not claim different inputs guarantee different estimates", () => {
    render(<ScenarioValuations {...props} cases={{...cases, bear: {"假设!B5": {value: .5}}}} />);
    expect(screen.getByTestId("scenario-status")).toHaveTextContent("情景输入已有差异，但当前估值结果相同");
    expect(screen.getByTestId("valuation-bear")).toHaveTextContent("189.11");
  });
  it("maps each scenario to its own unrounded calculation result", () => {
    const distinctCases: Cases = {bear: {"假设!B5": {value: 0}}, base: {"假设!B5": {value: .5}}, bull: {"假设!B5": {value: 1}}};
    const distinctCalculation = calculationFor([110.30877149383298, 162.83996466731116, 215.37115784078944]);
    render(<ScenarioValuations {...props} cases={distinctCases} calculation={distinctCalculation} />);
    expect(screen.getByTestId("valuation-bear")).toHaveTextContent("110.31");
    expect(screen.getByTestId("valuation-base")).toHaveTextContent("162.84");
    expect(screen.getByTestId("valuation-bull")).toHaveTextContent("215.37");
    expect(screen.queryByTestId("scenario-status")).not.toBeInTheDocument();
  });
  it("does not display stale estimates while a changed draft recalculates", () => {
    render(<ScenarioValuations {...props} calculating />);
    expect(screen.getByTestId("valuation-base")).toHaveTextContent("—");
    expect(screen.queryByText("相对市价 21.71%")).not.toBeInTheDocument();
  });
});
