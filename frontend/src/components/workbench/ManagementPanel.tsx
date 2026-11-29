"use client";

import { useState } from "react";
import { ExternalLink, RefreshCw } from "lucide-react";
import { request, workbookPath } from "./types";
import { SafeExternalLink } from "@/utils/SafeExternalLink";
import styles from "./workbench.module.css";
import { useData } from "./usePanelData";

type ManagementArticle = {
  id: string;
  title: string;
  url: string;
  date: string;
  date_basis?: string;
  source: string;
  kind: string;
  key_points: string[];
  excerpt: string;
  summary_basis: string;
  checked_at: string;
};

export function ManagementPanel({ ticker }: { ticker: string }) {
  const [refresh, setRefresh] = useState(0);
  const { data, error } = useData<{
    articles: ManagementArticle[];
    failures: { url: string; error: string }[];
    retrieved_at: string;
  }>(workbookPath(ticker, `/management?refresh=${refresh > 0}&request=${refresh}`));
  return (
    <section>
      <div className={styles.caseBar}>
        <h2>管理层预期与访谈</h2>
        <button
          title="更新管理层资料"
          aria-label="更新管理层资料"
          onClick={() => setRefresh((n) => n + 1)}
        >
          <RefreshCw size={16} />
        </button>
        <span>{data?.retrieved_at ? new Date(data.retrieved_at).toLocaleString() : ""}</span>
      </div>
      {error && <p role="alert">{error}</p>}
      {!data && !error && <p role="status">核验官方文章与发布时间…</p>}
      {data?.articles.map((article) => (
        <article key={article.id} className={styles.briefing}>
          <div className={styles.caseBar}>
            <h3>
              <SafeExternalLink url={article.url}>
                {article.title} <ExternalLink size={14} />
              </SafeExternalLink>
            </h3>
          </div>
          <p>
            {article.date} {article.date_basis} · {article.source} ·{" "}
            {article.kind === "event_notice"
              ? "电话会日程（非访谈）"
              : article.kind === "interview"
                ? "访谈 / 电话会"
                : "业绩 / 管理层预期"}
          </p>
          <ul>
            {article.key_points.map((point, index) => (
              <li key={index}>{point}</li>
            ))}
          </ul>
          <blockquote>{article.excerpt}…</blockquote>
          <p>
            {article.summary_basis} · 链接核验 {new Date(article.checked_at).toLocaleString()}
          </p>
        </article>
      ))}
      {data && !data.articles.length && (
        <p>尚未取得带明确日期和可读取正文的官方文章；未将网站首页标作最新访谈。</p>
      )}
      {data?.failures.length ? (
        <details>
          <summary>未能读取的来源 ({data.failures.length})</summary>
          {data.failures.map((row) => (
            <p key={row.url}>
              {row.url} · {row.error}
            </p>
          ))}
        </details>
      ) : null}
    </section>
  );
}
