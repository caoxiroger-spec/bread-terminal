import { describe, expect, it } from "vitest";
import { easternCivilToUtcMs, isOptionExpired, optionExpiryInstant } from "../eastern";

describe("US Eastern option expiry", () => {
  it("maps 16:00 Eastern to the right UTC instant in winter and summer", () => {
    expect(new Date(easternCivilToUtcMs("2026-01-15", 16, 0)).toISOString()).toBe("2026-01-15T21:00:00.000Z");
    expect(new Date(easternCivilToUtcMs("2026-06-18", 16, 0)).toISOString()).toBe("2026-06-18T20:00:00.000Z");
  });

  it("does not expire just because another timezone has reached the next calendar date", () => {
    const expiry = "2026-06-18";
    const shanghaiNextCalendarDay = Date.parse("2026-06-19T00:30:00+08:00");
    expect(isOptionExpired(expiry, shanghaiNextCalendarDay)).toBe(false);
    expect(isOptionExpired(expiry, optionExpiryInstant(expiry)! - 60_000)).toBe(false);
    expect(isOptionExpired(expiry, optionExpiryInstant(expiry)!)).toBe(true);
  });
});
