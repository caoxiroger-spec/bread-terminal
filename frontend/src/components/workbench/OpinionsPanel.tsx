"use client";

import { ExternalLink } from "lucide-react";
import { formatted, workbookPath } from "./types";
import { SafeExternalLink } from "@/utils/SafeExternalLink";
import styles from "./workbench.module.css";
import { useData } from "./usePanelData";

export function OpinionsPanel({ ticker }: { ticker: string }) {
  const { data, error } = useData<{
    estimates: {
      data_available: boolean;
      targets?: Record<string, number>;
      revenue?: Record<string, number | string>[];
      earnings?: Record<string, number | string>[];
      source_url?: string;
      assumption_disclosure?: string;
      error?: string;
      as_of?: string;
      conditions?: {
        period: string;
        period_end?: string;
        gross_margin?: number;
        operating_income?: number;
        free_cash_flow?: number;
      }[];
    };
    articles: {
      id: string;
      title: string;
      url: string;
      source: string;
      published_at: string;
      summary: string;
    }[];
  }>(workbookPath(ticker, "/opinions"));
  return (
    <section>
      <h2>市场估值观点与预期</h2>
      {error && <p role="alert">{error}</p>}
      {!data && !error && <p role="status">获取机构目标价及盈利预期…</p>}
      {data && (
        <>
          <p>
            {data.estimates.assumption_disclosure ||
              "未获取到可核验的聚合预期；新闻观点不代表市场共识。"}
          </p>
          {data.estimates.data_available ? (
            <>
              <div className={styles.caseBar}>
                {Object.entries(data.estimates.targets || {}).map(([key, number]) => (
                  <span key={key}>
                    {(
                      {
                        current: "现价",
                        mean: "平均目标价",
                        median: "中位目标价",
                        low: "最低目标价",
                        high: "最高目标价",
                      } as Record<string, string>
                    )[key] || key}
                    ：{formatted(number)}
                  </span>
                ))}
              </div>
              <div className={styles.tableScroll}>
                <table className={styles.mobileRecords}>
                  <thead>
                    <tr>
                      {[
                        "预期指标",
                        "期间（数据源口径）",
                        "平均",
                        "低",
                        "高",
                        "增速",
                        "分析师人数",
                      ].map((x) => (
                        <th key={x}>{x}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {[
                      ["收入", data.estimates.revenue],
                      ["EPS", data.estimates.earnings],
                    ].map(([name, periods]) =>
                      ((periods as Record<string, number | string>[]) || []).map((row) => (
                        <tr key={`${name}-${row.period}`}>
                          <th data-label="预期指标">{String(name)}</th>
                          <td data-label="期间（数据源口径）">{row.period}</td>
                          <td data-label="平均">{formatted(row.avg)}</td>
                          <td data-label="低">{formatted(row.low)}</td>
                          <td data-label="高">{formatted(row.high)}</td>
                          <td data-label="增速">{formatted(row.growth, "%")}</td>
                          <td data-label="分析师人数">{formatted(row.numberOfAnalysts)}</td>
                        </tr>
                      )),
                    )}
                  </tbody>
                </table>
              </div>
              <SafeExternalLink url={data.estimates.source_url}>
                聚合预期来源 <ExternalLink size={12} />
              </SafeExternalLink>
            </>
          ) : (
            <p>{data.estimates.error || "聚合目标价 / 盈利预期暂不可用"}</p>
          )}
          {data.estimates.as_of && <p>来源数据日期：{data.estimates.as_of}</p>}
          {!!data.estimates.conditions?.length && (
            <div className={styles.tableScroll}>
              <h3>公开预期对应的条件</h3>
              <table className={styles.mobileRecords} aria-label="市场预期假设">
                <thead>
                  <tr>
                    <th>财年</th>
                    <th>期末</th>
                    <th>毛利率</th>
                    <th>经营利润（十亿美元）</th>
                    <th>FCF（十亿美元）</th>
                  </tr>
                </thead>
                <tbody>
                  {data.estimates.conditions.map((row) => (
                    <tr key={row.period}>
                      <th data-label="财年">{row.period}</th>
                      <td data-label="期末">{row.period_end || "—"}</td>
                      <td data-label="毛利率">{formatted(row.gross_margin, "%")}</td>
                      <td data-label="经营利润（十亿美元）">
                        {formatted(
                          row.operating_income == null ? null : row.operating_income / 1e9,
                        )}
                      </td>
                      <td data-label="FCF（十亿美元）">
                        {formatted(row.free_cash_flow == null ? null : row.free_cash_flow / 1e9)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {data.articles.map((article) => (
            <article key={article.id} className={styles.briefing}>
              <SafeExternalLink url={article.url}>
                {article.title} <ExternalLink size={13} />
              </SafeExternalLink>
              <p>
                {article.source} · {new Date(article.published_at).toLocaleString()}
              </p>
              <p>{article.summary}</p>
            </article>
          ))}
        </>
      )}
    </section>
  );
}
