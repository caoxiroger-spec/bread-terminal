"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { emptyBook } from "@/portfolio/synthetic";
import { CASH_INTEREST_NOTE, evaluate, holdingContributions, type ChartScope, type LegResult } from "@/portfolio/model/evaluate";
import { accountNavCurve, priceIvGrid, priceTimeGrid, spotCurve } from "@/portfolio/model/grids";
import { applyStockToCall, applyTemplate, replaceNewLegIdentity, replaceSnapshotContract, setSymbolTarget, suggestReplacementContracts, TEMPLATES } from "@/portfolio/model/ledger";
import { applyPreset, PRESETS } from "@/portfolio/model/presets";
import { commitDecimal, directionLabel, formatMoney, formatQuantity, newId } from "@/portfolio/money";
import type { BookEdit, NewLeg, PlannedBook, ScenarioPlan } from "@/portfolio/types";
import { IV_SOURCE_LABEL, PATH_SCOPE_NOTE } from "@/portfolio/types";
import DraftNumber from "./DraftNumber";
import PositionGlyph from "./PositionGlyph";
import { usePortfolio } from "./usePortfolio";

function numberOrNull(value: string): number | null {
  const committed = commitDecimal(value);
  return committed.ok ? committed.value : null;
}

function isLegModified(leg: LegResult, book: PlannedBook): boolean {
  if (book.newLegs.some((item) => item.id === leg.id)) return true;
  const edit = book.edits.find((item) => item.positionId === leg.id);
  if (!edit) return false;
  return edit.quantity !== leg.quantityBaseline
    || edit.fillPrice != null
    || edit.fee !== 0
    || edit.multiplierOverride != null
    || edit.deliverableOverride != null
    || edit.manualBaselineIv != null;
}

function keyValue(leg: LegResult): string {
  if (leg.brokerValue != null) return formatMoney(leg.brokerValue);
  if (leg.quantityBaseline === 0) return "新加的一笔";
  return "未计价";
}

export default function PlannerView() {
  const portfolio = usePortfolio();
  const { ready, ensureWorkingPlan } = portfolio;
  const [gridMode, setGridMode] = useState<"iv" | "time">("iv");
  const [chartScope, setChartScope] = useState<"portfolio" | "underlying" | "leg">("portfolio");
  const [scopeLegId, setScopeLegId] = useState("");
  const [stockCall, setStockCall] = useState({ shares: null as number | null, deliverable: null as number | null, contracts: null as number | null });
  const [closePrices, setClosePrices] = useState<Record<string, number | null>>({});
  const [activeLegIds, setActiveLegIds] = useState<string[]>([]);
  const [draftLeg, setDraftLeg] = useState({
    symbol: "ALPHA",
    assetClass: "option" as "stock" | "etf" | "option",
    side: "sell" as "buy" | "sell",
    quantity: "1",
    fillPrice: "",
    fee: "0",
    right: "put" as "call" | "put",
    strike: "",
    expiry: "",
    multiplier: "",
    iv: "",
  });
  const snapshot = portfolio.snapshot;
  const active = portfolio.plans.find((plan) => plan.id === portfolio.activePlanId) ?? portfolio.plans[0] ?? null;

  useEffect(() => {
    if (ready && snapshot) void ensureWorkingPlan();
  }, [ensureWorkingPlan, ready, snapshot]);

  const result = useMemo(() => snapshot && active ? evaluate(snapshot, portfolio.planned, active) : null, [active, portfolio.planned, snapshot]);
  const symbol = active?.focusedSymbol ?? result?.underlyings[0]?.symbol ?? "";
  const scope: ChartScope = chartScope === "leg"
    ? { kind: "leg", legId: scopeLegId }
    : chartScope === "underlying"
      ? { kind: "underlying", symbol }
      : { kind: "portfolio" };
  const curveSymbol = chartScope === "leg"
    ? result?.legs.find((leg) => leg.id === scopeLegId)?.symbol ?? symbol
    : symbol;
  const curve = useMemo(() => snapshot && active && curveSymbol ? spotCurve(snapshot, portfolio.planned, active, curveSymbol, scope) : [], [active, curveSymbol, portfolio.planned, scope, snapshot]);
  const grid = useMemo(() => {
    if (!snapshot || !active || !curveSymbol) return null;
    return gridMode === "iv"
      ? priceIvGrid(snapshot, portfolio.planned, active, curveSymbol, scope)
      : priceTimeGrid(snapshot, portfolio.planned, active, curveSymbol, scope);
  }, [active, curveSymbol, gridMode, portfolio.planned, scope, snapshot]);
  const navCurve = useMemo(
    () => snapshot && active && symbol ? accountNavCurve(snapshot, portfolio.planned, active, symbol) : [],
    [active, portfolio.planned, snapshot, symbol],
  );

  if (!portfolio.ready) return <p>正在读取本机规划…</p>;
  if (!snapshot) return <section className="pf-panel"><h2>还没有导入持仓</h2><p>请先在持仓页导入快照或载入合成示例。规划器不会自己编造一份持仓，也不会改你已经导入的内容。</p><Link href="/portfolio">返回持仓</Link></section>;
  if (!active || !result) return <p>正在准备可编辑方案…</p>;

  const book = portfolio.planned ?? emptyBook(snapshot.id, active.id);
  const updatePlan = (patch: Partial<ScenarioPlan>) => void portfolio.savePlan({ ...active, ...patch });
  const editFor = (id: string, quantity: number): BookEdit => book.edits.find((edit) => edit.positionId === id) ?? {
    positionId: id, quantity, fillPrice: null, fee: 0, multiplierOverride: null,
  };
  const saveEdit = (edit: BookEdit) => {
    const edits = book.edits.filter((item) => item.positionId !== edit.positionId);
    const before = result?.legs.find((leg) => leg.id === edit.positionId)?.quantityBaseline ?? edit.quantity;
    const trades = [...book.trades.filter((trade) => trade.id !== `edit-${edit.positionId}`), {
      id: `edit-${edit.positionId}`, positionId: edit.positionId, quantityBefore: before, quantityAfter: edit.quantity, fillPrice: edit.fillPrice, fee: edit.fee,
    }];
    void portfolio.savePlanned({ ...book, edits: [...edits, edit], trades });
  };
  const saveNewLeg = (leg: NewLeg) => {
    void portfolio.savePlanned({ ...book, newLegs: book.newLegs.map((item) => item.id === leg.id ? leg : item) });
  };
  const setScenarioIv = (positionId: string, iv: number | null) => {
    const rest = active.legIv.filter((item) => item.positionId !== positionId);
    updatePlan({ legIv: iv == null ? rest : [...rest, { positionId, iv, source: "manual_assumption" }] });
  };
  const commitSnapshotIdentity = (positionId: string, patch: { symbol?: string; right?: "call" | "put"; strike?: number; expiry?: string }) => {
    const position = snapshot.positions.find((item) => item.id === positionId);
    if (position?.kind !== "option") return { applied: false, message: "只有期权按平旧开新改身份。" };
    const edit = editFor(positionId, position.quantity);
    const changed = replaceSnapshotContract(book, position, {
      symbol: patch.symbol ?? position.symbol,
      right: patch.right ?? position.right,
      strike: patch.strike ?? position.strike,
      expiry: patch.expiry ?? position.expiry,
      quantity: position.quantity,
      quoteMultiplier: position.multiplier,
      deliverable: edit.deliverableOverride ?? null,
    }, edit.fillPrice, edit.fee);
    portfolio.setError(changed.message);
    if (changed.applied) void portfolio.savePlanned(changed.book);
    return changed;
  };

  function addLeg() {
    const quantityAbs = Number(draftLeg.quantity);
    const fill = numberOrNull(draftLeg.fillPrice);
    const multiplier = numberOrNull(draftLeg.multiplier);
    if (!Number.isFinite(quantityAbs) || quantityAbs === 0) {
      portfolio.setError("请填写数量。");
      return;
    }
    if (fill == null) {
      portfolio.setError("请输入成交价。缺少真实报价时由你填写假设，不会虚构可成交价。");
      return;
    }
    if (draftLeg.assetClass === "option" && (multiplier == null || multiplier <= 0)) {
      portfolio.setError("新期权必须填写乘数，不会默认写成 100。");
      return;
    }
    const signed = draftLeg.side === "sell" ? -Math.abs(quantityAbs) : Math.abs(quantityAbs);
    const nextSymbol = draftLeg.symbol.toUpperCase();
    const leg: NewLeg = {
      id: newId("leg"),
      kind: draftLeg.assetClass === "option" ? "option" : "equity",
      assetClass: draftLeg.assetClass,
      symbol: nextSymbol,
      description: `${nextSymbol} 模拟新腿`,
      quantity: signed,
      fillPrice: fill,
      fee: numberOrNull(draftLeg.fee) ?? 0,
      right: draftLeg.assetClass === "option" ? draftLeg.right : null,
      strike: draftLeg.assetClass === "option" ? numberOrNull(draftLeg.strike) : null,
      expiry: draftLeg.assetClass === "option" ? draftLeg.expiry : null,
      multiplier: draftLeg.assetClass === "option" ? multiplier : null,
      iv: numberOrNull(draftLeg.iv),
    };
    void portfolio.savePlanned({ ...book, newLegs: [...book.newLegs, leg] });
    updatePlan({ focusedSymbol: nextSymbol });
    setActiveLegIds((ids) => ids.includes(leg.id) ? ids : [...ids, leg.id]);
    portfolio.setError(null);
  }

  const openLeg = (id: string) => setActiveLegIds((ids) => ids.includes(id) ? ids : [...ids, id]);
  const focusSymbol = (next: string) => {
    if (next !== symbol) updatePlan({ focusedSymbol: next });
  };
  const visibleLegs = result.legs.filter((leg) => leg.symbol === symbol);
  const editingLegs = visibleLegs.filter((leg) => activeLegIds.includes(leg.id) || isLegModified(leg, book));
  const currentAssumption = active.underlyings.find((item) => item.symbol === symbol);
  const focusedUnderlying = result.underlyings.find((item) => item.symbol === symbol) ?? result.underlyings[0] ?? null;
  const currentSpot = navCurve.find((point) => point.shock === 0)?.spot
    ?? focusedUnderlying?.baselineSpot
    ?? null;
  const assumedSpot = focusedUnderlying?.scenarioSpot ?? (
    currentSpot != null && currentAssumption?.priceChange != null
      ? currentSpot * (1 + currentAssumption.priceChange)
      : currentAssumption?.targetPrice ?? null
  );

  function shockCurrent(change: number) {
    const assumption = currentAssumption ?? {
      symbol, targetPrice: null, priceChange: 0, dividendYield: 0, referencePrice: null, expiryPrices: {},
    };
    const rest = active.underlyings.filter((item) => item.symbol !== symbol);
    updatePlan({ underlyings: [...rest, { ...assumption, symbol, priceChange: change, targetPrice: null }] });
  }

  function renderLegEditor(leg: LegResult) {
    const edit = editFor(leg.id, leg.quantityBaseline);
    const currentNew = book.newLegs.find((item) => item.id === leg.id);
    const isNew = currentNew != null;
    const scenarioIv = active.legIv.find((item) => item.positionId === leg.id)?.iv ?? null;
    const manualBaseline = isNew ? currentNew?.iv ?? null : edit.manualBaselineIv ?? null;
    const commitNewIdentity = (patch: { symbol?: string; right?: "call" | "put" | null; strike?: number | null; expiry?: string | null }) => {
      if (!currentNew) return { applied: false };
      const changed = replaceNewLegIdentity(book, leg.id, {
        symbol: patch.symbol ?? currentNew.symbol,
        right: patch.right === undefined ? currentNew.right : patch.right,
        strike: patch.strike === undefined ? currentNew.strike : patch.strike,
        expiry: patch.expiry === undefined ? currentNew.expiry : patch.expiry,
      }, currentNew.fillPrice == null ? null : closePrices[leg.id] ?? null, 0);
      portfolio.setError(changed.message);
      if (changed.applied) void portfolio.savePlanned(changed.book);
      return changed;
    };
    return <article className="pf-adjust-card" key={leg.id} data-testid={`adjust-card-${leg.id}`}>
      <header className="pf-adjust-head">
        <PositionGlyph symbol={leg.symbol} kind={leg.kind} assetClass={leg.assetClass} quantity={leg.quantityApplied} right={leg.right} />
        <div>
          <strong>改这一笔 · {leg.label}</strong>
          <div className="pf-holding-meta">{directionLabel(leg.quantityApplied)}{leg.assetClass === "etf" ? " · ETF 用它自己的价格" : ""} · 现在是 {formatQuantity(leg.quantityBaseline)}</div>
        </div>
        {!isNew && !isLegModified(leg, book) && <button type="button" onClick={() => setActiveLegIds((ids) => ids.filter((id) => id !== leg.id))}>收起</button>}
      </header>
      <p className="sentence">先填成交价和费用，再改数量或平仓。没有成交价时，不会假装已经成交，也不会改已经导入的持仓。</p>
      <div className="pf-adjust-grid">
        <label>成交价（先填）
          <DraftNumber aria={`模拟成交价 ${leg.id}`} placeholder="先填假设成交价" min={0} value={isNew ? currentNew?.fillPrice : edit.fillPrice} onValue={(fillPrice) => {
            if (isNew && currentNew) saveNewLeg({ ...currentNew, fillPrice });
            else saveEdit({ ...edit, fillPrice });
          }} />
        </label>
        <label>费用（先填）
          <DraftNumber aria={`费用 ${leg.id}`} min={0} allowEmpty={false} value={isNew ? currentNew?.fee : edit.fee} onValue={(fee) => {
            if (fee == null) return;
            if (isNew && currentNew) saveNewLeg({ ...currentNew, fee });
            else saveEdit({ ...edit, fee });
          }} />
        </label>
        <label>把数量改成
          {isNew && currentNew
            ? <DraftNumber aria={`数量 ${leg.id}`} allowEmpty={false} value={currentNew.quantity} onValue={(quantity) => { if (quantity != null) saveNewLeg({ ...currentNew, quantity }); }} />
            : <DraftNumber aria={`数量 ${leg.id}`} allowEmpty={false} value={edit.quantity} onValue={(quantity) => { if (quantity != null) saveEdit({ ...edit, quantity }); }} />}
        </label>
        <div className="pf-adjust-actions">
          {isNew
            ? <button type="button" onClick={() => {
              void portfolio.savePlanned({ ...book, newLegs: book.newLegs.filter((item) => item.id !== leg.id) });
              setActiveLegIds((ids) => ids.filter((id) => id !== leg.id));
            }}>移除</button>
            : <button type="button" onClick={() => saveEdit({ ...edit, quantity: 0 })}>平仓</button>}
        </div>
      </div>
      <details className="pf-leg-details">
        <summary>合约、乘数与波动率</summary>
        <div className="pf-adjust-grid">
          <label>标的
            <input className="pf-control" key={`${leg.id}-${leg.symbol}`} aria-label={`标的 ${leg.id}`} defaultValue={leg.symbol} onBlur={(event) => {
              const next = event.target.value.trim();
              if (!next || next === leg.symbol) return;
              if (isNew && currentNew && currentNew.kind !== "option") {
                saveNewLeg({ ...currentNew, symbol: next });
                return;
              }
              const changed = isNew ? commitNewIdentity({ symbol: next }) : leg.kind === "option" ? commitSnapshotIdentity(leg.id, { symbol: next }) : null;
              if (!isNew && leg.kind !== "option") {
                event.target.value = leg.symbol;
                portfolio.setError("正股标的来自导入快照，不能直接改名。");
              }
              if (changed && !changed.applied) event.target.value = leg.symbol;
            }} />
          </label>
          {leg.kind === "option" && <label>权利
            <select className="pf-control" aria-label={`权利 ${leg.id}`} value={leg.right ?? "call"} onChange={(event) => {
              const right = event.target.value === "put" ? "put" : "call";
              if (right === leg.right) return;
              if (isNew) commitNewIdentity({ right });
              else commitSnapshotIdentity(leg.id, { right });
            }}><option value="call">Call</option><option value="put">Put</option></select>
          </label>}
          {leg.kind === "option" && !isNew && <>
            <label>行权价
              <DraftNumber aria={`行权价 ${leg.id}`} placeholder="行权价" min={0} value={leg.strike} onValue={(strike) => {
                if (strike == null || strike === leg.strike) return;
                commitSnapshotIdentity(leg.id, { strike });
              }} />
            </label>
            <label>到期日
              <input className="pf-control" aria-label={`到期日 ${leg.id}`} type="date" defaultValue={leg.expiry ?? ""} onBlur={(event) => {
                if (!event.target.value || event.target.value === leg.expiry) return;
                commitSnapshotIdentity(leg.id, { expiry: event.target.value });
              }} />
            </label>
          </>}
          {isNew && leg.kind === "option" && currentNew && <>
            <label>行权价
              <DraftNumber aria={`新腿行权价 ${leg.id}`} placeholder="行权价" min={0} value={currentNew.strike} onValue={(strike) => {
                if (strike === currentNew.strike) return;
                commitNewIdentity({ strike });
              }} />
            </label>
            <label>到期日
              <input className="pf-control" aria-label={`新腿到期 ${leg.id}`} type="date" value={currentNew.expiry ?? ""} onChange={(event) => commitNewIdentity({ expiry: event.target.value || null })} />
            </label>
          </>}
          {isNew && currentNew?.fillPrice != null && <label>改合约前的平仓价
            <DraftNumber aria={`平仓价 ${leg.id}`} placeholder="改合约前的平仓价" min={0} value={closePrices[leg.id] ?? null} onValue={(value) => setClosePrices({ ...closePrices, [leg.id]: value })} />
          </label>}
          {leg.kind === "option" ? <>
            <label>乘数
              <DraftNumber aria={`乘数 ${leg.id}`} placeholder="报价乘数" min={1e-9} value={isNew ? currentNew?.multiplier : edit.multiplierOverride} onValue={(multiplier) => {
                if (isNew && currentNew) saveNewLeg({ ...currentNew, multiplier });
                else saveEdit({ ...edit, multiplierOverride: multiplier });
              }} />
            </label>
            <label>可交付股数
              <DraftNumber aria={`可交付股数 ${leg.id}`} placeholder="可交付股数" min={1e-9} value={isNew ? currentNew?.deliverable : edit.deliverableOverride} onValue={(deliverable) => {
                if (isNew && currentNew) saveNewLeg({ ...currentNew, deliverable });
                else saveEdit({ ...edit, deliverableOverride: deliverable });
              }} />
            </label>
          </> : null}
        </div>
        {leg.kind === "option" && <div className="pf-adjust-grid">
          <div>基准 {leg.ivBaseline == null ? "缺失" : `${(leg.ivBaseline * 100).toFixed(1)}%`} · {IV_SOURCE_LABEL[leg.ivSource]}</div>
          {(leg.ivSource === "manual_assumption" || leg.ivSource === "unavailable") && <label>基准波动率
            <DraftNumber aria={`基准 IV ${leg.id}`} placeholder="基准假设" min={0} max={5} value={manualBaseline} onValue={(iv) => {
              if (isNew && currentNew) saveNewLeg({ ...currentNew, iv });
              else saveEdit({ ...edit, manualBaselineIv: iv });
            }} />
          </label>}
          <div>情景 {scenarioIv == null ? "沿用基准" : `${(scenarioIv * 100).toFixed(1)}%`}</div>
          <label>情景波动率
            <DraftNumber aria={`情景 IV ${leg.id}`} placeholder="情景冲击" min={0} max={5} value={scenarioIv} onValue={(iv) => setScenarioIv(leg.id, iv)} />
          </label>
          {leg.quantityApplied < 0 && <label className="pf-check-label"><input type="checkbox" checked={active.stress.some((item) => item.positionId === leg.id && item.enabled)} onChange={(event) => {
            const rest = active.stress.filter((item) => item.positionId !== leg.id);
            updatePlan({ stress: [...rest, { positionId: leg.id, enabled: event.target.checked }] });
          }} /> 压力指派</label>}
        </div>}
        {leg.settlementNote && <div>{leg.settlementNote}</div>}
        {leg.multiplierNote && <div className="pf-note">{leg.multiplierNote}</div>}
      </details>
    </article>;
  }

  const chartPoints = navCurve.filter((point) => point.spot != null);

  return <div className="pf-page pf-scheme-c">
    <section className="pf-banner">
      <div>
        <div className="pf-kicker">一次只看一个标的</div>
        <h1>期权组合规划器</h1>
        <p>这页只做假设演练，不会改已经导入的持仓。先看整个账户大概值多少，再选一个名字看它的仓，点「改这一笔」写下成交价和费用后再改数量。最后看这个名字的价格涨了或跌了，整个账户会怎么变。</p>
      </div>
      <div className="pf-actions">
        <Link href="/portfolio">返回持仓</Link>
        <a href="#edit-positions">改这一笔</a>
        <a href="#add-position">新增股票或期权</a>
        <a href="#scenario-controls">看涨跌</a>
        <button type="button" onClick={() => void portfolio.restoreBaseline()}>恢复成导入时的样子</button>
        <button type="button" onClick={() => void portfolio.addPlan()}>新建方案</button>
        <button type="button" onClick={() => void portfolio.copyPlan(active.id)}>复制方案</button>
        {portfolio.plans.length > 1 && <button type="button" onClick={() => void portfolio.removePlan(active.id)}>删除当前方案</button>}
      </div>
    </section>
    {portfolio.error && <div className="pf-alert" role="alert">{portfolio.error}</div>}
    {portfolio.notice && <p className="pf-note">{portfolio.notice}</p>}
    {portfolio.planned && portfolio.planned.snapshotId !== snapshot.id && <div className="pf-alert" role="alert">当前假设指向另一份导入快照。恢复会按现在这份快照重新开始，不会改已经导入的持仓。</div>}
    <div className="pf-inline">
      <label>方案
        <select className="pf-control" aria-label="情景方案" value={active.id} onChange={(event) => void portfolio.selectPlan(event.target.value)}>
          {portfolio.plans.map((plan) => <option key={plan.id} value={plan.id}>{plan.name}</option>)}
        </select>
      </label>
      <label>方案名称
        <input className="pf-control" aria-label="方案名称" value={active.name} onChange={(event) => updatePlan({ name: event.target.value })} />
      </label>
    </div>

    <section className="pf-nav-trio" data-testid="nav-summary">
      <article className="pf-card" data-testid="broker-nav">
        <span>已导入净值</span>
        <strong>{formatMoney(result.brokerNav)}</strong>
        <div className="pf-nav-aux">
          <div data-testid="positions-plus-cash"><span>持仓加现金</span><strong>{formatMoney(result.positionsPlusCash)}</strong></div>
          <div data-testid="residual"><span>待核对差额</span><strong>{formatMoney(result.residual)}</strong></div>
        </div>
        <small>这是导入时的读数，不会被下面的假设改掉。待核对差额是导入时对不上的部分，不是可以花的钱，也不会被这些假设买卖填平。</small>
      </article>
      <article className="pf-card" data-testid="post-trade-nav">
        <span>做完假设买卖后大约</span>
        <strong>{result.postTradeSimulatedNavComplete ? formatMoney(result.postTradeSimulatedNav) : "未计算"}</strong>
        <strong className={`pf-nav-change ${result.postTradeNavChange != null && result.postTradeNavChange < 0 ? "pf-neg" : "pf-pos"}`} data-testid="post-trade-nav-change">{result.postTradeNavChange == null ? "未计算" : formatMoney(result.postTradeNavChange)}</strong>
        <small>相对持仓加现金。剩下的仓按导入时的标记价，新加的按你填的成交价，再加上买卖后的现金。费用会让这个数字变小。没有成交价时，不会假装已经成交。</small>
      </article>
      <article className="pf-card" data-testid="scenario-nav">
        <span>如果股价按你的假设变动后又大约</span>
        <strong>{formatMoney(result.scenarioSimulatedNav)}</strong>
        <strong className={`pf-nav-change ${result.scenarioNavChange != null && result.scenarioNavChange < 0 ? "pf-neg" : "pf-pos"}`} data-testid="scenario-nav-change">{formatMoney(result.scenarioNavChange)}</strong>
        <small>{result.scenarioSimulatedNavComplete ? "在买卖之后的数字上，加上价格变动带来的变化、现金利息，再减去你写下的滑点。这不是已经实现的利润。" : "已计入有完整假设的那些仓。缺少波动率或乘数的仓没有被当成 0。"}</small>
      </article>
    </section>

    <div className="pf-symbol-switch" role="tablist" aria-label="当前标的">
      <span className="pf-switch-lab">当前标的</span>
      {result.underlyings.map((item) => (
        <button
          type="button"
          key={item.symbol}
          role="tab"
          aria-selected={item.symbol === symbol}
          className={item.symbol === symbol ? "is-current" : undefined}
          onClick={() => focusSymbol(item.symbol)}
        >{item.symbol}</button>
      ))}
      <span className="pf-note">一次只打开一个名字。其他仓仍然计在上面的整户数字里。</span>
    </div>

    <div className="pf-scheme-mid">
      <section className="pf-panel" data-testid="holdings-overview">
        <h2>{symbol || "当前标的"} 现在有哪些仓</h2>
        <p className="pf-note">只读。要改，点「改这一笔」。没有改过的行不会写成「已选中」。</p>
        {visibleLegs.length === 0 && <p className="pf-note">这个名字下还没有仓。可以用下面的「新增股票或期权」加一笔。</p>}
        <ul className="pf-holdings-list">
          {visibleLegs.map((leg) => {
            const modified = isLegModified(leg, book);
            const opened = activeLegIds.includes(leg.id);
            return <li key={leg.id} className={`pf-holding-row${opened || modified ? " is-active" : ""}${modified ? " is-adjusted" : ""}`}>
              <PositionGlyph symbol={leg.symbol} kind={leg.kind} assetClass={leg.assetClass} quantity={leg.quantityApplied} right={leg.right} />
              <div>
                <div className="pf-holding-name">{leg.label}</div>
                <div className="pf-holding-meta">{modified ? "已按假设改过" : leg.quantityBaseline === 0 ? "新加的一笔" : ""}</div>
              </div>
              <div className="pf-holding-qty"><span className="pf-holding-k">数量</span>{formatQuantity(leg.quantityApplied)}</div>
              <div className="pf-holding-value"><span className="pf-holding-k">大约值多少</span>{keyValue(leg)}</div>
              <button
                type="button"
                aria-label={modified ? `已选中 ${leg.label}` : `改这一笔 ${leg.label}`}
                onClick={() => openLeg(leg.id)}
              >{modified ? "已选中" : "改这一笔"}</button>
            </li>;
          })}
        </ul>
        {result.underlyings.length > 1 && <p className="pf-note">没出现在这张清单里的其他名字，连同现金，都还在上面的整户数字里。</p>}
      </section>

      <section className="pf-panel pf-nav-chart" data-testid="account-nav-chart">
        <h2>{symbol || "当前标的"} 价格变动时，整个账户大约值多少</h2>
        <p className="pf-note">横轴是 {symbol || "当前标的"} 的价格，纵轴是整个账户大约值多少。没有概率钟形，也没有矩阵。</p>
        {chartPoints.length === 0 && <p className="pf-note">没有这个名字的基准价格，还画不出这条线。可以在更多假设里补一个基准价格。</p>}
        {chartPoints.length > 0 && <div style={{ width: "100%", height: 280 }}>
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={chartPoints} margin={{ top: 12, right: 16, bottom: 8, left: 8 }}>
              <CartesianGrid stroke="#2a3a52" />
              <XAxis dataKey="spot" tickFormatter={(value) => String(value)} />
              <YAxis tickFormatter={(value) => formatMoney(value)} width={88} domain={["auto", "auto"]} />
              <Tooltip formatter={(value) => {
                const number = typeof value === "number" ? value : Number(value);
                return Number.isFinite(number) ? formatMoney(number) : "未计算";
              }} />
              {currentSpot != null && <ReferenceLine x={currentSpot} stroke="#f5b544" strokeDasharray="4 4" />}
              {assumedSpot != null && assumedSpot !== currentSpot && <ReferenceLine x={assumedSpot} stroke="#3dd68c" strokeDasharray="4 4" />}
              <Line type="linear" dataKey="importedNav" name="只看已导入" stroke="#d7e3ee" strokeWidth={2} dot={false} connectNulls={false} />
              <Line type="linear" dataKey="afterTradeNav" name="假设交易之后" stroke="#5aa2ff" strokeWidth={2} dot={false} connectNulls={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>}
        <p className="pf-chart-caption">数字是整个账户，还包含没在看的其他仓和现金。这条线跟着 {symbol || "当前标的"} 的价格变，但不是只算它自己。</p>
        <div className="pf-actions" id="scenario-controls">
          <span className="pf-switch-lab">看这个名字涨了或跌了：</span>
          <button type="button" className="primary" onClick={() => shockCurrent(0.1)}>涨 10%</button>
          <button type="button" onClick={() => shockCurrent(-0.1)}>跌 10%</button>
          <button type="button" onClick={() => {
            if (!portfolio.snapshot) return;
            void portfolio.savePlan(applyPreset(active, "unchanged", portfolio.snapshot, portfolio.planned).plan);
          }}>不变</button>
        </div>
      </section>
    </div>

    <section className="pf-panel pf-drawer" id="edit-positions">
      <h2>改这一笔</h2>
      {editingLegs.length === 0 && <p className="pf-note">从上面选一笔，点「改这一笔」。先填成交价和费用，再改数量或平仓。</p>}
      <div className="pf-adjust-stack">{editingLegs.map((leg) => renderLegEditor(leg))}</div>
      {result.errors.length > 0 && <div className="pf-alert" role="alert">{result.errors.join("；")}</div>}
    </section>

    <section className="pf-panel" id="add-position">
      <h2>新增股票或期权</h2>
      <p className="pf-note">加进假设里的新买卖，要先写成交价和费用，才会进入现金和成本。不会改已经导入的持仓。</p>
      <div className="pf-add">
        <label>标的<input className="pf-control" aria-label="新腿标的" value={draftLeg.symbol} onChange={(event) => setDraftLeg({ ...draftLeg, symbol: event.target.value })} /></label>
        <label>类别<select className="pf-control" aria-label="新腿类别" value={draftLeg.assetClass} onChange={(event) => setDraftLeg({ ...draftLeg, assetClass: event.target.value as typeof draftLeg.assetClass })}><option value="stock">股票</option><option value="etf">ETF</option><option value="option">期权</option></select></label>
        <label>方向<select className="pf-control" aria-label="新腿方向" value={draftLeg.side} onChange={(event) => setDraftLeg({ ...draftLeg, side: event.target.value as typeof draftLeg.side })}><option value="buy">买入</option><option value="sell">卖出</option></select></label>
        <label>数量<input className="pf-control" aria-label="新腿数量" value={draftLeg.quantity} onChange={(event) => setDraftLeg({ ...draftLeg, quantity: event.target.value })} /></label>
        <label>成交价<input className="pf-control" aria-label="新腿成交价" placeholder="必填假设" value={draftLeg.fillPrice} onChange={(event) => setDraftLeg({ ...draftLeg, fillPrice: event.target.value })} /></label>
        <label>费用<input className="pf-control" aria-label="新腿费用" value={draftLeg.fee} onChange={(event) => setDraftLeg({ ...draftLeg, fee: event.target.value })} /></label>
        {draftLeg.assetClass === "option" && <>
          <label>Call/Put<select className="pf-control" aria-label="新腿权利" value={draftLeg.right} onChange={(event) => setDraftLeg({ ...draftLeg, right: event.target.value as typeof draftLeg.right })}><option value="call">Call</option><option value="put">Put</option></select></label>
          <label>行权价<input className="pf-control" aria-label="新腿行权价" value={draftLeg.strike} onChange={(event) => setDraftLeg({ ...draftLeg, strike: event.target.value })} /></label>
          <label>到期日<input className="pf-control" aria-label="新腿到期日" type="date" value={draftLeg.expiry} onChange={(event) => setDraftLeg({ ...draftLeg, expiry: event.target.value })} /></label>
          <label>乘数<input className="pf-control" aria-label="新腿乘数" placeholder="必填，不默认 100" value={draftLeg.multiplier} onChange={(event) => setDraftLeg({ ...draftLeg, multiplier: event.target.value })} /></label>
          <label>波动率假设<input className="pf-control" aria-label="新腿 IV" placeholder="没有报价就手填" value={draftLeg.iv} onChange={(event) => setDraftLeg({ ...draftLeg, iv: event.target.value })} /></label>
        </>}
        <button type="button" onClick={addLeg}>加入草稿</button>
      </div>
    </section>

    <details className="pf-panel pf-theory-details"><summary>估值明细、现金与风险说明</summary>
    <p className="pf-note">{CASH_INTEREST_NOTE} {PATH_SCOPE_NOTE}</p>
    <div className="pf-cards">
      <article className="pf-card"><span>券商快照估值</span><strong>{formatMoney(result.brokerMarketValue)}</strong><small>导入的标记市值</small></article>
      <article className="pf-card"><span>{result.modelBaselineComplete ? "模型基准理论估值" : "已定价腿的模型基准"}</span><strong>{formatMoney(result.modelBaselineValue)}</strong><small>不含与 mark 的差额</small></article>
      <article className="pf-card"><span>{result.modelScenarioComplete ? "未来情景理论估值" : "已定价腿的未来理论值"}</span><strong>{formatMoney(result.modelScenarioValue)}</strong><small>结算后的持仓理论值</small></article>
      <article className="pf-card" data-testid="scenario-increment"><span>情景增量</span><strong className={result.scenarioIncrement != null && result.scenarioIncrement < 0 ? "pf-neg" : "pf-pos"}>{result.scenarioIncrement == null ? "未计算" : formatMoney(result.scenarioIncrement)}</strong><small>{result.scenarioIncrementComplete ? "未来理论 + 结算现金 − 模型基准。不是模型减 mark。" : "已定价腿的增量。缺少 IV 或乘数的腿显示为未计算，没有被当成 0，也没有从合计里抹掉其他腿。"}</small></article>
      <article className="pf-card"><span>模型与标记价差额</span><strong>{result.modelMarkGap == null ? "未计算" : formatMoney(result.modelMarkGap)}</strong><small>不是情景利润，也不计入上面的模拟净值</small></article>
      <article className="pf-card" data-testid="historical-pnl"><span>历史浮盈亏</span><strong>{formatMoney(result.historicalUnrealized)}</strong><small>平仓也不会抹掉</small></article>
      <article className="pf-card"><span>交易成本</span><strong>{result.transactionCosts == null ? "未计算" : formatMoney(result.transactionCosts)}</strong><small>手续费 {formatMoney(result.fees)}</small></article>
      <article className="pf-card" data-testid="simulated-cash"><span>模拟现金余额</span><strong>{formatMoney(result.simulatedCash)}</strong><small>现金 {formatMoney(result.baselineCash)}，利息 {formatMoney(result.cashInterest)}，滑点 {formatMoney(result.explicitSlippage)}。不含购买力</small></article>
      <article className="pf-card"><span>{result.modelBaselineEquityComplete ? "模型基准口径" : "已定价腿的模型基准口径"}</span><strong>{formatMoney(result.modelBaselineEquity)}</strong><small>{result.modelBaselineEquityComplete ? "模型基准持仓 + 交易后现金，不含模型与标记价差额。这是理论口径，不是交易后模拟净值" : "未定价的腿没有被当成 0，所以这不是完整净值，也不含差额"}</small></article>
      <article className="pf-card"><span>{result.scenarioEquityComplete ? "情景口径" : "已定价腿的情景口径"}</span><strong>{formatMoney(result.scenarioEquity)}</strong><small>{result.scenarioEquityComplete ? "情景持仓理论值 + 模拟现金。差额没有加进来当收益。这是理论口径，不是情景模拟净值" : "未定价的腿没有被当成 0。差额没有加进来当收益"}</small></article>
      <article className="pf-card"><span>情景保证金</span><strong>未计算</strong><small>没有官方保证金预览</small></article>
    </div></details>

    <details className="pf-panel pf-advanced">
      <summary>更多价格、时间和波动率假设</summary>
      <div className="pf-presets">
        {PRESETS.map((preset) => <button type="button" key={preset.id} onClick={() => {
          if (!portfolio.snapshot) return;
          void portfolio.savePlan(applyPreset(active, preset.id, portfolio.snapshot, portfolio.planned).plan);
        }}>{preset.label}</button>)}
      </div>
      {focusedUnderlying && (() => {
        const item = focusedUnderlying;
        const assumption = active.underlyings.find((candidate) => candidate.symbol === item.symbol) ?? {
          symbol: item.symbol, targetPrice: null, priceChange: 0, dividendYield: 0, referencePrice: null, expiryPrices: {},
        };
        const write = (patch: Partial<typeof assumption>) => {
          const rest = active.underlyings.filter((candidate) => candidate.symbol !== item.symbol);
          updatePlan({ underlyings: [...rest, { ...assumption, ...patch }] });
        };
        return <div className="pf-inline" key={item.symbol}>
          <strong>{item.symbol}</strong>
          <DraftNumber label={item.assetClass === "etf" ? "ETF 自身目标价" : "目标价"} aria={`${item.symbol} 目标价`} value={assumption.targetPrice} onValue={(targetPrice) => write({ targetPrice })} />
          <DraftNumber label="涨跌幅" aria={`${item.symbol} 涨跌幅`} value={assumption.priceChange} onValue={(priceChange) => write({ priceChange, targetPrice: null })} />
          <DraftNumber label="股息率" aria={`${item.symbol} 股息率`} value={assumption.dividendYield} onValue={(dividendYield) => { if (dividendYield != null) write({ dividendYield }); }} />
          {item.baselineSpot == null && <DraftNumber label="基准价格假设" aria={`${item.symbol} 基准价格`} min={0} value={assumption.referencePrice} onValue={(referencePrice) => write({ referencePrice })} />}
          <label>目标价滑块<input aria-label={`${item.symbol} 目标价滑块`} type="range" min={0} max={200} step={1} value={assumption.targetPrice ?? item.baselineSpot ?? 0} onChange={(event) => updatePlan(setSymbolTarget(active, item.symbol, Number(event.target.value)))} /></label>
        </div>;
      })()}
      <details className="pf-advanced">
        <summary>情景日历、利率与滑点</summary>
        <div className="pf-inline">
          <label>模型基准日<input className="pf-control" aria-label="模型基准日" type="date" value={active.baselineDate} onChange={(event) => updatePlan({ baselineDate: event.target.value })} /></label>
          <label>模型基准时刻（美东）<input className="pf-control" aria-label="模型基准时刻" type="time" value={active.baselineTime} onChange={(event) => updatePlan({ baselineTime: event.target.value })} /></label>
          <label>情景日<input className="pf-control" aria-label="情景日" type="date" value={active.scenarioDate} onChange={(event) => updatePlan({ scenarioDate: event.target.value })} /></label>
          <label>情景时刻（美东）<input className="pf-control" aria-label="情景时刻" type="time" value={active.scenarioTime} onChange={(event) => updatePlan({ scenarioTime: event.target.value })} /></label>
          <DraftNumber label="利率假设" aria="利率假设" value={active.rate} onValue={(rate) => { if (rate != null) updatePlan({ rate }); }} />
          <DraftNumber label="现金利息" aria="现金利息" value={active.cashRate} onValue={(cashRate) => updatePlan({ cashRate })} />
          <DraftNumber label="滑点" aria="滑点" value={active.slippagePerShare} onValue={(slippagePerShare) => updatePlan({ slippagePerShare })} />
        </div>
        <p className="pf-note">到期判断用美东 16:00，不因浏览器时区已经换日就视为到期。模型时点是假设，不会拿来填报价时间。{CASH_INTEREST_NOTE}</p>
      </details>
    </details>

    <details className="pf-panel pf-advanced">
      <summary>交易模板与远期 Call 替代</summary>
      <p className="pf-note">交易模板只生成可编辑的腿，成交价和波动率留空。预设只改情景参数。{PATH_SCOPE_NOTE}</p>
      <div className="pf-presets">
        {TEMPLATES.map((template) => <button type="button" key={template.id} onClick={() => {
          const focus = symbol || snapshot.positions[0]?.symbol || "ALPHA";
          if (template.id === "stock-to-far-call") {
            setStockCall({ shares: null, deliverable: null, contracts: null });
            portfolio.setError("远期 Call 只替代你填写的那一部分正股。请填写减持股数、可交付股数和目标张数。未填有效报价不会执行。");
            return;
          }
          const applied = applyTemplate(snapshot, book, template.id, focus);
          void portfolio.savePlanned(applied.book);
          portfolio.setError(applied.notes.join(" "));
        }}>{template.label}</button>)}
      </div>
      <h2>远期 Call 替代部分正股</h2>
      <p className="pf-note">减持股数和目标张数都要手填。可交付股数已知时，建议张数 = 减持股数 / 可交付股数。张数乘可交付股数如果大于减持股数，会拒绝，避免把 100 股换成 100 张。成交价留空。</p>
      <div className="pf-inline">
        <DraftNumber label="减持股数" aria="减持股数" min={0} value={stockCall.shares} onValue={(shares) => setStockCall({ ...stockCall, shares })} />
        <DraftNumber label="替代可交付股数" aria="替代可交付股数" min={0} value={stockCall.deliverable} onValue={(deliverable) => setStockCall({ ...stockCall, deliverable })} />
        <DraftNumber label="目标合约张数" aria="目标合约张数" min={0} value={stockCall.contracts} onValue={(contracts) => setStockCall({ ...stockCall, contracts })} />
        <button type="button" onClick={() => {
          const focus = symbol || snapshot.positions[0]?.symbol || "ALPHA";
          const suggested = suggestReplacementContracts(stockCall.shares, stockCall.deliverable);
          const applied = applyStockToCall(snapshot, book, focus, {
            sharesToReduce: stockCall.shares,
            contracts: stockCall.contracts,
            deliverable: stockCall.deliverable,
          });
          portfolio.setError([...(suggested == null ? ["还不能给出建议张数。"] : [`按可交付股数，建议 ${suggested} 张。`]), ...applied.notes].join(" "));
          if (applied.applied) void portfolio.savePlanned(applied.book);
        }}>生成替代草稿</button>
      </div>
      <p className="pf-note">建议张数：{suggestReplacementContracts(stockCall.shares, stockCall.deliverable) ?? "空白，需要你填写可交付股数和减持股数"}</p>
    </details>

    <details className="pf-panel pf-advanced">
      <summary>高级：风险、占比、价格切片与情景矩阵</summary>
      <section>
        <h2>分标的风险</h2>
        <p className="pf-note">不同标的的 Delta 股数不能直接相加。美元风险 = Delta 等效股数 × 该标的情景价格，不是 VaR。Gamma 是 Delta 股数对 1 美元价格的变化，Theta 是每日理论金额，Vega 是每个波动率百分点的理论金额。潜在行权付款不是最大亏损，也不是保证金。</p>
        <div className="pf-table-wrap">
          <table className="pf-table">
            <thead><tr><th>标的</th><th>情景价格</th><th>拟持有股数</th><th>结算后股数</th><th>Delta 股数</th><th>美元风险</th><th>Gamma / $</th><th>Theta / 日</th><th>Vega / 点</th><th>短 Put 股数</th><th>短 Put 付款义务</th><th>短 Call 交付</th><th>覆盖</th></tr></thead>
            <tbody>
              {result.underlyings.map((item) => <tr key={item.symbol}>
                <td>{item.symbol}</td>
                <td>{formatMoney(item.scenarioSpot)}</td>
                <td>{formatQuantity(item.sharesProposed)}</td>
                <td>{formatQuantity(item.sharesFinal)}</td>
                <td>{item.deltaShares == null ? "未计算" : formatQuantity(item.deltaShares)}</td>
                <td>{item.dollarRisk == null ? "未计算" : formatMoney(item.dollarRisk)}</td>
                <td>{item.gammaPerDollar == null ? "未计算" : formatQuantity(item.gammaPerDollar)}</td>
                <td>{item.thetaPerDay == null ? "未计算" : formatMoney(item.thetaPerDay)}</td>
                <td>{item.vegaPerPoint == null ? "未计算" : formatMoney(item.vegaPerPoint)}</td>
                <td>{item.shortPutShares == null ? "未计算" : formatQuantity(item.shortPutShares)}</td>
                <td>{item.shortPutObligation == null ? "未计算" : formatMoney(item.shortPutObligation)}</td>
                <td>{item.shortCallDeliverShares == null ? "未计算" : formatQuantity(item.shortCallDeliverShares)}</td>
                <td>{item.coverage === "none" ? "无短 Call" : item.coverage === "covered" ? "覆盖" : item.coverage === "partial" ? "部分覆盖" : "裸卖"}</td>
              </tr>)}
            </tbody>
          </table>
        </div>
      </section>
      <section>
        <h2>持仓占比与盈亏贡献</h2>
        <p className="pf-note">占比的分母是券商持仓市值加现金，另一列对照券商净清算价值。情景增量是未来理论相对模型基准的变化，不是模型减标记价，也没有把待核对差额算成收益。新腿没有券商市值，占比留空。</p>
        <div className="pf-table-wrap">
          <table className="pf-table">
            <thead><tr><th>腿</th><th>券商市值</th><th>占持仓+现金</th><th>占净清算价值</th><th>情景增量</th><th>历史浮盈亏</th></tr></thead>
            <tbody>
              {holdingContributions(result).map((item) => <tr key={item.id}>
                <td>{item.label}<div>{item.symbol}</div></td>
                <td>{formatMoney(item.brokerValue)}</td>
                <td>{item.weightOfPositionsAndCash == null ? "未计入" : `${(item.weightOfPositionsAndCash * 100).toFixed(2)}%`}</td>
                <td>{item.weightOfBrokerNav == null ? "未计入" : `${(item.weightOfBrokerNav * 100).toFixed(2)}%`}</td>
                <td>{item.scenarioIncrement == null ? "未计算" : formatMoney(item.scenarioIncrement)}</td>
                <td>{item.historicalUnrealized == null ? "未知" : formatMoney(item.historicalUnrealized)}</td>
              </tr>)}
            </tbody>
          </table>
        </div>
      </section>
      <section className="pf-split">
        <div>
          <h2>价格切片</h2>
          <div className="pf-inline">
            <label>图表范围<select className="pf-control" aria-label="图表范围" value={chartScope} onChange={(event) => setChartScope(event.target.value as typeof chartScope)}>
              <option value="portfolio">全组合</option>
              <option value="underlying">当前标的</option>
              <option value="leg">单腿</option>
            </select></label>
            {chartScope === "leg" && <label>腿<select className="pf-control" aria-label="图表腿" value={scopeLegId} onChange={(event) => setScopeLegId(event.target.value)}>
              <option value="">选择</option>
              {result.legs.map((leg) => <option key={leg.id} value={leg.id}>{leg.symbol} {leg.label}</option>)}
            </select></label>}
          </div>
          <p className="pf-note">两条线都包含工作簿里的新腿。灰线只用基准波动率，蓝线保留情景波动率。其他标的保持已设假设。这不是路径比较，也不是模型减标记价。</p>
          <div style={{ width: "100%", height: 260 }}>
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={curve}>
                <CartesianGrid stroke="#1e2633" />
                <XAxis dataKey="spot" />
                <YAxis />
                <Tooltip formatter={(value) => {
                  const number = typeof value === "number" ? value : Number(value);
                  return Number.isFinite(number) ? formatMoney(number) : "未计算";
                }} />
                <Line type="monotone" dataKey="baselinePnl" name="基准 IV" stroke="#8b98a5" dot={false} connectNulls={false} />
                <Line type="monotone" dataKey="adjustedPnl" name="含情景 IV" stroke="#4ea1ff" dot={false} connectNulls={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
        <div>
          <h2>价格 × {gridMode === "iv" ? "IV" : "时间"}</h2>
          <div className="pf-actions">
            <button type="button" onClick={() => setGridMode("iv")}>价格 × IV</button>
            <button type="button" onClick={() => setGridMode("time")}>价格 × 时间</button>
          </div>
          {grid && <div className="pf-grid-scroll" role="region" aria-label="情景矩阵，可横向滚动" tabIndex={0}><table className="pf-grid">
            <thead><tr><th>价格</th>{grid.columns.map((column) => <th key={column}>{column}</th>)}</tr></thead>
            <tbody>{grid.rows.map((row) => <tr key={row[0]?.row}><td>{row[0]?.row}</td>{row.map((cell) => <td key={cell.column} title={cell.value == null ? "未计算" : formatMoney(cell.value)}>{cell.value == null ? "未计算" : formatMoney(cell.value)}</td>)}</tr>)}</tbody>
          </table></div>}
        </div>
      </section>
    </details>
  </div>;
}
