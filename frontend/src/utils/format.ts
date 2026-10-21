/** 格式化工具。 */

export function formatCurrency(
  value?: number | null,
  currency = "USD",
  digits = 2,
  compact = false
): string {
  if (value === undefined || value === null || Number.isNaN(value)) return "数据不可用";
  const symbol = currency === "USD" ? "$" : currency === "CNY" ? "¥" : "";
  if (compact) {
    const abs = Math.abs(value);
    if (abs >= 1e12) return `${symbol}${(value / 1e12).toFixed(2)}T`;
    if (abs >= 1e9) return `${symbol}${(value / 1e9).toFixed(2)}B`;
    if (abs >= 1e6) return `${symbol}${(value / 1e6).toFixed(2)}M`;
  }
  return `${symbol}${value.toLocaleString("en-US", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })}`;
}

export function formatPct(value?: number | null, digits = 2): string {
  if (value === undefined || value === null || Number.isNaN(value)) return "数据不可用";
  return `${(value * 100).toFixed(digits)}%`;
}

export function formatNumber(value?: number | null, digits = 2): string {
  if (value === undefined || value === null || Number.isNaN(value)) return "数据不可用";
  return value.toLocaleString("en-US", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

export function formatSignedPct(value?: number | null): string {
  if (value === undefined || value === null || Number.isNaN(value)) return "数据不可用";
  const sign = value >= 0 ? "+" : "";
  return `${sign}${(value * 100).toFixed(1)}%`;
}

/** 紧凑数字:1.2K / 3.4M / 5.6B / 7.8T */
export function formatCompactNumber(value?: number | null): string {
  if (value === undefined || value === null || Number.isNaN(value)) return "—";
  const abs = Math.abs(value);
  if (abs >= 1e12) return `${(value / 1e12).toFixed(1)}T`;
  if (abs >= 1e9) return `${(value / 1e9).toFixed(1)}B`;
  if (abs >= 1e6) return `${(value / 1e6).toFixed(1)}M`;
  if (abs >= 1e3) return `${(value / 1e3).toFixed(1)}K`;
  return String(value);
}

/** 大额金额按 1 亿美元 = 1e8 美元 换算展示(用于 DCF 桥接图等大额金额)。
 * 例:$950,399,145,315.57 → "9,503.99 亿美元"。 */
export function formatYiUsd(
  value?: number | null,
  currency = "USD",
  digits = 2,
): string {
  if (value === undefined || value === null || Number.isNaN(value)) return "数据不可用";
  const unit = currency === "CNY" ? "亿元" : "亿美元";
  const yi = value / 1e8;
  return `${yi.toLocaleString("en-US", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })} ${unit}`;
}

/** 时间戳格式化(支持秒或 ISO 字符串) */
export function formatTimestamp(value?: string | number): string {
  if (value === undefined || value === null) return "—";
  let ms: number;
  if (typeof value === "number") {
    ms = value > 1e12 ? value : value * 1000; // 秒 → 毫秒
  } else {
    const t = Date.parse(value);
    if (Number.isNaN(t)) return value;
    ms = t;
  }
  const d = new Date(ms);
  return d.toLocaleString("zh-CN", {
    month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit",
  });
}
