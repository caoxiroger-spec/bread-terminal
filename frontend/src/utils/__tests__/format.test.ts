import { describe, it, expect } from "vitest";
import {
  formatCurrency,
  formatPct,
  formatNumber,
  formatSignedPct,
  formatCompactNumber,
  formatTimestamp,
} from "@/utils/format";

describe("formatCurrency", () => {
  it("formats a number with $ and 2 decimals", () => {
    expect(formatCurrency(1234.5)).toBe("$1,234.50");
  });
  it("returns placeholder for nullish / NaN", () => {
    expect(formatCurrency(null)).toBe("数据不可用");
    expect(formatCurrency(undefined)).toBe("数据不可用");
    expect(formatCurrency(NaN)).toBe("数据不可用");
  });
  it("supports compact billions", () => {
    expect(formatCurrency(1.5e9, "USD", 2, true)).toBe("$1.50B");
  });
  it("uses CNY symbol", () => {
    expect(formatCurrency(100, "CNY")).toBe("¥100.00");
  });
});

describe("formatPct", () => {
  it("scales a fraction to percent", () => {
    expect(formatPct(0.1234)).toBe("12.34%");
    expect(formatPct(0.5, 0)).toBe("50%");
  });
  it("returns placeholder for nullish", () => {
    expect(formatPct(null)).toBe("数据不可用");
  });
});

describe("formatNumber", () => {
  it("groups thousands", () => {
    expect(formatNumber(1234567.891)).toBe("1,234,567.89");
  });
  it("returns placeholder for NaN", () => {
    expect(formatNumber(NaN)).toBe("数据不可用");
  });
});

describe("formatSignedPct", () => {
  it("adds a plus sign for positive", () => {
    expect(formatSignedPct(0.05)).toBe("+5.0%");
  });
  it("keeps the minus for negative", () => {
    expect(formatSignedPct(-0.05)).toBe("-5.0%");
  });
});

describe("formatCompactNumber", () => {
  it("formats billions / millions / thousands", () => {
    expect(formatCompactNumber(1.5e9)).toBe("1.5B");
    expect(formatCompactNumber(2.3e6)).toBe("2.3M");
    expect(formatCompactNumber(2300)).toBe("2.3K");
    expect(formatCompactNumber(500)).toBe("500");
  });
  it("returns dash for nullish", () => {
    expect(formatCompactNumber(null)).toBe("—");
  });
});

describe("formatTimestamp", () => {
  it("returns dash for nullish", () => {
    expect(formatTimestamp(undefined)).toBe("—");
  });
  it("returns the original string for unparseable input", () => {
    expect(formatTimestamp("abc")).toBe("abc");
  });
  it("converts a seconds timestamp into a date string", () => {
    const out = formatTimestamp(1700000000);
    expect(out).not.toBe("—");
    expect(typeof out).toBe("string");
  });
});
