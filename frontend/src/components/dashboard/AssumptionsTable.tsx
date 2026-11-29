"use client";

import { Download } from "lucide-react";
import { useEffect, useState } from "react";

export interface AssumptionRow {
  metric: string;
  y2026e: string;
  y2027e: string;
  y2028e: string;
  y2029e: string;
  y2030e: string;
}

interface Props {
  rows?: AssumptionRow[];
  wacc?: number | null;
  terminalGrowth?: number | null;
  onRowsChange?: (rows: AssumptionRow[]) => void;
  onExport?: () => void;
  onEdit?: () => void;
}

const YEARS: (keyof AssumptionRow)[] = ["y2026e", "y2027e", "y2028e", "y2029e", "y2030e"];
const EMPTY = "--";

export const defaultAssumptionRows: AssumptionRow[] = [
  { metric: "Revenue Growth", y2026e: EMPTY, y2027e: EMPTY, y2028e: EMPTY, y2029e: EMPTY, y2030e: EMPTY },
  { metric: "EBIT Margin", y2026e: EMPTY, y2027e: EMPTY, y2028e: EMPTY, y2029e: EMPTY, y2030e: EMPTY },
  { metric: "Tax Rate", y2026e: EMPTY, y2027e: EMPTY, y2028e: EMPTY, y2029e: EMPTY, y2030e: EMPTY },
  { metric: "D&A % Revenue", y2026e: EMPTY, y2027e: EMPTY, y2028e: EMPTY, y2029e: EMPTY, y2030e: EMPTY },
  { metric: "CapEx % Revenue", y2026e: EMPTY, y2027e: EMPTY, y2028e: EMPTY, y2029e: EMPTY, y2030e: EMPTY },
  { metric: "NWC % Revenue", y2026e: EMPTY, y2027e: EMPTY, y2028e: EMPTY, y2029e: EMPTY, y2030e: EMPTY },
];

export default function AssumptionsTable({
  rows = defaultAssumptionRows,
  wacc,
  terminalGrowth,
  onRowsChange,
  onExport,
  onEdit,
}: Props) {
  const [draft, setDraft] = useState(rows);
  const [phoneYear, setPhoneYear] = useState<keyof AssumptionRow>(YEARS[0]);

  useEffect(() => setDraft(rows), [rows]);

  const updateCell = (rowIndex: number, year: keyof AssumptionRow, value: string) => {
    setDraft((previous) => previous.map((row, index) => index === rowIndex ? { ...row, [year]: value } : row));
  };

  return (
    <div className="panel">
      <div className="panel-header">
        <span>Key DCF Assumptions (Base Case)</span>
        <div className="flex items-center gap-2">
          {onExport && (
            <button onClick={onExport} className="text-terminal-accent hover:text-terminal-text text-xxs flex items-center gap-1">
              <Download className="w-3 h-3" /> Export Excel
            </button>
          )}
          {onEdit && (
            <button onClick={onEdit} className="text-terminal-muted hover:text-terminal-accent text-xxs flex items-center gap-1">
              Edit Assumptions
            </button>
          )}
        </div>
      </div>
      <label className="phone-period-picker">编辑预测年份<select aria-label="手机DCF假设年份" value={phoneYear} onChange={event=>setPhoneYear(event.target.value as keyof AssumptionRow)}>{YEARS.map(year=><option key={year} value={year}>{year.replace("y", "").toUpperCase()}</option>)}</select><small>一次编辑一年；切换年份保留其他年份输入。</small></label>
      <div className="overflow-x-auto">
        <table className="phone-period-table w-full text-xs">
          <thead>
            <tr className="border-b border-terminal-border text-terminal-muted">
              <th className="text-left px-4 py-2 font-medium">Metric</th>
              {YEARS.map((year) => <th key={year} data-mobile-hidden={year !== phoneYear ? "true" : undefined} className="text-right px-2 py-2 font-medium">{year.replace("y", "").toUpperCase()}</th>)}
            </tr>
          </thead>
          <tbody>
            {draft.map((row, rowIndex) => (
              <tr key={row.metric} className="border-b border-terminal-border/50 hover:bg-terminal-bg/50">
                <td className="px-4 py-2 text-terminal-text font-medium">{row.metric}</td>
                {YEARS.map((year) => (
                  <td key={year} data-mobile-hidden={year !== phoneYear ? "true" : undefined} className="text-right px-1 py-1">
                    <input
                      type="text"
                      aria-label={`${row.metric} ${year.replace("y", "").toUpperCase()}`}
                      inputMode="decimal"
                      value={row[year]}
                      onChange={(event) => updateCell(rowIndex, year, event.target.value)}
                      onBlur={() => onRowsChange?.(draft)}
                      className="w-full min-w-[3.5rem] rounded border border-transparent bg-transparent px-1 py-1 text-right text-terminal-muted hover:border-terminal-border focus:border-terminal-accent focus:bg-terminal-bg focus:text-terminal-text outline-none"
                    />
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="p-4 grid grid-cols-2 gap-4 border-t border-terminal-border">
        <div className="panel p-3">
          <div className="label-muted mb-1">WACC</div>
          <div className="text-base font-bold text-terminal-text">{wacc != null && Number.isFinite(wacc) ? `${wacc.toFixed(1)}%` : EMPTY}</div>
        </div>
        <div className="panel p-3">
          <div className="label-muted mb-1">Terminal Growth</div>
          <div className="text-base font-bold text-terminal-text">{terminalGrowth != null && Number.isFinite(terminalGrowth) ? `${terminalGrowth.toFixed(1)}%` : EMPTY}</div>
        </div>
      </div>
    </div>
  );
}
