"use client";

import { useState } from "react";
import { ExternalLink, Pencil, Save, X } from "lucide-react";
import { formatted, request, workbookPath } from "./types";
import { SafeExternalLink } from "@/utils/SafeExternalLink";
import styles from "./workbench.module.css";
import { useData } from "./usePanelData";

type Peer = {
  ticker: string;
  currency?: string;
  price?: number;
  market_cap?: number;
  pe_ratio?: number;
  forward_pe?: number;
  ev_ebitda?: number;
  ps_ratio?: number;
  dividend_yield?: number;
  market_time?: string;
  error?: string;
  roe?: number;
  roa?: number;
  ratio_source_url?: string;
  ratio_retrieved_at?: string;
  ratio_error?: string;
};

export function ComparablesPanel({ ticker }: { ticker: string }) {
  const [version, setVersion] = useState(0),
    [editing, setEditing] = useState(false),
    [peers, setPeers] = useState(""),
    [busy, setBusy] = useState(false),
    [notice, setNotice] = useState("");
  const { data, error } = useData<{
    group: string;
    selection_basis: string;
    rows: Peer[];
    median_pe: number | null;
    median_pe_sample: number;
  }>(workbookPath(ticker, `/comparables?revision=${version}`));
  const save = async (reset = false) => {
    setBusy(true);
    setNotice("");
    try {
      await request(
        workbookPath(ticker, "/comparables"),
        {
          peers: reset
            ? []
            : peers
                .toUpperCase()
                .split(/[,，\s]+/)
                .filter(Boolean),
        },
        "PUT",
      );
      setEditing(false);
      setVersion((n) => n + 1);
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "保存可比公司失败");
    } finally {
      setBusy(false);
    }
  };
  return (
    <section>
      <div className={styles.caseBar}>
        <h2>可比公司 · {data?.group || ticker}</h2>
        <button
          title="修改可比公司"
          aria-label="修改可比公司"
          onClick={() => {
            setPeers(
              data?.rows
                .filter((row) => row.ticker !== ticker)
                .map((row) => row.ticker)
                .join(", ") || "",
            );
            setEditing(true);
          }}
        >
          <Pencil size={15} />
        </button>
      </div>
      <p>{data?.selection_basis}</p>
      {editing && (
        <div className={styles.caseBar}>
          <label>
            可比公司代码{" "}
            <input
              aria-label="可比公司代码"
              value={peers}
              onChange={(e) => setPeers(e.target.value)}
            />
          </label>
          <button disabled={busy} onClick={() => save()}>
            <Save size={15} />
            保存公司组
          </button>
          <button disabled={busy} onClick={() => save(true)}>
            恢复行业组
          </button>
          <button
            title="关闭公司组编辑"
            aria-label="关闭公司组编辑"
            onClick={() => setEditing(false)}
          >
            <X size={15} />
          </button>
        </div>
      )}
      {(error || notice) && <p role="alert">{error || notice}</p>}
      {!data ? (
        <p role="status">获取可比公司实际行情…</p>
      ) : (
        <>
          <p>
            正值 P/E 中位数：{formatted(data.median_pe)}x · 有效样本 {data.median_pe_sample}{" "}
            家（不含 {ticker}）。补充比率取自公开统计页，非同一时点实时重算。
          </p>
          <div className={styles.tableScroll}>
            <table className={styles.mobileRecords}>
              <thead>
                <tr>
                  {[
                    "股票",
                    "市价",
                    "市值（十亿）",
                    "P/E",
                    "Forward P/E",
                    "EV/EBITDA",
                    "P/S",
                    "ROE",
                    "ROA",
                    "报价时间 / 来源",
                  ].map((label) => (
                    <th key={label}>{label}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {data.rows.map((row) => (
                  <tr key={row.ticker}>
                    <th data-label="股票">{row.ticker}</th>
                    <td data-label="市价">
                      {formatted(row.price)} {row.currency}
                    </td>
                    <td data-label="市值（十亿）">
                      {formatted(row.market_cap == null ? null : row.market_cap / 1e9)}{" "}
                      {row.currency}
                    </td>
                    <td data-label="P/E">{formatted(row.pe_ratio)}</td>
                    <td data-label="Forward P/E">{formatted(row.forward_pe)}</td>
                    <td data-label="EV/EBITDA">{formatted(row.ev_ebitda)}</td>
                    <td data-label="P/S">{formatted(row.ps_ratio)}</td>
                    <td data-label="ROE">{formatted(row.roe, "%")}</td>
                    <td data-label="ROA">{formatted(row.roa, "%")}</td>
                    <td data-label="报价时间 / 来源">
                      {row.error ||
                        (row.market_time
                          ? new Date(row.market_time).toLocaleString()
                          : "源未提供时间")}
                      {row.ratio_source_url && (
                        <p>
                          <SafeExternalLink url={row.ratio_source_url}>
                            比率来源 <ExternalLink size={12} />
                          </SafeExternalLink>
                        </p>
                      )}
                      {row.ratio_error && <p>{row.ratio_error}</p>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}
