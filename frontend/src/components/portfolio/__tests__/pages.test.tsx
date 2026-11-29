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

  it("resets the file picker after a snapshot is chosen so the same file can be reselected", async () => {
    render(<PortfolioView />);
    const input = screen.getByLabelText("导入快照") as HTMLInputElement;
    const bad = new File(["{"], "bad.json", { type: "application/json" });
    await act(async () => { chooseFile(input, bad); });
    expect(input.value).toBe("");
    expect(await screen.findByRole("alert")).toHaveTextContent("JSON");
  });

  it("links portfolio from the sidebar on the planner route", () => {
    nav.pathname = "/portfolio/planner";
    render(<Sidebar />);
    const link = screen.getByRole("link", { name: "期权组合规划器" });
    expect(link).toHaveAttribute("href", "/portfolio/planner");
    expect(link).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "我的持仓" })).toHaveAttribute("href", "/portfolio");
    expect(screen.getByRole("link", { name: "存储产业" })).toHaveAttribute("href", "/storage");
    expect(screen.getByRole("link", { name: "公司债券" })).toHaveAttribute("href", "/bonds");
    expect(screen.getByRole("link", { name: "假设基础条件" })).toHaveAttribute("href", expect.stringContaining("view=foundation"));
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
    expect(screen.getByTestId("broker-nav")).toHaveTextContent("已导入净值");
    expect(screen.getByTestId("broker-nav")).toHaveTextContent("$46,000.00");
    expect(screen.getByTestId("positions-plus-cash")).toHaveTextContent("持仓加现金");
    expect(screen.getByTestId("positions-plus-cash")).toHaveTextContent("$44,849.00");
    expect(screen.getByTestId("residual")).toHaveTextContent("待核对差额");
    expect(screen.getByTestId("residual")).toHaveTextContent("$1,151.00");
    expect(screen.getByTestId("residual").closest(".pf-card")).toHaveTextContent("不是可以花的钱");
    expect(screen.getByTestId("post-trade-nav")).toHaveTextContent("做完假设买卖后大约");
    expect(screen.getByTestId("post-trade-nav")).toHaveTextContent("$44,849.00");
    expect(screen.getByTestId("scenario-nav")).toHaveTextContent("如果股价按你的假设变动后又大约");
    expect(screen.getByTestId("scenario-nav")).toHaveTextContent("$44,849.00");
    expect(screen.getByRole("heading", { name: "新增股票或期权" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "新增股票或期权" })).toHaveAttribute("href", "#add-position");
    expect(screen.getByRole("heading", { name: "改这一笔" })).toBeInTheDocument();
    expect(screen.getByText(/数字是整个账户，还包含没在看的其他仓和现金/)).toBeInTheDocument();
    expect(screen.getByText(/这页只做假设演练，不会改已经导入的持仓/)).toBeInTheDocument();
    expect(screen.queryByText("正在调整")).not.toBeInTheDocument();
    expect(screen.queryByText("原始净值（券商净清算价值）")).not.toBeInTheDocument();
    expect(screen.getByLabelText("新腿乘数")).toHaveAttribute("placeholder", "必填，不默认 100");
    expect(screen.getByLabelText("图表范围")).toBeInTheDocument();
    expect(screen.queryByLabelText("数量 eq-alpha")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("模拟成交价 opt-alpha-put")).not.toBeInTheDocument();
    expect(screen.getAllByText(/不分段计息/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/第一版路径/).length).toBeGreaterThan(0);
    expect(screen.getByText("情景保证金").parentElement).toHaveTextContent("未计算");
    const overview = screen.getByTestId("holdings-overview");
    expect(within(overview).getAllByText("股").length).toBeGreaterThan(0);
    expect(within(overview).getAllByText("期").length).toBeGreaterThan(0);
    expect(within(overview).getAllByText("多").length).toBeGreaterThan(0);
    expect(within(overview).getAllByText("空").length).toBeGreaterThan(0);
    expect(within(overview).getAllByText("Put").length).toBeGreaterThan(0);
    expect(within(overview).getAllByText("Call").length).toBeGreaterThan(0);
    expect(screen.getByLabelText("新腿成交价")).toHaveClass("pf-control");
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "涨 10%" })); });
    await waitFor(() => {
      const text = screen.getByTestId("scenario-increment").textContent ?? "";
      expect(text).toContain("$");
      expect(text).not.toContain("$0.00");
    });
    await act(async () => { fireEvent.click(screen.getAllByRole("button", { name: "不变" })[0]); });
    await waitFor(() => expect(screen.getByTestId("scenario-increment")).toHaveTextContent("$0.00"));
    expect(screen.getByTestId("post-trade-nav")).toHaveTextContent("$44,849.00");
    await act(async () => {
      fireEvent.change(screen.getByLabelText("新腿类别"), { target: { value: "stock" } });
      fireEvent.change(screen.getByLabelText("新腿方向"), { target: { value: "buy" } });
      fireEvent.change(screen.getByLabelText("新腿数量"), { target: { value: "10" } });
      fireEvent.change(screen.getByLabelText("新腿成交价"), { target: { value: "40" } });
      fireEvent.change(screen.getByLabelText("新腿费用"), { target: { value: "5" } });
      fireEvent.click(screen.getByRole("button", { name: "加入草稿" }));
    });
    await waitFor(() => expect(screen.getByTestId("post-trade-nav")).toHaveTextContent("$44,844.00"));
    expect(screen.getByTestId("post-trade-nav-change")).toHaveTextContent("$-5.00");
    expect(screen.getByTestId("scenario-nav")).toHaveTextContent("$44,844.00");
    expect(screen.getByTestId("broker-nav")).toHaveTextContent("$46,000.00");
    expect(screen.getByTestId("residual")).toHaveTextContent("$1,151.00");
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "涨 10%" })); });
    await waitFor(() => {
      expect(screen.getByTestId("post-trade-nav")).toHaveTextContent("$44,844.00");
      expect(screen.getByTestId("scenario-nav-change").textContent).toContain("$");
      expect(screen.getByTestId("scenario-nav-change").textContent).not.toContain("$0.00");
    });
    expect(screen.getByTestId("broker-nav")).toHaveTextContent("$46,000.00");
    await act(async () => { fireEvent.click(screen.getAllByRole("button", { name: "不变" })[0]); });
    await waitFor(() => expect(screen.getByTestId("scenario-increment")).toHaveTextContent("$0.00"));
    expect(screen.getByTestId("post-trade-nav")).toHaveTextContent("$44,844.00");
    const before = screen.getByTestId("historical-pnl").textContent;
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "改这一笔 ALPHA 合成认沽" })); });
    expect(screen.getByLabelText("标的 opt-alpha-put")).toBeInTheDocument();
    expect(screen.getByLabelText("权利 opt-alpha-put")).toBeInTheDocument();
    expect(screen.getByLabelText("模拟成交价 opt-alpha-put")).toHaveClass("pf-control");
    const editor = screen.getByTestId("adjust-card-opt-alpha-put");
    await act(async () => { fireEvent.click(within(editor).getByRole("button", { name: "平仓" })); });
    expect(await screen.findByRole("alert")).toHaveTextContent("不会虚构可成交价");
    expect(screen.getByTestId("historical-pnl")).toHaveTextContent(before ?? "");
    await act(async () => {
      const fill = screen.getByLabelText("模拟成交价 opt-alpha-put");
      fireEvent.change(fill, { target: { value: "0." } });
      expect((fill as HTMLInputElement).value).toBe("0.");
      fireEvent.change(fill, { target: { value: "1" } });
      fireEvent.blur(fill);
    });
    await waitFor(() => expect(screen.getByTestId("simulated-cash")).toHaveTextContent("$39,695.00"));
    expect(screen.getByTestId("historical-pnl")).toHaveTextContent(before ?? "");
    expect(writes).toHaveBeenCalledTimes(1);
    expect(await repo.readSnapshot()).toMatchObject({ id: "synthetic-snapshot", account: { cash: 40000 } });
    expect((await repo.readBooks()).some((book) => book.edits.some((edit) => edit.positionId === "opt-alpha-put"))).toBe(true);
  });
});


describe("mobile-first interaction structure", () => {
  it("keeps file import reachable and labels every holding field for phone cards", async () => {
    await loadSample();
    const input = screen.getByLabelText("导入快照");
    expect(input).not.toHaveAttribute("hidden");
    expect(input).toHaveAttribute("type", "file");
    const row = screen.getByText("ALPHA 合成普通股").closest("tr")!;
    expect(row.querySelectorAll("td[data-label]")).toHaveLength(14);
    expect(row.querySelector('[data-label="数量"]')).toHaveTextContent("100");
    const more = screen.getByText("数据管理与更多操作").closest("details")!;
    expect(more).not.toHaveAttribute("open");
    fireEvent.click(screen.getByText("数据管理与更多操作"));
    expect(more).toHaveAttribute("open");
    expect(within(more).getByLabelText("导入方案包")).toHaveAttribute("type", "file");
  });

  it("retains all planner edit fields with phone labels and keeps theory separate from headline NAV", async () => {
    const holdings = await loadSample(); holdings.unmount();
    nav.pathname = "/portfolio/planner";
    await act(async () => { render(<PlannerView />); });
    await screen.findByTestId("post-trade-nav");
    const summary = screen.getByTestId("nav-summary");
    expect(summary.children).toHaveLength(3);
    expect(summary).toContainElement(screen.getByTestId("broker-nav"));
    expect(summary).toContainElement(screen.getByTestId("post-trade-nav"));
    expect(summary).toContainElement(screen.getByTestId("scenario-nav"));
    expect(screen.queryByLabelText("数量 eq-alpha")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "改这一笔 ALPHA 合成普通股" })).toHaveTextContent("改这一笔");
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "改这一笔 ALPHA 合成普通股" })); });
    const editor = screen.getByTestId("adjust-card-eq-alpha");
    expect(within(editor).getByLabelText("数量 eq-alpha")).toBeInTheDocument();
    expect(within(editor).getByLabelText("模拟成交价 eq-alpha")).toBeInTheDocument();
    expect(within(editor).getByLabelText("费用 eq-alpha")).toBeInTheDocument();
    expect(within(editor).getByRole("button", { name: "平仓" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "改这一笔" })).toHaveAttribute("href", "#edit-positions");
    expect(screen.getByRole("link", { name: "看涨跌" })).toHaveAttribute("href", "#scenario-controls");
    const theory = screen.getByText("估值明细、现金与风险说明").closest("details")!;
    expect(theory).not.toHaveAttribute("open");
    expect(theory).not.toContainElement(screen.getByTestId("post-trade-nav"));
    const matrix = screen.getByText("高级：风险、占比、价格切片与情景矩阵").closest("details")!;
    expect(matrix).not.toHaveAttribute("open");
    expect(matrix).toContainElement(screen.getByLabelText("图表范围"));
  });

  it("shows only the current underlying and marks a row as selected after a real edit", async () => {
    const holdings = await loadSample(); holdings.unmount();
    nav.pathname = "/portfolio/planner";
    await act(async () => { render(<PlannerView />); });
    await screen.findByTestId("post-trade-nav");
    const overview = screen.getByTestId("holdings-overview");
    expect(within(overview).getByText("ALPHA 合成普通股")).toBeInTheDocument();
    expect(within(overview).queryByText("BETA 合成 ETF")).not.toBeInTheDocument();
    expect(within(overview).queryByText("GAMMA 合成普通股")).not.toBeInTheDocument();
    await act(async () => { fireEvent.click(screen.getByRole("tab", { name: "BETAETF" })); });
    await waitFor(() => expect(within(screen.getByTestId("holdings-overview")).getByText("BETA 合成 ETF")).toBeInTheDocument());
    expect(within(screen.getByTestId("holdings-overview")).queryByText("ALPHA 合成普通股")).not.toBeInTheDocument();
    await act(async () => { fireEvent.click(screen.getByRole("tab", { name: "ALPHA" })); });
    await waitFor(() => expect(within(screen.getByTestId("holdings-overview")).getByText("ALPHA 合成普通股")).toBeInTheDocument());
    expect(screen.queryByRole("button", { name: "已选中 ALPHA 合成普通股" })).not.toBeInTheDocument();
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "改这一笔 ALPHA 合成普通股" })); });
    await act(async () => {
      const fill = screen.getByLabelText("模拟成交价 eq-alpha");
      fireEvent.change(fill, { target: { value: "40" } });
      fireEvent.blur(fill);
    });
    await waitFor(() => expect(screen.getByRole("button", { name: "已选中 ALPHA 合成普通股" })).toBeInTheDocument());
    expect(screen.queryByText("正在调整")).not.toBeInTheDocument();
    expect(screen.getByTestId("account-nav-chart")).toHaveTextContent("数字是整个账户，还包含没在看的其他仓和现金");
  });

  it("offers phone destinations and an accessible all-functions drawer", () => {
    nav.pathname = "/portfolio/planner";
    render(<Sidebar />);
    const quick = screen.getByRole("navigation", { name: "手机快捷导航" });
    expect(within(quick).getByRole("link", { name: "持仓" })).toHaveAttribute("href", "/portfolio");
    expect(within(quick).getByRole("link", { name: "规划器" })).toHaveAttribute("aria-current", "page");
    const toggle = within(quick).getByRole("button", { name: "全部功能" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(toggle);
    expect(within(quick).getByRole("button", { name: "收起" })).toHaveAttribute("aria-expanded", "true");
    fireEvent.click(screen.getByRole("button", { name: "关闭导航" }));
    expect(within(quick).getByRole("button", { name: "全部功能" })).toHaveAttribute("aria-expanded", "false");
  });
});
