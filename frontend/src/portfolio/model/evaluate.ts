import { isOptionExpired, optionExpiryInstant, parseEastern, yearFractionMs } from "../eastern";
import { reconciliationResidual, viewMultiplier } from "../money";
import type {
  BookEdit,
  ImportedSnapshot,
  IvSource,
  NewLeg,
  OptionPosition,
  PlannedBook,
  ScenarioPlan,
  UnderlyingAssumption,
} from "../types";
import { PATH_SCOPE_NOTE } from "../types";
import { intrinsicValue, priceEquityOption, type OptionPrice } from "./crr";
import { baselineIv } from "./iv";

export interface TradeResult {
  id: string;
  symbol: string;
  label: string;
  quantityBefore: number;
  quantityAfter: number;
  fillPrice: number | null;
  multiplier: number | null;
  fee: number;
  cashflow: number;
  applied: boolean;
  message: string | null;
}

export interface LegResult {
  id: string;
  symbol: string;
  label: string;
  kind: "equity" | "option";
  assetClass: "stock" | "etf" | "option";
  right: "call" | "put" | null;
  strike: number | null;
  expiry: string | null;
  quoteTime: string | null;
  multiplier: number | null;
  multiplierSource: string;
  multiplierNote: string;
  quantityBaseline: number;
  quantityRequested: number;
  quantityApplied: number;
  quantityFinal: number;
  brokerMark: number | null;
  averageCost: number | null;
  premium: number | null;
  historicalUnrealized: number | null;
  brokerValue: number | null;
  modelNow: number | null;
  modelScenario: number | null;
  modelNowValue: number | null;
  modelScenarioValue: number | null;
  scenarioIncrement: number | null;
  ivBaseline: number | null;
  ivScenario: number | null;
  ivSource: IvSource;
  ivNote: string;
  settled: boolean;
  settlementNote: string | null;
  flags: string[];
}

export interface UnderlyingRisk {
  symbol: string;
  assetClass: "stock" | "etf" | "option" | "mixed";
  baselineSpot: number | null;
  scenarioSpot: number | null;
  sharesProposed: number;
  sharesFinal: number;
  deltaShares: number | null;
  dollarRisk: number | null;
  gammaPerDollar: number | null;
  thetaPerDay: number | null;
  vegaPerPoint: number | null;
  shortPutShares: number | null;
  shortPutObligation: number | null;
  shortCallDeliverShares: number | null;
  coverage: "covered" | "partial" | "naked" | "none";
}

export interface Evaluation {
  zeroShock: boolean;
  historicalUnrealized: number | null;
  historicalComplete: boolean;
  brokerMarketValue: number | null;
  modelBaselineValue: number | null;
  modelBaselineComplete: boolean;
  modelScenarioValue: number | null;
  modelScenarioComplete: boolean;
  settlementCash: number;
  modelMarkGap: number | null;
  scenarioIncrement: number | null;
  /** 为 false 时，增量只包含已定价的腿，缺少 IV 或乘数的腿没有被当成 0。 */
  scenarioIncrementComplete: boolean;
  fees: number;
  cashInterest: number;
  explicitSlippage: number;
  slippage: number | null;
  transactionCosts: number | null;
  baselineCash: number | null;
  tradeCash: number;
  simulatedCash: number | null;
  residual: number | null;
  legs: LegResult[];
  trades: TradeResult[];
  underlyings: UnderlyingRisk[];
  combinedDeltaShares: null;
  scenarioMarginLabel: "未计算";
  assumptions: string[];
  errors: string[];
  pathNote: string;
}

interface Working {
  id: string;
  symbol: string;
  label: string;
  kind: "equity" | "option";
  assetClass: "stock" | "etf" | "option";
  right: "call" | "put" | null;
  strike: number | null;
  expiry: string | null;
  quoteTime: string | null;
  position: OptionPosition | null;
  quantityBaseline: number;
  quantityRequested: number;
  quantityApplied: number;
  multiplier: number | null;
  deliverable: number | null;
  multiplierSource: string;
  multiplierNote: string;
  deliveryNote: string;
  fill: number | null;
  fee: number;
  brokerMark: number | null;
  averageCost: number | null;
  premium: number | null;
  historicalUnrealized: number | null;
  brokerValue: number | null;
  manualIv: number | null;
  blocked: string | null;
}

function assumptionFor(plan: ScenarioPlan, symbol: string): UnderlyingAssumption | undefined {
  return plan.underlyings.find((item) => item.symbol === symbol);
}

function equityMark(snapshot: ImportedSnapshot, symbol: string): number | null {
  const equity = snapshot.positions.find((position) => position.kind === "equity" && position.symbol === symbol && position.mark != null);
  return equity?.mark ?? null;
}

function equityQuote(snapshot: ImportedSnapshot, symbol: string): string | null {
  const equity = snapshot.positions.find((position) => position.kind === "equity" && position.symbol === symbol);
  return equity?.quoteTime ?? null;
}

export function linearPriceAt(atMs: number, startMs: number, startPrice: number, endMs: number, endPrice: number): number | null {
  if (!Number.isFinite(startPrice) || !Number.isFinite(endPrice) || !Number.isFinite(atMs)) return null;
  if (endMs === startMs) return startPrice;
  const weight = (atMs - startMs) / (endMs - startMs);
  if (!Number.isFinite(weight)) return null;
  if (weight <= 0) return startPrice;
  if (weight >= 1) return endPrice;
  return startPrice + (endPrice - startPrice) * weight;
}

function optionFromNew(leg: NewLeg): OptionPosition | null {
  if (leg.kind !== "option" || leg.right == null || leg.strike == null || leg.expiry == null) return null;
  return {
    id: leg.id,
    symbol: leg.symbol,
    description: leg.description,
    currency: "USD",
    quantity: leg.quantity,
    averageCost: leg.fillPrice,
    mark: null,
    marketValue: null,
    unrealizedPnl: null,
    quoteTime: null,
    kind: "option",
    right: leg.right,
    strike: leg.strike,
    expiry: leg.expiry,
    multiplier: leg.multiplier,
    multiplierSource: leg.multiplier == null ? "missing" : "snapshot",
    premium: leg.fillPrice,
    iv: null,
    ivSource: "unavailable",
  };
}

function settlementPackage(working: Working, note: string): { shares: number; cash: number; note: string } {
  const quote = working.multiplier ?? 0;
  const deliver = working.deliverable ?? quote;
  const shares = working.right === "call" ? working.quantityApplied * deliver : -working.quantityApplied * deliver;
  const cash = working.right === "call" ? -working.strike! * shares : working.strike! * -shares;
  const limit = working.deliverable == null
    ? "可交付股数未单列，交割暂按报价乘数，这是假设，不是标准合约。"
    : working.deliverable !== quote
      ? "非标准交付：权利金按报价乘数，交割按可交付股数。不是调整合约的官方估值。"
      : "";
  return { shares, cash, note: `${note}${limit}` };
}

function deliverableOf(explicit: number | null | undefined, extra: Record<string, unknown> | undefined): number | null {
  if (explicit != null && explicit > 0) return explicit;
  const raw = extra?.deliverable;
  return typeof raw === "number" && Number.isFinite(raw) && raw > 0 ? raw : null;
}

function pushWorking(list: Working[], working: Working) {
  list.push(working);
}

function buildWorkings(snapshot: ImportedSnapshot, book: PlannedBook | null, errors: string[]): { workings: Working[]; trades: TradeResult[] } {
  const workings: Working[] = [];
  const trades: TradeResult[] = [];
  const edits = new Map<string, BookEdit>((book?.edits ?? []).map((edit) => [edit.positionId, edit]));
  for (const position of snapshot.positions) {
    if (position.kind !== "equity" && position.kind !== "option") continue;
    const edit = edits.get(position.id);
    const multiplier = position.kind === "option"
      ? viewMultiplier(position, edit?.multiplierOverride ?? null)
      : { value: 1, source: "snapshot" as const, note: "正股按股数，不使用合约乘数" };
    const requested = edit ? edit.quantity : position.quantity;
    let applied = position.quantity;
    let blocked: string | null = null;
    const fill = edit?.fillPrice ?? null;
    const fee = edit?.fee ?? 0;
    if (requested !== position.quantity) {
      if (fill == null) blocked = "未输入模拟成交价，调仓未执行。不会虚构可成交价。";
      else if (multiplier.value == null) blocked = "乘数缺失，调仓未执行。不会把乘数写成 100。";
      else if (!Number.isFinite(fee) || fee < 0) blocked = "费用无效，调仓未执行。";
      else applied = requested;
    }
    if (blocked) errors.push(`${position.symbol} ${position.description}：${blocked}`);
    pushWorking(workings, {
      id: position.id,
      symbol: position.symbol,
      label: position.description,
      kind: position.kind,
      assetClass: position.kind === "equity" ? position.assetClass : "option",
      right: position.kind === "option" ? position.right : null,
      strike: position.kind === "option" ? position.strike : null,
      expiry: position.kind === "option" ? position.expiry : null,
      quoteTime: position.quoteTime,
      position: position.kind === "option" ? position : null,
      quantityBaseline: position.quantity,
      quantityRequested: requested,
      quantityApplied: applied,
      multiplier: multiplier.value,
      deliverable: deliverableOf(edit?.deliverableOverride, position.extra),
      multiplierSource: multiplier.source,
      multiplierNote: multiplier.note,
      deliveryNote: "",
      fill: requested === position.quantity ? null : fill,
      fee: applied === position.quantity ? 0 : fee,
      brokerMark: position.mark,
      averageCost: position.averageCost,
      premium: position.kind === "option" ? position.premium : null,
      historicalUnrealized: position.unrealizedPnl,
      brokerValue: position.marketValue,
      manualIv: null,
      blocked,
    });
    if (requested !== position.quantity) {
      const cashflow = applied !== position.quantity && fill != null && multiplier.value != null
        ? -fill * (applied - position.quantity) * multiplier.value - fee
        : 0;
      trades.push({
        id: position.id,
        symbol: position.symbol,
        label: position.description,
        quantityBefore: position.quantity,
        quantityAfter: applied,
        fillPrice: fill,
        multiplier: multiplier.value,
        fee: applied === position.quantity ? 0 : fee,
        cashflow,
        applied: applied !== position.quantity,
        message: blocked,
      });
    }
  }
  for (const leg of book?.newLegs ?? []) {
    const multiplier = leg.kind === "equity" ? 1 : leg.multiplier;
    let applied = 0;
    let blocked: string | null = null;
    if (leg.fillPrice == null) blocked = "未输入模拟成交价。不会虚构可成交价。";
    else if (leg.kind === "option" && (multiplier == null || multiplier <= 0)) blocked = "新期权必须填写乘数，不会默认 100。";
    else if (leg.kind === "option" && (leg.right == null || leg.strike == null || leg.expiry == null)) blocked = "新期权缺少方向、行权价或到期日。";
    else if (!Number.isFinite(leg.fee) || leg.fee < 0) blocked = "费用无效。";
    else applied = leg.quantity;
    if (blocked) errors.push(`${leg.symbol} 新腿：${blocked}`);
    const synthetic = optionFromNew(leg);
    pushWorking(workings, {
      id: leg.id,
      symbol: leg.symbol,
      label: leg.description || `${leg.symbol} 新腿`,
      kind: leg.kind,
      assetClass: leg.assetClass,
      right: leg.right,
      strike: leg.strike,
      expiry: leg.expiry,
      quoteTime: null,
      position: synthetic,
      quantityBaseline: 0,
      quantityRequested: leg.quantity,
      quantityApplied: applied,
      multiplier,
      deliverable: leg.deliverable ?? null,
      multiplierSource: leg.kind === "option" ? (multiplier == null ? "missing" : "user") : "user",
      multiplierNote: leg.kind === "option" ? (multiplier == null ? "乘数缺失。不会默认写成 100。" : "用户输入的报价乘数") : "正股按股数",
      deliveryNote: "",
      fill: leg.fillPrice,
      fee: applied === 0 ? 0 : leg.fee,
      brokerMark: null,
      averageCost: leg.fillPrice,
      premium: leg.kind === "option" ? leg.fillPrice : null,
      historicalUnrealized: null,
      brokerValue: null,
      manualIv: leg.iv,
      blocked,
    });
    trades.push({
      id: leg.id,
      symbol: leg.symbol,
      label: leg.description || `${leg.symbol} 新腿`,
      quantityBefore: 0,
      quantityAfter: applied,
      fillPrice: leg.fillPrice,
      multiplier,
      fee: applied === 0 ? 0 : leg.fee,
      cashflow: applied !== 0 && leg.fillPrice != null && multiplier != null ? -leg.fillPrice * applied * multiplier - leg.fee : 0,
      applied: applied !== 0,
      message: blocked,
    });
  }
  return { workings, trades };
}

interface PricedLeg {
  perShareNow: number | null;
  perShareScenario: number | null;
  now: OptionPrice | null;
  scenario: OptionPrice | null;
  ivBaseline: number | null;
  ivScenario: number | null;
  ivSource: IvSource;
  ivNote: string;
  flags: string[];
}

function priceLeg(
  working: Working,
  spotNow: number | null,
  spotScenario: number | null,
  timeNow: number,
  timeScenario: number,
  rate: number,
  dividend: number,
  ivBase: number | null,
  ivScenario: number | null,
  ivSource: IvSource,
  ivNote: string,
): PricedLeg {
  if (working.kind === "equity") {
    return {
      perShareNow: spotNow,
      perShareScenario: spotScenario,
      now: null,
      scenario: null,
      ivBaseline: null,
      ivScenario: null,
      ivSource: "unavailable",
      ivNote: "",
      flags: [],
    };
  }
  const flags: string[] = [];
  const priceAt = (spot: number | null, time: number, iv: number | null): OptionPrice | null => {
    if (working.right == null || working.strike == null || spot == null) return null;
    if (time <= 1e-8) {
      return priceEquityOption({
        right: working.right,
        spot,
        strike: working.strike,
        rate,
        dividendYield: dividend,
        volatility: 0,
        timeYears: 0,
      });
    }
    if (iv == null) return null;
    const priced = priceEquityOption({
      right: working.right,
      spot,
      strike: working.strike,
      rate,
      dividendYield: dividend,
      volatility: iv,
      timeYears: time,
    });
    flags.push(...priced.flags);
    return priced;
  };
  const now = priceAt(spotNow, timeNow, ivBase);
  const scenario = priceAt(spotScenario, timeScenario, ivScenario);
  return {
    perShareNow: now?.price ?? null,
    perShareScenario: scenario?.price ?? null,
    now,
    scenario,
    ivBaseline: timeNow <= 1e-8 ? null : ivBase,
    ivScenario: timeScenario <= 1e-8 ? null : ivScenario,
    ivSource,
    ivNote,
    flags,
  };
}

export function evaluate(snapshot: ImportedSnapshot, book: PlannedBook | null, plan: ScenarioPlan): Evaluation {
  const errors: string[] = [];
  const assumptions = [
    "利率、股息率、目标价、涨跌幅、手动 IV 和模型时点都是假设。",
    "模型理论价不是成交价，也不是券商 mark。",
    "情景增量 = 未来情景理论估值 + 结算现金 − 模型基准理论估值。模型与 mark 的差额单独列出，不算情景利润。",
    "购买力、可用资金、剩余流动性不进入模拟现金。待核对差额不是可交易资金。",
    "不同标的的 Delta 股数不能直接相加。",
    "没有官方保证金预览，情景保证金未计算。潜在行权付款不是最大亏损，也不是保证金。",
    "杠杆 ETF 只使用你为该 ETF 填写的自身价格，不会把指数涨幅乘杠杆倍数。",
    PATH_SCOPE_NOTE,
    "压力指派只结算被点名的空头短腿，不会自动行权其他腿，也不是指派概率。",
  ];
  const residualView = reconciliationResidual(snapshot);
  const start = parseEastern(plan.baselineDate, plan.baselineTime);
  const end = parseEastern(plan.scenarioDate, plan.scenarioTime);
  if (start == null || end == null) errors.push("模型基准时点或情景时点无效。时间按美东墙上时钟解释。");
  const { workings, trades } = buildWorkings(snapshot, book, errors);
  const symbols = Array.from(new Set(workings.map((working) => working.symbol)));
  const spotNow = new Map<string, number | null>();
  const spotScenario = new Map<string, number | null>();
  for (const symbol of symbols) {
    const assumption = assumptionFor(plan, symbol);
    const base = equityMark(snapshot, symbol) ?? assumption?.referencePrice ?? null;
    let next = base;
    if (assumption?.targetPrice != null) next = assumption.targetPrice;
    else if (assumption?.priceChange != null && base != null) next = base * (1 + assumption.priceChange);
    spotNow.set(symbol, base);
    spotScenario.set(symbol, next);
    if (base == null) errors.push(`${symbol} 没有基准价格。可在方案里填写基准价格假设；不会用指数涨幅代替。`);
  }

  const ivResolved = new Map<string, { base: number | null; scenario: number | null; source: IvSource; note: string }>();
  let zeroShock = start != null && end != null && start === end;
  for (const symbol of symbols) {
    if (spotNow.get(symbol) !== spotScenario.get(symbol)) zeroShock = false;
  }
  for (const working of workings) {
    if (working.kind !== "option" || working.expiry == null || working.right == null || working.strike == null) continue;
    const expiry = optionExpiryInstant(working.expiry);
    const timeNow = start == null || expiry == null ? 0 : yearFractionMs(start, expiry);
    const dividend = assumptionFor(plan, working.symbol)?.dividendYield ?? 0;
    const manual = plan.legIv.find((item) => item.positionId === working.id && item.source === "manual_assumption")?.iv ?? working.manualIv;
    const resolved = baselineIv({
      position: working.position,
      manualIv: manual,
      spot: spotNow.get(working.symbol) ?? null,
      rate: plan.rate,
      dividendYield: dividend,
      timeYears: Math.max(0, timeNow),
      spotQuoteTime: equityQuote(snapshot, working.symbol),
    });
    const scenarioOverride = plan.legIv.find((item) => item.positionId === working.id && item.source === "manual_assumption" && item.iv != null)?.iv ?? null;
    const scenarioIv = scenarioOverride ?? resolved.iv;
    const source: IvSource = scenarioOverride != null ? "manual_assumption" : resolved.source;
    ivResolved.set(working.id, {
      base: resolved.iv,
      scenario: scenarioIv,
      source,
      note: scenarioOverride != null ? "手动假设" : resolved.note,
    });
    if (resolved.iv !== scenarioIv) zeroShock = false;
  }
  const stressIds = new Set(plan.stress.filter((item) => item.enabled).map((item) => item.positionId));
  if (start != null && end != null) {
    for (const working of workings) {
      if (!stressIds.has(working.id) || working.quantityApplied >= 0 || working.expiry == null) continue;
      if (!isOptionExpired(working.expiry, end)) zeroShock = false;
    }
  }

  const settlements = new Map<string, { shares: number; cash: number; note: string }>();
  if (!zeroShock && start != null && end != null) {
    for (const working of workings) {
      if (working.kind !== "option" || working.expiry == null || working.right == null || working.strike == null) continue;
      if (working.quantityApplied === 0 || working.multiplier == null) continue;
      const expired = isOptionExpired(working.expiry, end);
      const stressed = stressIds.has(working.id) && working.quantityApplied < 0 && !expired;
      if (!expired && !stressed) continue;
      const assumption = assumptionFor(plan, working.symbol);
      const explicit = assumption?.expiryPrices[working.expiry];
      const base = spotNow.get(working.symbol) ?? null;
      const target = spotScenario.get(working.symbol) ?? null;
      const expiryMs = optionExpiryInstant(working.expiry);
      const expirySpot = explicit ?? (expiryMs != null && base != null && target != null ? linearPriceAt(expiryMs, start, base, end, target) : null);
      if (stressed) {
        settlements.set(working.id, settlementPackage(working, "压力事件：按行权价强制结算该空头腿。这不是指派概率，也不会自动行权其他腿。"));
        continue;
      }
      if (expirySpot == null) {
        errors.push(`${working.symbol} ${working.expiry} 跨越到期，但没有结算价，腿仍保留，未做交割。`);
        continue;
      }
      const intrinsic = intrinsicValue(working.right, expirySpot, working.strike);
      if (intrinsic <= 0) {
        settlements.set(working.id, { shares: 0, cash: 0, note: `到期价 ${expirySpot.toFixed(4)}，虚值到期，结算为现金 0、股票 0。` });
        continue;
      }
      settlements.set(working.id, settlementPackage(working, `美东到期时点结算，到期价 ${expirySpot.toFixed(4)}，内在价值 ${intrinsic.toFixed(4)}。交割进入股票和现金。`));
    }
  }

  const sharesFromSettlement = new Map<string, number>();
  let settlementCash = 0;
  for (const entry of Array.from(settlements.entries())) {
    const id = entry[0];
    const settlement = entry[1];
    const working = workings.find((item) => item.id === id);
    if (!working) continue;
    sharesFromSettlement.set(working.symbol, (sharesFromSettlement.get(working.symbol) ?? 0) + settlement.shares);
    settlementCash += settlement.cash;
  }

  const legs: LegResult[] = [];
  let modelBaseline = 0;
  let modelScenario = 0;
  let baselineComplete = true;
  let scenarioComplete = true;
  let increment = 0;
  let incrementComplete = true;
  let gap = 0;
  let gapComplete = true;
  let slippage = 0;
  let slippageComplete = true;
  for (const working of workings) {
    const baseSpot = spotNow.get(working.symbol) ?? null;
    const nextSpot = zeroShock ? baseSpot : spotScenario.get(working.symbol) ?? null;
    const expiry = working.expiry == null ? null : optionExpiryInstant(working.expiry);
    const timeNow = start != null && expiry != null ? Math.max(0, yearFractionMs(start, expiry)) : 0;
    const timeScenario = zeroShock || end == null || expiry == null ? timeNow : Math.max(0, yearFractionMs(end, expiry));
    const dividend = assumptionFor(plan, working.symbol)?.dividendYield ?? 0;
    const iv = ivResolved.get(working.id) ?? { base: null, scenario: null, source: "unavailable" as IvSource, note: "" };
    const scenarioIv = zeroShock ? iv.base : iv.scenario;
    const priced = priceLeg(working, baseSpot, nextSpot, timeNow, zeroShock ? timeNow : timeScenario, plan.rate, dividend, iv.base, scenarioIv, iv.source, iv.note);
    const settlement = settlements.get(working.id);
    const quantityFinal = settlement ? 0 : working.quantityApplied;
    const modelNowValue = priced.perShareNow == null || working.multiplier == null ? null : priced.perShareNow * working.multiplier * working.quantityApplied;
    let modelScenarioValue: number | null;
    if (settlement) modelScenarioValue = 0;
    else if (priced.perShareScenario == null || working.multiplier == null) modelScenarioValue = null;
    else modelScenarioValue = priced.perShareScenario * working.multiplier * quantityFinal;
    if (working.quantityApplied !== 0 && modelNowValue == null) baselineComplete = false;
    if (modelScenarioValue == null && !settlement && working.quantityApplied !== 0) scenarioComplete = false;
    if (modelNowValue != null) modelBaseline += modelNowValue;
    if (settlement) {
      if (nextSpot == null) scenarioComplete = false;
      else modelScenario += settlement.shares * nextSpot;
    } else if (modelScenarioValue != null) modelScenario += modelScenarioValue;
    else if (working.quantityApplied !== 0) scenarioComplete = false;

    const unchangedLeg = baseSpot === nextSpot
      && Math.abs(timeNow - timeScenario) < 1e-12
      && iv.base === scenarioIv
      && !settlement;
    let legIncrement: number | null = 0;
    if (zeroShock || unchangedLeg) legIncrement = 0;
    else if (working.kind === "equity") {
      if (baseSpot == null || nextSpot == null) legIncrement = null;
      else legIncrement = (nextSpot - baseSpot) * working.quantityApplied;
    } else if (modelNowValue == null || working.multiplier == null) legIncrement = null;
    else if (settlement) {
      if (nextSpot == null) legIncrement = null;
      else legIncrement = settlement.cash + settlement.shares * nextSpot - modelNowValue;
    } else if (modelScenarioValue == null) legIncrement = null;
    else legIncrement = modelScenarioValue - modelNowValue;
    if (legIncrement == null) incrementComplete = false;
    else increment += legIncrement;

    if (working.position && working.brokerValue != null && working.quantityBaseline !== 0 && priced.perShareNow != null && working.multiplier != null) {
      gap += working.brokerValue - priced.perShareNow * working.multiplier * working.quantityBaseline;
    } else if (working.position && working.quantityBaseline !== 0 && (working.brokerMark != null || working.brokerValue != null)) {
      if (priced.perShareNow == null || working.multiplier == null) gapComplete = false;
    }
    if (working.quantityApplied !== working.quantityBaseline && working.fill != null && working.multiplier != null) {
      if (priced.perShareNow == null) slippageComplete = false;
      else slippage += (working.fill - priced.perShareNow) * (working.quantityApplied - working.quantityBaseline) * working.multiplier;
    }

    legs.push({
      id: working.id,
      symbol: working.symbol,
      label: working.label,
      kind: working.kind,
      assetClass: working.assetClass,
      right: working.right,
      strike: working.strike,
      expiry: working.expiry,
      quoteTime: working.quoteTime,
      multiplier: working.multiplier,
      multiplierSource: working.multiplierSource,
      multiplierNote: working.multiplierNote,
      quantityBaseline: working.quantityBaseline,
      quantityRequested: working.quantityRequested,
      quantityApplied: working.quantityApplied,
      quantityFinal,
      brokerMark: working.brokerMark,
      averageCost: working.averageCost,
      premium: working.premium,
      historicalUnrealized: working.historicalUnrealized,
      brokerValue: working.brokerValue,
      modelNow: priced.perShareNow,
      modelScenario: settlement ? 0 : priced.perShareScenario,
      modelNowValue,
      modelScenarioValue,
      scenarioIncrement: legIncrement,
      ivBaseline: priced.ivBaseline,
      ivScenario: priced.ivScenario,
      ivSource: priced.ivSource,
      ivNote: priced.ivNote,
      settled: Boolean(settlement),
      settlementNote: settlement?.note ?? null,
      flags: Array.from(new Set(priced.flags)),
    });
  }

  const underlyings: UnderlyingRisk[] = symbols.map((symbol) => {
    const related = legs.filter((leg) => leg.symbol === symbol);
    const classes = new Set(related.map((leg) => leg.assetClass));
    const assetClass = classes.size === 1 ? Array.from(classes)[0] : "mixed";
    const sharesProposed = related.filter((leg) => leg.kind === "equity").reduce((sum, leg) => sum + leg.quantityApplied, 0);
    const sharesFinal = sharesProposed + (sharesFromSettlement.get(symbol) ?? 0);
    let shortPutShares = 0;
    let shortPutObligation = 0;
    let shortCallDeliver = 0;
    let obligationComplete = true;
    for (const leg of related) {
      if (leg.kind !== "option" || leg.quantityApplied >= 0 || leg.multiplier == null || leg.strike == null) {
        if (leg.kind === "option" && leg.quantityApplied < 0 && leg.multiplier == null) obligationComplete = false;
        continue;
      }
      const deliver = workings.find((item) => item.id === leg.id)?.deliverable ?? leg.multiplier;
      const contracts = -leg.quantityApplied;
      if (leg.right === "put") {
        shortPutShares += contracts * deliver;
        shortPutObligation += contracts * deliver * leg.strike;
      }
      if (leg.right === "call") shortCallDeliver += contracts * deliver;
    }
    let delta = sharesFinal;
    let gamma = 0;
    let theta = 0;
    let vega = 0;
    let greeksComplete = true;
    for (const leg of related) {
      if (leg.kind !== "option" || leg.quantityFinal === 0 || leg.multiplier == null) continue;
      const working = workings.find((item) => item.id === leg.id);
      const expiry = working?.expiry == null ? null : optionExpiryInstant(working.expiry);
      const time = zeroShock || end == null || expiry == null ? (start != null && expiry != null ? Math.max(0, yearFractionMs(start, expiry)) : 0) : Math.max(0, yearFractionMs(end, expiry));
      const iv = zeroShock ? leg.ivBaseline : leg.ivScenario;
      const spot = zeroShock ? spotNow.get(symbol) ?? null : spotScenario.get(symbol) ?? null;
      if (working?.right == null || working.strike == null || spot == null || (time > 1e-8 && iv == null)) {
        greeksComplete = false;
        continue;
      }
      const priced = priceEquityOption({
        right: working.right,
        spot,
        strike: working.strike,
        rate: plan.rate,
        dividendYield: assumptionFor(plan, symbol)?.dividendYield ?? 0,
        volatility: iv ?? 0,
        timeYears: time,
      });
      delta += priced.delta * leg.multiplier * leg.quantityFinal;
      gamma += priced.gamma * leg.multiplier * leg.quantityFinal;
      theta += (priced.thetaPerYear / 365) * leg.multiplier * leg.quantityFinal;
      vega += (priced.vegaPerVol / 100) * leg.multiplier * leg.quantityFinal;
    }
    const scenarioSpot = zeroShock ? spotNow.get(symbol) ?? null : spotScenario.get(symbol) ?? null;
    const coverage = shortCallDeliver === 0 ? "none" : sharesProposed >= shortCallDeliver - 1e-9 ? "covered" : sharesProposed > 0 ? "partial" : "naked";
    return {
      symbol,
      assetClass,
      baselineSpot: spotNow.get(symbol) ?? null,
      scenarioSpot,
      sharesProposed,
      sharesFinal,
      deltaShares: greeksComplete ? delta : null,
      dollarRisk: greeksComplete && scenarioSpot != null ? delta * scenarioSpot : null,
      gammaPerDollar: greeksComplete ? gamma : null,
      thetaPerDay: greeksComplete ? theta : null,
      vegaPerPoint: greeksComplete ? vega : null,
      shortPutShares: obligationComplete ? shortPutShares : null,
      shortPutObligation: obligationComplete ? shortPutObligation : null,
      shortCallDeliverShares: obligationComplete ? shortCallDeliver : null,
      coverage,
    };
  });

  let historical = 0;
  let historicalComplete = true;
  for (const position of snapshot.positions) {
    if (position.unrealizedPnl == null) historicalComplete = false;
    else historical += position.unrealizedPnl;
  }
  const fees = trades.reduce((sum, trade) => sum + (trade.applied ? trade.fee : 0), 0);
  const tradeCash = trades.reduce((sum, trade) => sum + trade.cashflow, 0);
  const explicitSlippage = (plan.slippagePerShare ?? 0) * trades.reduce((sum, trade) => {
    if (!trade.applied || trade.multiplier == null) return sum;
    return sum + Math.abs(trade.quantityAfter - trade.quantityBefore) * trade.multiplier;
  }, 0);
  const baselineCash = snapshot.account.cash;
  const horizon = start != null && end != null ? Math.max(0, yearFractionMs(start, end)) : 0;
  const cashInterest = baselineCash != null && plan.cashRate != null ? baselineCash * plan.cashRate * horizon : 0;
  const simulatedCash = baselineCash == null ? null : baselineCash + tradeCash + settlementCash + cashInterest - explicitSlippage;
  const scenarioIncrement = zeroShock ? 0 : increment;
  return {
    zeroShock,
    historicalUnrealized: historical,
    historicalComplete,
    brokerMarketValue: residualView.positionValue,
    modelBaselineValue: modelBaseline,
    modelBaselineComplete: baselineComplete,
    modelScenarioValue: modelScenario,
    modelScenarioComplete: scenarioComplete,
    settlementCash,
    modelMarkGap: gapComplete ? gap : null,
    scenarioIncrement,
    scenarioIncrementComplete: zeroShock || incrementComplete,
    fees,
    cashInterest,
    explicitSlippage,
    slippage: slippageComplete ? slippage : null,
    transactionCosts: slippageComplete ? fees + slippage + explicitSlippage : null,
    baselineCash,
    tradeCash,
    simulatedCash,
    residual: residualView.residual,
    legs,
    trades,
    underlyings,
    combinedDeltaShares: null,
    scenarioMarginLabel: "未计算",
    assumptions,
    errors,
    pathNote: PATH_SCOPE_NOTE,
  };
}

export function positionSpot(snapshot: ImportedSnapshot, plan: ScenarioPlan, symbol: string): number | null {
  return equityMark(snapshot, symbol) ?? assumptionFor(plan, symbol)?.referencePrice ?? null;
}
