/** 持仓与情景规划的本地数据形状。不含真实账户。 */

export const PORTFOLIO_SCHEMA_VERSION = 1 as const;

export type SchemaVersion = typeof PORTFOLIO_SCHEMA_VERSION;
export type AssetClass = "stock" | "etf" | "option";
export type OptionRight = "call" | "put";
export type IvSource = "broker" | "inferred" | "manual_assumption" | "unavailable";
export type MultiplierSource = "snapshot" | "inferred_from_market_value" | "user" | "missing" | string;

export type JsonValue = null | boolean | number | string | JsonValue[] | { [key: string]: JsonValue };

/** 账户摘要里的金额彼此独立，不允许互相填补。 */
export interface AccountSnapshot {
  /** 读取 / 抓取时间。不是报价时间。 */
  capturedAt: string | null;
  source: string;
  currency: string;
  netLiquidation: number | null;
  /** 现金余额 */
  cash: number | null;
  /** 购买力 */
  buyingPower: number | null;
  /** 可用资金 */
  availableFunds: number | null;
  /** 剩余流动性 */
  excessLiquidity: number | null;
  /** 券商保证金快照。不是情景保证金。 */
  margin: number | null;
  equityWithLoanValue?: number | null;
  grossPositionValue?: number | null;
  initialMargin?: number | null;
  maintenanceMargin?: number | null;
  dividends?: number | null;
  /** 账户层面的杠杆读数。不参与 ETF 价格换算。 */
  leverage?: number | null;
  /** 快照里其余账户字段，原样保留。 */
  extra?: Record<string, JsonValue>;
  /** 账户字段里无法换成数字的原文。 */
  unparsed?: Record<string, string>;
  /** 数字字段的原始 JSON 写法。 */
  numberLiterals?: Record<string, string>;
}

interface PositionBase {
  id: string;
  symbol: string;
  description: string;
  currency: string;
  /** 带符号数量。正数为多头，负数为空头。 */
  quantity: number;
  averageCost: number | null;
  /** 券商标记价（每股）。不是模型理论价。 */
  mark: number | null;
  marketValue: number | null;
  unrealizedPnl: number | null;
  /** 该笔报价时间。未知必须保持 null，不能改成读取时间。 */
  quoteTime: string | null;
  dailyPnl?: number | null;
  extra?: Record<string, JsonValue>;
  numberLiterals?: Record<string, string>;
}

export interface EquityPosition extends PositionBase {
  kind: "equity";
  assetClass: "stock" | "etf";
}

export interface OptionPosition extends PositionBase {
  kind: "option";
  right: OptionRight;
  strike: number;
  /** 到期日 YYYY-MM-DD。到期时点是该日美东 16:00，不是本地日历换日。 */
  expiry: string;
  /** 合约乘数。快照没给就保持 null，不能默认 100。 */
  multiplier: number | null;
  /** 导入文件里的原始来源，不会被改写成 snapshot。 */
  multiplierSource: string | null;
  premium: number | null;
  iv: number | null;
  ivSource: IvSource;
}

/** 文件里无法识别的持仓。原始字段留在 extra，计算时不假装成股票或期权。 */
export interface UnrecognizedPosition {
  kind: "unrecognized";
  id: string;
  symbol: string;
  description: string;
  currency: string;
  quantity: number | null;
  rawKind: string;
  quoteTime: string | null;
  dailyPnl: number | null;
  marketValue: number | null;
  mark: number | null;
  averageCost: number | null;
  unrealizedPnl: number | null;
  extra: Record<string, JsonValue>;
  numberLiterals: Record<string, string>;
  warning: string;
}

export type Position = EquityPosition | OptionPosition | UnrecognizedPosition;

/** 原始导入快照。rawPayload 是导入文本，规划器不得写回这份记录。 */
export interface ImportedSnapshot {
  schemaVersion: SchemaVersion;
  recordType: "broker-snapshot";
  id: string;
  /**
   * 新导入的原文。旧版本没有保存原文时为 null。
   * null 不是重建出的原文，不能当成逐字恢复。
   */
  rawPayload: string | null;
  /** false 表示原始文本不可追溯。 */
  rawPayloadTraceable?: boolean;
  /** 旧数据迁移说明。有原文的新导入不使用它冒充原文。 */
  migrationNote?: string;
  /** 无法解析成数字、但仍要保留的原文字段。 */
  unparsed?: Record<string, string>;
  account: AccountSnapshot;
  positions: Position[];
  warnings?: string[];
}

export interface BookEdit {
  positionId: string;
  quantity: number;
  /** 模拟成交价。为空表示这笔调仓还不能执行。 */
  fillPrice: number | null;
  fee: number;
  /** 报价乘数。权利金现金按它计算，不代表可交付股数。 */
  multiplierOverride: number | null;
  /** 每张合约可交付股数。空着表示快照没有单列。 */
  deliverableOverride?: number | null;
  /**
   * 没有券商 IV、也无法从报价反推时，用户给的基准波动率。
   * 情景冲击写在方案的 legIv，不能写到这里来把基准一起改掉。
   */
  manualBaselineIv?: number | null;
}

export interface NewLeg {
  id: string;
  kind: "equity" | "option";
  assetClass: AssetClass;
  symbol: string;
  description: string;
  quantity: number;
  fillPrice: number | null;
  fee: number;
  right: OptionRight | null;
  strike: number | null;
  expiry: string | null;
  /** 报价乘数。 */
  multiplier: number | null;
  /** 每张合约可交付股数，独立于报价乘数。 */
  deliverable?: number | null;
  /** 基准波动率假设。情景 IV 不写在这里。 */
  iv: number | null;
  /** 身份变更前已成交的开仓数量。未平仓时不使用。 */
  openedQuantity?: number | null;
  /** 平掉这条新腿的成交假设。空着表示还没平。 */
  closeFill?: number | null;
  closeFee?: number | null;
}

export interface TradeFill {
  id: string;
  positionId: string;
  quantityBefore: number;
  quantityAfter: number;
  fillPrice: number | null;
  fee: number;
}

/** 某一个方案自己的调整仓位和交易流水。 */
export interface PlannedBook {
  schemaVersion: SchemaVersion;
  planId: string;
  snapshotId: string;
  edits: BookEdit[];
  newLegs: NewLeg[];
  trades: TradeFill[];
}

export interface UnderlyingAssumption {
  symbol: string;
  /** 情景时点的自身目标价。ETF 也填自己的价格，不乘杠杆倍数。 */
  targetPrice: number | null;
  /** 相对基准价格的涨跌幅。targetPrice 优先。 */
  priceChange: number | null;
  /** 连续股息率，属于假设。 */
  dividendYield: number;
  /** 快照没有正股标记价时，用户给出的基准价格假设。 */
  referencePrice: number | null;
  /** 某到期日的明确结算价，键为 YYYY-MM-DD。 */
  expiryPrices: Record<string, number>;
}

export interface LegIvAssumption {
  positionId: string;
  iv: number | null;
  source: IvSource;
}

export interface StressAssignment {
  positionId: string;
  enabled: boolean;
}

/** 一份可编辑情景方案。可以有多份，互不影响原始快照。 */
export interface ScenarioPlan {
  schemaVersion: SchemaVersion;
  id: string;
  name: string;
  snapshotId: string;
  /** 模型基准时点的美东日历日。这是假设时钟，不是报价时间。 */
  baselineDate: string;
  /** HH:MM，美东时间。 */
  baselineTime: string;
  scenarioDate: string;
  scenarioTime: string;
  /** 连续无风险利率，属于假设。 */
  rate: number;
  /** 现金余额的年化利率假设。空着表示未设置，不当成市场利率。 */
  cashRate?: number | null;
  /** 每股滑点假设。空着表示未设置。 */
  slippagePerShare?: number | null;
  underlyings: UnderlyingAssumption[];
  legIv: LegIvAssumption[];
  stress: StressAssignment[];
  focusedSymbol: string | null;
  pathAssumption: "linear_price_v1";
}

export interface PlannerBundle {
  schemaVersion: SchemaVersion;
  recordType: "planner-bundle";
  snapshot: ImportedSnapshot;
  books: PlannedBook[];
  plans: ScenarioPlan[];
  activePlanId: string | null;
}

export const PATH_SCOPE_NOTE =
  "第一版路径只覆盖单一线性价格路径：模型基准时点的价格连到情景时点的目标价，到期结算取这条直线在美东 16:00 的价格，或你另行填写的到期价。它不比较多条交易路径，不模拟提前行权最优路径，也不把指数累计涨幅乘到杠杆 ETF 上。";

export const IV_SOURCE_LABEL: Record<IvSource, string> = {
  broker: "券商",
  inferred: "反推",
  manual_assumption: "手动假设",
  unavailable: "缺失",
};
