import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen, waitFor, fireEvent, within } from "@testing-library/react";
import PortfolioView from "@/components/portfolio/PortfolioView";
import PlannerView from "@/components/portfolio/PlannerView";
import Sidebar from "@/components/layout/Sidebar";
import { createMemoryRepository, setRepositoryFactory } from "@/portfolio/storage";
import type { PortfolioRepository } from "@/portfolio/storage";

const nav = vi.hoisted(() => ({ pathname: "/portfolio" }));
vi.mock("next/navigation", () => ({
  usePathname: () => nav.pathname,
  useSearchParams: () => new URLSearchParams(),
  useRouter: () => ({ push: vi.fn() }),
}));

let repo: PortfolioRepository;

beforeEach(() => {
  repo = createMemoryRepository();
  setRepositoryFactory(() => repo);
  nav.pathname = "/portfolio";
});

async function loadSample() {
  const view = render(<PortfolioView />);
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "载入合成示例" })); });
  expect(await screen.findByText("ALPHA 合成普通股")).toBeInTheDocument();
  return view;
}

function chooseFile(input: HTMLElement, file: File) {
  Object.defineProperty(input, "files", { configurable: true, value: [file] });
  fireEvent.change(input);
}

describe("portfolio pages", () => {
  it("shows an imported synthetic snapshot without pretending to be connected", async () => {
    await loadSample();
    expect(screen.getAllByText("导入快照").length).toBeGreaterThan(0);
    expect(screen.getByText(/未连接任何券商/)).toBeInTheDocument();
    expect(screen.queryByText(/已连接/)).not.toBeInTheDocument();
    expect(screen.getByTestId("cash")).toHaveTextContent("$40,000.00");
    expect(screen.getByTestId("buying-power")).toHaveTextContent("$15,000.00");
    expect(screen.getByTestId("available-funds")).toHaveTextContent("$9,000.00");
    expect(screen.getByTestId("excess-liquidity")).toHaveTextContent("$7,000.00");
    expect(screen.getByTestId("residual")).toHaveTextContent("$1,151.00");
    expect(screen.getByTestId("residual")).toHaveTextContent("不是可交易资金");
    const beta = screen.getByText("BETA 合成 ETF").closest("tr");
    expect(beta).toHaveTextContent("未知");
    expect(beta).not.toHaveTextContent("2026-01-15T21:00:00.000Z");
    expect(screen.getByText("读取时间").parentElement).toHaveTextContent("2026-01-15T21:00:00.000Z");
    expect(screen.getByText("2026-01-22")).toBeInTheDocument();
    expect(screen.getAllByText(/快照载明/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/由市值÷/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/不会默认写成 100/).length).toBeGreaterThan(0);
    expect(screen.getByRole("link", { name: "进入规划器" })).toHaveAttribute("href", "/portfolio/planner");
  });

  it("keeps the current snapshot when a file is invalid and restores it after remount", async () => {
    await loadSample();
    const input = screen.getByLabelText("导入快照");
    const bad = new File(["{"], "bad.json", { type: "application/json" });
    await act(async () => { chooseFile(input, bad); });
    expect(await screen.findByRole("alert")).toHaveTextContent("JSON");
    expect(screen.getByText("ALPHA 合成普通股")).toBeInTheDocument();
    const stored = await repo.readSnapshot();
    expect(stored?.id).toBe("synthetic-snapshot");
    render(<PortfolioView />);
    expect(await screen.findAllByText("ALPHA 合成普通股")).not.toHaveLength(0);
  });

  it("links portfolio from the sidebar on the planner route", () => {
    nav.pathname = "/portfolio/planner";
    render(<Sidebar />);
    const link = screen.getByRole("link", { name: "Portfolio" });
    expect(link).toHaveAttribute("href", "/portfolio");
    expect(link).toHaveAttribute("aria-current", "page");
  });
});

describe("planner interactions", () => {
  it("edits a draft without overwriting the snapshot and links scenario presets", async () => {
    const writes = vi.spyOn(repo, "writeSnapshot");
    const holdings = await loadSample();
    expect(writes).toHaveBeenCalledTimes(1);
    holdings.unmount();
    nav.pathname = "/portfolio/planner";
    await act(async () => { render(<PlannerView />); });
    expect(await screen.findByTestId("scenario-increment")).toHaveTextContent("$0.00");
    expect(screen.getByTestId("broker-nav")).toBeInTheDocument();
    expect(screen.getByTestId("positions-plus-cash")).toBeInTheDocument();
    expect(screen.getByTestId("residual")).toHaveTextContent("待核对差额");
    expect(screen.getByLabelText("图表范围")).toBeInTheDocument();
    expect(screen.getByLabelText("标的 opt-alpha-put")).toBeInTheDocument();
    expect(screen.getByLabelText("权利 opt-alpha-put")).toBeInTheDocument();
    expect(screen.getAllByText(/不分段计息/).length).toBeGreaterThan(0);
    expect(screen.getByText(/第一版路径/)).toBeInTheDocument();
    expect(screen.getByText("情景保证金").parentElement).toHaveTextContent("未计算");
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "价格 +10%" })); });
    await waitFor(() => {
      const text = screen.getByTestId("scenario-increment").textContent ?? "";
      expect(text).toContain("$");
      expect(text).not.toContain("$0.00");
    });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "不变" })); });
    await waitFor(() => expect(screen.getByTestId("scenario-increment")).toHaveTextContent("$0.00"));
    const before = screen.getByTestId("historical-pnl").textContent;
    const putRow = screen.getAllByRole("row").find((row) => row.textContent?.includes("ALPHA 合成认沽"));
    expect(putRow).toBeTruthy();
    await act(async () => { fireEvent.click(within(putRow as HTMLElement).getByRole("button", { name: "平仓" })); });
    expect(await screen.findByRole("alert")).toHaveTextContent("不会虚构可成交价");
    expect(screen.getByTestId("historical-pnl")).toHaveTextContent(before ?? "");
    await act(async () => {
      const fill = screen.getByLabelText("模拟成交价 opt-alpha-put");
      fireEvent.change(fill, { target: { value: "0." } });
      expect((fill as HTMLInputElement).value).toBe("0.");
      fireEvent.change(fill, { target: { value: "1" } });
      fireEvent.blur(fill);
    });
    await waitFor(() => expect(screen.getByTestId("simulated-cash")).toHaveTextContent("$40,100.00"));
    expect(screen.getByTestId("historical-pnl")).toHaveTextContent(before ?? "");
    expect(writes).toHaveBeenCalledTimes(1);
    expect(await repo.readSnapshot()).toMatchObject({ id: "synthetic-snapshot", account: { cash: 40000 } });
    expect((await repo.readBooks()).some((book) => book.edits.some((edit) => edit.positionId === "opt-alpha-put"))).toBe(true);
    expect(screen.getByLabelText("新腿乘数")).toHaveAttribute("placeholder", "必填，不默认 100");
  });
});
