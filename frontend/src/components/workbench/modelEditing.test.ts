import { describe, expect, it } from "vitest";
import { mergeCases, sliderBounds } from "./modelEditing";
import { Cases } from "./types";

const empty = (): Cases => ({bear: {}, base: {}, bull: {}});
describe("native workbook revision merge", () => {
  it("keeps local reasons while incorporating remote values in unrelated cells", () => {
    const before = empty(), mine = empty(), remote = empty();
    mine.base.a = {reason: "Local research"}; remote.base.b = {value: 20};
    expect(mergeCases(before, mine, remote)).toEqual({merged: {bear: {}, base: {a: mine.base.a, b: remote.base.b}, bull: {}}, conflicts: []});
  });
  it("requires a decision for changed values or reasons in the same cell", () => {
    const before = empty(), mine = empty(), remote = empty();
    before.bull.a = {value: 1, reason: "Before"};
    mine.bull.a = {value: 1, reason: "Mine"}; remote.bull.a = {value: 1, reason: "Theirs"};
    expect(mergeCases(before, mine, remote).conflicts).toHaveLength(1);
    delete mine.bull.a;
    expect(mergeCases(before, mine, remote).merged.bull.a).toBeUndefined();
  });
  it("does not conflict solely due to property order", () => {
    const before = empty(), mine = empty(), remote = empty();
    before.base.a = {value: 1, reason: "Unchanged"};
    mine.base.a = {reason: "Unchanged", value: 1}; remote.base.a = {value: 2};
    expect(mergeCases(before, mine, remote).merged.base.a.value).toBe(2);
    expect(mergeCases(before, mine, remote).conflicts).toEqual([]);
  });
});
describe("scenario slider ranges", () => {
  it("uses financial units and retains exceptional user inputs", () => {
    expect(sliderBounds({label: "WACC", format: "0.0%"}, 0.09).max).toBe(0.3);
    expect(sliderBounds({label: "永续增长率", format: "0.0%"}, 0.03).max).toBe(0.06);
    expect(sliderBounds({label: "Beta", format: "0.0"}, 4).max).toBe(4);
    expect(sliderBounds({label: "FY27 增长率", format: "0.0%"}, -0.8).min).toBe(-0.8);
  });
});
