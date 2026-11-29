"use client";

import { Suspense, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import "./bonds.css";
import { SafeExternalLink } from "@/utils/SafeExternalLink";

type Price = {
  available?: boolean;
  last_price?: number | null;
  bid?: number | null;
  ask?: number | null;
  unit?: string;
  quotation?: string;
  quote_time?: string | null;
  retrieved_at?: string | null;
  source_url?: string;
  frequency?: string;
  gap?: string;
};

type Bond = {
  isin: string;
  cusip?: string | null;
  name?: string;
  ticker?: string;
  stock_name?: string;
  issuer_name?: string;
  issuer_kind?: string;
  relationship?: string;
  currency?: string | null;
  coupon_percent?: number | null;
  coupon_type?: string | null;
  maturity?: string | null;
  clean_price?: number | null;
  dirty_price?: number | null;
  accrued_interest?: number | null;
  price_unit?: string;
  yield_pa_percent?: number | null;
  yield_label?: string | null;
  yield_disclaimer?: string | null;
  ytw?: number | null;
  ytc?: number | null;
  quote_time?: string | null;
  retrieved_at?: string | null;
  trading_day?: string | null;
  settlement_date?: string | null;
  source_url?: string;
  terms_source_url?: string;
  price_source_url?: string;
  source_name?: string;
  frequency?: string;
  gaps?: string[];
  interest_payment_cycle?: number | null;
  duration?: number | null;
  issue_volume?: number | null;
  outstanding_amount?: number | null;
  callable?: string | null;
  seniority?: string | null;
  rating?: string | null;
  price?: Price;
};

type Issuer = {
  ticker: string;
  stock_name?: string;
  bonds?: Bond[];
  issuer_gap?: string | null;
  stale?: boolean;
  error?: string | null;
  last_checked_at?: string | null;
};

type Snapshot = {
  universe?: { source?: string; note?: string; tickers?: string[] };
  issuers?: Issuer[];
  summary?: { issuers?: number; bonds?: number; with_price?: number; with_official_yield?: number; issuers_without_verified_bonds?: number };
  curves?: { issuer_name: string; currency: string; note: string; points: { isin: string; name: string; maturity: string; yield_pa_percent: number }[] }[];
  limitations?: string[];
  refresh?: { status?: string; started_at?: string | null; finished_at?: string | null; error?: string | null };
  last_checked_at?: string | null;
  retrieved_at?: string | null;
  partial?: boolean;
  stale?: boolean;
  note?: string;
};

const shanghai = (value?: string | null, empty = "没有可用时间") => {
  if (!value) return empty;
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return `${value}（仅有日期，无时刻）`;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return `时间无法解析：${value}`;
  return `${date.toLocaleString("zh-CN", { timeZone: "Asia/Shanghai" })}（北京时间）`;
};

const numberText = (value?: number | null, digits = 4, suffix = "") => {
  if (value == null || !Number.isFinite(value)) return "—";
  return `${value.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: digits })}${suffix}`;
};

function CorporateBondsPage() {
  const search = useSearchParams();
  const initialTicker = (search.get("ticker") || "").toUpperCase();
  const [data, setData] = useState<Snapshot | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [issuer, setIssuer] = useState(initialTicker);
  const [currency, setCurrency] = useState("");
  const [tenor, setTenor] = useState("");
  const [selected, setSelected] = useState<string>("");

  const load = async (refresh = false) => {
    const response = await fetch(refresh ? "/api/bonds?refresh=true" : "/api/bonds", { cache: "no-store" });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(typeof payload.detail === "string" ? payload.detail : `请求失败 (${response.status})`);
    return payload as Snapshot;
  };

  useEffect(() => {
    let live = true;
    const tick = async () => {
      try {
        const payload = await load(false);
        if (!live) return;
        setData(payload);
        setError("");
      } catch (err) {
        if (live) setError(err instanceof Error ? err.message : "读取公司债券失败");
      }
    };
    void tick();
    const timer = setInterval(() => {
      const status = data?.refresh?.status;
      if (status === "running" || data?.partial) void tick();
    }, 3000);
    return () => { live = false; clearInterval(timer); };
  }, [data?.refresh?.status, data?.partial]);

  const refresh = async () => {
    setBusy(true);
    try {
      await fetch("/api/bonds/refresh", { method: "POST" });
      setData(await load(true));
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "刷新请求失败，已保留已加载内容");
    } finally {
      setBusy(false);
    }
  };

  const issuers = data?.issuers || [];
  const currencies = Array.from(new Set(issuers.flatMap((item) => (item.bonds || []).map((bond) => bond.currency).filter(Boolean)))) as string[];
  const rows = useMemo(() => {
    const today = new Date();
    return issuers.flatMap((item) => (item.bonds || []).map((bond) => ({ ...bond, ticker: bond.ticker || item.ticker, stock_name: bond.stock_name || item.stock_name }))).filter((bond) => {
      if (issuer && bond.ticker !== issuer) return false;
      if (currency && bond.currency !== currency) return false;
      if (tenor && bond.maturity) {
        const years = (new Date(bond.maturity).getTime() - today.getTime()) / (365.25 * 24 * 3600 * 1000);
        if (tenor === "0-3" && !(years >= 0 && years < 3)) return false;
        if (tenor === "3-10" && !(years >= 3 && years < 10)) return false;
        if (tenor === "10+" && !(years >= 10)) return false;
      }
      return true;
    });
  }, [issuers, issuer, currency, tenor]);

  const selectedBond = rows.find((bond) => bond.isin === selected) || rows[0];
  const visibleCurves = (data?.curves || []).filter((curve) => curve.points.length >= 3 && (!currency || curve.currency === currency) && (!issuer || rows.some((bond) => bond.issuer_name === curve.issuer_name)));

  return (
    <section className="bonds-page" aria-label="公司债券">
      <h1>公司债券</h1>
      <p className="bonds-lead">针对关注股票对应发行人的已上市公司债券，展示可核对的公开名称、标识、价格与交易所年收益率。这里列出的是债券，不是股票行情。建议只供观察，不会自动改写模型融资成本，也不会保存工作簿。</p>
      <div className="bonds-banner">
        <p>{data?.universe?.note || "正在确认观察宇宙…"}</p>
        <p className="bonds-muted">宇宙来源：{data?.universe?.source || "未知"} · {data?.universe?.tickers?.join("、") || "尚无股票名单"}</p>
      </div>
      <div className="bonds-toolbar">
        <label>发行人 / 股票
          <select aria-label="按发行人筛选" value={issuer} onChange={(event) => setIssuer(event.target.value)}>
            <option value="">全部关注发行人</option>
            {issuers.map((item) => <option key={item.ticker} value={item.ticker}>{item.ticker} {item.stock_name || ""}</option>)}
          </select>
        </label>
        <label>币种
          <select aria-label="按币种筛选" value={currency} onChange={(event) => setCurrency(event.target.value)}>
            <option value="">全部币种</option>
            {currencies.map((code) => <option key={code} value={code}>{code}</option>)}
          </select>
        </label>
        <label>剩余期限
          <select aria-label="按期限筛选" value={tenor} onChange={(event) => setTenor(event.target.value)}>
            <option value="">全部期限</option>
            <option value="0-3">3年以内</option>
            <option value="3-10">3至10年</option>
            <option value="10+">10年以上</option>
          </select>
        </label>
        <button type="button" onClick={() => void refresh()} disabled={busy}>{busy ? "刷新请求已发出…" : "手动刷新公开源"}</button>
      </div>
      <div className="bonds-status">
        <p>公开源检查：{shanghai(data?.last_checked_at, "尚未完成首次检查")} · 最近成功采集：{shanghai(data?.retrieved_at, "尚无成功快照")}</p>
        <p>刷新状态：{data?.refresh?.status || "未知"}{data?.partial ? " · 正在分批写入已核对结果" : ""}{data?.refresh?.error ? ` · ${data.refresh.error}` : ""}</p>
        <p className="bonds-muted">交易所报价时间与采集时间分开记录。源更新频率以交易所交易时段为准，本页进入或手动刷新时按约5分钟短缓存重新确认；失败时保留上次成功值。</p>
      </div>
      {error && <p role="alert">{error}</p>}
      <div className="bonds-summary">
        <span>发行人<b>{data?.summary?.issuers ?? 0}</b></span>
        <span>已核债券<b>{data?.summary?.bonds ?? 0}</b></span>
        <span>有价格<b>{data?.summary?.with_price ?? 0}</b></span>
        <span>有官方年收益率<b>{data?.summary?.with_official_yield ?? 0}</b></span>
        <span>无已核债券的发行人<b>{data?.summary?.issuers_without_verified_bonds ?? 0}</b></span>
      </div>
      {issuers.filter((item) => !(item.bonds || []).length).map((item) => (
        <p key={item.ticker} className="bonds-gap">{item.ticker} {item.stock_name || ""}：{item.issuer_gap || item.error || "未找到可核债券"}</p>
      ))}
      <div className="bonds-table-wrap">
        <table>
          <thead>
            <tr>
              <th>股票</th><th>发行人</th><th>关系</th><th>债券名称</th><th>ISIN</th><th>币种</th><th>票息</th><th>到期日</th><th>净价（每100面值）</th><th>交易所年收益率</th><th>报价时间</th><th>采集时间</th><th>缺口</th>
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 && <tr><td colSpan={13}>当前筛选下没有已核债券记录。不会用股票价格或历史融资成本填补。</td></tr>}
            {rows.map((bond) => (
              <tr key={bond.isin} className={selectedBond?.isin === bond.isin ? "is-active" : undefined} onClick={() => setSelected(bond.isin)}>
                <td data-label="股票">{bond.ticker}<button type="button" aria-label={`查看债券 ${bond.isin} 详情`} aria-pressed={selectedBond?.isin === bond.isin} onClick={(event) => { event.stopPropagation(); setSelected(bond.isin); window.document.getElementById("bond-detail")?.scrollIntoView?.({block: "start"}); }}>查看详情</button></td>
                <td data-label="发行人">{bond.issuer_name}</td>
                <td data-label="关系">{bond.issuer_kind === "related" ? "关联主体" : "直接/同一主体"}</td>
                <td data-label="债券名称">{bond.name}</td>
                <td data-label="ISIN">{bond.isin}</td>
                <td data-label="币种">{bond.currency || "—"}</td>
                <td data-label="票息">{numberText(bond.coupon_percent, 3, "%")}{bond.coupon_type ? ` · ${bond.coupon_type}` : ""}</td>
                <td data-label="到期日">{bond.maturity || "—"}</td>
                <td data-label="净价（每100面值）">{numberText(bond.clean_price, 3)}</td>
                <td data-label="交易所年收益率">{numberText(bond.yield_pa_percent, 4, "%")}</td>
                <td data-label="报价时间">{shanghai(bond.quote_time, "无报价时间")}</td>
                <td data-label="采集时间">{shanghai(bond.retrieved_at, "无采集时间")}</td>
                <td data-label="缺口" className="bonds-gap">{bond.gaps?.length ? bond.gaps.join("；") : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {selectedBond && (
        <div className="bonds-detail" id="bond-detail">
          <h2>债券详情</h2>
          <dl>
            <dt>名称</dt><dd>{selectedBond.name}</dd>
            <dt>发行主体</dt><dd>{selectedBond.issuer_name}</dd>
            <dt>对应股票</dt><dd>{selectedBond.ticker} {selectedBond.stock_name || ""}{selectedBond.ticker ? <> · <Link href={`/?ticker=${encodeURIComponent(selectedBond.ticker)}&view=foundation`}>假设基础条件</Link></> : null}</dd>
            <dt>母子公司/担保</dt><dd>{selectedBond.relationship || "无独立证据，不推断担保"}</dd>
            <dt>标识</dt><dd>ISIN {selectedBond.isin}{selectedBond.cusip ? ` · CUSIP ${selectedBond.cusip}` : ""}</dd>
            <dt>票息</dt><dd>{numberText(selectedBond.coupon_percent, 3, "%")} · {selectedBond.coupon_type || "类型不明"}。票息不是到期收益率。</dd>
            <dt>到期日</dt><dd>{selectedBond.maturity || "来源未给出"}</dd>
            <dt>发行/未偿规模</dt><dd className="bonds-gap">{selectedBond.issue_volume == null && selectedBond.outstanding_amount == null ? "公开源未给出发行规模或未偿余额，不猜测" : `${numberText(selectedBond.issue_volume)} / ${numberText(selectedBond.outstanding_amount)}`}</dd>
            <dt>可赎回 / 优先级 / 评级</dt><dd className="bonds-gap">赎回权：{selectedBond.callable ?? "未给出，不猜测"}；优先级：{selectedBond.seniority ?? "未给出"}；评级：{selectedBond.rating ?? "未给出"}</dd>
            <dt>价格</dt><dd>净价 {numberText(selectedBond.clean_price, 3)}，全价 {numberText(selectedBond.dirty_price, 3)}，单位 {selectedBond.price_unit || "每100面值"}。买价 {numberText(selectedBond.price?.bid, 3)}，卖价 {numberText(selectedBond.price?.ask, 3)}，最新价 {numberText(selectedBond.price?.last_price, 3)}。应计利息 {numberText(selectedBond.accrued_interest, 4)}</dd>
            <dt>报价与采集时间</dt><dd>报价/成交时间 {shanghai(selectedBond.quote_time, "无报价时间")}；交易日 {selectedBond.trading_day || "无"}；结算日 {selectedBond.settlement_date || "无"}；采集时间 {shanghai(selectedBond.retrieved_at, "无采集时间")}。二者不互相替代。</dd>
            <dt>交易所年收益率</dt><dd>{numberText(selectedBond.yield_pa_percent, 4, "%")}。{selectedBond.yield_label || "无官方年收益率"}。{selectedBond.yield_disclaimer || "若无官方收益率，本页不把票息当作 YTM，也不在约定不清时自行估算。"} YTW/YTC：{selectedBond.ytw == null && selectedBond.ytc == null ? "来源未单独给出，不混称" : `${numberText(selectedBond.ytw, 4, "%")} / ${numberText(selectedBond.ytc, 4, "%")}`}</dd>
            <dt>来源</dt><dd>
              <div>{selectedBond.source_name}</div>
              {selectedBond.source_url && <div><SafeExternalLink url={selectedBond.source_url}>债券原文页</SafeExternalLink></div>}
              {selectedBond.price_source_url && <div><SafeExternalLink url={selectedBond.price_source_url}>价格接口</SafeExternalLink></div>}
              {selectedBond.terms_source_url && <div><SafeExternalLink url={selectedBond.terms_source_url}>条款与收益率接口</SafeExternalLink></div>}
              <div>更新频率：{selectedBond.frequency || selectedBond.price?.frequency}</div>
            </dd>
          </dl>
        </div>
      )}
      <h2>同一口径收益率曲线</h2>
      {visibleCurves.length === 0 && <p className="bonds-muted">当前筛选下没有足够多的同一发行人、同一币种、且带官方年收益率的债券，因此不绘制曲线，也不编造插值。</p>}
      {visibleCurves.map((curve) => (
        <div className="bonds-curve" key={`${curve.issuer_name}-${curve.currency}`}>
          <h3>{curve.issuer_name} · {curve.currency}</h3>
          <p className="bonds-muted">{curve.note}</p>
          <div style={{ width: "100%", height: 240 }}>
            <ResponsiveContainer>
              <LineChart data={curve.points.map((point) => ({ ...point, maturityLabel: point.maturity }))}>
                <XAxis dataKey="maturityLabel" />
                <YAxis unit="%" />
                <Tooltip formatter={(value) => [`${Number(value).toFixed(3)}%`, "交易所年收益率"]} />
                <Line type="linear" dataKey="yield_pa_percent" dot connectNulls={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      ))}
      <h2>来源限制</h2>
      <ul className="bonds-limitations">
        {(data?.limitations || []).map((item) => <li key={item}>{item}</li>)}
      </ul>
    </section>
  );
}

export default function CorporateBondsRoute() {
  return <Suspense fallback={<section className="bonds-page" aria-label="公司债券">正在打开公司债券页…</section>}><CorporateBondsPage /></Suspense>;
}
