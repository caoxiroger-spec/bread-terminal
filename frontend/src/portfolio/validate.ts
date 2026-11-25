import { isEasternTime, isIsoDate } from "./eastern";
import { parsePreserving } from "./jsonPreserve";
import { asFinite } from "./money";
import type {
  JsonValue,
  AccountSnapshot,
  BookEdit,
  EquityPosition,
  ImportedSnapshot,
  IvSource,
  LegIvAssumption,
  NewLeg,
  OptionPosition,
  PlannedBook,
  PlannerBundle,
  Position,
  ScenarioPlan,
  StressAssignment,
  UnderlyingAssumption,
} from "./types";
import { PORTFOLIO_SCHEMA_VERSION } from "./types";

export type Validation<T> = { ok: true; value: T } | { ok: false; errors: string[] };

const IV_SOURCES: readonly IvSource[] = ["broker", "inferred", "manual_assumption", "unavailable"];

function fail(errors: string[]): Validation<never> {
  return { ok: false, errors };
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function numericString(value: string): number | null {
  const trimmed = value.trim();
  if (!/^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$/.test(trimmed)) return null;
  const parsed = Number(trimmed);
  return Number.isFinite(parsed) ? parsed : null;
}

function nullableNumber(
  value: unknown,
  label: string,
  errors: string[],
  warnings: string[] = [],
  literals?: Record<string, string>,
  field?: string,
  unparsed?: Record<string, string>,
): number | null {
  if (value == null || value === "") return null;
  if (typeof value === "number") {
    if (!Number.isFinite(value)) {
      errors.push(`${label} 必须是有限数字、数字字符串或空值`);
      return null;
    }
    return value;
  }
  if (typeof value === "string") {
    const parsed = numericString(value);
    if (parsed != null) {
      if (literals && field) literals[field] = value;
      return parsed;
    }
    if (unparsed && field) unparsed[field] = value;
    warnings.push(`${label} 原文 ${JSON.stringify(value)} 不是数字，已保留，没有改成 0，也没有丢弃。`);
    return null;
  }
  errors.push(`${label} 必须是有限数字、数字字符串或空值`);
  return null;
}

function exactString(value: unknown, label: string, errors: string[]): string {
  if (typeof value !== "string" || value.trim() === "") {
    errors.push(`${label} 不能为空`);
    return "";
  }
  return value;
}

function requiredString(value: unknown, label: string, errors: string[]): string {
  if (typeof value !== "string" || value.trim() === "") {
    errors.push(`${label} 不能为空`);
    return "";
  }
  return value.trim();
}

function nullableString(value: unknown, label: string, errors: string[]): string | null {
  if (value == null || value === "") return null;
  if (typeof value !== "string") {
    errors.push(`${label} 必须是文本或空值`);
    return null;
  }
  return value;
}

function ivSource(value: unknown, label: string, errors: string[]): IvSource {
  if (typeof value === "string" && IV_SOURCES.includes(value as IvSource)) return value as IvSource;
  errors.push(`${label} 的 IV 来源无效`);
  return "unavailable";
}

const ACCOUNT_FIELDS = [
  "capturedAt", "source", "currency", "netLiquidation", "cash", "buyingPower", "availableFunds",
  "excessLiquidity", "margin", "equityWithLoanValue", "grossPositionValue", "initialMargin",
  "maintenanceMargin", "dividends", "leverage",
] as const;

function jsonRecord(value: JsonValue | undefined): Record<string, JsonValue> | null {
  return isRecord(value) ? value as Record<string, JsonValue> : null;
}

function literalsUnder(literals: Record<string, string>, prefix: string): Record<string, string> {
  const result: Record<string, string> = {};
  const head = `${prefix}.`;
  for (const [path, literal] of Object.entries(literals)) {
    if (path.startsWith(head)) result[path.slice(head.length)] = literal;
  }
  return result;
}

function extraFields(raw: Record<string, JsonValue>, known: readonly string[]): Record<string, JsonValue> {
  const extra: Record<string, JsonValue> = {};
  for (const [key, value] of Object.entries(raw)) {
    if (!known.includes(key)) extra[key] = value;
  }
  return extra;
}

function readAccount(raw: JsonValue | undefined, literals: Record<string, string>, errors: string[], warnings: string[]): AccountSnapshot {
  const record = jsonRecord(raw);
  if (!record) {
    errors.push("账户摘要缺失");
    return {
      capturedAt: null, source: "", currency: "", netLiquidation: null, cash: null, buyingPower: null,
      availableFunds: null, excessLiquidity: null, margin: null, equityWithLoanValue: null,
      grossPositionValue: null, initialMargin: null, maintenanceMargin: null, dividends: null,
      leverage: null, extra: {}, numberLiterals: {}, unparsed: {},
    };
  }
  const numberLiterals = literalsUnder(literals, "account");
  const unparsed: Record<string, string> = {};
  const num = (field: string, label: string) => nullableNumber(record[field], label, errors, warnings, numberLiterals, field, unparsed);
  return {
    capturedAt: nullableString(record.capturedAt, "读取时间", errors),
    source: exactString(record.source, "来源", errors),
    currency: exactString(record.currency, "币种", errors),
    netLiquidation: num("netLiquidation", "账户净值"),
    cash: num("cash", "现金余额"),
    buyingPower: num("buyingPower", "购买力"),
    availableFunds: num("availableFunds", "可用资金"),
    excessLiquidity: num("excessLiquidity", "剩余流动性"),
    margin: num("margin", "保证金快照"),
    equityWithLoanValue: num("equityWithLoanValue", "含贷款权益"),
    grossPositionValue: num("grossPositionValue", "持仓总市值"),
    initialMargin: num("initialMargin", "初始保证金"),
    maintenanceMargin: num("maintenanceMargin", "维持保证金"),
    dividends: num("dividends", "股息"),
    leverage: num("leverage", "账户杠杆读数"),
    extra: extraFields(record, ACCOUNT_FIELDS),
    numberLiterals,
    unparsed,
  };
}

const POSITION_FIELDS = [
  "id", "symbol", "description", "currency", "quantity", "averageCost", "mark", "marketValue",
  "unrealizedPnl", "quoteTime", "dailyPnl", "kind", "assetClass", "right", "strike", "expiry",
  "multiplier", "multiplierSource", "premium", "iv", "ivSource",
];

function readPosition(raw: JsonValue, index: number, literals: Record<string, string>, errors: string[], warnings: string[]): Position | null {
  const label = `持仓 #${index + 1}`;
  const record = jsonRecord(raw);
  if (!record) {
    errors.push(`${label} 不是对象，整份文件被拒绝`);
    return null;
  }
  const id = exactString(record.id, `${label} 编号`, errors);
  const symbol = typeof record.symbol === "string" ? record.symbol : "";
  if (!symbol) errors.push(`${label} 标的不能为空`);
  const description = typeof record.description === "string" ? record.description : "";
  const currency = typeof record.currency === "string" && record.currency ? record.currency : "USD";
  const numberLiterals = literalsUnder(literals, `positions.${index}`);
  const shared = {
    id,
    symbol,
    description,
    currency,
    averageCost: nullableNumber(record.averageCost, `${label} 成本`, errors),
    mark: nullableNumber(record.mark, `${label} 标记价`, errors),
    marketValue: nullableNumber(record.marketValue, `${label} 市值`, errors),
    unrealizedPnl: nullableNumber(record.unrealizedPnl, `${label} 历史盈亏`, errors),
    quoteTime: nullableString(record.quoteTime, `${label} 报价时间`, errors),
    dailyPnl: nullableNumber(record.dailyPnl, `${label} 当日盈亏`, errors),
    extra: extraFields(record, POSITION_FIELDS),
    numberLiterals,
  };
  if (record.kind === "equity" || record.kind === "option") {
    const quantity = nullableNumber(record.quantity, `${label} 数量`, errors);
    if (quantity == null) errors.push(`${label} 数量不能为空`);
    if (record.kind === "equity") {
      const assetClass = record.assetClass === "etf" || record.assetClass === "stock" ? record.assetClass : null;
      if (!assetClass) errors.push(`${label} 股票类别必须是 stock 或 etf`);
      const equity: EquityPosition = { ...shared, kind: "equity", assetClass: assetClass ?? "stock", quantity: quantity ?? 0 };
      return equity;
    }
    const right = record.right === "call" || record.right === "put" ? record.right : null;
    if (!right) errors.push(`${label} 必须标明 call 或 put`);
    const strike = nullableNumber(record.strike, `${label} 行权价`, errors);
    if (strike == null || strike < 0) errors.push(`${label} 行权价无效`);
    const expiry = typeof record.expiry === "string" ? record.expiry : "";
    if (!isIsoDate(expiry)) errors.push(`${label} 到期日必须是 YYYY-MM-DD`);
    const multiplier = nullableNumber(record.multiplier, `${label} 乘数`, errors);
    if (multiplier != null && multiplier <= 0) errors.push(`${label} 乘数必须大于 0；缺失时请留空，不能写成 0`);
    const multiplierSource = record.multiplierSource == null ? null : typeof record.multiplierSource === "string" ? record.multiplierSource : null;
    if (record.multiplierSource != null && multiplierSource == null) errors.push(`${label} 乘数来源必须是文本`);
    const source = record.ivSource == null ? "unavailable" : ivSource(record.ivSource, label, errors);
    const option: OptionPosition = {
      ...shared,
      kind: "option",
      quantity: quantity ?? 0,
      right: right ?? "call",
      strike: strike ?? 0,
      expiry,
      multiplier: multiplier != null && multiplier > 0 ? multiplier : null,
      multiplierSource,
      premium: nullableNumber(record.premium, `${label} 权利金`, errors),
      iv: nullableNumber(record.iv, `${label} IV`, errors),
      ivSource: source,
    };
    return option;
  }
  const warning = `${label} 类型 ${typeof record.kind === "string" ? record.kind : "未提供"} 当前不能估值，原始内容已保留，没有被丢弃。`;
  warnings.push(warning);
  return {
    kind: "unrecognized",
    id,
    symbol: symbol || id,
    description,
    currency,
    quantity: nullableNumber(record.quantity, `${label} 数量`, errors),
    rawKind: typeof record.kind === "string" ? record.kind : "",
    quoteTime: shared.quoteTime,
    dailyPnl: shared.dailyPnl,
    marketValue: shared.marketValue,
    mark: shared.mark,
    averageCost: shared.averageCost,
    unrealizedPnl: shared.unrealizedPnl,
    extra: shared.extra,
    numberLiterals,
    warning,
  };
}

export function validateSnapshot(input: unknown, rawText?: string): Validation<ImportedSnapshot> {
  if (rawText == null && isRecord(input) && typeof input.rawPayload === "string") {
    return validateSnapshotJson(input.rawPayload);
  }
  const source = rawText ?? JSON.stringify(input);
  const parsed = parsePreserving(source);
  if (!parsed.ok) return fail([parsed.error]);
  const root = jsonRecord(parsed.value);
  if (!root) return fail(["快照必须是 JSON 对象"]);
  const errors: string[] = [];
  const warnings: string[] = [];
  if (root.schemaVersion !== PORTFOLIO_SCHEMA_VERSION) errors.push("不支持的 schemaVersion");
  if (root.recordType !== "broker-snapshot") errors.push("这不是持仓快照文件");
  const id = exactString(root.id, "快照编号", errors);
  const account = readAccount(root.account, parsed.literals, errors, warnings);
  const positions: Position[] = [];
  if (!Array.isArray(root.positions)) errors.push("持仓列表缺失");
  else {
    const seen = new Set<string>();
    root.positions.forEach((item, index) => {
      const position = readPosition(item, index, parsed.literals, errors, warnings);
      if (!position) return;
      if (seen.has(position.id)) errors.push(`持仓编号重复：${position.id}`);
      seen.add(position.id);
      positions.push(position);
    });
  }
  if (errors.length > 0) return fail(errors);
  return {
    ok: true,
    value: { schemaVersion: PORTFOLIO_SCHEMA_VERSION, recordType: "broker-snapshot", id, rawPayload: source, account, positions, warnings },
  };
}

function readEdit(raw: unknown, index: number, errors: string[]): BookEdit | null {
  if (!isRecord(raw)) {
    errors.push(`调仓 #${index + 1} 无效`);
    return null;
  }
  const quantity = nullableNumber(raw.quantity, `调仓 #${index + 1} 数量`, errors);
  const fee = nullableNumber(raw.fee, `调仓 #${index + 1} 费用`, errors);
  const override = nullableNumber(raw.multiplierOverride, `调仓 #${index + 1} 乘数`, errors);
  if (quantity == null) errors.push(`调仓 #${index + 1} 数量不能为空`);
  if (fee == null || fee < 0) errors.push(`调仓 #${index + 1} 费用不能为负`);
  if (override != null && override <= 0) errors.push(`调仓 #${index + 1} 乘数必须大于 0`);
  return {
    positionId: requiredString(raw.positionId, `调仓 #${index + 1} 持仓`, errors),
    quantity: quantity ?? 0,
    fillPrice: nullableNumber(raw.fillPrice, `调仓 #${index + 1} 成交价`, errors),
    fee: fee ?? 0,
    multiplierOverride: override,
    deliverableOverride: nullableNumber(raw.deliverableOverride, `调仓 #${index + 1} 可交付股数`, errors),
    manualBaselineIv: nullableNumber(raw.manualBaselineIv, `调仓 #${index + 1} 基准 IV`, errors),
  };
}

function readNewLeg(raw: unknown, index: number, errors: string[]): NewLeg | null {
  if (!isRecord(raw)) {
    errors.push(`新腿 #${index + 1} 无效`);
    return null;
  }
  const kind = raw.kind === "equity" || raw.kind === "option" ? raw.kind : null;
  if (!kind) errors.push(`新腿 #${index + 1} 类型无效`);
  const assetClass = raw.assetClass === "stock" || raw.assetClass === "etf" || raw.assetClass === "option" ? raw.assetClass : null;
  if (!assetClass) errors.push(`新腿 #${index + 1} 资产类别无效`);
  const quantity = nullableNumber(raw.quantity, `新腿 #${index + 1} 数量`, errors);
  const fee = nullableNumber(raw.fee, `新腿 #${index + 1} 费用`, errors);
  const multiplier = nullableNumber(raw.multiplier, `新腿 #${index + 1} 乘数`, errors);
  if (quantity == null) errors.push(`新腿 #${index + 1} 数量不能为空`);
  if (fee == null || fee < 0) errors.push(`新腿 #${index + 1} 费用不能为负`);
  if (multiplier != null && multiplier <= 0) errors.push(`新腿 #${index + 1} 乘数必须大于 0`);
  const expiry = nullableString(raw.expiry, `新腿 #${index + 1} 到期日`, errors);
  if (expiry != null && !isIsoDate(expiry)) errors.push(`新腿 #${index + 1} 到期日无效`);
  const right = raw.right == null ? null : raw.right === "call" || raw.right === "put" ? raw.right : null;
  if (raw.right != null && right == null) errors.push(`新腿 #${index + 1} 方向无效`);
  return {
    id: requiredString(raw.id, `新腿 #${index + 1} 编号`, errors),
    kind: kind ?? "equity",
    assetClass: assetClass ?? "stock",
    symbol: requiredString(raw.symbol, `新腿 #${index + 1} 标的`, errors).toUpperCase(),
    description: typeof raw.description === "string" ? raw.description : "",
    quantity: quantity ?? 0,
    fillPrice: nullableNumber(raw.fillPrice, `新腿 #${index + 1} 成交价`, errors),
    fee: fee ?? 0,
    right,
    strike: nullableNumber(raw.strike, `新腿 #${index + 1} 行权价`, errors),
    expiry,
    multiplier,
    deliverable: nullableNumber(raw.deliverable, `新腿 #${index + 1} 可交付股数`, errors),
    iv: nullableNumber(raw.iv, `新腿 #${index + 1} IV`, errors),
    openedQuantity: nullableNumber(raw.openedQuantity, `新腿 #${index + 1} 开仓数量`, errors),
    closeFill: nullableNumber(raw.closeFill, `新腿 #${index + 1} 平仓价`, errors),
    closeFee: nullableNumber(raw.closeFee, `新腿 #${index + 1} 平仓费用`, errors),
  };
}

export function validatePlannedBook(input: unknown): Validation<PlannedBook> {
  if (!isRecord(input)) return fail(["规划组合必须是 JSON 对象"]);
  const errors: string[] = [];
  if (input.schemaVersion !== PORTFOLIO_SCHEMA_VERSION) errors.push("规划组合 schemaVersion 不受支持");
  const edits = Array.isArray(input.edits) ? input.edits.map(readEdit).filter((item): item is BookEdit => item != null) : null;
  const newLegs = Array.isArray(input.newLegs) ? input.newLegs.map(readNewLeg).filter((item): item is NewLeg => item != null) : null;
  if (!edits) errors.push("规划组合缺少调仓列表");
  if (!newLegs) errors.push("规划组合缺少新腿列表");
  const planId = typeof input.planId === "string" && input.planId
    ? input.planId
    : typeof input.activePlanId === "string" ? input.activePlanId : "";
  if (!planId) errors.push("规划组合必须带 planId，不能所有方案共用一份仓位");
  const snapshotId = requiredString(input.snapshotId, "规划组合对应的快照", errors);
  const trades = Array.isArray(input.trades) ? input.trades.flatMap((item) => {
    if (!isRecord(item)) return [];
    const fill = nullableNumber(item.fillPrice, "流水成交价", errors);
    const fee = nullableNumber(item.fee, "流水费用", errors);
    const before = nullableNumber(item.quantityBefore, "流水原数量", errors);
    const after = nullableNumber(item.quantityAfter, "流水后数量", errors);
    if (before == null || after == null || fee == null) return [];
    return [{
      id: typeof item.id === "string" ? item.id : `${planId}:${String(item.positionId ?? "")}`,
      positionId: typeof item.positionId === "string" ? item.positionId : "",
      quantityBefore: before,
      quantityAfter: after,
      fillPrice: fill,
      fee,
    }];
  }) : [];
  if (errors.length > 0 || !edits || !newLegs) return fail(errors);
  return {
    ok: true,
    value: { schemaVersion: PORTFOLIO_SCHEMA_VERSION, planId, snapshotId, edits, newLegs, trades },
  };
}

function readUnderlying(raw: unknown, index: number, errors: string[]): UnderlyingAssumption | null {
  if (!isRecord(raw)) {
    errors.push(`标的假设 #${index + 1} 无效`);
    return null;
  }
  const expiryPrices: Record<string, number> = {};
  if (raw.expiryPrices != null) {
    if (!isRecord(raw.expiryPrices)) errors.push(`标的假设 #${index + 1} 的到期价无效`);
    else {
      for (const [date, price] of Object.entries(raw.expiryPrices)) {
        if (!isIsoDate(date)) errors.push(`到期价日期无效：${date}`);
        const number = nullableNumber(price, `到期价 ${date}`, errors);
        if (number != null) expiryPrices[date] = number;
      }
    }
  }
  const dividend = nullableNumber(raw.dividendYield, `标的假设 #${index + 1} 股息率`, errors);
  return {
    symbol: requiredString(raw.symbol, `标的假设 #${index + 1}`, errors).toUpperCase(),
    targetPrice: nullableNumber(raw.targetPrice, `标的假设 #${index + 1} 目标价`, errors),
    priceChange: nullableNumber(raw.priceChange, `标的假设 #${index + 1} 涨跌幅`, errors),
    dividendYield: dividend ?? 0,
    referencePrice: nullableNumber(raw.referencePrice, `标的假设 #${index + 1} 基准价`, errors),
    expiryPrices,
  };
}

function readLegIv(raw: unknown, index: number, errors: string[]): LegIvAssumption | null {
  if (!isRecord(raw)) {
    errors.push(`IV 假设 #${index + 1} 无效`);
    return null;
  }
  return {
    positionId: requiredString(raw.positionId, `IV 假设 #${index + 1}`, errors),
    iv: nullableNumber(raw.iv, `IV 假设 #${index + 1} 数值`, errors),
    source: ivSource(raw.source, `IV 假设 #${index + 1}`, errors),
  };
}

function readStress(raw: unknown, index: number, errors: string[]): StressAssignment | null {
  if (!isRecord(raw)) {
    errors.push(`压力事件 #${index + 1} 无效`);
    return null;
  }
  if (typeof raw.enabled !== "boolean") errors.push(`压力事件 #${index + 1} 开关无效`);
  return {
    positionId: requiredString(raw.positionId, `压力事件 #${index + 1}`, errors),
    enabled: raw.enabled === true,
  };
}

export function validatePlan(input: unknown): Validation<ScenarioPlan> {
  if (!isRecord(input)) return fail(["情景方案必须是 JSON 对象"]);
  const errors: string[] = [];
  if (input.schemaVersion !== PORTFOLIO_SCHEMA_VERSION) errors.push("情景方案 schemaVersion 不受支持");
  if (input.pathAssumption !== "linear_price_v1") errors.push("当前只接受 linear_price_v1 路径");
  const baselineDate = requiredString(input.baselineDate, "模型基准日期", errors);
  const scenarioDate = requiredString(input.scenarioDate, "情景日期", errors);
  const baselineTime = requiredString(input.baselineTime, "模型基准时间", errors);
  const scenarioTime = requiredString(input.scenarioTime, "情景时间", errors);
  if (baselineDate && !isIsoDate(baselineDate)) errors.push("模型基准日期无效");
  if (scenarioDate && !isIsoDate(scenarioDate)) errors.push("情景日期无效");
  if (baselineTime && !isEasternTime(baselineTime)) errors.push("模型基准时间必须是美东 HH:MM");
  if (scenarioTime && !isEasternTime(scenarioTime)) errors.push("情景时间必须是美东 HH:MM");
  const rate = nullableNumber(input.rate, "利率", errors);
  if (rate == null) errors.push("利率不能为空");
  const underlyings = Array.isArray(input.underlyings) ? input.underlyings.map(readUnderlying).filter((item): item is UnderlyingAssumption => item != null) : null;
  const legIv = Array.isArray(input.legIv) ? input.legIv.map(readLegIv).filter((item): item is LegIvAssumption => item != null) : null;
  const stress = Array.isArray(input.stress) ? input.stress.map(readStress).filter((item): item is StressAssignment => item != null) : null;
  if (!underlyings) errors.push("方案缺少标的假设");
  if (!legIv) errors.push("方案缺少 IV 假设");
  if (!stress) errors.push("方案缺少压力事件");
  const focused = input.focusedSymbol == null || input.focusedSymbol === "" ? null : requiredString(input.focusedSymbol, "聚焦标的", errors).toUpperCase();
  const id = requiredString(input.id, "方案编号", errors);
  const name = requiredString(input.name, "方案名称", errors);
  const snapshotId = requiredString(input.snapshotId, "方案对应的快照", errors);
  if (errors.length > 0 || !underlyings || !legIv || !stress) return fail(errors);
  return {
    ok: true,
    value: {
      schemaVersion: PORTFOLIO_SCHEMA_VERSION,
      id,
      name,
      snapshotId,
      baselineDate,
      baselineTime,
      scenarioDate,
      scenarioTime,
      rate: rate ?? 0,
      underlyings,
      legIv,
      stress,
      focusedSymbol: focused,
      pathAssumption: "linear_price_v1",
    },
  };
}

export function validateBundle(input: unknown): Validation<PlannerBundle> {
  if (!isRecord(input)) return fail(["方案包必须是 JSON 对象"]);
  const errors: string[] = [];
  if (input.schemaVersion !== PORTFOLIO_SCHEMA_VERSION) errors.push("方案包 schemaVersion 不受支持");
  if (input.recordType !== "planner-bundle") errors.push("这不是规划方案包");
  const snapshot = validateSnapshot(input.snapshot);
  if (!snapshot.ok) errors.push(...snapshot.errors.map((item) => `快照：${item}`));
  const books: PlannedBook[] = [];
  const bookInputs = Array.isArray(input.books) ? input.books : input.planned != null ? [input.planned] : [];
  bookInputs.forEach((item, index) => {
    const book = validatePlannedBook(item);
    if (!book.ok) errors.push(...book.errors.map((error) => `规划组合 #${index + 1}：${error}`));
    else books.push(book.value);
  });
  const plans: ScenarioPlan[] = [];
  if (!Array.isArray(input.plans)) errors.push("方案包缺少方案列表");
  else {
    input.plans.forEach((item, index) => {
      const plan = validatePlan(item);
      if (!plan.ok) errors.push(...plan.errors.map((error) => `方案 #${index + 1}：${error}`));
      else plans.push(plan.value);
    });
  }
  const activePlanId = input.activePlanId == null ? null : requiredString(input.activePlanId, "当前方案", errors);
  if (errors.length > 0 || !snapshot.ok) return fail(errors);
  return { ok: true, value: { schemaVersion: PORTFOLIO_SCHEMA_VERSION, recordType: "planner-bundle", snapshot: snapshot.value, books, plans, activePlanId } };
}

export function parseJson(text: string): Validation<unknown> {
  const parsed = parsePreserving(text);
  if (!parsed.ok) return fail([parsed.error]);
  return { ok: true, value: parsed.value };
}

export function validateSnapshotJson(text: string): Validation<ImportedSnapshot> {
  return validateSnapshot(undefined, text);
}

export function validateBundleJson(text: string): Validation<PlannerBundle> {
  const parsed = parseJson(text);
  if (!parsed.ok) return parsed;
  return validateBundle(parsed.value);
}
