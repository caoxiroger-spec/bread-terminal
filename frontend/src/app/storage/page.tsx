"use client";
import { useCallback, useEffect, useMemo, useState } from "react";
import "./storage.css";
import { stamp, percent } from "./format";
import { SafeExternalLink } from "@/utils/SafeExternalLink";

type Price = {
  id: string;
  source_name: string;
  category: string;
  specification: string;
  price: number;
  currency: string | null;
  unit: string;
  comparison: string;
  change_pct: number | null;
  previous: number | null;
  raw_fields: Record<string, string>;
  quoted_at: string | null;
  collected_at: string;
  url: string;
  price_kind: string;
  stale: boolean;
  unit_note: string;
  cadence?: string;
};
type Event = {
  id: string;
  title: string;
  category: string;
  company: string;
  stage: string;
  published_at: string | null;
  collected_at: string;
  source_name: string;
  evidence: string;
  report_period: string | null;
  body: string;
  url: string;
  value?: number;
  unit?: string;
};
type Source = {
  id: string;
  name: string;
  url: string;
  status: string;
  error?: string;
  last_attempt?: string;
  last_success?: string;
};
type Desk = {
  updating: boolean;
  last_attempt: string | null;
  last_success: string | null;
  completed_at: string | null;
  last_error?: string;
  prices: Price[];
  events: Event[];
  sources: Source[];
  limitations: string[];
  history_count: number;
  universe: { stage: string; name: string; ticker: string }[];
  coverage: { prices: number; events: number; sources: number; successful_sources: number };
};
const tabs = [
  "全部",
  "监管公告",
  "公司公告",
  "业绩数据",
  "业绩发布",
  "管理层指引",
  "公司新闻",
  "产业事件",
];
export default function StoragePage() {
  const [data, setData] = useState<Desk | null>(null),
    [error, setError] = useState(""),
    [notice, setNotice] = useState(""),
    [busy, setBusy] = useState(false);
  const [query, setQuery] = useState(""),
    [category, setCategory] = useState("全部"),
    [stage, setStage] = useState("全部"),
    [product, setProduct] = useState("全部"),
    [days, setDays] = useState("全部");
  const load = useCallback(async () => {
    try {
      const r = await fetch("/api/storage-sector", { cache: "no-store" });
      if (!r.ok) throw Error(`HTTP ${r.status}`);
      setData(await r.json());
      setError("");
    } catch (e) {
      setError("读取失败，保留当前内容：" + String(e));
    }
  }, []);
  useEffect(() => {
    void load();
    const timer = setInterval(() => void load(), 5000);
    return () => clearInterval(timer);
  }, [load]);
  const refresh = async () => {
    setBusy(true);
    try {
      const r = await fetch("/api/storage-sector/refresh", { method: "POST" });
      if (!r.ok) throw Error(`HTTP ${r.status}`);
      const body = await r.json();
      setNotice(body.reason);
      await load();
    } catch (e) {
      setError("更新请求失败：" + String(e));
    } finally {
      setBusy(false);
    }
  };
  const events = useMemo(
    () =>
      data?.events.filter(
        (e) =>
          (category === "全部" || e.category === category) &&
          (stage === "全部" || e.stage === stage) &&
          (!query ||
            `${e.title} ${e.company} ${e.body}`.toLowerCase().includes(query.toLowerCase())) &&
          (days === "全部" ||
            (!!e.published_at &&
              Date.parse(e.published_at) >= Date.now() - Number(days) * 86400000)),
      ) || [],
    [data, category, stage, query, days],
  );
  const prices = useMemo(
    () =>
      data?.prices.filter(
        (p) =>
          (product === "全部" || p.category === product) &&
          (!query ||
            `${p.specification} ${p.category} ${p.source_name}`
              .toLowerCase()
              .includes(query.toLowerCase())),
      ) || [],
    [data, product, query],
  );
  const hbm = useMemo(
    () =>
      data?.events.filter(
        (e) =>
          /HBM/i.test(`${e.title} ${e.body}`) &&
          (stage === "全部" || e.stage === stage) &&
          (!query ||
            `${e.title} ${e.company} ${e.body}`.toLowerCase().includes(query.toLowerCase())) &&
          (days === "全部" ||
            (!!e.published_at &&
              Date.parse(e.published_at) >= Date.now() - Number(days) * 86400000)),
      ) || [],
    [data, stage, query, days],
  );
  return (
    <div className="storage-desk">
      <header className="storage-header">
        <div>
          <span className="storage-eyebrow">BREAD / MEMORY INTELLIGENCE</span>
          <h1>存储产业观察台</h1>
          <p>从芯片报价到供需、公告、指引与业绩。公开证据优先，不写入估值模型。</p>
        </div>
        <button onClick={() => void refresh()} disabled={busy || data?.updating}>
          {data?.updating ? "后台更新中…" : "立即更新"}
        </button>
      </header>
      {error && (
        <p role="alert" className="storage-alert">
          {error}
        </p>
      )}
      {notice && <p role="status">{notice}</p>}
      <section className="storage-status" aria-label="更新状态">
        <strong>{data?.updating ? "● 正在并行采集，页面可继续使用" : "● 最近成功缓存"}</strong>
        <span>最后尝试：{stamp(data?.last_attempt)}</span>
        <span>至少一源成功：{stamp(data?.last_success)}</span>
        <span>完成：{stamp(data?.completed_at)}</span>
      </section>
      {data?.last_error && <p role="alert">{data.last_error}</p>}
      {!data ? (
        <p>正在读取产业缓存…</p>
      ) : (
        <>
          <div className="storage-metrics">
            {[
              ["可核验报价", data.coverage.prices],
              ["信息条目", data.coverage.events],
              [
                "成功来源 / 已配置",
                `${data.coverage.successful_sources} / ${data.coverage.sources}`,
              ],
              ["报价历史快照", data.history_count],
            ].map(([label, n]) => (
              <div key={label}>
                <small>{label}</small>
                <b>{n}</b>
              </div>
            ))}
          </div>
          <section className="storage-panel storage-scope">
            <h2>口径与缺口</h2>
            <p>HBM：跟踪供需 / 认证 / 合同，不虚构每日现货价。股票价格不是存储芯片价格。</p>
            <details>
              <summary>数据边界、合约覆盖与使用限制</summary>
              <ul>
                {data.limitations.map((x) => (
                  <li key={x}>{x}</li>
                ))}
              </ul>
            </details>
          </section>
          <div className="storage-filters">
            <label>
              搜索公司 / 规格 / 关键词
              <input
                aria-label="搜索公司或规格"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="HBM / DDR5 / 美光 / 512Gb…"
              />
            </label>
            <label>
              产业环节
              <select
                aria-label="产业环节"
                value={stage}
                onChange={(e) => setStage(e.target.value)}
              >
                {["全部", ...Array.from(new Set(data.universe.map((x) => x.stage))), "产业链"].map(
                  (x) => (
                    <option key={x}>{x}</option>
                  ),
                )}
              </select>
            </label>
            <label>
              发布时间
              <select aria-label="发布时间" value={days} onChange={(e) => setDays(e.target.value)}>
                <option>全部</option>
                <option value="7">近7天</option>
                <option value="30">近30天</option>
                <option value="90">近90天</option>
              </select>
            </label>
          </div>
          <section className="storage-panel">
            <div className="storage-section-heading">
              <div>
                <h2>现货与公开合约报价</h2>
                <p>
                  涨跌仅使用源表同规格基期；周报与日报分开。跨来源不可直接比较。展开可查看原始字段。
                </p>
              </div>
              <select
                aria-label="报价品类"
                value={product}
                onChange={(e) => setProduct(e.target.value)}
              >
                {["全部", ...Array.from(new Set(data.prices.map((p) => p.category)))].map((x) => (
                  <option key={x}>{x}</option>
                ))}
              </select>
            </div>
            <div className="storage-table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>品类 / 规格</th>
                    <th>价格 / 单位</th>
                    <th>变动 / 基期</th>
                    <th>源报价时间</th>
                    <th>证据</th>
                  </tr>
                </thead>
                <tbody>
                  {prices.map((p) => (
                    <tr key={p.id}>
                      <td data-label="品类 / 规格">
                        <small>
                          {p.category} · {p.price_kind}
                          {p.cadence
                            ? ` · ${p.cadence === "monthly" ? "月频" : p.cadence === "weekly" ? "周频" : "日频"}`
                            : ""}
                        </small>
                        <strong>{p.specification}</strong>
                      </td>
                      <td data-label="价格 / 单位">
                        <b>{p.price.toLocaleString("en-US", { maximumFractionDigits: 3 })}</b>
                        <small>
                          {p.unit} {p.currency ? "" : "（币种待核）"}
                        </small>
                      </td>
                      <td data-label="变动 / 基期">
                        <span
                          className={
                            p.change_pct === null
                              ? ""
                              : p.change_pct > 0
                                ? "price-up"
                                : p.change_pct < 0
                                  ? "price-down"
                                  : ""
                          }
                        >
                          {percent(p.change_pct)}
                        </span>
                        <small>{p.comparison}</small>
                        {p.previous !== null && (
                          <small>
                            基期：{p.previous} {p.currency}
                          </small>
                        )}
                      </td>
                      <td data-label="源报价时间">
                        {stamp(p.quoted_at)}
                        {p.stale && <small className="storage-old">旧报价 / 时间待核</small>}
                        <small>采集：{stamp(p.collected_at)}</small>
                      </td>
                      <td data-label="证据">
                        <SafeExternalLink url={p.url}>{p.source_name} ↗</SafeExternalLink>
                        <details>
                          <summary>原始字段与口径</summary>
                          <p>{p.unit_note}</p>
                          <pre>{JSON.stringify(p.raw_fields, null, 2)}</pre>
                        </details>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {!prices.length && <p>没有匹配的公开报价；不使用模拟数字补齐。</p>}
          </section>
          <section className="storage-panel">
            <h2>HBM 供需 / 认证 / 合同</h2>
            <p>
              没有可核验的每日连续公开现货价单，因此这里不展示编造价格。仅列出原文明确提及 HBM
              的公告、指引或线索。
            </p>
            <div className="storage-events">
              {hbm.slice(0, 24).map((e) => (
                <article key={"hbm-" + e.id}>
                  <div className="storage-event-meta">
                    <span>{e.category}</span>
                    <span>
                      {e.stage} / {e.company || "跨产业链"}
                    </span>
                    <span>{e.evidence}</span>
                  </div>
                  <h3>
                    <SafeExternalLink url={e.url}>{e.title} ↗</SafeExternalLink>
                  </h3>
                  <small>
                    {e.source_name} · 发布：{stamp(e.published_at)}
                  </small>
                  {e.body && <p className="storage-excerpt">{e.body}</p>}
                </article>
              ))}
            </div>
            {!hbm.length && <p>当前筛选下没有可展示的 HBM 原文线索。</p>}
          </section>
          <section className="storage-panel">
            <h2>产业信息流</h2>
            <p>
              监管公告、官方发布、实际业绩、前瞻指引与新闻线索分开。按原文发布时间倒序，日期不详置后。
            </p>
            <div className="storage-tabs" role="tablist" aria-label="信息类型">
              {tabs.map((t) => (
                <button
                  key={t}
                  role="tab"
                  aria-selected={category === t}
                  onClick={() => setCategory(t)}
                >
                  {t}{" "}
                  {t === "全部"
                    ? data.events.length
                    : data.events.filter((e) => e.category === t).length}
                </button>
              ))}
            </div>
            <p>{events.length} 条匹配</p>
            <div className="storage-events">
              {events.slice(0, 150).map((e) => (
                <article key={e.id}>
                  <div className="storage-event-meta">
                    <span>{e.category}</span>
                    <span>
                      {e.stage} / {e.company || "跨产业链"}
                    </span>
                    <span>{e.evidence}</span>
                  </div>
                  <h3>
                    <SafeExternalLink url={e.url}>{e.title} ↗</SafeExternalLink>
                  </h3>
                  <small>
                    {e.source_name} · 发布：{stamp(e.published_at)}
                  </small>
                  {e.report_period && <p>报告期间：{e.report_period}</p>}
                  {e.value !== undefined && (
                    <p className="storage-financial">
                      {e.value.toLocaleString("en-US", { maximumFractionDigits: 4 })}{" "}
                      <small>{e.unit} · 原币种原单位，不换算</small>
                    </p>
                  )}
                  {e.body && <p className="storage-excerpt">{e.body}</p>}
                  <small>采集：{stamp(e.collected_at)}</small>
                </article>
              ))}
            </div>
            {events.length > 150 && <p>当前显示前150条，请使用环节、关键词或类型筛选收窄。</p>}
            {!events.length && (
              <p>
                暂无匹配的已核验条目。来源可能尚未发布、未覆盖或失败；不根据新闻标题推导指引和业绩。
              </p>
            )}
          </section>
          <section className="storage-panel">
            <h2>来源健康度</h2>
            <p>“最近成功”仅表示请求与解析成功，不表示原文今天更新；失败不清空历史成功缓存。</p>
            <div className="storage-sources">
              {data.sources.map((s) => (
                <div key={s.id}>
                  <SafeExternalLink url={s.url}>{s.name} ↗</SafeExternalLink>
                  <b>{s.status}</b>
                  <small>
                    尝试：{stamp(s.last_attempt)}
                    <br />
                    成功：{stamp(s.last_success)}
                  </small>
                  {s.error && <small className="storage-old">{s.error}</small>}
                </div>
              ))}
            </div>
          </section>
          <section className="storage-panel">
            <h2>产业链观察名单 · 不受工作簿限制</h2>
            <p>名单是研究宇宙，不表示每家公司官方公告已完整接入；覆盖以来源健康度为准。</p>
            <div className="storage-universe">
              {Array.from(new Set(data.universe.map((x) => x.stage))).map((s) => (
                <div key={s}>
                  <h3>{s}</h3>
                  <p>
                    {data.universe
                      .filter((x) => x.stage === s)
                      .map((x) => `${x.name} (${x.ticker})`)
                      .join(" · ")}
                  </p>
                </div>
              ))}
            </div>
          </section>
        </>
      )}
    </div>
  );
}
