"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { emptyBook } from "@/portfolio/synthetic";
import { evaluate } from "@/portfolio/model/evaluate";
import { priceIvGrid, priceTimeGrid, spotCurve } from "@/portfolio/model/grids";
import { applyTemplate, replaceSnapshotContract, setSymbolTarget, TEMPLATES } from "@/portfolio/model/ledger";
import { applyPreset, PRESETS } from "@/portfolio/model/presets";
import { decimalDraft, directionLabel, formatMoney, formatQuantity, newId } from "@/portfolio/money";
import type { BookEdit, NewLeg, ScenarioPlan } from "@/portfolio/types";
import { IV_SOURCE_LABEL, PATH_SCOPE_NOTE } from "@/portfolio/types";
import { usePortfolio } from "./usePortfolio";

function numberOrNull(value: string): number | null {
  const draft = decimalDraft(value);
  return draft.complete ? draft.value : null;
}

function DraftNumber({ label, aria, value, onValue }: { label: string; aria: string; value: number | null | undefined; onValue: (value: number | null) => void }) {
  const [text, setText] = useState(value == null ? "" : String(value));
  const [focused, setFocused] = useState(false);
  useEffect(() => {
    if (!focused) setText(value == null ? "" : String(value));
  }, [focused, value]);
  return <label>{label}<input aria-label={aria} value={text} onFocus={() => setFocused(true)} onBlur={() => setFocused(false)} onChange={(event) => {
    const draft = decimalDraft(event.target.value);
    if (!draft.accept) return;
    setText(event.target.value);
    if (draft.complete) onValue(draft.value);
  }} /></label>;
}

export default function PlannerView() {
  const portfolio = usePortfolio();
  const { ready, ensureWorkingPlan } = portfolio;
  const [gridMode, setGridMode] = useState<"iv" | "time">("iv");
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
  const curve = useMemo(() => snapshot && active && symbol ? spotCurve(snapshot, portfolio.planned, active, symbol) : [], [active, portfolio.planned, snapshot, symbol]);
  const grid = useMemo(() => {
    if (!snapshot || !active || !symbol) return null;
    return gridMode === "iv" ? priceIvGrid(snapshot, portfolio.planned, active, symbol) : priceTimeGrid(snapshot, portfolio.planned, active, symbol);
  }, [active, gridMode, portfolio.planned, snapshot, symbol]);

  if (!portfolio.ready) return <p>正在读取本机规划…</p>;
  if (!snapshot) return <section className="pf-panel"><h2>还没有导入快照</h2><p>请先在持仓页导入快照或载入合成示例。规划器不会发明一份持仓。</p><Link href="/portfolio">返回持仓</Link></section>;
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

  function addLeg() {
    const quantityAbs = Number(draftLeg.quantity);
    const fill = numberOrNull(draftLeg.fillPrice);
    const multiplier = numberOrNull(draftLeg.multiplier);
    if (!Number.isFinite(quantityAbs) || quantityAbs === 0) {
      portfolio.setError("请填写数量。");
      return;
    }
    if (fill == null) {
      portfolio.setError("请输入模拟成交价。缺少真实报价时由你填写假设，不会虚构可成交价。");
      return;
    }
    if (draftLeg.assetClass === "option" && (multiplier == null || multiplier <= 0)) {
      portfolio.setError("新期权必须填写乘数，不会默认写成 100。");
      return;
    }
    const signed = draftLeg.side === "sell" ? -Math.abs(quantityAbs) : Math.abs(quantityAbs);
    const leg: NewLeg = {
      id: newId("leg"),
      kind: draftLeg.assetClass === "option" ? "option" : "equity",
      assetClass: draftLeg.assetClass,
      symbol: draftLeg.symbol.toUpperCase(),
      description: `${draftLeg.symbol.toUpperCase()} 模拟新腿`,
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
    portfolio.setError(null);
  }

  return <div className="pf-page">
    <section className="pf-banner">
      <div>
        <div className="pf-kicker">导入快照上的模拟方案</div>
        <h1>期权组合规划器</h1>
        <p>理论价不是成交价。预设只生成可编辑模拟方案，不填写成交价。修改这里不会覆盖原始导入快照，也没有下单或回写券商。</p>
      </div>
      <div className="pf-actions">
        <Link href="/portfolio">返回持仓</Link>
        <button type="button" onClick={() => void portfolio.restoreBaseline()}>恢复基准</button>
        <button type="button" onClick={() => void portfolio.addPlan()}>新建方案</button>
        <button type="button" onClick={() => void portfolio.copyPlan(active.id)}>复制方案</button>
        {portfolio.plans.length > 1 && <button type="button" onClick={() => void portfolio.removePlan(active.id)}>删除当前方案</button>}
      </div>
    </section>
    {portfolio.error && <div className="pf-alert" role="alert">{portfolio.error}</div>}
    {portfolio.notice && <p className="pf-note">{portfolio.notice}</p>}
    {portfolio.planned && portfolio.planned.snapshotId !== snapshot.id && <div className="pf-alert" role="alert">当前手动调仓指向另一份导入快照。恢复基准会按现在这份快照重新开始，不会改写原始快照。</div>}
    <div className="pf-inline">
      <label>情景方案
        <select aria-label="情景方案" value={active.id} onChange={(event) => void portfolio.selectPlan(event.target.value)}>
          {portfolio.plans.map((plan) => <option key={plan.id} value={plan.id}>{plan.name}</option>)}
        </select>
      </label>
      <label>方案名称
        <input aria-label="方案名称" value={active.name} onChange={(event) => updatePlan({ name: event.target.value })} />
      </label>
      <label>聚焦标的
        <select aria-label="聚焦标的" value={symbol} onChange={(event) => updatePlan({ focusedSymbol: event.target.value })}>
          {result.underlyings.map((item) => <option key={item.symbol} value={item.symbol}>{item.symbol}</option>)}
        </select>
      </label>
    </div>
    <div className="pf-presets">
      {PRESETS.map((preset) => <button type="button" key={preset.id} onClick={() => {
        if (!portfolio.snapshot) return;
        void portfolio.savePlan(applyPreset(active, preset.id, portfolio.snapshot).plan);
      }}>{preset.label}</button>)}
    </div>
    <div className="pf-presets">
      {TEMPLATES.map((template) => <button type="button" key={template.id} onClick={() => {
        const applied = applyTemplate(snapshot, book, template.id, symbol || snapshot.positions[0]?.symbol || "ALPHA");
        void portfolio.savePlanned(applied.book);
        portfolio.setError(applied.notes.join(" "));
      }}>{template.label}</button>)}
    </div>
    <p className="pf-note">交易模板只生成可编辑的腿，成交价和 IV 留空。预设只改情景参数。{PATH_SCOPE_NOTE}</p>
    <section className="pf-cards">
      <article className="pf-card"><span>券商快照估值</span><strong>{formatMoney(result.brokerMarketValue)}</strong><small>导入的标记市值</small></article>
      <article className="pf-card"><span>{result.modelBaselineComplete ? "模型基准理论估值" : "已定价腿的模型基准"}</span><strong>{formatMoney(result.modelBaselineValue)}</strong><small>不含与 mark 的差额</small></article>
      <article className="pf-card"><span>{result.modelScenarioComplete ? "未来情景理论估值" : "已定价腿的未来理论值"}</span><strong>{formatMoney(result.modelScenarioValue)}</strong><small>结算后的持仓理论值</small></article>
      <article className="pf-card" data-testid="scenario-increment"><span>情景增量</span><strong className={result.scenarioIncrement != null && result.scenarioIncrement < 0 ? "pf-neg" : "pf-pos"}>{result.scenarioIncrement == null ? "未计算" : formatMoney(result.scenarioIncrement)}</strong><small>{result.scenarioIncrementComplete ? "未来理论 + 结算现金 − 模型基准。不是模型减 mark。" : "已定价腿的增量。缺少 IV 或乘数的腿显示为未计算，没有被当成 0，也没有从合计里抹掉其他腿。"}</small></article>
      <article className="pf-card"><span>模型与标记价差额</span><strong>{result.modelMarkGap == null ? "未计算" : formatMoney(result.modelMarkGap)}</strong><small>不是情景利润</small></article>
      <article className="pf-card" data-testid="historical-pnl"><span>历史浮盈亏</span><strong>{formatMoney(result.historicalUnrealized)}</strong><small>平仓也不会抹掉</small></article>
      <article className="pf-card"><span>交易成本</span><strong>{result.transactionCosts == null ? "未计算" : formatMoney(result.transactionCosts)}</strong><small>手续费 {formatMoney(result.fees)}</small></article>
      <article className="pf-card" data-testid="simulated-cash"><span>模拟现金余额</span><strong>{formatMoney(result.simulatedCash)}</strong><small>现金 {formatMoney(result.baselineCash)}，利息 {formatMoney(result.cashInterest)}，滑点 {formatMoney(result.explicitSlippage)}。不含购买力</small></article>
      <article className="pf-card"><span>情景保证金</span><strong>未计算</strong><small>没有官方保证金预览</small></article>
    </section>
    <section className="pf-split">
      <div className="pf-panel">
        <h2>基准与拟调整</h2>
        <div className="pf-table-wrap">
          <table className="pf-table">
            <thead><tr><th>腿</th><th>基准数量</th><th>拟调整</th><th>模拟成交价</th><th>费用</th><th>乘数</th><th>标记价</th><th>模型基准</th><th>情景理论</th><th>增量</th><th>IV</th><th></th></tr></thead>
            <tbody>
              {result.legs.map((leg) => {
                const edit = editFor(leg.id, leg.quantityBaseline);
                const isNew = book.newLegs.some((item) => item.id === leg.id);
                return <tr key={leg.id}>
                  <td>{leg.label}<div>{leg.symbol} · {leg.kind === "option" ? `${leg.right === "call" ? "Call" : "Put"} ${leg.strike ?? "行权价未填"} ${leg.expiry ?? "到期未填"}` : leg.assetClass === "etf" ? "ETF 自身价格" : "股票"} · {directionLabel(leg.quantityApplied)}</div>
                    {leg.kind === "option" && !isNew && <>
                      <input aria-label={`行权价 ${leg.id}`} placeholder="行权价" defaultValue={leg.strike ?? ""} onBlur={(event) => {
                        const strike = numberOrNull(event.target.value);
                        const position = snapshot.positions.find((item) => item.id === leg.id);
                        if (strike == null || position?.kind !== "option" || strike === position.strike) return;
                        const changed = replaceSnapshotContract(book, position, { symbol: position.symbol, right: position.right, strike, expiry: position.expiry, quantity: position.quantity, quoteMultiplier: position.multiplier, deliverable: null }, edit.fillPrice, edit.fee);
                        if (!changed.applied) portfolio.setError(changed.message);
                        else { portfolio.setError(changed.message); void portfolio.savePlanned(changed.book); }
                      }} />
                      <input aria-label={`到期日 ${leg.id}`} type="date" defaultValue={leg.expiry ?? ""} onBlur={(event) => {
                        const position = snapshot.positions.find((item) => item.id === leg.id);
                        if (!event.target.value || position?.kind !== "option" || event.target.value === position.expiry) return;
                        const changed = replaceSnapshotContract(book, position, { symbol: position.symbol, right: position.right, strike: position.strike, expiry: event.target.value, quantity: position.quantity, quoteMultiplier: position.multiplier, deliverable: null }, edit.fillPrice, edit.fee);
                        if (!changed.applied) portfolio.setError(changed.message);
                        else { portfolio.setError(changed.message); void portfolio.savePlanned(changed.book); }
                      }} />
                    </>}
                    {isNew && leg.kind === "option" && <>
                      <input aria-label={`新腿行权价 ${leg.id}`} placeholder="行权价" value={book.newLegs.find((item) => item.id === leg.id)?.strike ?? ""} onChange={(event) => {
                        const current = book.newLegs.find((item) => item.id === leg.id);
                        if (current) saveNewLeg({ ...current, strike: numberOrNull(event.target.value) });
                      }} />
                      <input aria-label={`新腿到期 ${leg.id}`} type="date" value={book.newLegs.find((item) => item.id === leg.id)?.expiry ?? ""} onChange={(event) => {
                        const current = book.newLegs.find((item) => item.id === leg.id);
                        if (current) saveNewLeg({ ...current, expiry: event.target.value || null });
                      }} />
                    </>}
                    {leg.settlementNote && <div>{leg.settlementNote}</div>}</td>
                  <td>{formatQuantity(leg.quantityBaseline)}</td>
                  <td>{isNew ? <input aria-label={`数量 ${leg.id}`} value={String(book.newLegs.find((item) => item.id === leg.id)?.quantity ?? leg.quantityRequested)} onChange={(event) => {
                    const quantity = numberOrNull(event.target.value);
                    const current = book.newLegs.find((item) => item.id === leg.id);
                    if (quantity == null || !current) return;
                    saveNewLeg({ ...current, quantity });
                  }} /> : <input aria-label={`数量 ${leg.id}`} value={String(edit.quantity)} onChange={(event) => {
                    const quantity = numberOrNull(event.target.value);
                    if (quantity == null) return;
                    saveEdit({ ...edit, quantity });
                  }} />}</td>
                  <td><input aria-label={`模拟成交价 ${leg.id}`} placeholder="成交假设" value={(isNew ? book.newLegs.find((item) => item.id === leg.id)?.fillPrice : edit.fillPrice) ?? ""} onChange={(event) => {
                    const fillPrice = numberOrNull(event.target.value);
                    if (isNew) {
                      const current = book.newLegs.find((item) => item.id === leg.id);
                      if (current) saveNewLeg({ ...current, fillPrice });
                    } else saveEdit({ ...edit, fillPrice });
                  }} /></td>
                  <td><input aria-label={`费用 ${leg.id}`} value={String((isNew ? book.newLegs.find((item) => item.id === leg.id)?.fee : edit.fee) ?? 0)} onChange={(event) => {
                    const fee = numberOrNull(event.target.value);
                    if (fee == null) return;
                    if (isNew) {
                      const current = book.newLegs.find((item) => item.id === leg.id);
                      if (current) saveNewLeg({ ...current, fee });
                    } else saveEdit({ ...edit, fee });
                  }} /></td>
                  <td>{leg.kind === "option" ? <>
                    <input aria-label={`乘数 ${leg.id}`} placeholder="报价乘数" value={(isNew ? book.newLegs.find((item) => item.id === leg.id)?.multiplier : edit.multiplierOverride) ?? ""} onChange={(event) => {
                      const multiplier = numberOrNull(event.target.value);
                      if (isNew) {
                        const current = book.newLegs.find((item) => item.id === leg.id);
                        if (current) saveNewLeg({ ...current, multiplier });
                      } else saveEdit({ ...edit, multiplierOverride: multiplier });
                    }} />
                    <input aria-label={`可交付股数 ${leg.id}`} placeholder="可交付股数" value={(isNew ? book.newLegs.find((item) => item.id === leg.id)?.deliverable : edit.deliverableOverride) ?? ""} onChange={(event) => {
                      const deliverable = numberOrNull(event.target.value);
                      if (isNew) {
                        const current = book.newLegs.find((item) => item.id === leg.id);
                        if (current) saveNewLeg({ ...current, deliverable });
                      } else saveEdit({ ...edit, deliverableOverride: deliverable });
                    }} />
                  </> : "—"}<div>{leg.multiplierNote}</div></td>
                  <td>{formatMoney(leg.brokerMark)}</td>
                  <td>{leg.modelNow == null ? "未计算" : formatMoney(leg.modelNow)}</td>
                  <td>{leg.modelScenario == null ? "未计算" : formatMoney(leg.modelScenario)}</td>
                  <td>{leg.scenarioIncrement == null ? "未计算" : formatMoney(leg.scenarioIncrement)}</td>
                  <td>{leg.kind === "option" ? <>{leg.ivScenario == null ? "缺失" : `${(leg.ivScenario * 100).toFixed(1)}%`} · {IV_SOURCE_LABEL[leg.ivSource]}<input aria-label={`IV ${leg.id}`} placeholder="手动假设" value={active.legIv.find((item) => item.positionId === leg.id)?.iv ?? ""} onChange={(event) => {
                    const iv = numberOrNull(event.target.value);
                    const rest = active.legIv.filter((item) => item.positionId !== leg.id);
                    updatePlan({ legIv: iv == null ? rest : [...rest, { positionId: leg.id, iv, source: "manual_assumption" }] });
                  }} /></> : "—"}</td>
                  <td>{isNew
                    ? <button type="button" onClick={() => void portfolio.savePlanned({ ...book, newLegs: book.newLegs.filter((item) => item.id !== leg.id) })}>移除</button>
                    : <button type="button" onClick={() => saveEdit({ ...edit, quantity: 0 })}>平仓</button>}
                    {leg.kind === "option" && leg.quantityApplied < 0 && <label><input type="checkbox" checked={active.stress.some((item) => item.positionId === leg.id && item.enabled)} onChange={(event) => {
                      const rest = active.stress.filter((item) => item.positionId !== leg.id);
                      updatePlan({ stress: [...rest, { positionId: leg.id, enabled: event.target.checked }] });
                    }} /> 压力指派</label>}</td>
                </tr>;
              })}
            </tbody>
          </table>
        </div>
        {result.errors.length > 0 && <div className="pf-alert" role="alert">{result.errors.join("；")}</div>}
      </div>
      <div className="pf-stack">
        <section className="pf-panel">
          <h2>情景参数（假设）</h2>
          <div className="pf-inline">
            <label>模型基准日<input aria-label="模型基准日" type="date" value={active.baselineDate} onChange={(event) => updatePlan({ baselineDate: event.target.value })} /></label>
            <label>模型基准时刻（美东）<input aria-label="模型基准时刻" type="time" value={active.baselineTime} onChange={(event) => updatePlan({ baselineTime: event.target.value })} /></label>
            <label>情景日<input aria-label="情景日" type="date" value={active.scenarioDate} onChange={(event) => updatePlan({ scenarioDate: event.target.value })} /></label>
            <label>情景时刻（美东）<input aria-label="情景时刻" type="time" value={active.scenarioTime} onChange={(event) => updatePlan({ scenarioTime: event.target.value })} /></label>
            <DraftNumber label="利率假设" aria="利率假设" value={active.rate} onValue={(rate) => { if (rate != null) updatePlan({ rate }); }} />
            <DraftNumber label="现金利息" aria="现金利息" value={active.cashRate} onValue={(cashRate) => updatePlan({ cashRate })} />
            <DraftNumber label="滑点" aria="滑点" value={active.slippagePerShare} onValue={(slippagePerShare) => updatePlan({ slippagePerShare })} />
          </div>
          <p className="pf-note">到期判断用美东 16:00，不因浏览器时区已经换日就视为到期。模型时点是假设，不会拿来填报价时间。</p>
        </section>
        <section className="pf-panel">
          <h2>标的假设</h2>
          {result.underlyings.map((item) => {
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
              {item.baselineSpot == null && <label>基准价格假设<input aria-label={`${item.symbol} 基准价格`} value={assumption.referencePrice ?? ""} onChange={(event) => write({ referencePrice: numberOrNull(event.target.value) })} /></label>}
              <label>目标价滑块<input aria-label={`${item.symbol} 目标价滑块`} type="range" min={0} max={200} step={1} value={assumption.targetPrice ?? item.baselineSpot ?? 0} onChange={(event) => updatePlan(setSymbolTarget(active, item.symbol, Number(event.target.value)))} /></label>
              {[40, 60, 80, 112].map((price) => <button type="button" key={price} onClick={() => updatePlan(setSymbolTarget(active, item.symbol, price))}>{item.symbol} {price}</button>)}
              {result.legs.filter((leg) => leg.symbol === item.symbol && leg.expiry).map((leg) => <DraftNumber key={`${leg.id}-${leg.expiry}`} label={`到期价 ${leg.expiry}`} aria={`${item.symbol} ${leg.expiry} 到期价`} value={assumption.expiryPrices[leg.expiry ?? ""]} onValue={(price) => {
                const expiryPrices = { ...assumption.expiryPrices };
                if (!leg.expiry) return;
                if (price == null) delete expiryPrices[leg.expiry];
                else expiryPrices[leg.expiry] = price;
                write({ expiryPrices });
              }} />)}
            </div>;
          })}
          <p className="pf-note">杠杆 ETF 只认上面的自身价格，不会把指数累计涨幅乘倍数。</p>
        </section>
      </div>
    </section>
    <section className="pf-panel">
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
    <section className="pf-split">
      <div className="pf-panel">
        <h2>{symbol} 价格切片</h2>
        <p className="pf-note">曲线是情景增量，不是路径比较。其他标的保持已设假设。</p>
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
              <Line type="monotone" dataKey="baselinePnl" name="基准组合" stroke="#8b98a5" dot={false} connectNulls={false} />
              <Line type="monotone" dataKey="adjustedPnl" name="调整后" stroke="#4ea1ff" dot={false} connectNulls={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </div>
      <div className="pf-panel">
        <h2>价格 × {gridMode === "iv" ? "IV" : "时间"}</h2>
        <div className="pf-actions">
          <button type="button" onClick={() => setGridMode("iv")}>价格 × IV</button>
          <button type="button" onClick={() => setGridMode("time")}>价格 × 时间</button>
        </div>
        {grid && <table className="pf-grid">
          <thead><tr><th>价格</th>{grid.columns.map((column) => <th key={column}>{column}</th>)}</tr></thead>
          <tbody>{grid.rows.map((row) => <tr key={row[0]?.row}><td>{row[0]?.row}</td>{row.map((cell) => <td key={cell.column} title={cell.value == null ? "未计算" : formatMoney(cell.value)}>{cell.value == null ? "未计算" : formatMoney(cell.value)}</td>)}</tr>)}</tbody>
        </table>}
      </div>
    </section>
    <section className="pf-panel">
      <h2>增加腿</h2>
      <div className="pf-add">
        <label>标的<input aria-label="新腿标的" value={draftLeg.symbol} onChange={(event) => setDraftLeg({ ...draftLeg, symbol: event.target.value })} /></label>
        <label>类别<select aria-label="新腿类别" value={draftLeg.assetClass} onChange={(event) => setDraftLeg({ ...draftLeg, assetClass: event.target.value as typeof draftLeg.assetClass })}><option value="stock">股票</option><option value="etf">ETF</option><option value="option">期权</option></select></label>
        <label>方向<select aria-label="新腿方向" value={draftLeg.side} onChange={(event) => setDraftLeg({ ...draftLeg, side: event.target.value as typeof draftLeg.side })}><option value="buy">买入</option><option value="sell">卖出</option></select></label>
        <label>数量<input aria-label="新腿数量" value={draftLeg.quantity} onChange={(event) => setDraftLeg({ ...draftLeg, quantity: event.target.value })} /></label>
        <label>模拟成交价<input aria-label="新腿成交价" placeholder="必填假设" value={draftLeg.fillPrice} onChange={(event) => setDraftLeg({ ...draftLeg, fillPrice: event.target.value })} /></label>
        <label>费用<input aria-label="新腿费用" value={draftLeg.fee} onChange={(event) => setDraftLeg({ ...draftLeg, fee: event.target.value })} /></label>
        {draftLeg.assetClass === "option" && <>
          <label>Call/Put<select aria-label="新腿权利" value={draftLeg.right} onChange={(event) => setDraftLeg({ ...draftLeg, right: event.target.value as typeof draftLeg.right })}><option value="call">Call</option><option value="put">Put</option></select></label>
          <label>行权价<input aria-label="新腿行权价" value={draftLeg.strike} onChange={(event) => setDraftLeg({ ...draftLeg, strike: event.target.value })} /></label>
          <label>到期日<input aria-label="新腿到期日" type="date" value={draftLeg.expiry} onChange={(event) => setDraftLeg({ ...draftLeg, expiry: event.target.value })} /></label>
          <label>乘数<input aria-label="新腿乘数" placeholder="必填，不默认 100" value={draftLeg.multiplier} onChange={(event) => setDraftLeg({ ...draftLeg, multiplier: event.target.value })} /></label>
          <label>IV 假设<input aria-label="新腿 IV" placeholder="没有报价就手填" value={draftLeg.iv} onChange={(event) => setDraftLeg({ ...draftLeg, iv: event.target.value })} /></label>
        </>}
        <button type="button" onClick={addLeg}>加入草稿</button>
      </div>
    </section>
  </div>;
}
