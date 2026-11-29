import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor } from "@testing-library/react";
import TopBar from "./TopBar";
import { mount } from "@/app/__tests__/regression-helpers";

const api = vi.hoisted(() => ({
  get: vi.fn<(path: string) => Promise<unknown>>(),
}));
vi.mock("@/services/api", () => ({ api, default: api }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));

describe("TopBar notifications", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    localStorage.clear();
    api.get.mockImplementation(async (path: string) => {
      if (path === "/system/notifications") {
        return {
          prices: [{
            id: 7,
            ticker: "NVDA",
            price: 100,
            valuation_price: null,
            base: null,
            quote_currency: "USD",
            currency: "USD",
          }],
          news: [],
          alerts: [],
        };
      }
      if (path === "/market/indices") {
        return { indices: [] };
      }
      throw new Error(`unexpected path ${path}`);
    });
  });
  afterEach(() => {
    cleanup();
  });

  it("polls the aggregated notifications path and tolerates null prices", async () => {
    await mount(<TopBar />);
    await waitFor(() => {
      expect(api.get).toHaveBeenCalledWith("/system/notifications");
    });
    expect(api.get).toHaveBeenCalledWith("/market/indices");
    const paths = api.get.mock.calls.map((call) => call[0]);
    expect(paths).not.toContain("/workbooks/monitor/events");
    expect(paths).not.toContain("/workbooks/monitor/news-events");
    expect(paths).not.toContain("/alerts/events");
    expect(
      await screen.findByText("市价 — USD 低于已保存 Base — USD"),
    ).toBeInTheDocument();
  });
});
