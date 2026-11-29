export const show = (value: unknown, percent = false) =>
  typeof value === "number" && Number.isFinite(value)
    ? `${(value * (percent ? 100 : 1)).toLocaleString("en-US", {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
      })}${percent ? "%" : ""}`
    : "数据不可用";

export const time = (value?: string | null, empty = "没有可用时间") => {
  if (!value) return empty;
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? `时间无法解析：${value}`
    : `${date.toLocaleString("zh-CN", { timeZone: "Asia/Shanghai" })} 北京时间`;
};
