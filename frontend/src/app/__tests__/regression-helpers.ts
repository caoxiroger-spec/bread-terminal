import type { ReactElement } from "react";
import { act, fireEvent, render, type RenderResult } from "@testing-library/react";
import { vi } from "vitest";
import type { DCFResult, DcfDefaultAssumptions, DcfDefaultBase } from "@/types";

export function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason: Error) => void;
  const promise = new Promise<T>((resolvePromise, rejectPromise) => {
    resolve = resolvePromise;
    reject = rejectPromise;
  });
  return { promise, resolve, reject };
}

export async function mount(element: ReactElement): Promise<RenderResult> {
  let view!: RenderResult;
  await act(async () => { view = render(element); });
  return view;
}

export async function click(element: HTMLElement) {
  await act(async () => { fireEvent.click(element); });
}

export async function change(element: HTMLElement, value: string) {
  await act(async () => { fireEvent.change(element, { target: { value } }); });
}

export async function tick(milliseconds: number) {
  await act(async () => { await vi.advanceTimersByTimeAsync(milliseconds); });
}

export function modelDefaults(overrides: Partial<DcfDefaultAssumptions> = {}): DcfDefaultAssumptions {
  const base: DcfDefaultBase = {
    wacc: 0.09, tgr: 0.03, growth: 0.1, margin: 0.2,
    rev: 100, ebit: 20, da: 5, capex: 8, nwc: 2,
    shares: 1e9, currentPrice: 100, tax_rate: 0.25,
    growth_years: [0.1, 0.09, 0.08, 0.07, 0.06],
  };
  return {
    available: true,
    currency: "USD",
    assumptions: { base, bear: { ...base }, bull: { ...base } },
    balance_sheet: { cash: 1e9, debt: 2e9, investments: 0, minority_interest: 0 },
    ...overrides,
  };
}

export function dcfResult(label = "RESULT", price = 100, years = 5): DCFResult {
  return {
    forecast_years: years,
    currency: "USD",
    base: {
      scenario: "base", ev: 100e9, equity_value: price * 1e9,
      intrinsic_per_share: price, terminal_value: 80e9, upside: 0,
      fcff_series: { y1: 1e9 }, terminal_growth: 0.03, wacc: 0.09,
    },
    bridge: [{ label, value: 1e9 }],
    metrics: { wacc: 0.09, terminal_growth: 0.03 },
  };
}
