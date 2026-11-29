import { CASES, Cases, Workbook, Calculation, formatFinancialNumber } from "./types";
import { scenarioInputGroups } from "./scenarioStatus";
import styles from "./workbench.module.css";
const labels = { bear: "Bear", base: "Base", bull: "Bull" };
const colors = { bear: "#f87171", base: "#60a5fa", bull: "#4ade80" };

type Props = {
  document: Workbook | null; cases: Cases; calculation: Calculation | null; calculating: boolean;
  currency: string; quote: { price?: number; currency?: string; market_time?: string } | null;
  quoteError: string; quoteAt: string; comparablePrice: number | null; onConfigure: () => void;
};
export default function ScenarioValuations({document, cases, calculation, calculating, currency, quote, quoteError, quoteAt, comparablePrice, onConfigure}: Props) {
  const groups = document ? scenarioInputGroups(document.cells, cases) : null;
  const sameInputs = groups?.base.length === 3;
  const results = CASES.map(name => calculation?.cases[name]);
  const sameResult = !calculating && results.every(result => result?.valid) && results.every(result => result?.metrics.intrinsic === results[0]?.metrics.intrinsic);
  return <>
    {document && sameInputs && <div role="status" className={styles.warning} data-testid="scenario-status">
      <strong>尚未设置差异：Bear / Base / Bull 当前使用同一组有效输入。</strong>
      <p>下方是同一组假设的估值，不代表已经建立悲观、基准、乐观三种预测；价格和相对市价幅度相同是相同输入的计算结果。</p>
      <button onClick={onConfigure}>设置三情景假设</button><span>在现有假设表分别修改各列并补充依据，确认后保存；不会自动生成或写入新假设。</span>
    </div>}
    {document && !sameInputs && sameResult && <p className={styles.warning} data-testid="scenario-status">情景输入已有差异，但当前估值结果相同；输入差异不一定影响估值，请核对生效的估值假设。</p>}
    <section className={styles.metrics} aria-label="市场价格与情景估值">
      <div><small>市场价格 · {quote?.currency || currency}</small><strong>{formatFinancialNumber(quote?.price)}</strong><span>{quoteError || `最近获取 ${quoteAt || "—"}`}</span>{quote?.market_time && <span>行情时间 {new Date(quote.market_time).toLocaleString()}</span>}</div>
      {CASES.map(scenario => {
        const result = calculation?.cases[scenario];
        const intrinsic = !calculating && result?.valid ? result.metrics.intrinsic : null;
        const shared = groups?.[scenario].filter(other => other !== scenario) || [];
        return <div key={scenario} style={{borderTopColor: colors[scenario]}}>
          <small>{labels[scenario]} · {currency} / 股{sameInputs ? " · 尚未设置差异" : ""}</small>
          <strong data-testid={`valuation-${scenario}`} title={intrinsic == null ? undefined : `原始计算值：${intrinsic} ${currency} / 股`} style={{color: colors[scenario]}}>{formatFinancialNumber(intrinsic)}</strong>
          {shared.length > 0 && <span>与 {shared.map(name => labels[name]).join(" / ")} 共用相同输入{sameInputs ? "（非独立情景预测）" : ""}</span>}
          <span>{calculating ? "正在按原公式重算…" : result?.valid ? comparablePrice != null && comparablePrice > 0 ? `相对市价 ${formatFinancialNumber(result.metrics.intrinsic! / comparablePrice - 1, "%")}` : "等待同币种行情" : "等待有效计算"}</span>
        </div>;
      })}
    </section>
  </>;
}
