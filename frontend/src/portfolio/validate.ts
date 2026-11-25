import { isEasternTime, isIsoDate } from "./eastern";
import { asFinite } from "./money";
import type {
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

function nullableNumber(value: unknown, label: string, errors: string[]): number | null {
  if (value == null) return null;
  const number = asFinite(value);
  if (number == null) {
    errors.push(`${label} 必须是有限数字或空值`);
    return null;
  }
  return number;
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

function readAccount(raw: unknown, errors: string[]): AccountSnapshot {
  if (!isRecord(raw)) {
    errors.push("账户摘要缺失");
    return {
      capturedAt: null,
      source: "",
      currency: "",
      netLiquidation: null,
      cash: null,
      buyingPower: null,
      availableFunds: null,
      excessLiquidity: null,
      margin: null,
    };
  }
  return {
    capturedAt: nullableString(raw.capturedAt, "读取时间", errors),
    source: requiredString(raw.source, "来源", errors),
    currency: requiredString(raw.currency, "币种", errors),
    netLiquidation: nullableNumber(raw.netLiquidation, "账户净值", errors),
    cash: nullableNumber(raw.cash, "现金余额", errors),
    buyingPower: nullableNumber(raw.buyingPower, "购买力", errors),
    availableFunds: nullableNumber(raw.availableFunds, "可用资金", errors),
    excessLiquidity: nullableNumber(raw.excessLiquidity, "剩余流动性", errors),
    margin: nullableNumber(raw.margin, "保证金快照", errors),
  };
}

function readPosition(raw: unknown, index: number, errors: string[]): Position | null {
  const label = `持仓 #${index + 1}`;
  if (!isRecord(raw)) {
    errors.push(`${label} 不是对象`);
    return null;
  }
  const id = requiredString(raw.id, `${label} 编号`, errors);
  const symbol = requiredString(raw.symbol, `${label} 标的`, errors).toUpperCase();
  const description = typeof raw.description === "string" ? raw.description : symbol;
  const currency = requiredString(raw.currency, `${label} 币种`, errors);
  const quantity = nullableNumber(raw.quantity, `${label} 数量`, errors);
  if (quantity == null) errors.push(`${label} 数量不能为空`);
  const base = {
    id,
    symbol,
    description,
    currency,
    quantity: quantity ?? 0,
    averageCost: nullableNumber(raw.averageCost, `${label} 成本`, errors),
    mark: nullableNumber(raw.mark, `${label} 标记价`, errors),
    marketValue: nullableNumber(raw.marketValue, `${label} 市值`, errors),
    unrealizedPnl: nullableNumber(raw.unrealizedPnl, `${label} 历史盈亏`, errors),
    quoteTime: nullableString(raw.quoteTime, `${label} 报价时间`, errors),
  };
  if (raw.kind === "equity") {
    const assetClass = raw.assetClass === "etf" ? "etf" : raw.assetClass === "stock" ? "stock" : null;
    if (!assetClass) errors.push(`${label} 股票类别必须是 stock 或 etf`);
    const equity: EquityPosition = { ...base, kind: "equity", assetClass: assetClass ?? "stock" };
    return equity;
  }
  if (raw.kind === "option") {
    const right = raw.right === "call" || raw.right === "put" ? raw.right : null;
    if (!right) errors.push(`${label} 必须标明 call 或 put`);
    const strike = nullableNumber(raw.strike, `${label} 行权价`, errors);
    if (strike == null || strike < 0) errors.push(`${label} 行权价无效`);
    const expiry = typeof raw.expiry === "string" ? raw.expiry : "";
    if (!isIsoDate(expiry)) errors.push(`${label} 到期日必须是 YYYY-MM-DD`);
    let multiplier = nullableNumber(raw.multiplier, `${label} 乘数`, errors);
    let multiplierSource: "snapshot" | "missing" = "missing";
    if (multiplier == null) {
      multiplier = null;
      multiplierSource = "missing";
    } else if (multiplier <= 0) {
      errors.push(`${label} 乘数必须大于 0；缺失时请留空，不能写成 0`);
      multiplier = null;
    } else {
      multiplierSource = "snapshot";
    }
    const source = raw.ivSource == null ? "unavailable" : ivSource(raw.ivSource, label, errors);
    const option: OptionPosition = {
      ...base,
      kind: "option",
      right: right ?? "call",
      strike: strike ?? 0,
      expiry,
      multiplier,
      multiplierSource,
      premium: nullableNumber(raw.premium, `${label} 权利金`, errors),
      iv: nullableNumber(raw.iv, `${label} IV`, errors),
      ivSource: source,
    };
    return option;
  }
  errors.push(`${label} 类型必须是 equity 或 option`);
  return null;
}

export function validateSnapshot(input: unknown): Validation<ImportedSnapshot> {
  if (!isRecord(input)) return fail(["快照必须是 JSON 对象"]);
  const errors: string[] = [];
  if (input.schemaVersion !== PORTFOLIO_SCHEMA_VERSION) errors.push("不支持的 schemaVersion");
  if (input.recordType !== "broker-snapshot") errors.push("这不是持仓快照文件");
  const id = requiredString(input.id, "快照编号", errors);
  const account = readAccount(input.account, errors);
  const positions: Position[] = [];
  if (!Array.isArray(input.positions)) errors.push("持仓列表缺失");
  else {
    const seen = new Set<string>();
    input.positions.forEach((item, index) => {
      const position = readPosition(item, index, errors);
      if (!position) return;
      if (seen.has(position.id)) errors.push(`持仓编号重复：${position.id}`);
      seen.add(position.id);
      positions.push(position);
    });
  }
  if (errors.length > 0) return fail(errors);
  return {
    ok: true,
    value: { schemaVersion: PORTFOLIO_SCHEMA_VERSION, recordType: "broker-snapshot", id, account, positions },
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
    iv: nullableNumber(raw.iv, `新腿 #${index + 1} IV`, errors),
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
  const active = input.activePlanId == null ? null : requiredString(input.activePlanId, "当前方案", errors);
  const snapshotId = requiredString(input.snapshotId, "规划组合对应的快照", errors);
  if (errors.length > 0 || !edits || !newLegs) return fail(errors);
  return {
    ok: true,
    value: {
      schemaVersion: PORTFOLIO_SCHEMA_VERSION,
      snapshotId,
      activePlanId: active,
      edits,
      newLegs,
    },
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
  const planned = input.planned == null ? { ok: true as const, value: null } : validatePlannedBook(input.planned);
  if (!snapshot.ok) errors.push(...snapshot.errors.map((item) => `快照：${item}`));
  if (!planned.ok) errors.push(...planned.errors.map((item) => `规划组合：${item}`));
  const plans: ScenarioPlan[] = [];
  if (!Array.isArray(input.plans)) errors.push("方案包缺少方案列表");
  else {
    input.plans.forEach((item, index) => {
      const plan = validatePlan(item);
      if (!plan.ok) errors.push(...plan.errors.map((error) => `方案 #${index + 1}：${error}`));
      else plans.push(plan.value);
    });
  }
  if (errors.length > 0 || !snapshot.ok || !planned.ok) return fail(errors);
  return { ok: true, value: { schemaVersion: PORTFOLIO_SCHEMA_VERSION, recordType: "planner-bundle", snapshot: snapshot.value, planned: planned.value, plans } };
}

export function parseJson(text: string): Validation<unknown> {
  try {
    return { ok: true, value: JSON.parse(text) as unknown };
  } catch {
    return fail(["JSON 无法解析"]);
  }
}

export function validateSnapshotJson(text: string): Validation<ImportedSnapshot> {
  const parsed = parseJson(text);
  if (!parsed.ok) return parsed;
  return validateSnapshot(parsed.value);
}

export function validateBundleJson(text: string): Validation<PlannerBundle> {
  const parsed = parseJson(text);
  if (!parsed.ok) return parsed;
  return validateBundle(parsed.value);
}
