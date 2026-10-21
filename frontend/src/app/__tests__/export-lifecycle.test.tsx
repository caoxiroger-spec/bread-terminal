import type { AnchorHTMLAttributes } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, screen } from "@testing-library/react";
import ExportPage from "@/app/company/[ticker]/export/page";
import type { ExportStatus } from "@/types";
import { click, deferred, mount, tick } from "./regression-helpers";

const { api, route } = vi.hoisted(() => ({
  api: {
    get: vi.fn<(url: string) => Promise<unknown>>(),
    post: vi.fn<(url: string, body?: unknown) => Promise<unknown>>(),
  },
  route: { ticker: "NVDA" },
}));
vi.mock("@/services/api", () => ({ api, apiUrl: (path: string) => `/api${path}` }));
vi.mock("next/navigation", () => ({ useParams: () => route, useSearchParams: () => new URLSearchParams() }));
vi.mock("next/link", () => ({ default: (props: AnchorHTMLAttributes<HTMLAnchorElement>) => <a {...props} /> }));

const completed: ExportStatus = {
  file_id: "job-1", status: "completed", progress: 100,
  file_path: "local.xlsx", filename: "local.xlsx", sheets: ["Stock News"],
  audit: { items: [], summary: { pass: 0, warn: 0, fail: 0, info: 0 } },
};
const createButton = () => screen.getByRole("button", { name: "\u751f\u6210 Excel \u5de5\u4f5c\u7c3f" });
const downloadButton = () => screen.queryByRole("button", { name: /\.xlsx/ });

beforeEach(() => {
  vi.resetAllMocks();
  vi.useFakeTimers();
  route.ticker = "NVDA";
  api.post.mockResolvedValue({ file_id: "job-1" });
});
afterEach(() => { cleanup(); vi.useRealTimers(); vi.restoreAllMocks(); });

describe("Export job lifecycle", () => {
  it("terminates not_found, permits retry, and downloads the completed workbook", async () => {
    api.get.mockResolvedValueOnce({ file_id: "job-1", status: "not_found" }).mockResolvedValue(completed);
    const open = vi.spyOn(window, "open").mockReturnValue(null);
    await mount(<ExportPage />);
    await click(createButton());
    await tick(1500);
    expect(screen.getByRole("alert")).toHaveTextContent("not found");
    expect(createButton()).toBeEnabled();
    await tick(600000);
    expect(api.get).toHaveBeenCalledTimes(1);
    await click(createButton());
    await tick(1500);
    expect(downloadButton()).toBeInTheDocument();
    await click(downloadButton()!);
    expect(open).toHaveBeenCalledWith("/api/export/job-1/download", "_blank");
  });

  it("terminates a stalled status request at the total deadline and ignores late completion", async () => {
    const pending = deferred<unknown>();
    api.get.mockReturnValue(pending.promise);
    await mount(<ExportPage />);
    await click(createButton());
    await tick(1500);
    await tick(298500);
    expect(screen.getByRole("alert")).toHaveTextContent("timed out");
    await act(async () => { pending.resolve(completed); });
    expect(downloadButton()).not.toBeInTheDocument();
    expect(createButton()).toBeEnabled();
    expect(vi.getTimerCount()).toBe(0);
  });

  it("includes job creation in the timeout and prevents double-click creation", async () => {
    const pending = deferred<unknown>();
    api.post.mockReturnValue(pending.promise);
    await mount(<ExportPage />);
    const button = createButton();
    await act(async () => { fireEvent.click(button); fireEvent.click(button); });
    expect(api.post).toHaveBeenCalledTimes(1);
    await tick(300000);
    expect(screen.getByRole("alert")).toHaveTextContent("timed out");
    await act(async () => { pending.resolve({ file_id: "late" }); });
    await tick(1500);
    expect(api.get).not.toHaveBeenCalled();
    expect(createButton()).toBeEnabled();
  });

  it("polls serially and cancels all timers after failed status", async () => {
    const pending = deferred<unknown>();
    api.get.mockReturnValueOnce(pending.promise).mockResolvedValue({ status: "failed", error: "generation failed" });
    await mount(<ExportPage />);
    await click(createButton());
    await tick(1500);
    await tick(60000);
    expect(api.get).toHaveBeenCalledTimes(1);
    await act(async () => { pending.resolve({ status: "running", progress: 50 }); });
    await tick(1499);
    expect(api.get).toHaveBeenCalledTimes(1);
    await tick(1);
    expect(api.get).toHaveBeenCalledTimes(2);
    expect(screen.getByText(/generation failed/)).toBeInTheDocument();
    await tick(600000);
    expect(api.get).toHaveBeenCalledTimes(2);
    expect(vi.getTimerCount()).toBe(0);
  });

  it("invalidates pending job creation when the ticker changes", async () => {
    const pending = deferred<unknown>();
    api.post.mockReturnValue(pending.promise);
    const view = await mount(<ExportPage />);
    await click(createButton());
    route.ticker = "MSFT";
    await act(async () => { view.rerender(<ExportPage />); });
    await act(async () => { pending.resolve({ file_id: "NVDA-job" }); });
    await tick(300000);
    expect(api.get).not.toHaveBeenCalled();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(createButton()).toBeEnabled();
  });

  it("recognizes the Stock News sheet instead of the obsolete X Insights sheet", async () => {
    api.get.mockResolvedValue(completed);
    await mount(<ExportPage />);
    await click(createButton());
    await tick(1500);
    expect(screen.getByText("Stock News")).toHaveClass("text-emerald-300");
    expect(screen.queryByText("X Insights")).not.toBeInTheDocument();
  });
});
