export function stamp(value?:string|null) {
  if (!value) return "原文日期不详 / 待核";
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return value + "（原文日期，无时刻）";
  const d=new Date(value); return Number.isNaN(d.valueOf()) ? value : d.toLocaleString("zh-CN",{timeZone:"Asia/Shanghai",hour12:false})+" 北京时间";
}
export function percent(value:number|null) { return value===null ? "— 无同规格基期" : `${value>0?"+":""}${value.toFixed(2)}%`; }
