"use client";

import { useParams } from "next/navigation";
import Link from "next/link";
import { useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { api } from "@/services/api";
import type { FinancialData } from "@/types";

export default function FinancialsPage() {
  const { ticker } = useParams<{ ticker: string }>();
  const [reload, setReload] = useState(0);
  const [result, setResult] = useState<{ ticker: string; rows: FinancialData[]; loading: boolean; error: string | null }>({
    ticker: "", rows: [], loading: true, error: null,
  });

  useEffect(() => {
    let active = true;
    setResult({ ticker, rows: [], loading: Boolean(ticker), error: null });
    if (!ticker) return () => { active = false; };
    (async () => {
      try {
        const rows = await api.get<FinancialData[]>(`/company/${encodeURIComponent(ticker)}/financials${reload ? "?refresh=true" : ""}`);
        if (!Array.isArray(rows)) throw new Error("Invalid financial statement response.");
        if (active) setResult({ ticker, rows, loading: false, error: null });
      } catch (e) {
        if (active) setResult({ ticker, rows: [], loading: false, error: e instanceof Error ? e.message : "Financial statements unavailable." });
      }
    })();
    return () => { active = false; };
  }, [ticker, reload]);

  const rows = result.ticker === ticker ? result.rows : [];
  const loading = result.ticker !== ticker || result.loading;
  const error = result.ticker === ticker ? result.error : null;

  const income = rows.filter((r) => r.statement_type === "income");
  const balance = rows.filter((r) => r.statement_type === "balance");
  const cashflow = rows.filter((r) => r.statement_type === "cashflow");
  const isMock = rows.some((r) => {
    const src = r.source;
    if (!src) return false;
    if (src.provider === "mock") return true;
    const rawMeta = src.raw_meta as Record<string, unknown> | undefined;
    return rawMeta?.is_mock === true;
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-bold break-words">{ticker} Financial Statements</h1>
        <button type="button" onClick={() => setReload((value) => value + 1)} disabled={loading}
          aria-label="Refresh financial statements" title="Refresh financial statements"
          className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded border border-terminal-border disabled:opacity-50">
          <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
        </button>
        <Link href={`/company/${ticker}`} className="text-sm text-blue-400">
          ← 返回概览
        </Link>
      </div>

      {isMock && (
        <div className="rounded border border-yellow-600/40 bg-yellow-900/20 px-4 py-2 text-sm text-yellow-200">
          当前展示的是演示财务数据（mock/demo），仅用于功能验证，不构成投资建议。
        </div>
      )}

      {loading && <p role="status" className="text-terminal-muted">加载中...</p>}
      {error && <p role="alert" className="text-red-400">{error}</p>}
      {!loading && !error && rows.length === 0 && (
        <p className="text-terminal-muted">财务数据不可用。</p>
      )}

      {!loading && !error && rows.length > 0 && <>
        <StatementTable title="Income Statement" rows={income} />
        <StatementTable title="Balance Sheet" rows={balance} />
        <StatementTable title="Cash Flow" rows={cashflow} />
      </>}
    </div>
  );
}

function StatementTable({ title, rows }: { title: string; rows: FinancialData[] }) {
  const [phonePeriod, setPhonePeriod] = useState("");
  const selectedPeriod = rows.some(row => row.period === phonePeriod) ? phonePeriod : rows[0]?.period;
  const keys = Array.from(new Set(rows.flatMap((row) => Object.keys(row.data)))).filter(
    (k) => !["period", "fiscal_year", "is_actual", "statement_type", "currency", "unit"].includes(k)
  );
  const source = record(rows[0]?.source);
  const meta = record(record(source.statements)[rows[0]?.statement_type]);
  const fieldUnits = record(meta.field_units);
  const workbook = source.source_type === "user_workbook";
  const missingFormulas = Object.values(record(meta.missing_formula_cells))
    .reduce<number>((count, value) => count + Object.keys(record(value)).length, 0);
  const excludedForecasts = Array.isArray(meta.excluded_forecast_periods) ? meta.excluded_forecast_periods : [];
  const currency = text(meta.currency) || rows[0]?.currency || "未声明";
  const unit = text(meta.unit) || rows[0]?.unit || "未声明";
  return (
    <section className="border-t border-terminal-border pt-4">
      <h2 className="mb-3 text-base font-semibold">{title}</h2>
      {rows.length === 0 ? <p className="text-sm text-terminal-muted">该报表数据不可用。</p> : <>
      <div className="mb-3 space-y-1 break-words text-xs text-terminal-muted">
        <p>币种: {currency} · 单位: {unit} · 来源: {workbook ? "用户工作簿" : text(source.provider) || "未声明"}</p>
        {workbook && <>
          <p>工作簿: {text(source.workbook_name)} · Sheet: {text(meta.sheet)}</p>
          <p>工作簿修改时间: <time dateTime={text(source.last_modified)}>{text(source.last_modified) || "未声明"}</time></p>
          <p>历史/实际标记来自工作簿，不代表独立核验或 SEC 实时数据。{excludedForecasts.length > 0 && `已排除预测期: ${excludedForecasts.join(", ")}。`}</p>
          {missingFormulas > 0 && <p className="text-amber-300">{missingFormulas} 个历史公式无可用缓存，保留缺失值；未重新计算。</p>}
        </>}
      </div>
      <label className="phone-period-picker">查看报表期间<select aria-label={`${title} 手机报表期间`} value={selectedPeriod ?? ""} onChange={event=>setPhonePeriod(event.target.value)}>{rows.map(row=><option key={row.period} value={row.period}>{row.period} · {row.is_actual ? "历史/实际" : "预测"}</option>)}</select></label>
      <div className="overflow-x-auto" role="region" aria-label={`${title} 数据表`} tabIndex={0}>
      <table aria-label={title} className="phone-period-table w-full text-sm">
        <thead>
          <tr className="border-b border-terminal-border text-left text-terminal-muted">
            <th scope="col" className="px-4 py-2">指标</th>
            {rows.map((r) => (
              <th scope="col" key={r.period} data-mobile-hidden={r.period !== selectedPeriod ? "true" : undefined} className="px-4 py-2 text-right whitespace-nowrap">
                {r.period}
                <span className={`block text-xs font-normal ${r.is_actual ? "text-terminal-muted" : "text-amber-300"}`}>
                  {source.provider === "mock" ? "演示" : r.is_actual ? "历史/实际" : "预测"}
                </span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {keys.map((k) => (
            <tr key={k} className="border-b border-terminal-border/50 last:border-0">
              <th scope="row" className="min-w-48 px-4 py-2 text-left font-normal text-terminal-muted">
                {k}{fieldUnits[k] === "percent" ? " (%)" : text(fieldUnits[k]).includes("/share") ? ` (${text(fieldUnits[k])})` : ""}
              </th>
              {rows.map((r) => {
                const v = (r.data as Record<string, unknown>)[k];
                const missingFormula = text(record(record(meta.missing_formula_cells)[r.period])[k]);
                return (
                  <td key={r.period} data-mobile-hidden={r.period !== selectedPeriod ? "true" : undefined} className="px-4 py-2 text-right whitespace-nowrap"
                    title={missingFormula ? `${text(meta.sheet)}!${missingFormula}: 公式无可用缓存` : undefined}>
                    {typeof v === "number" && Number.isFinite(v)
                      ? fieldUnits[k] === "percent" ? `${(v * 100).toFixed(2)}%` : v.toLocaleString("en-US", { maximumFractionDigits: 4 })
                      : "—"}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
      </div>
      </>}
    </section>
  );
}

function record(value: unknown): Record<string, unknown> {
  return value != null && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : {};
}

function text(value: unknown): string {
  return typeof value === "string" ? value : "";
}
