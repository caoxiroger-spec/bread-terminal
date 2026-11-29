"use client";
import { useCallback, useEffect, useState } from "react";
import { usePolling, type PollingTick } from "@/hooks/usePolling";
import { Calculation, Cases, CaseName, Cell, Edit, Workbook, request, workbookPath } from "./types";
import { SafeExternalLink } from "@/utils/SafeExternalLink";
import NumberInput from "./NumberInput";
import styles from "./foundation.module.css";

type Target = { before: number; after: number; formula: string };
type Suggestion = { suggestion_id: string; status: string; cell_key: string; revision: number; targets: Partial<Record<CaseName, Target>>; updated_at?: string; evidence?: { source_url?: string } };
type Point = { value?: number | null; date?: string; source?: string; error?: string };
type Basis = { field_key?: string | null; relevant_reason?: string; relevant_evidence?: string; attribution?: string | null; gap?: string | null; omitted_unrelated?: boolean };
type PublicReference = { value?: number | null; unit?: string; source?: string; source_url?: string; filing_url?: string; benchmark_source_url?: string; observed_at?: string; published_at?: string; period?: string; retrieved_at?: string; last_checked_at?: string; frequency?: string; method?: string; stale?: boolean; error?: string; can_adopt?: boolean; inputs?: Record<string, {value: number; source?: string; source_url?: string; observed_at?: string; method?: string}> };
type FoundationRow = Cell & { basis?: Basis; public_reference?: PublicReference; model_basis_status?: string };
type Foundation = { revision: number; rows: FoundationRow[]; items: Suggestion[]; policy_rule: string; retrieved_at: string; revision_note?: { updated_at?: string | null; revision?: number; available?: boolean; display?: string }; rates: { ust10y?: Point; china_10y?: Point; fed_funds?: { lower?: number; upper?: number; date?: string; error?: string }; error?: string }; events: { items?: { title: string; url: string; published?: string; description?: string; decision?: { excerpt?: string; action?: string } }[]; error?: string } };
const show = (value: unknown, percent = false) => typeof value === "number" && Number.isFinite(value) ? `${(value * (percent ? 100 : 1)).toLocaleString("en-US", {minimumFractionDigits: 2, maximumFractionDigits: 2})}${percent ? "%" : ""}` : "数据不可用";
const time = (value?: string | null, empty = "没有可用时间") => { if (!value) return empty; const date = new Date(value); return Number.isNaN(date.getTime()) ? `时间无法解析：${value}` : `${date.toLocaleString("zh-CN", {timeZone: "Asia/Shanghai"})} 北京时间`; };

export default function AssumptionFoundation({ document, cases, calculation, scenario, currency, onEdit }: { document: Workbook; cases: Cases; calculation: Calculation | null; scenario: CaseName; currency: string; onEdit: (cell: Cell, change: Edit & {suggestion_id?: string}) => void }) {
  const [data, setData] = useState<Foundation | null>(null), [error, setError] = useState("");
  const [busy, setBusy] = useState(false), [saved, setSaved] = useState<Calculation | null>(null);
  useEffect(() => {
    let live = true;
    request<Calculation>(workbookPath(document.ticker, "/calculate"), {cases: document.cases}).then(value => {if (live) setSaved(value);}).catch(() => {if (live) setSaved(null);});
    return () => {live = false;};
  }, [document.ticker, document.revision]);
  const loadFoundation = useCallback(async ({ isStale }: PollingTick) => {
    try {
      const result = await request<Foundation>(workbookPath(document.ticker, "/foundation"));
      if (isStale()) return;
      setData(result);
      setError("");
    } catch (e) {
      if (isStale()) return;
      setError(e instanceof Error ? e.message : "宏观数据不可用");
    }
  }, [document.ticker, document.revision]);
  useEffect(() => {
    setData(null);
  }, [document.ticker, document.revision]);
  usePolling(loadFoundation, 60_000, true);
  const refresh = async () => {setBusy(true); try {setData(await request<Foundation>(`/${document.ticker}/foundation?refresh=true`)); setError("");} catch(e) {setError(e instanceof Error ? e.message : "刷新失败，保留上次数据");} finally {setBusy(false);}};
  const dismiss = async (item: Suggestion) => {try {await request(`/${document.ticker}/suggestions/${item.suggestion_id}/dismiss`, {note: "假设基础条件：人工忽略"}); setData(previous => previous && ({...previous, items: previous.items.map(p => p.suggestion_id === item.suggestion_id ? {...p, status: "dismissed"} : p)}));} catch(e) {setError(e instanceof Error ? e.message : "忽略失败");}};
  const rf = currency === "USD" ? data?.rates?.ust10y : currency === "CNY" ? data?.rates?.china_10y : null;
  const fed = data?.rates?.fed_funds;
  const rows = Array.isArray(data?.rows) ? data.rows : [];
  const items = Array.isArray(data?.items) ? data.items : [];
  return <section className={styles.panel} aria-label="假设基础条件">
    <header><div><h2>假设基础条件</h2><p>央行政策 → 市场利率 → 可复核建议 → 人工确认保存。公开源按实际发布频率更新，5分钟短缓存；确定性规则，不调用大模型。</p></div><button onClick={refresh} disabled={busy}>{busy ? "更新中…" : "刷新宏观数据"}</button></header>
    {error && <p role="alert">{error}</p>}
    <div className={styles.macro}>
      <article><strong>{currency === "USD" ? "美国10年期国债" : currency === "CNY" ? "中国10年期国债" : "对应币种10Y"}</strong><b>{show(rf?.value, true)}</b><small>{rf?.source || "无可用来源"} · 观测 {rf?.date || "不可用"}</small>{currency === "USD" && <SafeExternalLink url={rf?.source?.includes("Treasury") ? "https://home.treasury.gov/resource-center-data-chart-center/interest-rates" : "https://fred.stlouisfed.org/series/DGS10"}>利率原始来源</SafeExternalLink>}<p>{rf?.error || (currency !== "USD" && !rf ? "本币国债曲线不可用，未套用美债" : "Rf以模型币种为准；不会用中国10Y替代美元Rf")}</p></article>
      <article><strong>联邦基金目标区间（政策参照）</strong><b>{show(fed?.lower, true)} – {show(fed?.upper, true)}</b><small>FRED DFEDTARL / DFEDTARU · {fed?.date || "观测时间不可用"}</small><SafeExternalLink url="https://fred.stlouisfed.org/series/DFEDTARU">政策利率来源</SafeExternalLink><p>{fed?.error || "政策利率不等于长期无风险利率；不按降息幅度机械修改Rf"}</p></article>
    </div>
    <p>{data?.policy_rule || "正在读取宏观参照和模型字段…"}</p><p>数据获取：{time(data?.retrieved_at, "尚未获取")} · 模型现行值：r{document.revision} · {data?.revision_note?.display || (document.revision === 0 && !document.updated_at ? "尚无已保存修订，因此没有修订时间（当前为原模型 r0）" : `最近保存修订：${time(document.updated_at)}`)} · 当前情景 {scenario}。建议不会自动写入草稿或工作簿。</p>
    <div className={styles.scroll}><table><thead><tr><th>实际模型字段</th><th>模型现行值</th><th>市场参照 / 建议</th><th>人工调整 / 草稿</th><th>依据、来源与操作</th></tr></thead><tbody>{rows.map(cell => {
      const percent = cell.format.includes("%");
      const original = document.cases[scenario][cell.key]?.value ?? saved?.cases[scenario]?.values[cell.key] ?? (cell.formula ? null : cell.raw);
      const draft = cases[scenario][cell.key] as (Edit & {suggestion_id?: string}) | undefined;
      const current = draft?.value ?? calculation?.cases[scenario]?.values[cell.key] ?? (cell.formula ? null : cell.raw);
      const item = items.find(p => p.cell_key === cell.key && p.status === "new" && p.targets?.[scenario]);
      const target = item?.targets[scenario];
      const pending = !!draft && JSON.stringify(draft) !== JSON.stringify(document.cases[scenario][cell.key]);
      const conflict = !!target && (item?.revision !== document.revision || document.source_conflicts.includes(cell.key) || (typeof current === "number" && current !== target.before));
      const isRf = /^无风险/.test(cell.label);
      const publicRef = cell.public_reference;
      const modelRevisionLabel = document.updated_at ? `最近保存：${time(document.updated_at)}` : (data?.revision_note?.display || "尚无已保存修订，因此没有修订时间");
      return <tr key={cell.key}><th>{cell.label}<small>{cell.key}</small>{cell.formula && <code>{cell.formula}</code>}</th><td data-label="模型现行值">{show(original, percent)}</td><td data-label="市场参照 / 建议">{publicRef ? <><p><strong>公开参照：{show(publicRef.value, publicRef.unit === "ratio")}{publicRef.unit && publicRef.unit !== "ratio" ? ` ${publicRef.unit}` : ""}</strong></p><small>{publicRef.stale ? "过期 / 刷新失败，仅保留历史观测" : "来源最近已确认"}</small></> : isRf ? <p>对应10Y：{show(rf?.value, true)}<small>{rf?.source} · {rf?.date}</small></p> : <p>暂无可靠的独立市场参照</p>}<b>{target ? `建议：${show(target.after, percent)}` : cell.formula ? "原模型公式随草稿重算" : `模型维持：${show(original, percent)}`}</b><small>{target ? "待评估建议（未保存）" : "公开参照不自动替代模型假设；口径和报告期须人工确认"}</small>{publicRef?.can_adopt && !publicRef.stale && typeof publicRef.value === "number" && <button disabled={pending} onClick={() => onEdit(cell, {value: publicRef.value!, source: "public_reference", suggestion_id: undefined, reason: `人工采纳公开参照；${publicRef.method}；来源 ${publicRef.source_url}；观测 ${publicRef.observed_at}；采集 ${publicRef.retrieved_at}`})}>采纳公开参照到草稿</button>}</td><td data-label="人工调整 / 草稿">{cell.editable ? <><label>本字段数值<NumberInput name={`基础 ${scenario} ${cell.label}`} value={typeof current === "number" ? current : null} percent={percent} onChange={value => onEdit(cell, {value, source: "manual", suggestion_id: undefined})}/></label>{cell.formula && <small>手工输入将覆盖本情景公式；原xlsx不变</small>}<textarea aria-label={`基础 ${cell.address} 调整依据`} rows={3} placeholder="仅填写本字段的调整理由（可选），不要粘贴其他假设的综合摘要" value={draft?.reason ?? ""} onChange={event => onEdit(cell, {reason: event.target.value, source: "manual"})}/></> : show(current, percent)}{pending && <strong className={styles.pending}>{draft?.suggestion_id ? "建议未保存" : "人工修改未保存"}</strong>}</td><td data-label="依据、来源与操作">{publicRef && <><strong>{publicRef.source || "公开来源缺口"}</strong>{publicRef.source_url && <p><SafeExternalLink url={publicRef.source_url}>核对原始公开数据</SafeExternalLink>{publicRef.filing_url && <> · <SafeExternalLink url={publicRef.filing_url}>公司申报原文</SafeExternalLink></>}{publicRef.benchmark_source_url && <> · <SafeExternalLink url={publicRef.benchmark_source_url}>基准价格序列</SafeExternalLink></>}</p>}<small>观测日：{publicRef.observed_at || "不可用"} · 单位：{publicRef.unit === "ratio" ? "%（底层小数）" : publicRef.unit || "不可用"}</small><small>期间：{publicRef.period || "不可用"}{publicRef.published_at ? ` · 发布：${publicRef.published_at}` : " · 源站未提供独立发布日期"}</small><small>采集：{time(publicRef.retrieved_at, "尚无成功采集")} · 最近检查：{time(publicRef.last_checked_at)}</small><small>更新频率：{publicRef.frequency || "未知"}</small><p>{publicRef.method}</p>{publicRef.error && <p role="status">{publicRef.error}</p>}{cell.basis?.field_key === "tax_rate" && <p>财报有效税率不等于法定税率/未来税率指引；尚无可核验的最新官方前瞻税率解析，不将原模型摘要当实时指引。</p>}{publicRef.inputs && <details><summary>原公式公开输入与日期</summary>{Object.entries(publicRef.inputs).map(([key,input]) => <p key={key}>{key} = {show(input.value, key !== "beta")} · {input.observed_at} · {input.source} {input.source_url && <SafeExternalLink url={input.source_url}>来源</SafeExternalLink>}</p>)}</details>}</>}{target?.formula && <p>{target.formula}</p>}<details><summary>原模型历史备注（不是实时公开源）</summary><small>{cell.model_basis_status || "原模型C/D列注释，尚未独立原文核验"}</small>{cell.basis?.relevant_reason && <p>本字段依据：{cell.basis.relevant_reason}</p>}{cell.basis?.relevant_evidence && <p>该行D列：{cell.basis.relevant_evidence}</p>}{cell.basis?.attribution && <small>{cell.basis.attribution}</small>}{cell.basis?.gap && <p>{cell.basis.gap}</p>}</details>{!target && !cell.basis?.relevant_reason && !cell.basis?.relevant_evidence && !cell.basis?.gap && <p>需人工核对政策、信用风险和长期假设；不凭央行事件自动改变此项。</p>}{item?.evidence?.source_url && <SafeExternalLink url={item.evidence.source_url}>数据来源</SafeExternalLink>}<small>{item ? `建议更新：${time(item.updated_at, "建议没有时间戳")}` : modelRevisionLabel}</small>{item && target && <><button disabled={conflict} onClick={() => onEdit(cell, {value: target.after, reason: `${target.formula}；央行政策参照见本页；来源：${item.evidence?.source_url || "FRED"}；${time(item.updated_at)}`, source: "macro.foundation", suggestion_id: item.suggestion_id})}>采纳到草稿</button><button onClick={() => dismiss(item)}>忽略建议</button>{conflict && <p>草稿已手改、修订或原件发生变化；保留人工值，不自动覆盖。</p>}</>}</td></tr>;
    })}</tbody></table></div>
    <p><a href={`/bonds?ticker=${encodeURIComponent(document.ticker)}`}>公司债券市场行情与交易所年收益率</a>仅作为观察债务成本的公开市场参照，不会自动用某一只债券的收益率改写本页融资成本，也不会保存工作簿。</p>
    <h2>央行政策与公开指引</h2><p>仅展示已公布决议和官方原文；未接入利率期货概率/点阵图结构化预测，不把预期当作已实施政策。人民币模型尚无本地央行结构化事件源，需人工核对，不用美联储替代。</p>
    {data?.events?.error && <p>{data.events.error}</p>}{(Array.isArray(data?.events?.items) ? data.events.items : []).map((event, index) => <article className={styles.event} key={`${event.url}-${index}`}><SafeExternalLink url={event.url}>{event.title}</SafeExternalLink><small>{time(event.published)}</small><p>{event.decision?.excerpt || event.description || "暂无可核验的结构化决议，请查看官方原文。"}</p><small>官方前瞻指引 / 利率路径请审阅原文；不推断下一次决议。</small></article>)}
  </section>;
}
