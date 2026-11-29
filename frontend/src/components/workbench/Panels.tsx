"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { usePolling } from "@/hooks/usePolling";
import { RefreshCw, FileDown, ExternalLink, Save, Pencil, X } from "lucide-react";
import { Calculation, CaseName, formatted, request, workbookPath } from "./types";
import { SafeExternalLink } from "@/utils/SafeExternalLink";
import styles from "./workbench.module.css";

function useData<T>(path: string, polling = false) {
  const [data, setData] = useState<T | null>(null), [error, setError] = useState("");
  const load = useCallback(async (tick?: { isStale: () => boolean }) => {
    try {
      const value = await request<T>(path);
      if (tick?.isStale()) return;
      setData(value);
      setError("");
    } catch (e) {
      if (tick?.isStale()) return;
      setError(e instanceof Error ? e.message : "数据不可用");
    }
  }, [path]);
  useEffect(() => {
    setData(null);
    setError("");
  }, [path]);
  useEffect(() => {
    if (polling) {
      return;
    }
    let live = true;
    void load({ isStale: () => !live });
    return () => { live = false; };
  }, [load, polling]);
  usePolling(load, 15_000, polling);
  return { data, error };
}
type PoolRow = { ticker: string; currency?: string; quote_currency?: string; price?: number; valuation_price?: number; base?: number; bear?: number; bull?: number; below_base?: boolean; revision?: number; updated_at?: string; wacc?: number; pe_ratio?: number; error?: string };
export function PoolPanel({ pool, onSelect }: { pool: { ticker: string; currency: string; engine_available?: boolean; warnings?: string[] }[]; onSelect: (ticker: string) => void }) {
  const [query, setQuery] = useState(""), [onlyBelow, setOnlyBelow] = useState(false), [minUpside, setMinUpside] = useState("");
  const { data, error } = useData<{ running: boolean; rows: PoolRow[] }>("/monitor/overview", true);
  const events = useData<(PoolRow & { id: number })[]>("/monitor/events", true);
  const newsEvents = useData<{id: number; ticker: string; title: string; url: string; source: string; published_at: string; review_note: string; valuation_topics: string[]}[]>("/monitor/news-events", true);
  const visiblePool = pool.filter(model => {const row = data?.rows.find(r => r.ticker === model.ticker); return model.ticker.includes(query.toUpperCase()) && (!onlyBelow || row?.below_base) && (minUpside === "" || (row?.base != null && row.valuation_price != null && row.valuation_price > 0 && (row.base / row.valuation_price - 1) * 100 >= Number(minUpside)));});
  return <section><div className={styles.caseBar}><h2>股票池 · {pool.length} 个原始模型</h2><a href="/api/workbooks/portfolio/export" download title="按各股票已保存修订、由原工作簿公式计算的三情景汇总">导出核心持仓汇总</a></div><p>{!data ? "正在读取监控状态…" : data.running ? "终端运行中自动监控已保存模型；首次加载逐只计算。" : "监控尚未运行。"}</p>{error && <p role="alert">{error}</p>}
    <div className={styles.caseBar}><input aria-label="筛选股票代码" placeholder="股票代码" value={query} onChange={e => setQuery(e.target.value)}/><label><input type="checkbox" checked={onlyBelow} onChange={e => setOnlyBelow(e.target.checked)}/>仅股价低于 Base</label><label>最低上行空间 % <input type="number" aria-label="最低上行空间" value={minUpside} onChange={e => setMinUpside(e.target.value)}/></label><span>{visiblePool.length} / {pool.length}</span></div>
    <div className={styles.tableScroll}><table className={styles.mobileRecords}><thead><tr>{["股票", "市价", "Bear", "Base", "Bull", "模型币种", "修订", "状态", "WACC", "P/E"].map((label) => <th key={label}>{label}</th>)}</tr></thead><tbody>{visiblePool.map((model) => { const row = data?.rows.find((r) => r.ticker === model.ticker); return <tr key={model.ticker}><td data-label="股票"><button onClick={() => onSelect(model.ticker)}>{model.ticker}</button>{model.warnings?.length ? <span role="img" aria-label="模型口径提示" title={model.warnings.join("\n")}> ⚠</span> : null}{model.engine_available === false ? <span title="公司页 DCF 引擎不复现此工作簿的现金流链；工作台按原公式计算"> ·仅原公式</span> : null}</td><td data-label="市价">{formatted(row?.price)} {row?.quote_currency}</td><td data-label="Bear">{formatted(row?.bear)}</td><td data-label="Base">{formatted(row?.base)}</td><td data-label="Bull">{formatted(row?.bull)}</td><td data-label="模型币种">{model.currency}</td><td data-label="修订">{row?.revision ?? "—"}</td><td data-label="状态" className={row?.below_base ? styles.warning : undefined}>{row?.error || (row?.below_base ? "股价低于 Base" : row?.base != null ? "监控中" : "计算中…")}</td><td data-label="WACC">{formatted(row?.wacc, "%")}</td><td data-label="P/E">{formatted(row?.pe_ratio)}</td></tr>; })}</tbody></table></div>
    <h2>触发记录</h2>{events.data?.length ? <table className={styles.mobileRecords}><thead><tr><th>股票</th><th>触发时间</th><th>市价</th><th>Base</th><th>模型版本</th></tr></thead><tbody>{events.data.map((row) => <tr key={row.id}><td data-label="股票">{row.ticker}</td><td data-label="触发时间">{row.updated_at ? new Date(row.updated_at).toLocaleString() : "—"}</td><td data-label="市价">{formatted(row.price)} {row.quote_currency}</td><td data-label="Base">{formatted(row.base)} {row.currency}</td><td data-label="模型版本">r{row.revision}</td></tr>)}</tbody></table> : <p>{events.error || "暂无触发记录。"}</p>}
    <h2>重要信息待评估</h2>{newsEvents.data?.map(row => <article key={row.id} className={styles.briefing}><SafeExternalLink url={row.url}>{row.ticker} · {row.title} <ExternalLink size={12}/></SafeExternalLink><p>{row.source} · {new Date(row.published_at).toLocaleString()} · {row.valuation_topics?.join("、")}</p><p>{row.review_note}</p></article>)}{!newsEvents.data?.length && <p>{newsEvents.error || "暂无近两日的重要信息记录。"}</p>}
  </section>;
}
export function RatiosPanel({ calculation, scenario }: { calculation: Calculation | null; scenario: CaseName }) {
  const rows = calculation?.cases[scenario].ratios || [];
  const [phonePeriod, setPhonePeriod] = useState("");
  const selectedPeriod = rows.some(row=>row.period === phonePeriod) ? phonePeriod : rows[0]?.period;
  if (!rows.length) return null;
  return <section><h2>财务比率</h2><p>按当前情景报表计算；缺少分子、正分母或期初余额时保留空值。</p><label className={styles.mobileView}>查看比率期间<select aria-label="手机财务比率期间" value={selectedPeriod ?? ""} onChange={event=>setPhonePeriod(event.target.value)}>{rows.map(row=><option key={row.period} value={row.period}>{row.period}</option>)}</select></label><div className={styles.tableScroll}><table aria-label="财务比率" className="phone-period-table"><thead><tr><th>指标 / 计算口径</th>{rows.map((row) => <th key={row.period} data-mobile-hidden={row.period !== selectedPeriod ? "true" : undefined}>{row.period}</th>)}</tr></thead><tbody>{Object.keys(rows[0].metrics).map((name) => <tr key={name}><th>{name}<p>{rows[0].metrics[name].formula}</p></th>{rows.map((row) => <td key={row.period} data-mobile-hidden={row.period !== selectedPeriod ? "true" : undefined}>{formatted(row.metrics[name].value, row.metrics[name].unit === "%" ? "%" : "")}{row.metrics[name].value != null && row.metrics[name].unit === "x" ? "x" : ""}</td>)}</tr>)}</tbody></table></div></section>;
}
type Peer = { ticker: string; currency?: string; price?: number; market_cap?: number; pe_ratio?: number; forward_pe?: number; ev_ebitda?: number; ps_ratio?: number; dividend_yield?: number; market_time?: string; error?: string; roe?: number; roa?: number; ratio_source_url?: string; ratio_retrieved_at?: string; ratio_error?: string };
export function ComparablesPanel({ ticker }: { ticker: string }) {
  const [version, setVersion] = useState(0), [editing, setEditing] = useState(false), [peers, setPeers] = useState(""), [busy, setBusy] = useState(false), [notice, setNotice] = useState("");
  const { data, error } = useData<{ group: string; selection_basis: string; rows: Peer[]; median_pe: number | null; median_pe_sample: number }>(workbookPath(ticker, `/comparables?revision=${version}`));
  const save = async (reset = false) => {
    setBusy(true); setNotice("");
    try {await request(workbookPath(ticker, "/comparables"), {peers: reset ? [] : peers.toUpperCase().split(/[,，\s]+/).filter(Boolean)}, "PUT"); setEditing(false); setVersion(n => n + 1);}
    catch(e) {setNotice(e instanceof Error ? e.message : "保存可比公司失败");} finally {setBusy(false);}
  };
  return <section><div className={styles.caseBar}><h2>可比公司 · {data?.group || ticker}</h2><button title="修改可比公司" aria-label="修改可比公司" onClick={() => {setPeers(data?.rows.filter(row => row.ticker !== ticker).map(row => row.ticker).join(", ") || ""); setEditing(true);}}><Pencil size={15}/></button></div><p>{data?.selection_basis}</p>
    {editing && <div className={styles.caseBar}><label>可比公司代码 <input aria-label="可比公司代码" value={peers} onChange={e => setPeers(e.target.value)}/></label><button disabled={busy} onClick={() => save()}><Save size={15}/>保存公司组</button><button disabled={busy} onClick={() => save(true)}>恢复行业组</button><button title="关闭公司组编辑" aria-label="关闭公司组编辑" onClick={() => setEditing(false)}><X size={15}/></button></div>}
    {(error || notice) && <p role="alert">{error || notice}</p>}{!data ? <p role="status">获取可比公司实际行情…</p> : <><p>正值 P/E 中位数：{formatted(data.median_pe)}x · 有效样本 {data.median_pe_sample} 家（不含 {ticker}）。补充比率取自公开统计页，非同一时点实时重算。</p><div className={styles.tableScroll}><table className={styles.mobileRecords}><thead><tr>{["股票", "市价", "市值（十亿）", "P/E", "Forward P/E", "EV/EBITDA", "P/S", "ROE", "ROA", "报价时间 / 来源"].map((label) => <th key={label}>{label}</th>)}</tr></thead><tbody>{data.rows.map((row) => <tr key={row.ticker}><th data-label="股票">{row.ticker}</th><td data-label="市价">{formatted(row.price)} {row.currency}</td><td data-label="市值（十亿）">{formatted(row.market_cap == null ? null : row.market_cap / 1e9)} {row.currency}</td><td data-label="P/E">{formatted(row.pe_ratio)}</td><td data-label="Forward P/E">{formatted(row.forward_pe)}</td><td data-label="EV/EBITDA">{formatted(row.ev_ebitda)}</td><td data-label="P/S">{formatted(row.ps_ratio)}</td><td data-label="ROE">{formatted(row.roe, "%")}</td><td data-label="ROA">{formatted(row.roa, "%")}</td><td data-label="报价时间 / 来源">{row.error || (row.market_time ? new Date(row.market_time).toLocaleString() : "源未提供时间")}{row.ratio_source_url && <p><SafeExternalLink url={row.ratio_source_url}>比率来源 <ExternalLink size={12}/></SafeExternalLink></p>}{row.ratio_error && <p>{row.ratio_error}</p>}</td></tr>)}</tbody></table></div></>}</section>;
}

type FilingFact = { metric: string; value: number; unit: string; start: string | null; end: string; filed: string; form: string; url: string; tag: string; period_type: string };
type FilingReview = { revision: number; data_available: boolean; error?: string; retrieved_at?: string; facts: FilingFact[]; rows: {key: string; label: string; period: string; current: number; proposed: number; changed: boolean; manual_conflict: boolean; fact: FilingFact}[]; config: { enabled: boolean; keys: string[] } };
export function FilingsPanel({ticker, dirty, onSaved}: {ticker: string; dirty: boolean; onSaved: () => void}) {
  const mounted = useRef(true);
  useEffect(() => {mounted.current = true; return () => {mounted.current = false;};}, []);
  const [version, setVersion] = useState(0), [selected, setSelected] = useState<string[]>([]), [period, setPeriod] = useState("");
  const [busy, setBusy] = useState(false), [notice, setNotice] = useState("");
  const {data, error} = useData<FilingReview>(workbookPath(ticker, `/filing-review?refresh=${version > 0}&request=${version}`));
  useEffect(() => {setSelected([]); setPeriod(""); setNotice("");}, [ticker]);
  useEffect(() => {if(data) setSelected(data.config.keys);}, [data]);
  const save = async (automatic: boolean | null) => {
    if (!data || dirty) return;
    setBusy(true); setNotice("");
    try {
      if(automatic == null) {
        const result = await request<{updated: string[]}>(workbookPath(ticker, "/filing-sync"), {revision: data.revision, keys: selected});
        if (!mounted.current) return;
        setNotice(`已同步 ${result.updated.length} 个实际数据单元格`); onSaved();
      } else {
        await request(workbookPath(ticker, "/filing-sync"), {enabled: automatic, keys: selected}, "PUT");
        if (!mounted.current) return;
        setNotice(automatic ? "已启用所选映射自动同步" : "已暂停自动同步");
      }
      setVersion(n => n + 1);
    } catch(e) {setNotice(e instanceof Error ? e.message : "财报同步失败");} finally {setBusy(false);}
  };
  const periods = Array.from(new Set(data?.facts.map(row => row.end)));
  const actualPeriod = period || periods[0];
  return <section><div className={styles.caseBar}><h2>财报事实与更新</h2><button title="重新抓取 SEC 财报" aria-label="重新抓取 SEC 财报" onClick={() => setVersion(n => n + 1)} disabled={busy}><RefreshCw size={16}/></button><span>{data?.retrieved_at ? new Date(data.retrieved_at).toLocaleString() : "SEC EDGAR"}</span></div>
    {(error || data?.error) && <p role="alert">{error || data?.error}</p>}{notice && <p role="status">{notice}</p>}
    {!data && !error ? <p>正在获取披露事实…</p> : data?.data_available ? <>
      <div className={styles.caseBar}><label>报表截止日 <select aria-label="财报截止日" value={actualPeriod} onChange={e => setPeriod(e.target.value)}>{periods.map(end => <option key={end}>{end}</option>)}</select></label><span>原披露单位；累计期间与单季度分列</span></div>
      <div className={styles.tableScroll}><table className={styles.mobileRecords} aria-label="SEC 披露事实"><thead><tr>{["指标", "期间", "口径", "披露数值", "单位", "披露日期", "原始文件"].map(x => <th key={x}>{x}</th>)}</tr></thead><tbody>{data.facts.filter(row => row.end === actualPeriod).map((row, i) => <tr key={`${row.tag}-${row.start}-${i}`}><th data-label="指标">{row.metric}</th><td data-label="期间">{row.start || "期末"} / {row.end}</td><td data-label="口径">{({annual:"年度", quarter:"季度", instant:"时点", year_to_date:"累计"} as Record<string,string>)[row.period_type]}</td><td data-label="披露数值">{formatted(row.value)}</td><td data-label="单位">{row.unit}</td><td data-label="披露日期">{row.filed}</td><td data-label="原始文件"><SafeExternalLink url={row.url}>{row.form} <ExternalLink size={12}/></SafeExternalLink></td></tr>)}</tbody></table></div>
      <h3>年度模型映射</h3><div className={styles.caseBar}><button onClick={() => setSelected(data.rows.filter(row => !row.manual_conflict).map(row => row.key))} disabled={busy}>选择已匹配数据</button><button onClick={() => save(null)} disabled={dirty || busy || !selected.length}><FileDown size={15}/>回填并保存修订</button><label><input type="checkbox" aria-label="自动同步所选财报映射" checked={data.config.enabled} disabled={dirty || busy || (!selected.length && !data.config.enabled)} onChange={e => save(e.target.checked)}/> 自动同步所选映射</label>{dirty && <span className={styles.warning}>存在未保存假设，财报回填暂不可用</span>}</div>
      <div className={styles.tableScroll}><table className={styles.mobileRecords} aria-label="财报回填映射"><thead><tr>{["同步", "原单元格", "指标", "财年", "Base 当前值", "披露值（模型单位）", "状态"].map(x => <th key={x}>{x}</th>)}</tr></thead><tbody>{data.rows.map(row => <tr key={row.key}><td data-label="同步"><input type="checkbox" aria-label={`同步 ${row.key}`} checked={selected.includes(row.key)} disabled={row.manual_conflict || busy} onChange={e => setSelected(prev => e.target.checked ? [...prev, row.key] : prev.filter(key => key !== row.key))}/></td><td data-label="原单元格">{row.key}</td><th data-label="指标">{row.label}</th><td data-label="财年">{row.period}</td><td data-label="Base 当前值">{formatted(row.current)}</td><td data-label="披露值（模型单位）">{formatted(row.proposed)}</td><td data-label="状态">{row.manual_conflict ? "手工修订，未自动覆盖" : row.changed ? "披露值发生变化" : "一致"}</td></tr>)}</tbody></table></div>
    </> : null}
  </section>;
}

type ManagementArticle = {id: string; title: string; url: string; date: string; date_basis?: string; source: string; kind: string; key_points: string[]; excerpt: string; summary_basis: string; checked_at: string};
export function ManagementPanel({ticker}: {ticker: string}) {
  const [refresh, setRefresh] = useState(0);
  const {data, error} = useData<{articles: ManagementArticle[]; failures: {url: string; error: string}[]; retrieved_at: string}>(workbookPath(ticker, `/management?refresh=${refresh > 0}&request=${refresh}`));
  return <section><div className={styles.caseBar}><h2>管理层预期与访谈</h2><button title="更新管理层资料" aria-label="更新管理层资料" onClick={() => setRefresh(n => n + 1)}><RefreshCw size={16}/></button><span>{data?.retrieved_at ? new Date(data.retrieved_at).toLocaleString() : ""}</span></div>
    {error && <p role="alert">{error}</p>}{!data && !error && <p role="status">核验官方文章与发布时间…</p>}
    {data?.articles.map(article => <article key={article.id} className={styles.briefing}><div className={styles.caseBar}><h3><SafeExternalLink url={article.url}>{article.title} <ExternalLink size={14}/></SafeExternalLink></h3></div><p>{article.date} {article.date_basis} · {article.source} · {article.kind === "event_notice" ? "电话会日程（非访谈）" : article.kind === "interview" ? "访谈 / 电话会" : "业绩 / 管理层预期"}</p><ul>{article.key_points.map((point, index) => <li key={index}>{point}</li>)}</ul><blockquote>{article.excerpt}…</blockquote><p>{article.summary_basis} · 链接核验 {new Date(article.checked_at).toLocaleString()}</p></article>)}
    {data && !data.articles.length && <p>尚未取得带明确日期和可读取正文的官方文章；未将网站首页标作最新访谈。</p>}
    {data?.failures.length ? <details><summary>未能读取的来源 ({data.failures.length})</summary>{data.failures.map(row => <p key={row.url}>{row.url} · {row.error}</p>)}</details> : null}
  </section>;
}

export function OpinionsPanel({ticker}: {ticker: string}) {
  const {data, error} = useData<{estimates: {data_available: boolean; targets?: Record<string, number>; revenue?: Record<string, number|string>[]; earnings?: Record<string, number|string>[]; source_url?: string; assumption_disclosure?: string; error?: string; as_of?: string; conditions?: {period: string; period_end?: string; gross_margin?: number; operating_income?: number; free_cash_flow?: number}[]}; articles: {id: string; title: string; url: string; source: string; published_at: string; summary: string}[]}>(workbookPath(ticker, "/opinions"));
  return <section><h2>市场估值观点与预期</h2>{error && <p role="alert">{error}</p>}{!data && !error && <p role="status">获取机构目标价及盈利预期…</p>}
    {data && <><p>{data.estimates.assumption_disclosure || "未获取到可核验的聚合预期；新闻观点不代表市场共识。"}</p>
      {data.estimates.data_available ? <><div className={styles.caseBar}>{Object.entries(data.estimates.targets || {}).map(([key, number]) => <span key={key}>{({current:"现价", mean:"平均目标价", median:"中位目标价", low:"最低目标价", high:"最高目标价"} as Record<string,string>)[key] || key}：{formatted(number)}</span>)}</div><div className={styles.tableScroll}><table className={styles.mobileRecords}><thead><tr>{["预期指标", "期间（数据源口径）", "平均", "低", "高", "增速", "分析师人数"].map(x => <th key={x}>{x}</th>)}</tr></thead><tbody>{[["收入", data.estimates.revenue], ["EPS", data.estimates.earnings]].map(([name, periods]) => (periods as Record<string, number|string>[] || []).map(row => <tr key={`${name}-${row.period}`}><th data-label="预期指标">{String(name)}</th><td data-label="期间（数据源口径）">{row.period}</td><td data-label="平均">{formatted(row.avg)}</td><td data-label="低">{formatted(row.low)}</td><td data-label="高">{formatted(row.high)}</td><td data-label="增速">{formatted(row.growth, "%")}</td><td data-label="分析师人数">{formatted(row.numberOfAnalysts)}</td></tr>))}</tbody></table></div><SafeExternalLink url={data.estimates.source_url}>聚合预期来源 <ExternalLink size={12}/></SafeExternalLink></> : <p>{data.estimates.error || "聚合目标价 / 盈利预期暂不可用"}</p>}
      {data.estimates.as_of && <p>来源数据日期：{data.estimates.as_of}</p>}
      {!!data.estimates.conditions?.length && <div className={styles.tableScroll}><h3>公开预期对应的条件</h3><table className={styles.mobileRecords} aria-label="市场预期假设"><thead><tr><th>财年</th><th>期末</th><th>毛利率</th><th>经营利润（十亿美元）</th><th>FCF（十亿美元）</th></tr></thead><tbody>{data.estimates.conditions.map(row => <tr key={row.period}><th data-label="财年">{row.period}</th><td data-label="期末">{row.period_end || "—"}</td><td data-label="毛利率">{formatted(row.gross_margin, "%")}</td><td data-label="经营利润（十亿美元）">{formatted(row.operating_income == null ? null : row.operating_income / 1e9)}</td><td data-label="FCF（十亿美元）">{formatted(row.free_cash_flow == null ? null : row.free_cash_flow / 1e9)}</td></tr>)}</tbody></table></div>}
      {data.articles.map(article => <article key={article.id} className={styles.briefing}><SafeExternalLink url={article.url}>{article.title} <ExternalLink size={13}/></SafeExternalLink><p>{article.source} · {new Date(article.published_at).toLocaleString()}</p><p>{article.summary}</p></article>)}
    </>}
  </section>;
}
