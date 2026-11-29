import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, screen } from "@testing-library/react";
import AlertsPage from "@/app/alerts/page";
import { change, click, deferred, mount, tick } from "./regression-helpers";

const api = vi.hoisted(() => ({
  post: vi.fn<(url: string, body?: unknown) => Promise<unknown>>(),
  delete: vi.fn<(url: string) => Promise<unknown>>(),
}));
vi.mock("@/services/api", () => ({ api }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("@/utils/stockPool", () => ({ STOCK_POOL: [] }));

const alert = {
  id: "alert-1", ticker: "NVDA", condition: "above", target: 100,
  current_price: 90, note: "Existing alert", triggered: false,
};

beforeEach(() => { vi.resetAllMocks(); vi.useFakeTimers(); });
afterEach(() => { cleanup(); vi.useRealTimers(); });

describe("Alerts polling", () => {
  it("waits for completion before scheduling the next check and retains data after errors", async () => {
    const first = deferred<unknown>();
    const second = deferred<unknown>();
    api.post.mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise);
    await mount(<AlertsPage />);
    await tick(90000);
    expect(api.post).toHaveBeenCalledTimes(1);
    expect(api.post).toHaveBeenCalledWith("/alerts/check", {});
    await act(async () => { first.resolve([alert]); });
    await tick(29999);
    expect(api.post).toHaveBeenCalledTimes(1);
    await tick(1);
    expect(api.post).toHaveBeenCalledTimes(2);
    await act(async () => { second.reject(new Error("offline")); });
    expect(screen.getByText("Existing alert")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("offline");
  });

  it("does not let a stale check resurrect a deleted alert and queues a fresh check", async () => {
    const stale = deferred<unknown>();
    const fresh = deferred<unknown>();
    api.post.mockResolvedValueOnce([alert]).mockReturnValueOnce(stale.promise).mockReturnValueOnce(fresh.promise);
    api.delete.mockResolvedValue({});
    await mount(<AlertsPage />);
    await tick(30000);
    await click(screen.getByRole("button", { name: "Remove alert for NVDA" }));
    expect(api.delete).toHaveBeenCalledWith("/alerts/alert-1");
    expect(screen.queryByText("Existing alert")).not.toBeInTheDocument();
    expect(api.post).toHaveBeenCalledTimes(2);
    await act(async () => { stale.resolve([alert]); });
    expect(api.post).toHaveBeenCalledTimes(3);
    expect(screen.queryByText("Existing alert")).not.toBeInTheDocument();
    await act(async () => { fresh.resolve([]); });
    expect(screen.queryByText("Existing alert")).not.toBeInTheDocument();
  });

  it("single-flights creation and preserves the created alert when the refresh fails", async () => {
    const pending = deferred<unknown>();
    let checks = 0;
    api.post.mockImplementation((url) => url === "/alerts" ? pending.promise
      : ++checks === 1 ? Promise.resolve([]) : Promise.reject(new Error("offline")));
    await mount(<AlertsPage />);
    await change(screen.getByPlaceholderText("\u5982 1200"), "100");
    const add = screen.getByRole("button", { name: "\u6dfb\u52a0" });
    await act(async () => { fireEvent.click(add); fireEvent.click(add); });
    expect(api.post.mock.calls.filter(([url]) => url === "/alerts")).toHaveLength(1);
    await act(async () => { pending.resolve({ ...alert, current_price: null }); });
    expect(screen.getByText("Existing alert")).toBeInTheDocument();
    expect(screen.getByText("Price unavailable")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("offline");
  });

  it("does not restart polling after unmount with an outstanding check", async () => {
    const pending = deferred<unknown>();
    api.post.mockReturnValue(pending.promise);
    const view = await mount(<AlertsPage />);
    view.unmount();
    await act(async () => { pending.resolve([alert]); });
    await tick(120000);
    expect(api.post).toHaveBeenCalledTimes(1);
    expect(vi.getTimerCount()).toBe(0);
  });
});

it("exposes labelled phone form fields and an explicit card delete control", async () => {
 api.post.mockResolvedValue([alert]); await mount(<AlertsPage/>);
 expect(screen.getByLabelText("股票")).toBeInTheDocument();
 expect(screen.getByLabelText("条件")).toBeInTheDocument();
 expect(screen.getByLabelText("目标价 ($)")).toHaveAttribute("inputmode", "decimal");
 expect(screen.getByLabelText("备注")).toBeInTheDocument();
 expect(screen.getByRole("button", {name:"Remove alert for NVDA"})).toHaveTextContent("删除预警");
 expect(document.querySelector(".phone-alert-card")).toHaveTextContent("Existing alert");
});
