export type CaseName = "bear" | "base" | "bull";
export const CASES: CaseName[] = ["bear", "base", "bull"];
export type Edit = { value?: number | null; reason?: string; source?: string };
export type Cases = Record<CaseName, Record<string, Edit>>;
export type Cell = { key: string; sheet: string; address: string; row: number; column: number; raw: string | number; formula: string | null; format: string; label: string; reason: string; evidence: string; editable: boolean };
export type Workbook = { ticker: string; revision: number; updated_at: string | null; cases: Cases; workbook_name: string; sheets: { name: string; rows: number; columns: number }[]; cells: Cell[]; source_conflicts: string[]; required_cells?: string[]; source_fingerprint_current: string };
export type Calculation = { cases: Record<CaseName, { values: Record<string, string | number | null>; metrics: Record<string, number | null>; ratios: {period: string; metrics: Record<string, { value: number | null; unit: string; formula: string }>}[]; valid: boolean; errors: { cell: string; error: string }[]; unresolved: string[]; missing_inputs?: string[] }>; milliseconds: number };
export async function request<T>(path: string, body?: unknown, method = "POST"): Promise<T> {
  const response = await fetch(`/api/workbooks${path}`, { method: body ? method : "GET", headers: { "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined, signal: AbortSignal.timeout(180000) });
  if (!response.ok) { const error = await response.json().catch(() => ({})); throw new Error(typeof error.detail === "string" ? error.detail : `请求失败 (${response.status})`); }
  return response.json();
}
export function formatted(value: unknown, format = "") {
  if (value == null) return "—";
  if (typeof value !== "number") return String(value);
  return format.includes("%") ? `${(value * 100).toFixed(2)}%` : value.toLocaleString("en-US", { maximumFractionDigits: 4 });
}
