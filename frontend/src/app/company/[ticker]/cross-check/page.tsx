"use client";

import { useParams } from "next/navigation";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { api } from "@/services/api";
import { useCompany } from "@/hooks/useCompany";
import type { CrossCheckResult, DcfDefaultAssumptions } from "@/types";
import { formatCurrency, formatSignedPct } from "@/utils/format";

function emptyInputs(): Record<string, number | undefined> {
  return {
    current_price: undefined,
    diluted_shares: undefined,
    forward_eps: undefined,
    base_ebitda: undefined,
    forward_ebitda: undefined,
    forward_revenue: undefined,
    trailing_revenue: undefined,
    cash: undefined,
    investments: undefined,
    debt: undefined,
    minority_interest: undefined,
    pe_multiple: undefined,
    ev_ebitda_multiple: undefined,
    ev_sales_multiple: undefined,
    ps_multiple: undefined,
    fcf_yield_target: undefined,
    dcf_intrinsic: undefined,
    dcf_equity_value: undefined,
    dcf_fcff_terminal: undefined,
  };
}

export default function CrossCheckPage() {
  const { ticker } = useParams<{ ticker: string }>();
  const { market } = useCompany(ticker);
  const [result, setResult] = useState<CrossCheckResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [inputs, setInputs] = useState(emptyInputs());
  const [currency, setCurrency] = useState("USD");
  const requestId = useRef(0);
  const currencyText = (value?: number | null) => formatCurrency(value, currency);

  // 用真实数据预填 Cross Check 输入
  useEffect(() => {
    if (!ticker) return;
    let active = true;
    requestId.current += 1;
    setInputs(emptyInputs());
    setResult(null);
    (async () => {
      try {
        const defaults = await api.get<DcfDefaultAssumptions>(
          `/dcf/default-assumptions?ticker=${encodeURIComponent(ticker)}`,
        );
        if (!active) return;
        setCurrency(defaults.currency ?? "USD");
        const base = defaults.assumptions?.base;
        const bs = defaults.balance_sheet;
        if (!defaults.available || !base) return;
        const B = 1e9;
        const price = market && market.currency === defaults.currency && !market.is_demo ? market.price : defaults.current_price;
        const shares = base.shares;
        const baseEbitda = (base.ebit + base.da) * B;
        const trailingRevenue = base.rev * B;
        const intrinsic = defaults.base_intrinsic;
        const equityValue = intrinsic != null ? intrinsic * shares : undefined;
        setInputs((s) => ({
          ...s,
          current_price: price,
          diluted_shares: shares,
          base_ebitda: baseEbitda,
          trailing_revenue: trailingRevenue,
          cash: bs?.cash ?? s.cash,
          investments: bs?.investments ?? s.investments,
          debt: bs?.debt ?? s.debt,
          minority_interest: bs?.minority_interest ?? s.minority_interest,
          dcf_intrinsic: intrinsic,
          dcf_equity_value: equityValue,
        }));
      } catch {
        // 保持默认空值,用户可手动覆盖
      }
    })();
    return () => { active = false; requestId.current += 1; };
  }, [ticker]);

  const run = async () => {
    const id = ++requestId.current;
    setLoading(true);
    try {
      const res = await api.post<CrossCheckResult>("/dcf/cross-check", {
        ticker,
        currency,
        ...inputs,
      });
      if (id === requestId.current) setResult(res);
    } catch {
      if (id === requestId.current) setResult(null);
    } finally {
      if (id === requestId.current) setLoading(false);
    }
  };

  useEffect(() => {
    run();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ticker, currency, inputs.current_price, inputs.diluted_shares, inputs.base_ebitda, inputs.forward_revenue, inputs.trailing_revenue, inputs.cash, inputs.debt, inputs.dcf_intrinsic, inputs.dcf_equity_value]);

  return (
    <div className="phone-cross-check space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold">Valuation Cross Check</h1>
        <Link href={`/company/${ticker}`} className="text-sm text-blue-400">← 返回概览</Link>
      </div>
      <p className="text-sm text-terminal-muted">
        用多种独立估值方法交叉验证 DCF 结果,减少单一模型依赖。倍数估值使用可覆盖的参考倍数;股本与财务基准来自本地模型，不代表最新市场共识；不同币种时使用模型内同币种价格。
      </p>

      {/* 输入面板 */}
      <div className="panel">
        <div className="panel-header">输入参数（{currency}，金额与股数均为原始单位）</div>
        <div className="phone-financial-inputs grid grid-cols-2 gap-3 p-4 md:grid-cols-4">
          {(
            [
              ["current_price", "当前股价"],
              ["diluted_shares", "稀释股本"],
              ["forward_eps", "远期 EPS"],
              ["pe_multiple", "Forward P/E"],
              ["base_ebitda", "基准 EBITDA"],
              ["ev_ebitda_multiple", "EV/EBITDA"],
              ["forward_revenue", "远期收入"],
              ["ev_sales_multiple", "EV/Sales"],
              ["trailing_revenue", "TTM 收入"],
              ["ps_multiple", "P/S"],
              ["cash", "现金"],
              ["debt", "债务"],
              ["dcf_intrinsic", "DCF 内在价值"],
              ["dcf_fcff_terminal", "末期 FCFF"],
              ["fcf_yield_target", "目标 FCF Yield"],
              ["dcf_equity_value", "DCF 股权价值"],
            ] as Array<[keyof typeof inputs, string]>
          ).map(([key, label]) => (
            <label key={key} className="flex flex-col gap-1 text-xs text-terminal-muted">
              {label}
              <input
                type="number"
                step="any"
                value={inputs[key] ?? ""}
                onChange={(e) =>
                  setInputs((s) => ({ ...s, [key]: e.target.value === "" ? undefined : Number(e.target.value) }))
                }
                className="rounded border border-terminal-border bg-terminal-bg px-2 py-1 text-sm text-terminal-fg"
              />
            </label>
          ))}
        </div>
        <div className="px-4 pb-4">
          <button
            onClick={run}
            disabled={loading}
            className="rounded-md bg-terminal-accent px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
          >
            {loading ? "计算中..." : "重新计算"}
          </button>
        </div>
      </div>

      {result && (
        <>
          {/* 汇总 */}
          <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
            <Stat label="当前股价" value={currencyText(result.current_price)} />
            <Stat label="方法中位数隐含价" value={result.median_implied_price !== undefined ? currencyText(result.median_implied_price) : "数据不可用"} />
            <Stat label="方法均值隐含价" value={result.consensus_implied_price !== undefined ? currencyText(result.consensus_implied_price) : "数据不可用"} />
          </div>

          {/* 方法表格 */}
          <div className="panel overflow-x-auto">
            <div className="panel-header">各方法对比</div>
            <table className="phone-records w-full text-sm">
              <thead>
                <tr className="border-b border-terminal-border">
                  <th className="px-3 py-2 text-left text-terminal-muted">方法</th>
                  <th className="px-3 py-2 text-right text-terminal-muted">隐含价</th>
                  <th className="px-3 py-2 text-right text-terminal-muted">Upside</th>
                  <th className="px-3 py-2 text-center text-terminal-muted">数据可用</th>
                  <th className="px-3 py-2 text-left text-terminal-muted">备注</th>
                </tr>
              </thead>
              <tbody>
                {result.methods.map((m) => (
                  <tr key={m.method} className="border-b border-terminal-border/50 last:border-0">
                    <td data-label="方法" className="px-3 py-2 font-medium">{m.label}</td>
                    <td data-label="隐含价" className="px-3 py-2 text-right">
                      {m.data_available ? currencyText(m.implied_price) : "—"}
                    </td>
                    <td data-label="Upside" className={`px-3 py-2 text-right ${m.upside !== undefined && m.upside < 0 ? "text-red-400" : "text-emerald-400"}`}>
                      {m.data_available ? formatSignedPct((m.upside ?? 0) / 100) : "—"}
                    </td>
                    <td data-label="数据可用" className="px-3 py-2 text-center">
                      {m.data_available ? <span className="text-emerald-400">✓</span> : <span className="text-red-400">✗</span>}
                    </td>
                    <td data-label="备注" className="px-3 py-2 text-xs text-terminal-muted">
                      {m.note || (m.method === "dcf" ? "DCF 模型结果" : m.multiple_used ? "用户参考倍数" : "内置参考倍数，非市场共识")}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* 横向条形图 */}
          <div className="panel">
            <div className="panel-header">各方法隐含价(相对当前股价)</div>
            <div className="space-y-3 p-4">
              {result.methods.filter((m) => m.data_available).map((m) => {
                const price = m.implied_price ?? 0;
                const current = result.current_price ?? 0;
                const ratio = current > 0 ? price / current : 0;
                const width = Math.min(100, Math.max(4, ratio * 50));
                return (
                  <div key={m.method} className="phone-crossbar flex items-center gap-3">
                    <span className="w-36 shrink-0 text-xs text-terminal-muted">{m.label}</span>
                    <div className="relative h-6 flex-1 overflow-hidden rounded bg-terminal-border/30">
                      <div
                        className="h-full rounded transition-all"
                        style={{
                          width: `${width}%`,
                          backgroundColor: ratio >= 1 ? "rgba(34,197,94,0.6)" : "rgba(239,68,68,0.6)",
                        }}
                      />
                    </div>
                    <span className="w-24 shrink-0 text-right text-xs">{currencyText(price)}</span>
                  </div>
                );
              })}
            </div>
          </div>
        </>
      )}
      {!loading && !result && <p className="text-red-400">Cross Check 数据不可用,请检查输入。</p>}
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="panel">
      <div className="panel-header">{label}</div>
      <div className="p-4 text-2xl font-bold text-terminal-fg">{value}</div>
    </div>
  );
}
