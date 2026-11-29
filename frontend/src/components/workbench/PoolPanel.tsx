"use client";

import { useState } from "react";
import { ExternalLink } from "lucide-react";
import { formatted } from "./types";
import { SafeExternalLink } from "@/utils/SafeExternalLink";
import styles from "./workbench.module.css";
import { useData } from "./usePanelData";

type PoolRow = {
  ticker: string;
  currency?: string;
  quote_currency?: string;
  price?: number;
  valuation_price?: number;
  base?: number;
  bear?: number;
  bull?: number;
  below_base?: boolean;
  revision?: number;
  updated_at?: string;
  wacc?: number;
  pe_ratio?: number;
  error?: string;
};
export function PoolPanel({
  pool,
  onSelect,
}: {
  pool: { ticker: string; currency: string; engine_available?: boolean; warnings?: string[] }[];
  onSelect: (ticker: string) => void;
}) {
  const [query, setQuery] = useState(""),
    [onlyBelow, setOnlyBelow] = useState(false),
    [minUpside, setMinUpside] = useState("");
  const { data, error } = useData<{ running: boolean; rows: PoolRow[] }>("/monitor/overview", true);
  const events = useData<(PoolRow & { id: number })[]>("/monitor/events", true);
  const newsEvents = useData<
    {
      id: number;
      ticker: string;
      title: string;
      url: string;
      source: string;
      published_at: string;
      review_note: string;
      valuation_topics: string[];
    }[]
  >("/monitor/news-events", true);
  const visiblePool = pool.filter((model) => {
    const row = data?.rows.find((r) => r.ticker === model.ticker);
    return (
      model.ticker.includes(query.toUpperCase()) &&
      (!onlyBelow || row?.below_base) &&
      (minUpside === "" ||
        (row?.base != null &&
          row.valuation_price != null &&
          row.valuation_price > 0 &&
          (row.base / row.valuation_price - 1) * 100 >= Number(minUpside)))
    );
  });
  return (
    <section>
      <div className={styles.caseBar}>
        <h2>股票池 · {pool.length} 个原始模型</h2>
        <a
          href="/api/workbooks/portfolio/export"
          download
          title="按各股票已保存修订、由原工作簿公式计算的三情景汇总"
        >
          导出核心持仓汇总
        </a>
      </div>
      <p>
        {!data
          ? "正在读取监控状态…"
          : data.running
            ? "终端运行中自动监控已保存模型；首次加载逐只计算。"
            : "监控尚未运行。"}
      </p>
      {error && <p role="alert">{error}</p>}
      <div className={styles.caseBar}>
        <input
          aria-label="筛选股票代码"
          placeholder="股票代码"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        <label>
          <input
            type="checkbox"
            checked={onlyBelow}
            onChange={(e) => setOnlyBelow(e.target.checked)}
          />
          仅股价低于 Base
        </label>
        <label>
          最低上行空间 %{" "}
          <input
            type="number"
            aria-label="最低上行空间"
            value={minUpside}
            onChange={(e) => setMinUpside(e.target.value)}
          />
        </label>
        <span>
          {visiblePool.length} / {pool.length}
        </span>
      </div>
      <div className={styles.tableScroll}>
        <table className={styles.mobileRecords}>
          <thead>
            <tr>
              {[
                "股票",
                "市价",
                "Bear",
                "Base",
                "Bull",
                "模型币种",
                "修订",
                "状态",
                "WACC",
                "P/E",
              ].map((label) => (
                <th key={label}>{label}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {visiblePool.map((model) => {
              const row = data?.rows.find((r) => r.ticker === model.ticker);
              return (
                <tr key={model.ticker}>
                  <td data-label="股票">
                    <button onClick={() => onSelect(model.ticker)}>{model.ticker}</button>
                    {model.warnings?.length ? (
                      <span role="img" aria-label="模型口径提示" title={model.warnings.join("\n")}>
                        {" "}
                        ⚠
                      </span>
                    ) : null}
                    {model.engine_available === false ? (
                      <span title="公司页 DCF 引擎不复现此工作簿的现金流链；工作台按原公式计算">
                        {" "}
                        ·仅原公式
                      </span>
                    ) : null}
                  </td>
                  <td data-label="市价">
                    {formatted(row?.price)} {row?.quote_currency}
                  </td>
                  <td data-label="Bear">{formatted(row?.bear)}</td>
                  <td data-label="Base">{formatted(row?.base)}</td>
                  <td data-label="Bull">{formatted(row?.bull)}</td>
                  <td data-label="模型币种">{model.currency}</td>
                  <td data-label="修订">{row?.revision ?? "—"}</td>
                  <td data-label="状态" className={row?.below_base ? styles.warning : undefined}>
                    {row?.error ||
                      (row?.below_base
                        ? "股价低于 Base"
                        : row?.base != null
                          ? "监控中"
                          : "计算中…")}
                  </td>
                  <td data-label="WACC">{formatted(row?.wacc, "%")}</td>
                  <td data-label="P/E">{formatted(row?.pe_ratio)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <h2>触发记录</h2>
      {events.data?.length ? (
        <table className={styles.mobileRecords}>
          <thead>
            <tr>
              <th>股票</th>
              <th>触发时间</th>
              <th>市价</th>
              <th>Base</th>
              <th>模型版本</th>
            </tr>
          </thead>
          <tbody>
            {events.data.map((row) => (
              <tr key={row.id}>
                <td data-label="股票">{row.ticker}</td>
                <td data-label="触发时间">
                  {row.updated_at ? new Date(row.updated_at).toLocaleString() : "—"}
                </td>
                <td data-label="市价">
                  {formatted(row.price)} {row.quote_currency}
                </td>
                <td data-label="Base">
                  {formatted(row.base)} {row.currency}
                </td>
                <td data-label="模型版本">r{row.revision}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p>{events.error || "暂无触发记录。"}</p>
      )}
      <h2>重要信息待评估</h2>
      {newsEvents.data?.map((row) => (
        <article key={row.id} className={styles.briefing}>
          <SafeExternalLink url={row.url}>
            {row.ticker} · {row.title} <ExternalLink size={12} />
          </SafeExternalLink>
          <p>
            {row.source} · {new Date(row.published_at).toLocaleString()} ·{" "}
            {row.valuation_topics?.join("、")}
          </p>
          <p>{row.review_note}</p>
        </article>
      ))}
      {!newsEvents.data?.length && <p>{newsEvents.error || "暂无近两日的重要信息记录。"}</p>}
    </section>
  );
}
