import { describe, expect, it } from "vitest";
import { fallbackRouteHref } from "../[...slug]/fallbackRoute";

describe("fallbackRouteHref", () => {
  it("jumps directly to the workbench view, encoding the ticker", () => {
    expect(fallbackRouteHref(["dcf"], "BRK.B")).toBe(
      "/?ticker=BRK.B&view=assumptions",
    );
    expect(fallbackRouteHref(["financials"], "BRK.B")).toBe(
      "/?ticker=BRK.B&view=financials",
    );
    expect(fallbackRouteHref(["sensitivity"], "BRK.B")).toBe(
      "/?ticker=BRK.B&view=scenarios",
    );
    expect(fallbackRouteHref(["scenario-matrix"], "BRK.B")).toBe(
      "/?ticker=BRK.B&view=scenarios",
    );
    expect(fallbackRouteHref(["cross-check"], "600519")).toBe(
      "/?ticker=600519&view=comparables",
    );
    expect(fallbackRouteHref(["guidance"], "600519")).toBe(
      "/?ticker=600519&view=management",
    );
    expect(fallbackRouteHref(["x"], "BRK.B")).toBe("/?ticker=BRK.B&view=news");
    expect(fallbackRouteHref(["export"], "PDD")).toBe(
      "/?ticker=PDD&view=assumptions",
    );
  });

  it("keeps the live AI page and encodes reserved ticker characters", () => {
    expect(fallbackRouteHref(["ai"], "BRK.B")).toBe("/company/BRK.B/ai");
    expect(fallbackRouteHref(["ai-research"], "BRK/B")).toBe(
      "/company/BRK%2FB/ai",
    );
    expect(fallbackRouteHref(["dcf"], "BRK/B")).toBe(
      "/?ticker=BRK%2FB&view=assumptions",
    );
  });

  it("returns null for unknown slugs so the placeholder can render", () => {
    expect(fallbackRouteHref(["unknown-module"], "NVDA")).toBeNull();
    expect(fallbackRouteHref([], "NVDA")).toBeNull();
  });
});
