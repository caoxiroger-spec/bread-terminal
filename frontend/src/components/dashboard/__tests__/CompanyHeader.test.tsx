import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, screen } from "@testing-library/react";
import CompanyHeader from "@/components/dashboard/CompanyHeader";
import { click, deferred, mount } from "@/app/__tests__/regression-helpers";

const api = vi.hoisted(() => ({
  get: vi.fn<(url: string) => Promise<unknown>>(),
  post: vi.fn<(url: string, body?: unknown) => Promise<unknown>>(),
  delete: vi.fn<(url: string) => Promise<unknown>>(),
}));
vi.mock("@/services/api", () => ({ api }));

beforeEach(() => { vi.resetAllMocks(); });
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

describe("CompanyHeader watchlist button", () => {
  it("persists add/remove, prevents duplicate clicks, and retains state on mutation failure", async () => {
    const pending = deferred<unknown>();
    const dispatch = vi.spyOn(window, "dispatchEvent");
    api.get.mockResolvedValue([]);
    api.post.mockReturnValue(pending.promise);
    api.delete.mockRejectedValueOnce(new Error("delete failed")).mockResolvedValue({});
    await mount(<CompanyHeader company={{ ticker: "NVDA", name: "NVIDIA" }} market={{}} />);

    const add = screen.getByRole("button", { name: "Add to watchlist" });
    await act(async () => { fireEvent.click(add); fireEvent.click(add); });
    expect(api.post).toHaveBeenCalledTimes(1);
    expect(api.post).toHaveBeenCalledWith("/watchlist", { ticker: "NVDA" });
    expect(add).toBeDisabled();
    await act(async () => { pending.resolve({ ticker: "NVDA" }); });
    expect(screen.getByRole("button", { name: "Remove from watchlist" })).toHaveAttribute("aria-pressed", "true");
    expect(dispatch).toHaveBeenCalledWith(expect.objectContaining({
      type: "bread:watchlist", detail: { ticker: "NVDA", watching: true },
    }));

    await click(screen.getByRole("button", { name: "Remove from watchlist" }));
    expect(screen.getByRole("alert")).toHaveTextContent("delete failed");
    expect(screen.getByRole("button", { name: "Remove from watchlist" })).toHaveAttribute("aria-pressed", "true");
    expect(dispatch).toHaveBeenCalledTimes(1);
    await click(screen.getByRole("button", { name: "Remove from watchlist" }));
    expect(api.delete).toHaveBeenCalledWith("/watchlist/NVDA");
    expect(screen.getByRole("button", { name: "Add to watchlist" })).toHaveAttribute("aria-pressed", "false");
    expect(dispatch).toHaveBeenLastCalledWith(expect.objectContaining({
      type: "bread:watchlist", detail: { ticker: "NVDA", watching: false },
    }));
  });

  it("ignores old ticker status and permits retrying the current ticker", async () => {
    const old = deferred<unknown>();
    const fresh = deferred<unknown>();
    api.get.mockReturnValueOnce(old.promise).mockReturnValueOnce(fresh.promise).mockResolvedValue([]);
    const view = await mount(<CompanyHeader company={{ ticker: "NVDA", name: "NVIDIA" }} market={{}} />);
    await act(async () => { view.rerender(<CompanyHeader company={{ ticker: "MSFT", name: "Microsoft" }} market={{}} />); });
    await act(async () => { fresh.reject(new Error("status offline")); });
    expect(screen.getByRole("button", { name: "Retry watchlist status" })).toBeEnabled();
    await act(async () => { old.resolve([{ ticker: "NVDA" }]); });
    expect(screen.getByRole("alert")).toHaveTextContent("status offline");
    await click(screen.getByRole("button", { name: "Retry watchlist status" }));
    expect(screen.getByRole("button", { name: "Add to watchlist" })).toHaveAttribute("aria-pressed", "false");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});
