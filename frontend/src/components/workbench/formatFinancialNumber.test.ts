import { describe, expect, it } from "vitest";
import { formatted, formatFinancialNumber, formatFinancialInput, editNumericDisplay, parseNumericInput, isYearOrDateFormat } from "./types";

describe("formatted (unchanged valuation/percent semantics)", () => {
  it("keeps empty and percent formatting", () => {
    expect(formatted(null)).toBe("—");
    expect(formatted(undefined)).toBe("—");
    expect(formatted(0.2, "0.0%")).toBe("20.00%");
    expect(formatted("FY22")).toBe("FY22");
  });
  it("does not force trailing zeros on valuation-style numbers", () => {
    expect(formatted(200)).toBe("200");
  });
});

describe("formatFinancialNumber", () => {
  it("shows two decimal places with grouping and a minus sign", () => {
    expect(formatFinancialNumber(3778.915, "#,##0;(#,##0)")).toBe("3,778.92");
    expect(formatFinancialNumber(4912.5895)).toBe("4,912.59");
    expect(formatFinancialNumber(269.14)).toBe("269.14");
    expect(formatFinancialNumber(24.4)).toBe("24.40");
    expect(formatFinancialNumber(-1.07, "#,##0;(#,##0)")).toBe("-1.07");
    expect(formatFinancialNumber(-1234567.8)).toBe("-1,234,567.80");
  });
  it("preserves empty values, percentages, years, and period labels", () => {
    expect(formatFinancialNumber(null)).toBe("—");
    expect(formatFinancialNumber(undefined)).toBe("—");
    expect(formatFinancialNumber(NaN)).toBe("—");
    expect(formatFinancialNumber(0.654, "0.0%")).toBe("65.40%");
    expect(formatFinancialNumber("FY22")).toBe("FY22");
    expect(formatFinancialNumber("FY31E")).toBe("FY31E");
    expect(formatFinancialNumber(2024, "yyyy")).toBe("2024");
    expect(isYearOrDateFormat("yyyy")).toBe(true);
    expect(isYearOrDateFormat("#,##0;(#,##0)")).toBe(false);
    expect(isYearOrDateFormat("0.0%")).toBe(false);
  });
});

describe("financial input parsing and edit display", () => {
  it("formats idle inputs to two decimals and keeps full precision while editing", () => {
    expect(formatFinancialInput(3778.915)).toBe("3,778.92");
    expect(formatFinancialInput(null)).toBe("");
    expect(editNumericDisplay(3778.915, false)).toBe("3778.915");
    expect(editNumericDisplay(0.2, true)).toBe("20");
  });
  it("parses grouped text and ignores incomplete or invalid input", () => {
    expect(parseNumericInput("3,778.915")).toBe(3778.915);
    expect(parseNumericInput("-1.07")).toBe(-1.07);
    expect(parseNumericInput("-")).toBeNull();
    expect(parseNumericInput("12.")).toBeNull();
    expect(parseNumericInput("")).toBeNull();
  });
});
