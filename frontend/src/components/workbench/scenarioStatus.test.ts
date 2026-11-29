import { describe, expect, it } from "vitest";
import { scenarioInputGroups } from "./scenarioStatus";
import { Cases, Cell } from "./types";
const cells: Cell[] = [
  {key: "假设!B5", raw: .75, editable: true},
  {key: "假设!B31", raw: "=B28*(1-B30)+B29*(1-B18)*B30", editable: true},
] as Cell[];
const empty = (): Cases => ({bear: {}, base: {}, bull: {}});
describe("effective scenario input grouping", () => {
  it("treats original defaults, metadata-only changes and explicit original values as identical", () => {
    const cases = empty();
    cases.bear["假设!B5"] = {reason: "different explanation", source: "manual"};
    cases.bull["假设!B5"] = {value: .75};
    expect(scenarioInputGroups(cells, cases).base).toEqual(["bear", "base", "bull"]);
  });
  it("detects only real input changes, including zero and formula overrides", () => {
    const cases = empty();
    cases.bear["假设!B5"] = {value: 0};
    cases.bull["假设!B31"] = {value: .10249600000000002};
    const groups = scenarioInputGroups(cells, cases);
    expect(groups.bear).toEqual(["bear"]);
    expect(groups.base).toEqual(["base"]);
    expect(groups.bull).toEqual(["bull"]);
  });
  it("does not round away small input differences or care about edit ordering", () => {
    const cases = empty();
    cases.bear["假设!B5"] = {value: .75000001};
    cases.bull["假设!B5"] = {value: .75};
    expect(scenarioInputGroups(cells, cases).base).toEqual(["base", "bull"]);
  });
});
