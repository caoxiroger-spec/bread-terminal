"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { directionLabel, formatMoney, formatQuantity, formatQuoteTime, formatTimestamp, reconciliationResidual, viewMultiplier } from "@/portfolio/money";
import type { Position } from "@/portfolio/types";
import { usePortfolio } from "./usePortfolio";

type Filter = "all" | "stock" | "etf" | "option";
type SortKey = "symbol" | "marketValue" | "pnl" | "expiry";

function readFile(file: File): Promise<string> {
  if (typeof file.text === "function") return file.text();
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result ?? ""));
    reader.onerror = () => reject(reader.error ?? new Error("文件读取失败"));
    reader.readAsText(file);
  });
}

function download(filename: string, text: string) {
  const blob = new Blob([text], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

function assetOf(position: Position): "stock" | "etf" | "option" {
  return position.kind === "equity" ? position.assetClass : "option";
}

function showLiteral(snapshot: { account: { numberLiterals?: Record<string, string> } }, path: string, value: number | null | undefined): string {
  const literal = snapshot.account.numberLiterals?.[path.slice("account.".length)];
  if (literal) return literal.startsWith("-") ? `-$${literal.slice(1)}` : `$${literal}`;
  return formatMoney(value);
}

function showPositionLiteral(position: { numberLiterals?: Record<string, string>; dailyPnl?: number | null }, key: string): string {
  const literal = position.numberLiterals?.[key];
  if (literal) return literal;
  return formatMoney(position.dailyPnl);
}

function signedClass(value: number | null): string {
  if (value == null || value === 0) return "";
  return value > 0 ? "pf-pos" : "pf-neg";
}

export default function PortfolioView() {
  const portfolio = usePortfolio();
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<Filter>("all");
  const [sortKey, setSortKey] = useState<SortKey>("symbol");
  const [grouped, setGrouped] = useState(true);
  const [confirmClear, setConfirmClear] = useState(false);
  const snapshot = portfolio.snapshot;
  const residual = snapshot ? reconciliationResidual(snapshot) : null;

  const groups = useMemo(() => {
    if (!snapshot) return [];
    const filtered = snapshot.positions.filter((position) => {
      if (filter !== "all" && assetOf(position) !== filter) return false;
      const haystack = `${position.symbol} ${position.description}`.toLowerCase();
      return haystack.includes(query.trim().toLowerCase());
    });
    const bySymbol = new Map<string, Position[]>();
    for (const position of filtered) {
      const list = bySymbol.get(position.symbol) ?? [];
      list.push(position);
      bySymbol.set(position.symbol, list);
    }
    const sortedGroups = Array.from(bySymbol.entries()).sort((left, right) => left[0].localeCompare(right[0]));
    return sortedGroups.map(([symbol, positions]) => ({
      symbol,
      positions: [...positions].sort((left, right) => {
        if (sortKey === "marketValue") return (right.marketValue ?? 0) - (left.marketValue ?? 0);
        if (sortKey === "pnl") return (right.unrealizedPnl ?? 0) - (left.unrealizedPnl ?? 0);
        if (sortKey === "expiry") {
          const leftExpiry = left.kind === "option" ? left.expiry : "";
          const rightExpiry = right.kind === "option" ? right.expiry : "";
          return leftExpiry.localeCompare(rightExpiry);
        }
        if (left.kind !== right.kind) return left.kind === "equity" ? -1 : 1;
        return left.description.localeCompare(right.description);
      }),
    }));
  }, [filter, query, snapshot, sortKey]);

  async function onFile(file: File | undefined, kind: "snapshot" | "bundle") {
    if (!file) return;
    const text = await readFile(file);
    if (kind === "snapshot") await portfolio.importSnapshot(text);
    else await portfolio.importBundle(text);
  }

  return <div className="pf-page">
    <section className="pf-banner">
      <div>
        <div className="pf-kicker">导入快照</div>
        <h1>持仓</h1>
        <p>未连接任何券商，不会下单，也不会把导入数据写成实时同步。读取时间和每一笔报价时间分开显示；报价时间未知就保持未知。</p>
      </div>
      <div className="pf-actions pf-import-actions">
        <label className="primary">导入快照
          <input
            aria-label="导入快照"
            type="file"
            accept="application/json"
            className="pf-file-input"
            onChange={(event) => {
              const file = event.target.files?.[0];
              event.target.value = "";
              void onFile(file, "snapshot");
            }}
          />
        </label>
        <Link href="/portfolio/planner" className="primary">进入规划器</Link>
        <details className="pf-more-actions"><summary>数据管理与更多操作</summary><div className="pf-actions">
        <label>导入方案包
          <input
            aria-label="导入方案包"
            type="file"
            accept="application/json"
            className="pf-file-input"
            onChange={(event) => {
              const file = event.target.files?.[0];
              event.target.value = "";
              void onFile(file, "bundle");
            }}
          />
        </label>
        <button type="button" onClick={() => snapshot && download("synthetic-snapshot.json", portfolio.exportSnapshotText())} disabled={!snapshot}>导出快照</button>
        <button type="button" onClick={() => snapshot && download("synthetic-planner-bundle.json", portfolio.exportBundleText())} disabled={!snapshot}>导出方案</button>
        <button type="button" onClick={() => void portfolio.loadSynthetic()}>载入合成示例</button>
        <button type="button" onClick={() => void portfolio.reload()}>重新读取</button>
        <button type="button" onClick={() => void portfolio.restoreBaseline()} disabled={!snapshot}>恢复基准</button>
        <button type="button" onClick={() => confirmClear ? void portfolio.clearAll().then(() => setConfirmClear(false)) : setConfirmClear(true)}>{confirmClear ? "确认清空本地三份数据" : "清空"}</button>
        </div></details>
      </div>
    </section>
    {portfolio.error && <div className="pf-alert" role="alert">{portfolio.error}</div>}
    {portfolio.notice && <div className="pf-note">{portfolio.notice}</div>}
    {!portfolio.ready && <p>正在读取本机持仓…</p>}
    {portfolio.ready && !snapshot && <section className="pf-panel"><h2>还没有导入快照</h2><p>可以导入 JSON，或载入合成示例。合成示例不是真实账户。错误文件不会覆盖已保存的数据。</p></section>}
    {snapshot && residual && <>
      <section className="pf-cards">
        <article className="pf-card"><span>账户净值</span><strong>{formatMoney(snapshot.account.netLiquidation, snapshot.account.currency)}</strong></article>
        <article className="pf-card" data-testid="cash"><span>现金余额</span><strong>{formatMoney(snapshot.account.cash, snapshot.account.currency)}</strong><small>模拟现金只从这项出发</small></article>
        <article className="pf-card" data-testid="buying-power"><span>购买力</span><strong>{formatMoney(snapshot.account.buyingPower, snapshot.account.currency)}</strong><small>不与现金混用</small></article>
        <article className="pf-card" data-testid="available-funds"><span>可用资金</span><strong>{formatMoney(snapshot.account.availableFunds, snapshot.account.currency)}</strong></article>
        <article className="pf-card" data-testid="excess-liquidity"><span>剩余流动性</span><strong>{formatMoney(snapshot.account.excessLiquidity, snapshot.account.currency)}</strong></article>
        <article className="pf-card"><span>保证金快照</span><strong>{formatMoney(snapshot.account.margin, snapshot.account.currency)}</strong><small>这是导入值，不是情景保证金</small></article>
        <article className="pf-card"><span>持仓净市值</span><strong>{formatMoney(residual.positionValue, snapshot.account.currency)}</strong></article>
        <article className="pf-card" data-testid="residual"><span>待核对差额</span><strong>{residual.complete ? formatMoney(residual.residual, snapshot.account.currency) : "未计算"}</strong><small>净值 − 持仓净市值 − 现金。不改现金凑平，也不是可交易资金。</small></article>
        <article className="pf-card"><span>读取时间</span><strong>{formatTimestamp(snapshot.account.capturedAt)}</strong></article>
        <article className="pf-card"><span>来源 / 币种</span><strong>{snapshot.account.source} · {snapshot.account.currency}</strong><small>各持仓报价时间见下表</small></article>
        <article className="pf-card"><span>含贷款权益</span><strong>{showLiteral(snapshot, "account.equityWithLoanValue", snapshot.account.equityWithLoanValue)}</strong></article>
        <article className="pf-card"><span>持仓总市值</span><strong>{showLiteral(snapshot, "account.grossPositionValue", snapshot.account.grossPositionValue)}</strong></article>
        <article className="pf-card"><span>初始保证金</span><strong>{showLiteral(snapshot, "account.initialMargin", snapshot.account.initialMargin)}</strong></article>
        <article className="pf-card"><span>维持保证金</span><strong>{showLiteral(snapshot, "account.maintenanceMargin", snapshot.account.maintenanceMargin)}</strong></article>
        <article className="pf-card"><span>股息</span><strong>{showLiteral(snapshot, "account.dividends", snapshot.account.dividends)}</strong></article>
        <article className="pf-card"><span>账户杠杆读数</span><strong>{snapshot.account.numberLiterals?.leverage ?? snapshot.account.unparsed?.leverage ?? (snapshot.account.leverage ?? "未知")}</strong><small>不参与 ETF 价格换算</small></article>
      </section>
      {(snapshot.warnings ?? []).length > 0 && <div className="pf-alert" role="alert">{(snapshot.warnings ?? []).join("；")}</div>}
      {snapshot.migrationNote && <p className="pf-note">{snapshot.migrationNote}</p>}
      {Object.keys(snapshot.account.extra ?? {}).length > 0 && <section className="pf-panel"><h2>账户原始字段</h2><ul>{Object.entries(snapshot.account.extra ?? {}).map(([key, value]) => <li key={key}>{key}：{JSON.stringify(value)}</li>)}</ul></section>}
      <div className="pf-filters">
        <input aria-label="搜索持仓" value={query} placeholder="搜索标的" onChange={(event) => setQuery(event.target.value)} />
        <select aria-label="资产类别" value={filter} onChange={(event) => setFilter(event.target.value as Filter)}>
          <option value="all">全部</option><option value="stock">股票</option><option value="etf">ETF</option><option value="option">期权</option>
        </select>
        <select aria-label="排序" value={sortKey} onChange={(event) => setSortKey(event.target.value as SortKey)}>
          <option value="symbol">按标的</option><option value="marketValue">按市值</option><option value="pnl">按历史盈亏</option><option value="expiry">按到期日</option>
        </select>
        <label><input type="checkbox" checked={grouped} onChange={(event) => setGrouped(event.target.checked)} /> 按标的汇总</label>
      </div>
      <section className="pf-panel">
        <h2>股票、ETF 与期权</h2>
        <p className="mobile-only pf-note">每笔持仓独立显示；可先搜索或筛选，再查看完整明细。</p>
        <div className="pf-table-wrap pf-holdings-table">
          <table className="pf-table">
            <thead><tr><th>标的</th><th>名称</th><th>方向</th><th>类别</th><th>行权价</th><th>到期</th><th>乘数</th><th>数量</th><th>成本/权利金</th><th>标记价</th><th>市值</th><th>历史盈亏</th><th>当日盈亏</th><th>报价时间</th></tr></thead>
            <tbody>
              {(grouped ? groups : [{ symbol: "全部", positions: groups.flatMap((group) => group.positions) }]).map((group) => <GroupRows key={group.symbol} symbol={group.symbol} positions={group.positions} showHeader={grouped} />)}
            </tbody>
          </table>
        </div>
      </section>
    </>}
  </div>;
}

function GroupRows({ symbol, positions, showHeader }: { symbol: string; positions: Position[]; showHeader: boolean }) {
  const value = positions.reduce((sum, position) => sum + (position.marketValue ?? 0), 0);
  return <>
    {showHeader && <tr className="group"><td colSpan={14}>{symbol} · {positions.length} 笔 · 快照市值 {formatMoney(value)}{positions.some((position) => position.kind === "equity" && position.assetClass === "etf") ? " · ETF 情景请直接填写该 ETF 自身价格" : ""}</td></tr>}
    {positions.map((position) => {
      const multiplier = position.kind === "option" ? viewMultiplier(position, null) : null;
      return <tr key={position.id}>
        <td data-label="标的">{position.symbol}</td>
        <td data-label="名称">{position.description}</td>
        <td data-label="方向">{typeof position.extra?.direction === "string" ? position.extra.direction : directionLabel(position.quantity ?? 0)}</td>
        <td data-label="类别">{position.kind === "unrecognized" ? (position.rawKind || "未识别") : position.kind === "equity" ? (position.assetClass === "etf" ? "ETF" : "股票") : position.right === "call" ? "Call" : "Put"}</td>
        <td data-label="行权价">{position.kind === "option" ? formatQuantity(position.strike) : "—"}</td>
        <td data-label="到期">{position.kind === "option" ? position.expiry : "—"}</td>
        <td data-label="乘数">{multiplier ? multiplier.value == null ? multiplier.note : `${formatQuantity(multiplier.value)}（${multiplier.note}）` : "—"}</td>
        <td data-label="数量">{formatQuantity(position.quantity)}</td>
        <td data-label="成本/权利金">{position.kind === "option" && position.numberLiterals?.premium ? position.numberLiterals.premium : formatMoney(position.kind === "option" ? position.premium ?? position.averageCost : position.averageCost)}</td>
        <td data-label="标记价">{formatMoney(position.mark)}</td>
        <td data-label="市值" className={signedClass(position.marketValue)}>{formatMoney(position.marketValue)}</td>
        <td data-label="历史盈亏" className={signedClass(position.unrealizedPnl)}>{formatMoney(position.unrealizedPnl)}</td>
        <td data-label="当日盈亏">{position.kind === "unrecognized" ? formatMoney(position.dailyPnl) : showPositionLiteral(position, "dailyPnl")}</td>
        <td data-label="报价时间">{formatQuoteTime(position.quoteTime)}</td>
      </tr>;
    })}
  </>;
}
