"use client";

import { useParams } from "next/navigation";
import Link from "next/link";
import { useCompany } from "@/hooks/useCompany";
import { api } from "@/services/api";
import WorkspaceGrid from "@/components/WorkspaceGrid";
import { useEffect, useState } from "react";
import { formatCurrency, formatNumber, formatSignedPct } from "@/utils/format";
import type { DCFResult, DcfDefaultAssumptions } from "@/types";
import { marketLabels, marketStatus, quoteTime } from "@/utils/market";
import { buildDcfBodyFromDefaults } from "@/utils/dcf";

export default function CompanyPage() {
  const { ticker } = useParams<{ ticker: string }>();
  return <CompanyWorkspace key={ticker} ticker={ticker} />;
}

function CompanyWorkspace({ ticker }: { ticker: string }) {
  const { company, market, marketError, loading, error } = useCompany(ticker);
  const [dcf, setDcf] = useState<DCFResult | null>(null);
  const [calcLoading, setCalcLoading] = useState(true);

  useEffect(() => {
    let alive = true;
    setDcf(null);
    setCalcLoading(Boolean(ticker));
    if (!ticker) return;
    (async () => {
      try {
        const defaults = await api.get<DcfDefaultAssumptions>(
          `/dcf/default-assumptions?ticker=${encodeURIComponent(ticker)}`,
        );
        if (!alive) return;
        const body = buildDcfBodyFromDefaults(ticker, defaults);
        if (!body) throw new Error("默认假设不可用");
        const res = await api.post<DCFResult>("/dcf/calculate", body);
        if (alive) setDcf(res);
      } catch {
        if (alive) setDcf(null);
      } finally {
        if (alive) setCalcLoading(false);
      }
    })();
    return () => { alive = false; };
  }, [ticker]);

  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 30_000);
    return () => clearInterval(timer);
  }, []);
  const status = marketStatus(market, marketError, now);
  const time = quoteTime(market);
  const displayMarket = status === "unavailable" ? null : market;
  const intrinsic = dcf?.base?.intrinsic_per_share;
  // Compare against exactly the quote displayed here, never a backend upside
  // computed from a different snapshot. Cross-currency comparisons need FX.
  const comparable = status === "real" && !!dcf?.currency
    && dcf.currency === market?.currency;
  const upside = comparable && typeof intrinsic === "number" && Number.isFinite(intrinsic)
    ? (intrinsic / market!.price! - 1) * 100 : null;

  if (loading) return <div className="text-terminal-muted">加载中...</div>;
  if (error) return <div className="text-red-400">加载失败: {error}</div>;
  if (!company) return null;

  const navTabs = [
    { href: `/company/${ticker}`, label: "Overview" },
    { href: `/company/${ticker}/financials`, label: "Financials" },
    { href: `/company/${ticker}/dcf`, label: "DCF" },
    { href: `/company/${ticker}/sensitivity`, label: "Sensitivity" },
    { href: `/company/${ticker}/scenario-matrix`, label: "Scenario Matrix" },
    { href: `/company/${ticker}/cross-check`, label: "Cross Check" },
    { href: `/company/${ticker}/guidance`, label: "Guidance" },
    { href: `/company/${ticker}/management-discussion`, label: "Management Discussion" },
    { href: `/company/${encodeURIComponent(ticker)}/news`, label: "股票新闻" },
    { href: `/company/${ticker}/ai`, label: "AI Research" },
    { href: `/company/${ticker}/export`, label: "Excel Export" },
  ];

  return (
    <div className="space-y-6">
      {/* 顶部信息 */}
      <section className="panel p-5">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <div className="flex items-center gap-3">
              <h1 className="text-2xl font-bold text-terminal-text">{company.name}</h1>
              <span className="rounded bg-blue-600/20 px-2 py-0.5 text-xs font-semibold text-blue-400">
                {company.ticker}
              </span>
            </div>
            <div className="mt-1 text-sm text-terminal-muted">
              {company.exchange} · {company.currency} · {company.sector || "—"}
              {company.country ? ` · ${company.country}` : ""}
            </div>
          </div>
          <div className="text-right">
            <div className="text-3xl font-bold text-terminal-text">
              {formatCurrency(displayMarket?.price, displayMarket?.currency, 2)}
            </div>
            <div className="text-xs text-terminal-muted">Market Cap: {formatCurrency(displayMarket?.market_cap, displayMarket?.currency, 0, true)}</div>
            <div className="text-xs text-terminal-muted">Enterprise Value: {formatCurrency(displayMarket?.ev, displayMarket?.currency, 0, true)}</div>
            <div className="text-xs text-terminal-muted">
              <span role="status">{marketLabels[status]}</span>
            </div>
            <div className="text-xs text-terminal-muted">
              行情来源：{typeof market?.source?.provider === "string" ? market.source.provider : "未知"}
            </div>
            <div className="text-xs text-terminal-muted">
              报价时间：{time === null ? "未知（不使用请求完成时间）" : new Date(time).toISOString()}
            </div>
            <div className="text-xs text-terminal-muted">超过 24 小时的报价仅供参考（含休市期间）</div>
            {(marketError || market?.warning) && <p role="alert" className="text-xs text-amber-400">{marketError || market?.warning}</p>}
          </div>
        </div>

        {/* 导航 */}
        <nav className="mt-4 flex flex-wrap gap-1 border-t border-terminal-border pt-3">
          {navTabs.map((t) => (
            <Link
              key={t.href}
              href={t.href}
              className="rounded-md px-3 py-1.5 text-sm text-terminal-muted hover:bg-terminal-panel hover:text-terminal-text"
            >
              {t.label}
            </Link>
          ))}
        </nav>
      </section>

      {/* DCF 概览 - 可拖拽/缩放 */}
      <WorkspaceGrid
        storageKey={`overview-${ticker}`}
        cols={3}
        gap={16}
        rowHeight={210}
        minW={320}
        minH={200}
        defaultLayout={{
          "dcf-card": { x: 0, y: 0, w: 2, h: 2 },
          "metrics-card": { x: 2, y: 0, w: 1, h: 2 },
        }}
      >
        {/* 三情景估值 */}
        <div id="dcf-card" className="panel h-full overflow-hidden">
          <div className="panel-header cursor-move select-none" data-drag>
            DCF Intrinsic Value
          </div>
          <div className="h-full overflow-auto p-5">
            {calcLoading && <p className="text-sm text-terminal-muted">计算中...</p>}
            {!calcLoading && dcf && (
              <>
                <div className="flex flex-wrap gap-3">
                  <ValuationCard label="Bear" value={dcf.bear?.intrinsic_per_share} currency={dcf.currency} color="text-red-400" />
                  <ValuationCard label="Base" value={dcf.base?.intrinsic_per_share} currency={dcf.currency} color="text-blue-400" />
                  <ValuationCard label="Bull" value={dcf.bull?.intrinsic_per_share} currency={dcf.currency} color="text-green-400" />
                </div>
                <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-md border border-terminal-border bg-terminal-bg/50 px-4 py-3">
                  <div>
                    <div className="text-xs text-terminal-muted">Current Price</div>
                    <div className="text-xl font-semibold">{formatCurrency(displayMarket?.price, displayMarket?.currency)}</div>
                  </div>
                  <div className="text-right">
                    <div className="text-xs text-terminal-muted">Base Upside / Downside</div>
                    <div
                      className={`text-xl font-bold ${
                        upside === null ? "text-terminal-muted" : upside >= 0 ? "text-green-400" : "text-red-400"
                      }`}
                    >
                      {upside === null ? "不可用" : formatSignedPct(upside / 100)}
                    </div>
                    {upside === null && <p className="text-xs text-terminal-muted">需有效真实行情及可比较币种</p>}
                    {dcf.currency !== market?.currency && (
                      <p className="mt-1 max-w-xs text-xs text-terminal-muted">模型与报价币种不可直接比较</p>
                    )}
                  </div>
                  <div className="text-right">
                    <div className="text-xs text-terminal-muted">Probability Weighted</div>
                    <div className="text-xl font-semibold text-terminal-text">
                      {formatCurrency(dcf.probability_weighted_intrinsic, dcf.currency)}
                    </div>
                    {dcf.probability_weighting?.note && (
                      <div className="mt-1 text-[11px] text-amber-400">{dcf.probability_weighting.note}</div>
                    )}
                    {dcf.probability_weighting && !dcf.probability_weighting.normalized && (
                      <div className="mt-1 text-[11px] text-amber-400">概率已归一化到 100%</div>
                    )}
                  </div>
                </div>
              </>
            )}
            {!calcLoading && !dcf && (
              <p className="text-sm text-red-400">DCF 数据不可用(请检查后端)。</p>
            )}
          </div>
        </div>

        {/* 关键指标 */}
        <div id="metrics-card" className="panel h-full overflow-hidden">
          <div className="panel-header cursor-move select-none" data-drag>
            Key Metrics
          </div>
          <div className="h-full overflow-auto p-4 space-y-2 text-sm">
            <MetricRow label="Revenue CAGR" value={dcf?.metrics?.revenue_cagr} pct />
            <MetricRow label="EBIT Margin" value={dcf?.metrics?.ebit_margin} pct />
            <MetricRow label="WACC" value={dcf?.metrics?.wacc} pct />
            <MetricRow label="Terminal Growth" value={dcf?.metrics?.terminal_growth} pct />
            <MetricRow label="FCF Yield" value={undefined} pct />
            <MetricRow label="EV/EBITDA" value={undefined} />
            <p className="text-xs text-terminal-muted">FCF Yield / EV/EBITDA 暂不展示：无法核验其计算所用报价的来源与时间。</p>
          </div>
        </div>
      </WorkspaceGrid>
    </div>
  );
}

function ValuationCard({ label, value, currency, color }: { label: string; value?: number; currency?: string; color: string }) {
  return (
    <div className="flex-1 min-w-[130px] rounded-md border border-terminal-border bg-terminal-bg/50 p-4 text-center">
      <div className="text-xs uppercase tracking-wide text-terminal-muted">{label}</div>
      <div className={`mt-1 text-2xl font-bold ${color}`}>
        {value !== undefined && value !== null ? formatCurrency(value, currency) : "—"}
      </div>
    </div>
  );
}

function MetricRow({ label, value, pct }: { label: string; value?: number; pct?: boolean }) {
  return (
    <div className="flex items-center justify-between border-b border-terminal-border/50 pb-1.5 last:border-0">
      <span className="text-terminal-muted">{label}</span>
      <span className="font-medium">
        {pct
          ? value !== undefined && value !== null
            ? `${(value * 100).toFixed(1)}%`
            : "—"
          : formatNumber(value)}
      </span>
    </div>
  );
}

