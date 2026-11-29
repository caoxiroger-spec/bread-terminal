"use client";

import { useEffect, useRef, useState } from "react";
import { ExternalLink, FileDown, RefreshCw } from "lucide-react";
import { formatted, request, workbookPath } from "./types";
import { SafeExternalLink } from "@/utils/SafeExternalLink";
import styles from "./workbench.module.css";
import { useData } from "./usePanelData";

type FilingFact = {
  metric: string;
  value: number;
  unit: string;
  start: string | null;
  end: string;
  filed: string;
  form: string;
  url: string;
  tag: string;
  period_type: string;
};
type FilingReview = {
  revision: number;
  data_available: boolean;
  error?: string;
  retrieved_at?: string;
  facts: FilingFact[];
  rows: {
    key: string;
    label: string;
    period: string;
    current: number;
    proposed: number;
    changed: boolean;
    manual_conflict: boolean;
    fact: FilingFact;
  }[];
  config: { enabled: boolean; keys: string[] };
};

export function FilingsPanel({
  ticker,
  dirty,
  onSaved,
}: {
  ticker: string;
  dirty: boolean;
  onSaved: () => void;
}) {
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  const [version, setVersion] = useState(0),
    [selected, setSelected] = useState<string[]>([]),
    [period, setPeriod] = useState("");
  const [busy, setBusy] = useState(false),
    [notice, setNotice] = useState("");
  const { data, error } = useData<FilingReview>(
    workbookPath(ticker, `/filing-review?refresh=${version > 0}&request=${version}`),
  );
  useEffect(() => {
    setSelected([]);
    setPeriod("");
    setNotice("");
  }, [ticker]);
  useEffect(() => {
    if (data) setSelected(data.config.keys);
  }, [data]);
  const save = async (automatic: boolean | null) => {
    if (!data || dirty) return;
    setBusy(true);
    setNotice("");
    try {
      if (automatic == null) {
        const result = await request<{ updated: string[] }>(workbookPath(ticker, "/filing-sync"), {
          revision: data.revision,
          keys: selected,
        });
        if (!mounted.current) return;
        setNotice(`已同步 ${result.updated.length} 个实际数据单元格`);
        onSaved();
      } else {
        await request(
          workbookPath(ticker, "/filing-sync"),
          { enabled: automatic, keys: selected },
          "PUT",
        );
        if (!mounted.current) return;
        setNotice(automatic ? "已启用所选映射自动同步" : "已暂停自动同步");
      }
      setVersion((n) => n + 1);
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "财报同步失败");
    } finally {
      setBusy(false);
    }
  };
  const periods = Array.from(new Set(data?.facts.map((row) => row.end)));
  const actualPeriod = period || periods[0];
  return (
    <section>
      <div className={styles.caseBar}>
        <h2>财报事实与更新</h2>
        <button
          title="重新抓取 SEC 财报"
          aria-label="重新抓取 SEC 财报"
          onClick={() => setVersion((n) => n + 1)}
          disabled={busy}
        >
          <RefreshCw size={16} />
        </button>
        <span>
          {data?.retrieved_at ? new Date(data.retrieved_at).toLocaleString() : "SEC EDGAR"}
        </span>
      </div>
      {(error || data?.error) && <p role="alert">{error || data?.error}</p>}
      {notice && <p role="status">{notice}</p>}
      {!data && !error ? (
        <p>正在获取披露事实…</p>
      ) : data?.data_available ? (
        <>
          <div className={styles.caseBar}>
            <label>
              报表截止日{" "}
              <select
                aria-label="财报截止日"
                value={actualPeriod}
                onChange={(e) => setPeriod(e.target.value)}
              >
                {periods.map((end) => (
                  <option key={end}>{end}</option>
                ))}
              </select>
            </label>
            <span>原披露单位；累计期间与单季度分列</span>
          </div>
          <div className={styles.tableScroll}>
            <table className={styles.mobileRecords} aria-label="SEC 披露事实">
              <thead>
                <tr>
                  {["指标", "期间", "口径", "披露数值", "单位", "披露日期", "原始文件"].map((x) => (
                    <th key={x}>{x}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {data.facts
                  .filter((row) => row.end === actualPeriod)
                  .map((row, i) => (
                    <tr key={`${row.tag}-${row.start}-${i}`}>
                      <th data-label="指标">{row.metric}</th>
                      <td data-label="期间">
                        {row.start || "期末"} / {row.end}
                      </td>
                      <td data-label="口径">
                        {
                          (
                            {
                              annual: "年度",
                              quarter: "季度",
                              instant: "时点",
                              year_to_date: "累计",
                            } as Record<string, string>
                          )[row.period_type]
                        }
                      </td>
                      <td data-label="披露数值">{formatted(row.value)}</td>
                      <td data-label="单位">{row.unit}</td>
                      <td data-label="披露日期">{row.filed}</td>
                      <td data-label="原始文件">
                        <SafeExternalLink url={row.url}>
                          {row.form} <ExternalLink size={12} />
                        </SafeExternalLink>
                      </td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
          <h3>年度模型映射</h3>
          <div className={styles.caseBar}>
            <button
              onClick={() =>
                setSelected(data.rows.filter((row) => !row.manual_conflict).map((row) => row.key))
              }
              disabled={busy}
            >
              选择已匹配数据
            </button>
            <button onClick={() => save(null)} disabled={dirty || busy || !selected.length}>
              <FileDown size={15} />
              回填并保存修订
            </button>
            <label>
              <input
                type="checkbox"
                aria-label="自动同步所选财报映射"
                checked={data.config.enabled}
                disabled={dirty || busy || (!selected.length && !data.config.enabled)}
                onChange={(e) => save(e.target.checked)}
              />{" "}
              自动同步所选映射
            </label>
            {dirty && <span className={styles.warning}>存在未保存假设，财报回填暂不可用</span>}
          </div>
          <div className={styles.tableScroll}>
            <table className={styles.mobileRecords} aria-label="财报回填映射">
              <thead>
                <tr>
                  {[
                    "同步",
                    "原单元格",
                    "指标",
                    "财年",
                    "Base 当前值",
                    "披露值（模型单位）",
                    "状态",
                  ].map((x) => (
                    <th key={x}>{x}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {data.rows.map((row) => (
                  <tr key={row.key}>
                    <td data-label="同步">
                      <input
                        type="checkbox"
                        aria-label={`同步 ${row.key}`}
                        checked={selected.includes(row.key)}
                        disabled={row.manual_conflict || busy}
                        onChange={(e) =>
                          setSelected((prev) =>
                            e.target.checked
                              ? [...prev, row.key]
                              : prev.filter((key) => key !== row.key),
                          )
                        }
                      />
                    </td>
                    <td data-label="原单元格">{row.key}</td>
                    <th data-label="指标">{row.label}</th>
                    <td data-label="财年">{row.period}</td>
                    <td data-label="Base 当前值">{formatted(row.current)}</td>
                    <td data-label="披露值（模型单位）">{formatted(row.proposed)}</td>
                    <td data-label="状态">
                      {row.manual_conflict
                        ? "手工修订，未自动覆盖"
                        : row.changed
                          ? "披露值发生变化"
                          : "一致"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      ) : null}
    </section>
  );
}
