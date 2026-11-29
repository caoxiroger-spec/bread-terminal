"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { usePolling, type PollingTick } from "@/hooks/usePolling";
import { useRouter, useSearchParams } from "next/navigation";
import {
  Save,
  Download,
  RotateCcw,
  RefreshCw,
  Bell,
  FileSpreadsheet,
  Plus,
  X,
  MessageSquareText,
} from "lucide-react";
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  CartesianGrid,
  XAxis,
  YAxis,
  Tooltip,
  Cell as ChartCell,
  ReferenceLine,
} from "recharts";
import StockNewsPage from "@/components/news/StockNewsPage";
import { setDefaultTicker } from "@/utils/ticker";
import {
  CASES,
  Cases,
  CaseName,
  Cell,
  Workbook,
  Calculation,
  Edit,
  formatted,
  formatFinancialNumber,
  request,
  workbookPath,
  workbenchHref,
  workbookQuoteUrl,
} from "./types";
import NumberInput from "./NumberInput";
import AssumptionFoundation from "./AssumptionFoundation";
import ScenarioValuations from "./ScenarioValuations";
import styles from "./workbench.module.css";
import { mergeCases, sliderBounds } from "./modelEditing";
import {
  PoolPanel,
  RatiosPanel,
  ComparablesPanel,
  FilingsPanel,
  ManagementPanel,
  OpinionsPanel,
} from "./Panels";

const labels = { bear: "Bear", base: "Base", bull: "Bull" };
const colors = { bear: "#f87171", base: "#60a5fa", bull: "#4ade80" };
export default function Workbench() {
  const params = useSearchParams(),
    router = useRouter();
  const ticker = (params.get("ticker") || "NVDA").toUpperCase(),
    view = params.get("view") || "pool";
  const [pool, setPool] = useState<
    {
      ticker: string;
      currency: string;
      template_ticker?: string;
      engine_available?: boolean;
      warnings?: string[];
    }[]
  >([]);
  const [document, setDocument] = useState<Workbook | null>(null);
  const [cases, setCases] = useState<Cases>({ bear: {}, base: {}, bull: {} });
  const [calculation, setCalculation] = useState<Calculation | null>(null);
  const [active, setActive] = useState<CaseName>("base"),
    [sheet, setSheet] = useState("");
  const [error, setError] = useState(""),
    [calculating, setCalculating] = useState(false),
    [saving, setSaving] = useState(false);
  const [dirty, setDirty] = useState(false),
    [message, setMessage] = useState(""),
    [reload, setReload] = useState(0);
  const [quote, setQuote] = useState<{
    price?: number;
    currency?: string;
    is_demo?: boolean;
    valuation_price?: number;
    market_time?: string;
  } | null>(null);
  const [quoteError, setQuoteError] = useState(""),
    [quoteAt, setQuoteAt] = useState("");
  const [revisions, setRevisions] = useState<
    { revision: number; updated_at: string; message: string; cases: Cases }[]
  >([]);
  const [adding, setAdding] = useState(false),
    [newTicker, setNewTicker] = useState(""),
    [newName, setNewName] = useState(""),
    [newTemplate, setNewTemplate] = useState("NVDA");
  const [reasonCell, setReasonCell] = useState<Cell | null>(null);
  const [remoteChanged, setRemoteChanged] = useState(false);
  const [mergeConflicts, setMergeConflicts] = useState<
    { scenario: CaseName; key: string; mine?: Edit; theirs?: Edit }[]
  >([]);
  const generation = useRef(0),
    calculationId = useRef(0),
    latestCases = useRef(cases);
  const dirtyRef = useRef(dirty);
  const documentRef = useRef(document);
  latestCases.current = cases;
  dirtyRef.current = dirty;
  documentRef.current = document;
  const currency = pool.find((item) => item.ticker === ticker)?.currency || "USD";
  useEffect(() => {
    request<typeof pool>("")
      .then(setPool)
      .catch((e) => setError(e.message));
  }, []);
  useEffect(() => {
    const id = ++generation.current;
    ++calculationId.current;
    setDocument(null);
    setCalculation(null);
    setError("");
    setDirty(false);
    setMessage("");
    setReasonCell(null);
    setDefaultTicker(ticker);
    setRemoteChanged(false);
    setMergeConflicts([]);
    setSaving(false);
    request<Workbook>(workbookPath(ticker))
      .then((data) => {
        if (id === generation.current) {
          setDocument(data);
          setCases(data.cases);
          setSheet(data.sheets[1]?.name || data.sheets[0].name);
        }
      })
      .catch((e) => {
        if (id === generation.current) setError(e.message);
      });
    return () => {
      ++generation.current;
      ++calculationId.current;
    };
  }, [ticker, reload]);
  useEffect(() => {
    if (!document || document.ticker !== ticker) return;
    const id = ++calculationId.current;
    setCalculating(true);
    const timer = setTimeout(() => {
      request<Calculation>(workbookPath(ticker, "/calculate"), { cases })
        .then((data) => {
          if (id === calculationId.current) {
            setCalculation(data);
            setError("");
          }
        })
        .catch((e) => {
          if (id === calculationId.current) {
            setError(e.message);
            setCalculation(null);
          }
        })
        .finally(() => {
          if (id === calculationId.current) setCalculating(false);
        });
    }, 300);
    return () => {
      clearTimeout(timer);
      ++calculationId.current;
    };
  }, [cases, document?.ticker, ticker]);
  const loadQuote = useCallback(
    async ({ isStale, signal }: PollingTick) => {
      try {
        const url = workbookQuoteUrl(ticker, currency);
        const timeout = AbortSignal.timeout(15000);
        const response = await fetch(url, {
          signal:
            typeof AbortSignal.any === "function" ? AbortSignal.any([signal, timeout]) : timeout,
        });
        if (!response.ok) throw new Error(`行情请求失败 (${response.status})`);
        const data = await response.json();
        if (isStale()) return;
        if (!data.data_available || data.is_demo) throw new Error("真实行情不可用");
        setQuote(data);
        setQuoteAt(new Date().toLocaleTimeString());
        setQuoteError(data.quote_error || "");
      } catch (e) {
        if (isStale() || (e instanceof DOMException && e.name === "AbortError")) return;
        setQuoteError(e instanceof Error ? e.message : "行情不可用");
      }
    },
    [ticker, currency],
  );
  useEffect(() => {
    setQuote(null);
    setQuoteError("");
  }, [ticker, currency]);
  usePolling(loadQuote, 15_000, true);
  useEffect(() => {
    if (!dirty) return;
    const prevent = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    const navigation = (event: MouseEvent) => {
      const anchor = (event.target as Element)?.closest?.("a[href]") as HTMLAnchorElement | null;
      if (
        !anchor ||
        anchor.target === "_blank" ||
        anchor.hasAttribute("download") ||
        event.ctrlKey ||
        event.metaKey ||
        event.shiftKey
      )
        return;
      const target = new URL(anchor.href, window.location.href);
      const stays =
        target.origin === window.location.origin &&
        target.pathname === "/" &&
        (target.searchParams.get("ticker") || "NVDA").toUpperCase() === ticker;
      if (!stays && !window.confirm("当前模型有未保存修改。放弃草稿并离开？")) {
        event.preventDefault();
        event.stopPropagation();
      }
    };
    window.addEventListener("beforeunload", prevent);
    window.addEventListener("click", navigation, true);
    return () => {
      window.removeEventListener("beforeunload", prevent);
      window.removeEventListener("click", navigation, true);
    };
  }, [dirty, ticker]);
  const checkStatus = useCallback(
    async ({ isStale }: PollingTick) => {
      const current = documentRef.current;
      if (!current) {
        return;
      }
      try {
        const status = await request<{ revision: number; source_fingerprint_current: string }>(
          workbookPath(ticker, "/status"),
        );
        if (isStale()) return;
        const revisionChanged = status.revision !== current.revision;
        const sourceChanged =
          status.source_fingerprint_current !== current.source_fingerprint_current;
        if (revisionChanged || sourceChanged) {
          if (dirtyRef.current) setRemoteChanged(true);
          else setReload((n) => n + 1);
        }
      } catch {
        /* Existing values remain visible during status outages. */
      }
    },
    [ticker],
  );
  usePolling(checkStatus, 15_000, Boolean(document), { immediate: false });
  useEffect(() => {
    if (view !== "history") return;
    let live = true;
    request<typeof revisions>(workbookPath(ticker, "/revisions"))
      .then((rows) => {
        if (live) setRevisions(rows);
      })
      .catch((e) => setError(e.message));
    return () => {
      live = false;
    };
  }, [view, ticker, document?.revision]);
  const edit = (cell: Cell, scenario: CaseName, change: { value?: number; reason?: string }) => {
    setCases((previous) => ({
      ...previous,
      [scenario]: {
        ...previous[scenario],
        [cell.key]: { ...previous[scenario][cell.key], ...change, source: "manual" },
      },
    }));
    setDirty(true);
  };
  const reset = (cell: Cell, scenario: CaseName) => {
    setCases((previous) => {
      const next = { ...previous[scenario] };
      delete next[cell.key];
      return { ...previous, [scenario]: next };
    });
    setDirty(true);
  };
  const save = async (accept_source_changes = false) => {
    if (!document) return;
    const current = generation.current;
    setSaving(true);
    try {
      const saved = await request<Workbook>(
        workbookPath(ticker),
        {
          revision: document.revision,
          cases,
          message,
          accept_source_changes,
          source_fingerprint: document.source_fingerprint_current,
        },
        "PUT",
      );
      if (current === generation.current) {
        setDocument((previous) => previous && { ...previous, ...saved, source_conflicts: [] });
        setDirty(JSON.stringify(latestCases.current) !== JSON.stringify(saved.cases));
        setRemoteChanged(false);
        setMessage("");
        setError("");
      }
    } catch (e) {
      if (current === generation.current) setError(e instanceof Error ? e.message : "保存失败");
    } finally {
      if (current === generation.current) setSaving(false);
    }
  };
  const mergeRemote = async () => {
    if (!document) return;
    const id = generation.current;
    setSaving(true);
    try {
      const remote = await request<Workbook>(workbookPath(ticker));
      if (id !== generation.current) return;
      const { merged, conflicts } = mergeCases(document.cases, latestCases.current, remote.cases);
      setDocument(remote);
      setCases(merged);
      setMergeConflicts(conflicts);
      setRemoteChanged(false);
      setDirty(JSON.stringify(merged) !== JSON.stringify(remote.cases));
      setError("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "版本合并失败");
    } finally {
      setSaving(false);
    }
  };
  const createWorkbook = async () => {
    if (dirty) {
      setError("请先保存当前模型");
      return;
    }
    setSaving(true);
    try {
      const created = await request<Workbook>("", {
        ticker: newTicker.toUpperCase(),
        company_name: newName,
        template_ticker: newTemplate,
      });
      setPool(await request<typeof pool>(""));
      setAdding(false);
      setNewTicker("");
      setNewName("");
      router.push(workbenchHref(created.ticker, "assumptions"));
    } catch (e) {
      setError(e instanceof Error ? e.message : "创建失败");
    } finally {
      setSaving(false);
    }
  };
  const exportWorkbook = async (incomplete = false) => {
    if (!document || dirty) return;
    setSaving(true);
    try {
      const exportTicker = encodeURIComponent(ticker);
      const exportCase = encodeURIComponent(active);
      const exportUrl =
        `/api/workbooks/${exportTicker}/export` +
        `?case=${exportCase}&revision=${document.revision}` +
        `&incomplete=${incomplete}`;
      const response = await fetch(exportUrl, { signal: AbortSignal.timeout(180000) });
      if (!response.ok) {
        const body = await response.json();
        throw new Error(body.detail || "导出失败");
      }
      const url = URL.createObjectURL(await response.blob()),
        link = window.document.createElement("a");
      link.href = url;
      link.download = `DCF_${ticker}_${active}_r${document.revision}${incomplete ? "_INCOMPLETE" : ""}.xlsx`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) {
      setError(e instanceof Error ? e.message : "导出失败");
    } finally {
      setSaving(false);
    }
  };
  const value = (cell: Cell, scenario = active) =>
    calculation?.cases[scenario].values[cell.key] ?? (cell.formula ? null : cell.raw);
  const inputValue = (cell: Cell, scenario: CaseName) =>
    cases[scenario][cell.key]?.value ??
    (typeof value(cell, scenario) === "number" ? (value(cell, scenario) as number) : null);
  const assumptions =
    document?.cells.filter(
      (c) => c.sheet === document.sheets[1]?.name && c.column === 2 && c.editable,
    ) || [];
  const financialSheets =
    document?.sheets.filter((s) =>
      /利润表|资产负债表|现金流量表|营运资本|income|balance|cashflow/i.test(s.name),
    ) || [];
  const baseValue = calculation?.cases.base.valid ? calculation.cases.base.metrics.intrinsic : null;
  const comparablePrice =
    quote && typeof quote.valuation_price === "number" ? quote.valuation_price : null;
  const belowBase =
    !calculating &&
    !quoteError &&
    !document?.source_conflicts.length &&
    !remoteChanged &&
    comparablePrice != null &&
    baseValue != null &&
    comparablePrice < baseValue;
  const selectedSheet =
    view === "financials" && !financialSheets.some((s) => s.name === sheet)
      ? financialSheets[0]?.name
      : sheet;
  return (
    <div className={styles.workspace}>
      <header className={styles.heading}>
        <div>
          <h1>
            <FileSpreadsheet size={22} />
            模型工作台
          </h1>
          <p>
            {document?.workbook_name || ticker} {document && `· 修订 ${document.revision}`}
          </p>
        </div>
        <label>
          股票池{" "}
          <select
            aria-label="股票池"
            value={ticker}
            onChange={(e) => {
              if (!dirty || window.confirm("放弃未保存修改并切换股票？"))
                router.push(workbenchHref(e.target.value, view));
            }}
          >
            {pool.map((item) => (
              <option key={item.ticker}>{item.ticker}</option>
            ))}
          </select>
        </label>
        <button
          title="从原模型模板添加股票"
          aria-label="添加股票模型"
          onClick={() => setAdding(true)}
        >
          <Plus size={17} />
        </button>
        <div className={styles.actions}>
          <span className={dirty ? styles.warning : styles.muted}>
            {dirty ? "未保存" : document?.updated_at ? "已保存" : "原始模型"}
          </span>
          <button
            title="重新加载已保存模型"
            aria-label="重新加载已保存模型"
            onClick={() => {
              if (!dirty || window.confirm("放弃未保存修改并重新加载？")) setReload((n) => n + 1);
            }}
          >
            <RefreshCw size={17} />
          </button>
          <button
            onClick={() => save()}
            disabled={!dirty || saving || !document || !!mergeConflicts.length || remoteChanged}
          >
            <Save size={16} />
            保存修订
          </button>
          <button
            onClick={() => exportWorkbook()}
            disabled={
              dirty ||
              saving ||
              calculating ||
              !!document?.source_conflicts.length ||
              remoteChanged ||
              !calculation?.cases[active].valid
            }
            title={dirty ? "请先保存修改" : "基于原始工作簿导出当前情景"}
          >
            <Download size={16} />
            导出原模型
          </button>
        </div>
      </header>
      {error && (
        <div role="alert" className={styles.error}>
          {error}
        </div>
      )}
      {remoteChanged && (
        <div role="alert" className={styles.error}>
          后台模型已有更新；未保存草稿仍保留。
          <button onClick={mergeRemote} disabled={saving}>
            合并后台版本
          </button>
        </div>
      )}
      {mergeConflicts.map((conflict) => (
        <div key={`${conflict.scenario}:${conflict.key}`} className={styles.error}>
          <strong>
            {conflict.scenario} · {conflict.key}
          </strong>
          <p>
            本地：{formatted(conflict.mine?.value)} · {conflict.mine?.reason || "无修订理由"}
          </p>
          <p>
            后台：{formatted(conflict.theirs?.value)} · {conflict.theirs?.reason || "无修订理由"}
          </p>
          {(
            [
              ["保留本地", conflict.mine],
              ["采用后台", conflict.theirs],
            ] as const
          ).map(([label, selected]) => (
            <button
              key={label}
              onClick={() => {
                setCases((previous) => {
                  const next = { ...previous[conflict.scenario] };
                  if (selected) next[conflict.key] = selected;
                  else delete next[conflict.key];
                  return { ...previous, [conflict.scenario]: next };
                });
                setMergeConflicts((previous) => previous.filter((item) => item !== conflict));
                setDirty(true);
              }}
            >
              {label}
            </button>
          ))}
        </div>
      ))}
      {adding && (
        <section className={styles.newModel} aria-label="新股票模型">
          <div className={styles.caseBar}>
            <h2>新股票模型</h2>
            <button title="关闭" aria-label="关闭新股票模型" onClick={() => setAdding(false)}>
              <X size={16} />
            </button>
          </div>
          <div className={styles.caseBar}>
            <label>
              股票代码{" "}
              <input
                aria-label="新股票代码"
                value={newTicker}
                onChange={(e) => setNewTicker(e.target.value)}
              />
            </label>
            <label>
              公司名称{" "}
              <input
                aria-label="新公司名称"
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
              />
            </label>
            <label>
              原模型模板{" "}
              <select
                aria-label="原模型模板"
                value={newTemplate}
                onChange={(e) => setNewTemplate(e.target.value)}
              >
                {pool
                  .filter((row) => !row.template_ticker)
                  .map((row) => (
                    <option key={row.ticker} value={row.ticker}>
                      {row.ticker} · {row.currency}
                    </option>
                  ))}
              </select>
            </label>
            <button disabled={saving || dirty || !newTicker || !newName} onClick={createWorkbook}>
              创建模型
            </button>
          </div>
          <p>继承工作表、公式与币种；公司数值输入清空，待补齐后才能形成有效估值。</p>
        </section>
      )}
      {document?.source_conflicts.length ? (
        <div role="alert" className={styles.error}>
          原文件变更冲突：{document.source_conflicts.join("、")}
          <button
            disabled={saving || !!mergeConflicts.length || remoteChanged}
            onClick={() => save(true)}
          >
            确认沿用覆盖值并重新关联
          </button>
        </div>
      ) : null}
      <ScenarioValuations
        document={document}
        cases={cases}
        calculation={calculation}
        calculating={calculating}
        currency={currency}
        quote={quote}
        quoteError={quoteError}
        quoteAt={quoteAt}
        comparablePrice={comparablePrice}
        onConfigure={() => router.push(workbenchHref(ticker, "assumptions"))}
      />
      {belowBase && (
        <div role="alert" className={styles.priceAlert}>
          <Bell size={18} />
          {ticker} 当前价格低于 {dirty ? "未保存草稿" : "已加载模型"} Base：
          {formatted(comparablePrice)} &lt; {formatted(baseValue)} {currency}
        </div>
      )}
      {quote && quote.currency !== currency && (
        <p className={styles.warning}>
          {comparablePrice == null
            ? "缺少汇率，未比较不同币种价格。"
            : `模型币种价格：${formatted(comparablePrice)} ${currency}（已按市场汇率换算）`}
        </p>
      )}
      {reasonCell && (
        <div className={styles.reasonEditor}>
          <div className={styles.caseBar}>
            <strong>
              {reasonCell.key} · {reasonCell.label} · {labels[active]}
            </strong>
            <button
              title="关闭理由编辑"
              aria-label="关闭理由编辑"
              onClick={() => setReasonCell(null)}
            >
              <X size={15} />
            </button>
            <button title="恢复原模型输入" onClick={() => reset(reasonCell, active)}>
              <RotateCcw size={14} />
              恢复原值
            </button>
          </div>
          <textarea
            aria-label={`${reasonCell.key} 修订理由`}
            value={cases[active][reasonCell.key]?.reason ?? reasonCell.reason}
            onChange={(e) => edit(reasonCell, active, { reason: e.target.value })}
            rows={4}
          />
        </div>
      )}
      <label className={styles.mobileView}>
        研究功能
        <select
          aria-label="手机研究功能"
          value={view}
          onChange={(event) => router.push(workbenchHref(ticker, event.target.value))}
        >
          {[
            ["pool", "股票池与预警"],
            ["assumptions", "三情景假设 / DCF"],
            ["foundation", "假设基础条件"],
            ["financials", "财务与预测"],
            ["comparables", "可比公司"],
            ["scenarios", "情景模拟"],
            ["opinions", "市场观点"],
            ["sheets", "原模型全部工作表"],
            ["management", "管理层讨论"],
            ["news", "新闻与讨论"],
            ["history", "修订记录"],
          ].map(([id, label]) => (
            <option key={id} value={id}>
              {label}
            </option>
          ))}
        </select>
      </label>
      <nav className={styles.tabs} aria-label="模型视图">
        {[
          ["pool", "股票池与预警"],
          ["assumptions", "三情景假设"],
          ["foundation", "假设基础条件"],
          ["financials", "财务与预测"],
          ["comparables", "可比公司"],
          ["scenarios", "情景模拟"],
          ["opinions", "市场观点"],
          ["sheets", "原模型全部工作表"],
          ["management", "管理层讨论"],
          ["news", "新闻与讨论"],
          ["history", "修订记录"],
        ].map(([id, label]) => (
          <button
            key={id}
            aria-current={view === id ? "page" : undefined}
            onClick={() => router.push(workbenchHref(ticker, id))}
          >
            {label}
          </button>
        ))}
      </nav>
      {!document ? (
        <p role="status">读取原始模型…</p>
      ) : (
        <>
          {view !== "news" && (
            <div className={styles.caseBar}>
              <label>
                当前情景{" "}
                <select
                  aria-label="当前情景"
                  value={active}
                  onChange={(e) => setActive(e.target.value as CaseName)}
                >
                  {CASES.map((name) => (
                    <option key={name} value={name}>
                      {labels[name]}
                    </option>
                  ))}
                </select>
              </label>
              <span>
                {calculation ? `原公式计算 ${calculation.milliseconds} ms` : "首次初始化公式引擎…"}
              </span>
              {dirty && (
                <input
                  aria-label="本次修订说明"
                  placeholder="本次修订说明"
                  value={message}
                  onChange={(e) => setMessage(e.target.value)}
                />
              )}
            </div>
          )}
          {calculation && !calculation.cases[active].valid && (
            <div className={styles.error}>
              {calculation.cases[active].errors
                .map((item) => `${item.cell}: ${item.error}`)
                .join("；")}{" "}
              {calculation.cases[active].unresolved.length > 0 &&
                `未解析公式 ${calculation.cases[active].unresolved.length} 项`}
            </div>
          )}
          {calculation?.cases[active].missing_inputs?.length ? (
            <div className={styles.warning}>
              <details>
                <summary>
                  当前情景待补齐 {calculation.cases[active].missing_inputs?.length} 项输入
                </summary>
                {calculation.cases[active].missing_inputs?.join("、")}
              </details>
              <button disabled={dirty || saving} onClick={() => exportWorkbook(true)}>
                <Download size={15} />
                导出未完成模板（无有效估值）
              </button>
            </div>
          ) : null}
          {view === "foundation" && (
            <AssumptionFoundation
              key={ticker}
              document={document}
              cases={cases}
              calculation={calculation}
              scenario={active}
              currency={currency}
              onEdit={(cell, change) => {
                setCases((previous) => ({
                  ...previous,
                  [active]: {
                    ...previous[active],
                    [cell.key]: { ...previous[active][cell.key], ...change },
                  },
                }));
                setDirty(true);
              }}
            />
          )}
          {view === "assumptions" && (
            <div className={styles.tableScroll}>
              <table className={styles.assumptions}>
                <thead>
                  <tr>
                    <th>关键假设与依据</th>
                    {CASES.map((name) => (
                      <th key={name} style={{ color: colors[name] }}>
                        {labels[name]}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {assumptions.map((cell) => (
                    <tr key={cell.key}>
                      <th>
                        {cell.label}
                        <small>
                          {cell.sheet}!{cell.address}
                          {cell.format.includes("%") ? " · %" : ""}
                        </small>
                        {cell.formula && <code title={cell.formula}>{cell.formula}</code>}
                        {cell.evidence && (
                          <details>
                            <summary>历史依据 / 市场观点</summary>
                            {cell.evidence}
                          </details>
                        )}
                      </th>
                      {CASES.map((name) => (
                        <td key={name} data-label={labels[name]}>
                          <div className={styles.inputRow}>
                            <NumberInput
                              name={`${labels[name]} ${cell.address} ${cell.label}`}
                              value={inputValue(cell, name)}
                              percent={cell.format.includes("%")}
                              onChange={(number) => edit(cell, name, { value: number })}
                            />
                            <button
                              title="恢复原模型数值及理由"
                              aria-label={`恢复 ${name} ${cell.address}`}
                              onClick={() => reset(cell, name)}
                              disabled={!cases[name][cell.key]}
                            >
                              <RotateCcw size={14} />
                            </button>
                          </div>
                          <textarea
                            aria-label={`${labels[name]} ${cell.address} 原因`}
                            rows={3}
                            value={cases[name][cell.key]?.reason ?? cell.reason}
                            onChange={(e) => edit(cell, name, { reason: e.target.value })}
                            placeholder="假设原因 / 来源 / 日期"
                          />
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {view === "scenarios" && (
            <section className={styles.simulation}>
              <div>
                {assumptions
                  .filter((cell) => /增长率|毛利率|税率|WACC|Beta|永续/.test(cell.label))
                  .map((cell) => (
                    <label key={cell.key}>
                      <span>{cell.label}</span>
                      <div className={styles.inputRow}>
                        <input
                          type="range"
                          aria-label={`${active} ${cell.address} 滑杆`}
                          {...sliderBounds(cell, inputValue(cell, active))}
                          value={inputValue(cell, active) ?? 0}
                          onChange={(e) => edit(cell, active, { value: Number(e.target.value) })}
                        />
                        <NumberInput
                          name={`${active} ${cell.address} 情景数值`}
                          percent={cell.format.includes("%")}
                          value={inputValue(cell, active)}
                          onChange={(number) => edit(cell, active, { value: number })}
                        />
                        <button
                          title="修订理由"
                          aria-label={`情景 ${cell.address} 理由`}
                          onClick={() => setReasonCell(cell)}
                        >
                          <MessageSquareText size={14} />
                        </button>
                      </div>
                    </label>
                  ))}
              </div>
              <div className={styles.chart}>
                <ResponsiveContainer width="100%" height={340}>
                  <BarChart
                    data={CASES.map((name) => ({
                      name: labels[name],
                      value: calculation?.cases[name].valid
                        ? calculation.cases[name].metrics.intrinsic
                        : null,
                    }))}
                    margin={{ top: 30, right: 30, bottom: 0, left: 10 }}
                  >
                    <CartesianGrid stroke="#263342" vertical={false} />
                    <XAxis dataKey="name" />
                    <YAxis />
                    <Tooltip formatter={(number) => formatted(number)} />
                    {comparablePrice != null && (
                      <ReferenceLine
                        y={comparablePrice}
                        ifOverflow="extendDomain"
                        stroke="#eab308"
                        strokeDasharray="5 4"
                        label={{
                          value: `市价 ${formatted(comparablePrice)}`,
                          position: "insideTopRight",
                          fill: "#eab308",
                        }}
                      />
                    )}
                    <Bar dataKey="value" isAnimationActive={false}>
                      {CASES.map((name) => (
                        <ChartCell key={name} fill={colors[name]} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
                <p>
                  {currency} / 股 · {labels[active]}{" "}
                  {dirty ? "未保存修改" : `修订 ${document.revision}`}
                </p>
              </div>
            </section>
          )}
          {(view === "sheets" || view === "financials") && (
            <>
              <div className={styles.caseBar}>
                <label>
                  工作表{" "}
                  <select
                    aria-label="工作表"
                    value={selectedSheet}
                    onChange={(e) => setSheet(e.target.value)}
                  >
                    {(view === "financials" ? financialSheets : document.sheets).map((item) => (
                      <option key={item.name}>{item.name}</option>
                    ))}
                  </select>
                </label>
                <span>原模型历史及预测期间；来源事实尚未独立核验</span>
              </div>
              <WorkbookGrid
                document={document}
                name={selectedSheet}
                values={calculation?.cases[active].values || {}}
                onReason={setReasonCell}
                onEdit={(cell, number) => {
                  if (["利润表", "资产负债表", "现金流量表"].includes(cell.sheet))
                    CASES.forEach((name) => edit(cell, name, { value: number }));
                  else edit(cell, active, { value: number });
                }}
              />
            </>
          )}
          {view === "pool" && (
            <PoolPanel
              pool={pool}
              onSelect={(next) => {
                if (!dirty || window.confirm("放弃未保存修改并切换股票？"))
                  router.push(workbenchHref(next, "assumptions"));
              }}
            />
          )}
          {view === "financials" && <RatiosPanel calculation={calculation} scenario={active} />}
          {view === "financials" && (
            <FilingsPanel
              key={ticker}
              ticker={ticker}
              dirty={dirty}
              onSaved={() => setReload((n) => n + 1)}
            />
          )}
          {view === "comparables" && <ComparablesPanel key={ticker} ticker={ticker} />}
          {view === "news" && <StockNewsPage ticker={ticker} />}
          {view === "management" && <ManagementPanel key={ticker} ticker={ticker} />}
          {view === "opinions" && <OpinionsPanel key={ticker} ticker={ticker} />}
          {view === "history" && (
            <section>
              <h2>模型修订</h2>
              {revisions.length === 0 ? (
                <p>尚无已保存修订。</p>
              ) : (
                <table aria-label="模型修订记录" className={styles.mobileRecords}>
                  <thead>
                    <tr>
                      <th>版本</th>
                      <th>保存时间</th>
                      <th>修订说明</th>
                      <th>操作</th>
                    </tr>
                  </thead>
                  <tbody>
                    {revisions.map((revision) => (
                      <tr key={revision.revision}>
                        <td data-label="版本">r{revision.revision}</td>
                        <td data-label="保存时间">
                          {new Date(revision.updated_at).toLocaleString()}
                        </td>
                        <td data-label="修订说明">{revision.message || "—"}</td>
                        <td data-label="操作">
                          <button
                            onClick={() => {
                              if (!dirty || window.confirm("替换未保存草稿？")) {
                                setCases(revision.cases);
                                setDirty(true);
                                setMessage(`恢复自 r${revision.revision}`);
                              }
                            }}
                          >
                            恢复为草稿
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </section>
          )}
        </>
      )}
    </div>
  );
}
function WorkbookGrid({
  document,
  name,
  values,
  onEdit,
  onReason,
}: {
  document: Workbook;
  name: string;
  values: Record<string, string | number | null>;
  onEdit: (cell: Cell, value: number) => void;
  onReason: (cell: Cell) => void;
}) {
  const [mobileColumn, setMobileColumn] = useState(1);
  const sheet = document.sheets.find((item) => item.name === name);
  const cells = new Map(
    document.cells
      .filter((cell) => cell.sheet === name)
      .map((cell) => [`${cell.row}:${cell.column}`, cell]),
  );
  if (!sheet) return null;
  const columnLabel = (column: number) => {
    const header = document.cells.find(
      (cell) =>
        cell.sheet === name &&
        cell.column === column + 1 &&
        cell.row <= 6 &&
        cell.raw != null &&
        String(cell.raw).trim() !== "",
    );
    return header ? String(header.raw) : `第 ${column + 1} 列`;
  };
  return (
    <>
      <label className={styles.mobileView}>
        查看期间 / 数据列
        <select
          aria-label="手机查看期间"
          value={Math.min(mobileColumn, sheet.columns - 1)}
          onChange={(event) => setMobileColumn(Number(event.target.value))}
        >
          {Array.from({ length: Math.max(0, sheet.columns - 1) }, (_, index) => (
            <option key={index + 1} value={index + 1}>
              {columnLabel(index + 1)}
            </option>
          ))}
        </select>
        <small>手机一次查看一个数据列，切换可查看全部历史及预测；修改仍遵循原模型规则。</small>
      </label>
      <div className={styles.tableScroll} role="region" aria-label={`${name} 数据表`} tabIndex={0}>
        <table aria-label={name} className={styles.financialGrid}>
          <tbody>
            {Array.from({ length: sheet.rows }, (_, row) => (
              <tr key={row}>
                {Array.from({ length: sheet.columns }, (_, column) => {
                  const cell = cells.get(`${row + 1}:${column + 1}`),
                    number = cell ? (values[cell.key] ?? cell.raw) : null;
                  return (
                    <td
                      key={column}
                      data-mobile-hidden={
                        column !== 0 && column !== Math.min(mobileColumn, sheet.columns - 1)
                          ? "true"
                          : undefined
                      }
                      title={cell ? `${cell.key}${cell.formula ? `\n${cell.formula}` : ""}` : ""}
                      className={column === 0 ? styles.rowLabel : undefined}
                    >
                      {cell && !cell.formula && cell.editable ? (
                        <div className={styles.inputRow}>
                          <NumberInput
                            name={cell.key}
                            value={typeof number === "number" ? number : null}
                            percent={cell.format.includes("%")}
                            onChange={(value) => onEdit(cell, value)}
                          />
                          <button
                            title="修订理由与来源"
                            aria-label={`编辑 ${cell.key} 理由`}
                            onClick={() => onReason(cell)}
                          >
                            <MessageSquareText size={12} />
                          </button>
                        </div>
                      ) : cell ? (
                        formatFinancialNumber(
                          values[cell.key] ?? (cell.formula ? null : cell.raw),
                          cell.format,
                        )
                      ) : (
                        ""
                      )}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
