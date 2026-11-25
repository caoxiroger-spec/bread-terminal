/**
 * 美股期权到期时点：到期日当天 America/New_York 16:00。
 * 其他时区已经换日，只要还没到这个时点，就不算到期。
 * 夏令时按 2007 年起的美国规则：3 月第二个周日 02:00 至 11 月第一个周日 02:00。
 */

const DAY_MS = 24 * 60 * 60 * 1000;
const YEAR_MS = 365 * DAY_MS;

export function isIsoDate(value: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const [year, month, day] = value.split("-").map(Number);
  const probe = new Date(Date.UTC(year, month - 1, day));
  return probe.getUTCFullYear() === year && probe.getUTCMonth() === month - 1 && probe.getUTCDate() === day;
}

export function isEasternTime(value: string): boolean {
  return /^([01]\d|2[0-3]):[0-5]\d$/.test(value);
}

function nthWeekday(year: number, monthIndex: number, weekday: number, n: number): number {
  const first = new Date(Date.UTC(year, monthIndex, 1));
  const delta = (weekday - first.getUTCDay() + 7) % 7;
  return 1 + delta + (n - 1) * 7;
}

/** 给定美东墙上时钟，判断该时刻是否处于夏令时。 */
export function isEasternDaylight(year: number, month: number, day: number, hour: number): boolean {
  if (month < 3 || month > 11) return false;
  if (month > 3 && month < 11) return true;
  if (month === 3) {
    const start = nthWeekday(year, 2, 0, 2);
    if (day > start) return true;
    if (day < start) return false;
    return hour >= 2;
  }
  const end = nthWeekday(year, 10, 0, 1);
  if (day < end) return true;
  if (day > end) return false;
  return hour < 2;
}

/** 把美东墙上时间换成 UTC 毫秒。 */
export function easternCivilToUtcMs(date: string, hour: number, minute: number): number {
  const [year, month, day] = date.split("-").map(Number);
  const daylight = isEasternDaylight(year, month, day, hour);
  const offsetHours = daylight ? 4 : 5;
  return Date.UTC(year, month - 1, day, hour + offsetHours, minute, 0, 0);
}

export function parseEastern(date: string, time: string): number | null {
  if (!isIsoDate(date) || !isEasternTime(time)) return null;
  const [hour, minute] = time.split(":").map(Number);
  return easternCivilToUtcMs(date, hour, minute);
}

/** 期权到期瞬间。到期日 16:00 整开始视为已到期。 */
export function optionExpiryInstant(expiryDate: string): number | null {
  if (!isIsoDate(expiryDate)) return null;
  return easternCivilToUtcMs(expiryDate, 16, 0);
}

export function isOptionExpired(expiryDate: string, atMs: number): boolean {
  const expiry = optionExpiryInstant(expiryDate);
  if (expiry == null || !Number.isFinite(atMs)) return false;
  return atMs >= expiry;
}

export function yearFractionMs(fromMs: number, toMs: number): number {
  return (toMs - fromMs) / YEAR_MS;
}

export function addCalendarMonths(isoDate: string, months: number): string {
  const [year, month, day] = isoDate.split("-").map(Number);
  const probe = new Date(Date.UTC(year, month - 1 + months, 1));
  const last = new Date(Date.UTC(probe.getUTCFullYear(), probe.getUTCMonth() + 1, 0)).getUTCDate();
  const clamped = Math.min(day, last);
  return new Date(Date.UTC(probe.getUTCFullYear(), probe.getUTCMonth(), clamped)).toISOString().slice(0, 10);
}

export function easternParts(ms: number): { date: string; time: string } | null {
  if (!Number.isFinite(ms)) return null;
  const guess = new Intl.DateTimeFormat("en-US", {
    timeZone: "America/New_York",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(new Date(ms));
  const pick = (type: string) => guess.find((part) => part.type === type)?.value;
  const year = pick("year");
  const month = pick("month");
  const day = pick("day");
  const hour = pick("hour");
  const minute = pick("minute");
  if (!year || !month || !day || !hour || !minute) return null;
  return { date: `${year}-${month}-${day}`, time: `${hour}:${minute}` };
}
