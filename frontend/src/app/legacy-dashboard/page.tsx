"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import CompanyHeader from "@/components/dashboard/CompanyHeader";
import TabNav from "@/components/dashboard/TabNav";
import WorkspaceGrid from "@/components/WorkspaceGrid";
import ValuationCards from "@/components/dashboard/ValuationCards";
import BridgeChart from "@/components/dashboard/BridgeChart";
import XInsightsPanel from "@/components/dashboard/XInsightsPanel";
import MarketData from "@/components/dashboard/MarketData";
import PriceChart from "@/components/dashboard/PriceChart";
import AssumptionsTable, {
  type AssumptionRow,
  defaultAssumptionRows,
} from "@/components/dashboard/AssumptionsTable";
import NewsReviewPanel from "@/components/news/NewsReviewPanel";
import WatchlistMini from "@/components/dashboard/WatchlistMini";
import SensitivityHeatmap from "@/components/dashboard/SensitivityHeatmap";
import NewsEventsPanel from "@/components/news/NewsEventsPanel";
import api from "@/services/api";
import {
  num,
  normalizeMarket,
  buildDcfBody,
  modelContext,
  computeCases,
  computeProbabilityWeighted,
  computeBridgeData,
  defaultRowsFromDefaults,
} from "@/utils/dcf";
import type { DcfAssum } from "@/utils/dcf";
import type {
  CompanyProfile,
  DCFResult,
  MarketData as MarketDataT,
  EarningsInfo,
  SensitivityResult,
  DcfDefaultAssumptions,
} from "@/types";

interface BalanceSheet {
  cash: number;
  investments: number;
  debt: number;
  minority_interest: number;
  market_cap: number;
  beta: number | null;
}

type DcfDefaultsPayload = DcfDefaultAssumptions;

interface PriceHistory {
  ticker: string;
  range: string;
  data_available: boolean;
  points: { date: string; close: number }[];
  message?: string | null;
}

interface WatchItem {
  ticker: string;
  name: string;
  exchange: string;
  sector: string;
  industry: string;
}

const WATCHLIST: WatchItem[] = [
  { ticker: "NVDA", name: "NVIDIA Corporation", exchange: "NASDAQ", sector: "Technology", industry: "Semiconductors" },
  { ticker: "MSFT", name: "Microsoft Corporation", exchange: "NASDAQ", sector: "Technology", industry: "Software" },
  { ticker: "GOOG", name: "Alphabet Inc.", exchange: "NASDAQ", sector: "Technology", industry: "Internet" },
  { ticker: "AAPL", name: "Apple Inc.", exchange: "NASDAQ", sector: "Technology", industry: "Consumer Electronics" },
  { ticker: "TSLA", name: "Tesla, Inc.", exchange: "NASDAQ", sector: "Consumer Cyclical", industry: "Auto Manufacturers" },
];

const EMPTY_ASSUMPTIONS: DcfAssum = {
  wacc: 0, tgr: 0, growth: 0, margin: 0, rev: 0, ebit: 0, da: 0, capex: 0, nwc: 0,
  shares: 0, currentPrice: 0, bear: 0, base: 0, bull: 0,
};

const EMPTY_BALANCE_SHEET: BalanceSheet = {
  cash: 0, investments: 0, debt: 0, minority_interest: 0, market_cap: 0, beta: null,
};

export default function Home() {
  const [ticker, setTicker] = useState("NVDA");
  const [tab, setTab] = useState("Overview");
  const [markets, setMarkets] = useState<Record<string, MarketDataT>>({});
  const [dcf, setDcf] = useState<DCFResult | null>(null);
  const [assum, setAssum] = useState<DcfAssum>(EMPTY_ASSUMPTIONS);
  const [assumptionRows, setAssumptionRows] = useState<AssumptionRow[]>(defaultAssumptionRows);
  const [defaultsAvailable, setDefaultsAvailable] = useState(false);
  const [modelDefaults, setModelDefaults] = useState<DcfDefaultAssumptions | null>(null);
  const [modelError, setModelError] = useState("");
  const [loadingDcf, setLoadingDcf] = useState(false);
  const [sensitivity, setSensitivity] = useState<SensitivityResult | null>(null);
  const [priceHistory, setPriceHistory] = useState<PriceHistory | null>(null);
  const [range, setRange] = useState("1Y");
  const [balanceSheet, setBalanceSheet] = useState<BalanceSheet>(EMPTY_BALANCE_SHEET);
  const [earnings, setEarnings] = useState<EarningsInfo | null>(null);
  const [watchIntrinsics, setWatchIntrinsics] = useState<Record<string, number | null>>({});
  const [linkedModel, setLinkedModel] = useState<DcfDefaultsPayload["model"] | null>(null);

  const item = WATCHLIST.find((w) => w.ticker === ticker) ?? WATCHLIST[0];

  const YEARS: (keyof AssumptionRow)[] = ["y2026e", "y2027e", "y2028e", "y2029e", "y2030e"];

  function parsePct(s: string): number | null {
    const n = parseFloat(s.replace("%", "").trim());
    return Number.isFinite(n) ? n / 100 : null;
  }

  const dcfOverrides = useMemo(() => {
    const ov: Record<string, number> = {};
    assumptionRows.forEach((r) => {
      const metric = r.metric;
      YEARS.forEach((year, idx) => {
        const v = parsePct(r[year]);
        if (v == null) return;
        if (metric === "Revenue Growth") ov[`revenue_growth_y${idx + 1}`] = v;
        if (metric === "EBIT Margin") ov[`ebit_margin_y${idx + 1}`] = v;
        if (metric === "D&A % Revenue") ov[`da_pct_revenue_y${idx + 1}`] = v;
        if (metric === "CapEx % Revenue") ov[`capex_pct_revenue_y${idx + 1}`] = v;
        if (metric === "NWC % Revenue") ov[`nwc_pct_revenue_y${idx + 1}`] = v;
      });
      const first = parsePct(r.y2026e);
      if (first == null) return;
      if (metric === "Tax Rate") ov.tax_rate = first;
    });
    return ov;
  }, [assumptionRows]);

  useEffect(() => {
    let alive = true;
    WATCHLIST.forEach((w) => {
      api.get<MarketDataT>(`/company/${w.ticker}/market`).then((m) => {
        if (alive) setMarkets((prev) => ({ ...prev, [w.ticker]: normalizeMarket(m) }));
      }).catch(() => {});
      api.get<DcfDefaultsPayload>(`/dcf/default-assumptions?ticker=${encodeURIComponent(w.ticker)}`).then((d) => {
        if (alive) setWatchIntrinsics((prev) => ({ ...prev, [w.ticker]: d.available ? d.base_intrinsic ?? null : null }));
      }).catch(() => {});
    });
    return () => { alive = false; };
  }, []);

  // 行情新鲜度:切换标的后立即在后台强制刷新最新价(绕过 30s 行情缓存),
  // 首屏仍用缓存快显,最新结果回来后覆盖,兼顾速度与实时性。
  useEffect(() => {
    let alive = true;
    api
      .get<MarketDataT>(`/company/${ticker}/market?refresh=true`)
      .then((m) => {
        if (alive && m && m.price != null) {
          setMarkets((prev) => ({ ...prev, [ticker]: normalizeMarket(m) }));
        }
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, [ticker]);

  // 每 30s 轮询刷新关注列表行情(当前选中标的强制刷新),保证股价接近实时;
  // 拉取失败时保留旧数据,不覆盖。
  useEffect(() => {
    const id = setInterval(async () => {
      const entries = await Promise.all(
        WATCHLIST.map(async (w) => {
          try {
            const url =
              w.ticker === ticker
                ? `/company/${w.ticker}/market?refresh=true`
                : `/company/${w.ticker}/market`;
            const m = await api.get<MarketDataT>(url);
            if (!m || m.price == null) return null;
            return [w.ticker, normalizeMarket(m)] as const;
          } catch {
            return null;
          }
        })
      );
      const next = Object.fromEntries(
        entries.filter((e): e is readonly [string, MarketDataT] => e !== null)
      );
      if (Object.keys(next).length > 0) setMarkets((prev) => ({ ...prev, ...next }));
    }, 30000);
    return () => clearInterval(id);
  }, [ticker]);

  useEffect(() => {
    let alive = true;
    setTab("Overview");
    setDefaultsAvailable(false);
    setModelDefaults(null);
    setModelError("");
    setDcf(null);
    setAssum(EMPTY_ASSUMPTIONS);
    setAssumptionRows(defaultAssumptionRows);
    setBalanceSheet(EMPTY_BALANCE_SHEET);
    setLinkedModel(null);
    setEarnings(null);
    api.get<DcfDefaultsPayload>(`/dcf/default-assumptions?ticker=${encodeURIComponent(ticker)}`)
      .then((defaults) => {
        if (!alive) return;
        setModelDefaults(defaults);
        setDefaultsAvailable(Boolean(defaults.available && defaults.assumptions?.base));
        setLinkedModel(defaults.model ?? null);
        const a = defaults.assumptions?.base;
        if (!defaults.available || !a) {
          setModelError(String(defaults.meta?.reason ?? "当前股票的模型数据不可用"));
          return;
        }
        const bs = defaults.balance_sheet;
        setAssum({
          wacc: a.wacc * 100, tgr: a.tgr * 100, growth: a.growth * 100,
          margin: a.margin * 100, rev: a.rev, ebit: a.ebit, da: a.da,
          capex: a.capex, nwc: a.nwc, shares: a.shares,
          currentPrice: defaults.current_price ?? 0, bear: 0, base: 0, bull: 0,
        });
        setAssumptionRows(defaultRowsFromDefaults(defaults));
        setBalanceSheet({
          cash: bs?.cash ?? 0, investments: bs?.investments ?? 0, debt: bs?.debt ?? 0,
          minority_interest: bs?.minority_interest ?? 0, market_cap: bs?.market_cap ?? 0,
          beta: bs?.beta ?? null,
        });
      })
      .catch((error) => { if (alive) setModelError(error instanceof Error ? error.message : "模型加载失败"); });
    api.get<EarningsInfo>(`/company/${ticker}/earnings`)
      .then((result) => { if (alive && !result.is_demo) setEarnings(result); })
      .catch(() => {});
    return () => { alive = false; };
  }, [ticker]);

  // 依赖假设实时重算 DCF
  useEffect(() => {
    let alive = true;
    if (!defaultsAvailable) {
      setDcf(null);
      setLoadingDcf(false);
      return () => {
        alive = false;
      };
    }
    setLoadingDcf(true);
    (async () => {
      try {
        const res = await api.post<DCFResult>("/dcf/calculate", buildDcfBody(ticker, assum, balanceSheet, dcfOverrides, modelDefaults));
        if (alive) { setDcf(res); setModelError(""); }
      } catch (error) {
        if (alive) { setDcf(null); setModelError(error instanceof Error ? error.message : "模型计算失败"); }
      } finally {
        if (alive) setLoadingDcf(false);
      }
    })();
    return () => {
      alive = false;
    };
  }, [ticker, assum, dcfOverrides, defaultsAvailable, balanceSheet, modelDefaults]);

  // 依赖假设实时重算敏感性矩阵
  useEffect(() => {
    let alive = true;
    setSensitivity(null);
    if (!defaultsAvailable) {
      return () => {
        alive = false;
      };
    }
    (async () => {
      try {
        const res = await api.post<SensitivityResult>("/dcf/sensitivity", {
          ticker,
          ...modelContext(modelDefaults),
          x_axis: "wacc",
          y_axis: "terminal_growth",
          assumptions: buildSensAssumptions(ticker, assum, balanceSheet, dcfOverrides, modelDefaults),
          x_range: [-1, -0.5, 0, 0.5, 1].map((delta) => (assum.wacc + delta) / 100),
          y_range: [-1, -0.5, 0, 0.5, 1].map((delta) => (assum.tgr + delta) / 100),
        });
        if (alive) setSensitivity(res);
      } catch {
        if (alive) setSensitivity(null);
      }
    })();
    return () => {
      alive = false;
    };
  }, [ticker, assum, defaultsAvailable, balanceSheet, dcfOverrides, modelDefaults]);

  // 价格历史(周期切换驱动)
  useEffect(() => {
    let alive = true;
    setPriceHistory(null);
    (async () => {
      try {
        const res = await api.get<PriceHistory>(
          `/company/${ticker}/price-history?range=${range}`
        );
        if (alive) setPriceHistory(res);
      } catch {
        if (alive) setPriceHistory(null);
      }
    })();
    return () => {
      alive = false;
    };
  }, [ticker, range]);

  const market = markets[ticker];
  const headerMarket = {
    price: num(market?.price),
    change_percent: num(market?.change_percent),
    market_cap: num(market?.market_cap),
    enterprise_value: num(market?.ev),
    fifty_two_week_high: num(market?.fifty_two_week_high),
    fifty_two_week_low: num(market?.fifty_two_week_low),
  };
  const profile: CompanyProfile = {
    ticker: item.ticker,
    name: item.name,
    exchange: item.exchange,
    sector: item.sector,
    industry: item.industry,
  };

  const cap = (v: number | null) => (v == null ? "—" : `$${(v / 1e9).toFixed(1)}B`);
  const marketData = market
    ? {
        Price: num(market.price) != null
          ? `$${num(market.price)?.toLocaleString("en-US", { maximumFractionDigits: 2 })}`
          : "--",
        "Market Cap": cap(num(market.market_cap)),
        "Enterprise Value": cap(num(market.ev)),
        "P/E (Trailing)": num(market.pe_ratio) != null ? `${(num(market.pe_ratio) as number).toFixed(2)}x` : "—",
        "EV/EBITDA": num(market.ev_ebitda) != null ? `${(num(market.ev_ebitda) as number).toFixed(2)}x` : "—",
        "FCF Yield": (() => {
          const v = num(market.fcf_yield);
          return v != null ? `${(v * 100).toFixed(2)}%` : "—";
        })(),
        // 股息率 DCF 模型本身不产出(依赖实际派息政策),行情缺失时保留占位
        "Dividend Yield": (() => {
          const v = num(market.dividend_yield);
          return v != null ? `${(v * 100).toFixed(2)}%` : "—";
        })(),
      }
    : undefined;

  const modelCurrency = modelDefaults?.currency ?? "USD";
  const currentPrice = (market?.currency === modelCurrency && !market.is_demo ? num(market.price) : null)
    ?? (dcf?.price_comparison?.data_available ? num(dcf.price_comparison.valuation_price) : null)
    ?? (assum.currentPrice > 0 ? assum.currentPrice : null);

  const cases = useMemo(
    () => computeCases(dcf, assum, currentPrice),
    [dcf, assum, currentPrice]
  );

  const probabilityWeighted = useMemo(
    () => computeProbabilityWeighted(dcf, cases),
    [dcf, cases]
  );

  const bridgeData = useMemo(
    () => computeBridgeData(dcf, cases),
    [dcf, cases]
  );

  const watchStocks = useMemo(
    () =>
      WATCHLIST.map((w) => {
        const m = markets[w.ticker];
        const price = num(m?.price);
        // DCF 内在价值:优先用后端真实财务算出的 base intrinsic,否则用现价占位
        const intrinsic = watchIntrinsics[w.ticker] ?? null;
        const upside = price != null && intrinsic != null && price > 0
          ? ((intrinsic - price) / price) * 100
          : null;
        // WACC:仅当前 ticker 用真实值,其他显示占位(—)
        const waccTxt = w.ticker === ticker && defaultsAvailable && assum.wacc > 0 ? assum.wacc : null;
        return {
          ticker: w.ticker,
          name: w.name,
          price,
          dcf: intrinsic,
          upside,
          wacc: waccTxt,
        };
      }),
    [markets, ticker, watchIntrinsics, assum.wacc, defaultsAvailable]
  );

  const setField = useCallback((key: keyof DcfAssum, v: number) => {
    setAssum((prev) => ({ ...prev, [key]: v }));
    if (key === "growth" || key === "margin") {
      const metric = key === "growth" ? "Revenue Growth" : "EBIT Margin";
      setAssumptionRows((prev) => prev.map((row) => row.metric === metric ? { ...row, y2026e: `${v}%`, y2027e: `${v}%`, y2028e: `${v}%`, y2029e: `${v}%`, y2030e: `${v}%` } : row));
    }
  }, []);

  const exportExcel = () => {
    const values = Object.fromEntries(buildSensAssumptions(ticker, assum, balanceSheet, dcfOverrides, modelDefaults).map((a) => [a.key, a.value]));
    window.open(`/company/${encodeURIComponent(ticker)}/export?assumptions=${encodeURIComponent(JSON.stringify(values))}`, "_blank");
  };

  const lastEarningsDate = earnings?.last?.date
    ? new Date(earnings.last.date).toLocaleDateString("en-US", {
        month: "short",
        day: "numeric",
        year: "numeric",
      })
      : undefined;
  const currentPriceText = currentPrice == null
    ? "--"
    : `${modelCurrency} ${currentPrice.toLocaleString("en-US", { maximumFractionDigits: 2 })}`;

  return (
    <div className="phone-page phone-legacy space-y-4 pr-4">
      <CompanyHeader
        company={profile}
        market={headerMarket}
        lastEarnings={lastEarningsDate}
        earningsResult={earnings?.result ?? null}
        earnings={earnings}
      />

      {modelError && <p role="alert" className="text-sm text-red-400">{modelError}</p>}
      {market?.is_demo && <p role="status" className="text-sm text-amber-300">行情为演示数据，不用于实际价格判断。</p>}
      <div className="panel px-0">
        <TabNav active={tab} onChange={setTab} />
      </div>

      {tab === "Overview" && <nav className="phone-legacy-sections" aria-label="旧版研究面板定位">{[["valuation","估值"],["market","行情"],["watchlist","自选"],["bridge","估值桥"],["price","价格走势"],["sensitivity","敏感性"],["xinsights","新闻"],["assumptions","假设"],["impact","影响"],["events","事件"]].map(([id,label])=><a key={id} href={`#${id}`}>{label}</a>)}</nav>}
      {tab === "DCF Model" ? (
        <div className="panel p-4">
          <div className="panel-header mb-3">
            <span>DCF Assumptions</span>
            {linkedModel?.workbook_name && <span className="ml-2 text-xxs text-terminal-muted" title={linkedModel.workbook_path}>Excel linked · {linkedModel.model_type ?? "OPERATING"} · {linkedModel.unit_label ?? "model units"}</span>}
            {loadingDcf && <span className="text-xxs text-terminal-muted">recalculating…</span>}
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <label className="text-xxs text-terminal-muted">
              WACC (%)
              <input
                type="number"
                step="0.1"
                value={assum.wacc}
                onChange={(e) => setField("wacc", Number(e.target.value))}
                className="input mt-1"
              />
            </label>
            <label className="text-xxs text-terminal-muted">
              Terminal Growth (%)
              <input
                type="number"
                step="0.1"
                value={assum.tgr}
                onChange={(e) => setField("tgr", Number(e.target.value))}
                className="input mt-1"
              />
            </label>
            <label className="text-xxs text-terminal-muted">
              Revenue Growth (%)
              <input
                type="number"
                step="0.1"
                value={assum.growth}
                onChange={(e) => setField("growth", Number(e.target.value))}
                className="input mt-1"
              />
            </label>
            <label className="text-xxs text-terminal-muted">
              EBIT Margin (%)
              <input
                type="number"
                step="0.1"
                value={assum.margin}
                onChange={(e) => setField("margin", Number(e.target.value))}
                className="input mt-1"
              />
            </label>
          </div>
          <p className="text-xxs text-terminal-muted mt-2">
            Adjust parameters to recalculate DCF (current price: {currentPriceText})
          </p>
        </div>
      ) : tab === "Overview" ? (
        <WorkspaceGrid
          storageKey={`dashboard-v2-${ticker}`}
          cols={12}
          gap={16}
          rowHeight={150}
          minW={200}
          minH={140}
          defaultLayout={{
            valuation: { x: 0, y: 0, w: 5, h: 3 },
            market: { x: 0, y: 3, w: 5, h: 3 },
            watchlist: { x: 0, y: 6, w: 5, h: 4 },
            bridge: { x: 5, y: 0, w: 4, h: 3 },
            price: { x: 5, y: 3, w: 4, h: 3 },
            sensitivity: { x: 5, y: 6, w: 4, h: 4 },
            xinsights: { x: 9, y: 0, w: 3, h: 4 },
            assumptions: { x: 9, y: 4, w: 3, h: 3 },
            impact: { x: 9, y: 7, w: 3, h: 3 },
            events: { x: 9, y: 10, w: 3, h: 3 },
          }}
        >
          <div id="valuation" className="h-full">
            <ValuationCards
              cases={cases}
              currency={modelCurrency}
              currentPrice={currentPrice}
              probabilityWeighted={probabilityWeighted}
              modelSummary={{
                wacc: dcf?.metrics?.wacc != null
                  ? dcf.metrics.wacc * 100
                  : assum.wacc > 0 ? assum.wacc : null,
                terminalGrowth: dcf?.metrics?.terminal_growth != null
                  ? dcf.metrics.terminal_growth * 100
                  : assum.tgr > 0 ? assum.tgr : null,
                evEbitda: dcf?.metrics?.ev_ebitda ?? null,
                fcfYield: dcf?.metrics?.fcff_yield ?? null,
                valid: dcf ? (dcf.checks?.dcf_valid ?? dcf.checks?.valid ?? true) : false,
              }}
              onViewModel={() => setTab("DCF Model")}
              onExportExcel={exportExcel}
            />
          </div>
          <div id="market" className="h-full">
            <MarketData data={marketData} />
          </div>
          <div id="watchlist" className="h-full">
            <WatchlistMini stocks={watchStocks} selected={ticker} onSelect={setTicker} />
          </div>
          <div id="bridge" className="h-full">
            <BridgeChart data={bridgeData} currency={modelCurrency} />
          </div>
          <div id="price" className="h-full">
            <PriceChart ticker={ticker} history={priceHistory} range={range} onRange={setRange} />
          </div>
          <div id="sensitivity" className="h-full">
            <SensitivityHeatmap result={sensitivity} baseWacc={assum.wacc / 100} baseTgr={assum.tgr / 100} />
          </div>
          <div id="xinsights" className="h-full">
            <XInsightsPanel ticker={ticker} />
          </div>
          <div id="assumptions" className="h-full">
            <AssumptionsTable
              rows={assumptionRows}
              wacc={assum.wacc}
              terminalGrowth={assum.tgr}
              onRowsChange={setAssumptionRows}
              onExport={exportExcel}
              onEdit={() => setTab("DCF Model")}
            />
          </div>
          <div id="impact" className="h-full">
            <NewsReviewPanel ticker={ticker} />
          </div>
          <div id="events" className="h-full">
            <NewsEventsPanel ticker={ticker} />
          </div>
        </WorkspaceGrid>
      ) : (
        <div className="panel p-12 text-center text-terminal-muted">
          <div className="text-sm font-semibold mb-2">{tab}</div>
          <div className="text-xs">该视图暂不提供独立布局，请先从 Overview 或 DCF Model 进入对应模块。</div>
        </div>
      )}
    </div>
  );
}

function buildSensAssumptions(
  ticker: string, a: DcfAssum, balanceSheet: BalanceSheet,
  overrides: Record<string, number>, defaults: DcfDefaultAssumptions | null,
) {
  const body = buildDcfBody(ticker, a, balanceSheet, overrides, defaults);
  return [
    ...body.assumptions,
    ...(["base_revenue", "base_ebit", "base_da", "base_capex", "base_nwc_change", "forecast_years"] as const)
      .map((key) => ({ key, value: body[key], source: "user" })),
  ];
}
