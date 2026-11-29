"use client";

import { useParams, useSearchParams } from "next/navigation";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, apiUrl } from "@/services/api";
import type { ExportJobResponse, ExportStatus } from "@/types";

const EXPECTED_SHEETS = [
  "Cover", "Summary", "Assumptions", "Historical Financials", "Forecast",
  "DCF", "WACC", "Sensitivity", "Scenarios", "Valuation",
  "Market Data", "Stock News", "Sources",
];
const EXPORT_TIMEOUT_MS = 5 * 60 * 1000;

export default function ExportPage() {
  const { ticker } = useParams<{ ticker: string }>();
  const searchParams = useSearchParams();
  const assumptions = useMemo(() => {
    const raw = searchParams.get("assumptions");
    if (!raw) return undefined;
    try {
      return JSON.parse(decodeURIComponent(raw)) as Record<string, number>;
    } catch {
      return undefined;
    }
  }, [searchParams]);
  const [scenario, setScenario] = useState("base");
  const [unit, setUnit] = useState("millions");
  const [running, setRunning] = useState(false);
  const [status, setStatus] = useState<ExportStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const pollRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const deadlineRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const generation = useRef(0);
  const runningRef = useRef(false);
  const currentTicker = useRef(ticker);
  currentTicker.current = ticker;

  const stopPolling = useCallback(() => {
    generation.current += 1;
    runningRef.current = false;
    if (pollRef.current !== null) clearTimeout(pollRef.current);
    if (deadlineRef.current !== null) clearTimeout(deadlineRef.current);
    pollRef.current = null;
    deadlineRef.current = null;
  }, []);

  useEffect(() => {
    stopPolling();
    setRunning(false);
    setStatus(null);
    setError(null);
    return stopPolling;
  }, [ticker, stopPolling]);

  const startExport = async () => {
    if (runningRef.current) return;
    stopPolling();
    runningRef.current = true;
    const requestId = generation.current;
    const current = () => generation.current === requestId && currentTicker.current === ticker;
    const fail = (message: string) => {
      if (!current()) return;
      stopPolling();
      setRunning(false);
      setStatus(null);
      setError(message);
    };
    setError(null);
    setStatus(null);
    setRunning(true);
    // The deadline also covers a stalled create request or status request.
    deadlineRef.current = setTimeout(() => fail("Export timed out after 5 minutes. Check the backend before retrying."), EXPORT_TIMEOUT_MS);
    try {
      const res = await api.post<ExportJobResponse>("/export/excel", {
        ticker,
        scenario,
        unit,
        assumptions,
      });
      if (!current()) return;
      if (!res.file_id) throw new Error("The export service did not return a job ID.");
      const poll = async () => {
        if (!current()) return;
        try {
          const st = await api.get<ExportStatus>(`/export/${res.file_id}`);
          if (!current()) return;
          if (st.status === "not_found") {
            fail("Export job not found. The backend may have restarted; create a new export.");
            return;
          }
          if (!["pending", "running", "completed", "failed"].includes(st.status)) {
            fail("The export service returned an unknown job status.");
            return;
          }
          setStatus(st);
          if (st.status === "completed" || st.status === "failed") {
            stopPolling();
            setRunning(false);
          } else {
            pollRef.current = setTimeout(() => void poll(), 1500);
          }
        } catch (e) {
          fail((e as Error).message);
        }
      };
      pollRef.current = setTimeout(() => void poll(), 1500);
    } catch (e) {
      fail((e as Error).message);
    }
  };

  const download = () => {
    if (!status?.file_path) return;
    window.open(apiUrl(`/export/${status.file_id}/download`), "_blank");
  };

  const auditStatus = status?.audit?.summary;

  return (
    <div className="phone-export space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold">Excel 计算快照导出</h1>
        <Link href={`/company/${ticker}`} className="text-sm text-blue-400">← 返回概览</Link>
      </div>

      <p className="text-sm text-amber-300">导出文件保存当前假设与计算结果，不含输入修改后的公式联动；原始 Excel 模型保持不变。</p>
      <p className="text-sm text-terminal-muted">
        需要保留原模型公式、可在 Excel 内继续联动修改的文件，请使用{" "}
        <Link href={`/?ticker=${encodeURIComponent(ticker)}&view=assumptions`} className="text-blue-400 underline">模型工作台的原工作簿导出</Link>。
      </p>

      {/* 导出配置 */}
      <section className="panel p-5">
        <div className="panel-header mb-3">导出配置</div>
        <div className="grid gap-4 md:grid-cols-2">
          <div>
            <label htmlFor="export-scenario" className="mb-1 block text-xs text-terminal-muted">情景</label>
            <select id="export-scenario"
              value={scenario}
              disabled={running}
              onChange={(e) => setScenario(e.target.value)}
              className="w-full rounded-md border border-terminal-border bg-terminal-bg px-3 py-2 text-sm text-terminal-text"
            >
              <option value="base">Base</option>
              <option value="bull">Bull</option>
              <option value="bear">Bear</option>
            </select>
          </div>
          <div>
            <label htmlFor="export-unit" className="mb-1 block text-xs text-terminal-muted">单位</label>
            <select id="export-unit"
              value={unit}
              disabled={running}
              onChange={(e) => setUnit(e.target.value)}
              className="w-full rounded-md border border-terminal-border bg-terminal-bg px-3 py-2 text-sm text-terminal-text"
            >
              <option value="millions">百万 (Millions)</option>
              <option value="billions">十亿 (Billions)</option>
            </select>
          </div>
        </div>
        <div className="mt-4">
          <button
            onClick={startExport}
            disabled={running}
            className="rounded-md bg-terminal-accent px-5 py-2 text-sm font-semibold text-white transition-opacity hover:opacity-90 disabled:opacity-50"
          >
            {running ? "生成中…" : "生成 Excel 工作簿"}
          </button>
        </div>
        {error && <p role="alert" className="mt-3 text-sm text-red-400">{error}</p>}
      </section>

      {/* 进度 */}
      {running && status && status.status !== "completed" && status.status !== "failed" && (
        <section className="panel p-5">
          <div className="flex items-center justify-between">
            <span className="text-sm text-terminal-muted">任务状态</span>
            <span className="text-sm font-medium">{status.message ?? status.status}</span>
          </div>
          <div className="mt-3 h-2 overflow-hidden rounded bg-terminal-border/30">
            <div className="h-2 rounded bg-terminal-accent transition-all" style={{ width: `${status.progress}%` }} />
          </div>
        </section>
      )}

      {/* 失败 */}
      {status?.status === "failed" && (
        <div className="rounded-md border border-red-500/40 bg-red-500/10 p-4 text-sm text-red-300">
          导出失败: {status.error ?? status.message}
        </div>
      )}

      {/* 完成 */}
      {status?.status === "completed" && status.audit && (
        <>
          {status.is_demo && (
            <div className="rounded-md border border-amber-500/40 bg-amber-500/10 px-4 py-2 text-sm text-amber-300">
              当前为演示数据(Mock),导出的财务与市场数据并非真实数据,请勿用于投资决策。
            </div>
          )}

          <section className="panel p-5">
            <div className="panel-header mb-3">导出完成</div>
            <div className="flex flex-wrap items-center gap-4">
              <div>
                <div className="text-xs text-terminal-muted">文件名</div>
                <div className="text-sm font-medium">{status.filename}</div>
              </div>
              <button
                onClick={download}
                className="rounded-md bg-emerald-600 px-4 py-2 text-sm font-semibold text-white hover:opacity-90"
              >
                ⬇ 下载 .xlsx
              </button>
            </div>
            <div className="mt-4 flex flex-wrap gap-2">
              {EXPECTED_SHEETS.map((s) => (
                <span
                  key={s}
                  className={`rounded border px-2 py-0.5 text-xs ${
                    status.sheets?.includes(s)
                      ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-300"
                      : "border-terminal-border text-terminal-muted"
                  }`}
                >
                  {s}
                </span>
              ))}
            </div>
          </section>

          {/* 审计结果 */}
          <section className="panel p-5">
            <div className="panel-header mb-3">
              公式审计
              {auditStatus && (
                <span className="ml-3 text-xs font-normal text-terminal-muted">
                  <span className="text-emerald-400">{auditStatus.pass} pass</span>
                  {" · "}
                  <span className="text-amber-300">{auditStatus.warn} warn</span>
                  {" · "}
                  <span className="text-red-400">{auditStatus.fail} fail</span>
                  {" · "}
                  <span className="text-gray-400">{auditStatus.info} info</span>
                </span>
              )}
            </div>
            <div className="divide-y divide-terminal-border/50">
              {status.audit.items.map((it, idx) => (
                <AuditRow key={idx} item={it} />
              ))}
            </div>
          </section>
        </>
      )}
    </div>
  );
}

const STATUS_STYLE: Record<string, string> = {
  pass: "bg-emerald-500/15 text-emerald-400",
  warn: "bg-amber-500/15 text-amber-300",
  fail: "bg-red-500/15 text-red-400",
  info: "bg-gray-500/15 text-gray-300",
};

function AuditRow({ item }: { item: { check: string; status: string; message: string; details?: string } }) {
  return (
    <div className="phone-export-audit flex items-start gap-3 py-2.5">
      <span className="mt-0.5 w-16 shrink-0 rounded px-2 py-0.5 text-center text-xs font-medium text-white bg-blue-600/40">
        {item.check}
      </span>
      <span className={`mt-0.5 w-14 shrink-0 rounded px-2 py-0.5 text-center text-xs font-medium ${STATUS_STYLE[item.status] ?? STATUS_STYLE.info}`}>
        {item.status.toUpperCase()}
      </span>
      <div className="flex-1">
        <div className="text-sm text-terminal-fg">{item.message}</div>
        {item.details && <div className="text-xs text-terminal-muted">{item.details}</div>}
      </div>
    </div>
  );
}
