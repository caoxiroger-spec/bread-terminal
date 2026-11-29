import { describe, expect, it } from "vitest";
import { workbookPath, workbenchHref, workbookQuoteUrl } from "../types";

describe("workbook URL encoding", () => {
  it("encodes special characters in ticker and currency paths", () => {
    expect(workbookPath("A&B")).toBe("/A%26B");
    expect(workbookPath("A&B", "/calculate")).toBe("/A%26B/calculate");
    expect(workbookPath("100%", "/status")).toBe("/100%25/status");
    expect(workbenchHref("A&B", "foundation")).toBe("/?ticker=A%26B&view=foundation");
    expect(workbookQuoteUrl("A&B", "USD")).toBe("/api/workbooks/A%26B/quote?currency=USD");
    expect(workbookQuoteUrl("BRK.B", "CNY/USD")).toBe(
      "/api/workbooks/BRK.B/quote?currency=CNY%2FUSD",
    );
  });
});
