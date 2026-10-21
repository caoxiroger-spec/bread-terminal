import { expect, it } from "vitest";
import { bridgeSteps } from "../BridgeChart";

it("accumulates bridge changes and resets totals without double-counting EV", () => {
  const result = bridgeSteps([
    { name: "PV of Explicit FCF", value: 100 }, { name: "PV of Terminal Value", value: 200 },
    { name: "Enterprise Value", value: 300 }, { name: "Cash + Investments", value: 50 },
    { name: "Debt", value: -80 }, { name: "Equity Value", value: 270 }, { name: "Intrinsic / Share", value: 27 },
  ]);
  expect(result.map((step) => step.span)).toEqual([[0, 100], [100, 300], [0, 300], [300, 350], [270, 350], [0, 270]]);
  expect(result[2].color).toBe("#3b82f6");
  expect(result[4].color).toBe("#ef4444");
});
