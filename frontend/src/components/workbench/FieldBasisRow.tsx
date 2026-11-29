"use client";

import { SafeExternalLink } from "@/utils/SafeExternalLink";
import NumberInput from "./NumberInput";
import styles from "./foundation.module.css";
import { show, time } from "./foundationFormat";
import type { Foundation, FoundationRow, Suggestion } from "./foundationTypes";
import type { Calculation, Cases, CaseName, Cell, Edit, Workbook } from "./types";

export function FieldBasisRow({
  cell,
  document,
  cases,
  calculation,
  scenario,
  saved,
  items,
  rf,
  data,
  onEdit,
  dismiss,
}: {
  cell: FoundationRow;
  document: Workbook;
  cases: Cases;
  calculation: Calculation | null;
  scenario: CaseName;
  saved: Calculation | null;
  items: Suggestion[];
  rf: Foundation["rates"]["ust10y"] | null;
  data: Foundation | null;
  onEdit: (cell: Cell, change: Edit & { suggestion_id?: string }) => void;
  dismiss: (item: Suggestion) => void;
}) {
  const percent = cell.format.includes("%");
  const original =
    document.cases[scenario][cell.key]?.value ??
    saved?.cases[scenario]?.values[cell.key] ??
    (cell.formula ? null : cell.raw);
  const draft = cases[scenario][cell.key] as (Edit & { suggestion_id?: string }) | undefined;
  const current =
    draft?.value ??
    calculation?.cases[scenario]?.values[cell.key] ??
    (cell.formula ? null : cell.raw);
  const item = items.find(
    (p) => p.cell_key === cell.key && p.status === "new" && p.targets?.[scenario],
  );
  const target = item?.targets[scenario];
  const pending =
    !!draft && JSON.stringify(draft) !== JSON.stringify(document.cases[scenario][cell.key]);
  const conflict =
    !!target &&
    (item?.revision !== document.revision ||
      document.source_conflicts.includes(cell.key) ||
      (typeof current === "number" && current !== target.before));
  const isRf = /^无风险/.test(cell.label);
  const publicRef = cell.public_reference;
  const modelRevisionLabel = document.updated_at
    ? `最近保存：${time(document.updated_at)}`
    : data?.revision_note?.display || "尚无已保存修订，因此没有修订时间";
  return (
    <tr key={cell.key}>
      <th>
        {cell.label}
        <small>{cell.key}</small>
        {cell.formula && <code>{cell.formula}</code>}
      </th>
      <td data-label="模型现行值">{show(original, percent)}</td>
      <td data-label="市场参照 / 建议">
        {publicRef ? (
          <>
            <p>
              <strong>
                公开参照：{show(publicRef.value, publicRef.unit === "ratio")}
                {publicRef.unit && publicRef.unit !== "ratio" ? ` ${publicRef.unit}` : ""}
              </strong>
            </p>
            <small>{publicRef.stale ? "过期 / 刷新失败，仅保留历史观测" : "来源最近已确认"}</small>
          </>
        ) : isRf ? (
          <p>
            对应10Y：{show(rf?.value, true)}
            <small>
              {rf?.source} · {rf?.date}
            </small>
          </p>
        ) : (
          <p>暂无可靠的独立市场参照</p>
        )}
        <b>
          {target
            ? `建议：${show(target.after, percent)}`
            : cell.formula
              ? "原模型公式随草稿重算"
              : `模型维持：${show(original, percent)}`}
        </b>
        <small>
          {target ? "待评估建议（未保存）" : "公开参照不自动替代模型假设；口径和报告期须人工确认"}
        </small>
        {publicRef?.can_adopt && !publicRef.stale && typeof publicRef.value === "number" && (
          <button
            disabled={pending}
            onClick={() =>
              onEdit(cell, {
                value: publicRef.value!,
                source: "public_reference",
                suggestion_id: undefined,
                reason:
                  `人工采纳公开参照；${publicRef.method}；` +
                  `来源 ${publicRef.source_url}；观测 ${publicRef.observed_at}；` +
                  `采集 ${publicRef.retrieved_at}`,
              })
            }
          >
            采纳公开参照到草稿
          </button>
        )}
      </td>
      <td data-label="人工调整 / 草稿">
        {cell.editable ? (
          <>
            <label>
              本字段数值
              <NumberInput
                name={`基础 ${scenario} ${cell.label}`}
                value={typeof current === "number" ? current : null}
                percent={percent}
                onChange={(value) =>
                  onEdit(cell, { value, source: "manual", suggestion_id: undefined })
                }
              />
            </label>
            {cell.formula && <small>手工输入将覆盖本情景公式；原xlsx不变</small>}
            <textarea
              aria-label={`基础 ${cell.address} 调整依据`}
              rows={3}
              placeholder="仅填写本字段的调整理由（可选），不要粘贴其他假设的综合摘要"
              value={draft?.reason ?? ""}
              onChange={(event) => onEdit(cell, { reason: event.target.value, source: "manual" })}
            />
          </>
        ) : (
          show(current, percent)
        )}
        {pending && (
          <strong className={styles.pending}>
            {draft?.suggestion_id ? "建议未保存" : "人工修改未保存"}
          </strong>
        )}
      </td>
      <td data-label="依据、来源与操作">
        {publicRef && (
          <>
            <strong>{publicRef.source || "公开来源缺口"}</strong>
            {publicRef.source_url && (
              <p>
                <SafeExternalLink url={publicRef.source_url}>核对原始公开数据</SafeExternalLink>
                {publicRef.filing_url && (
                  <>
                    {" "}
                    · <SafeExternalLink url={publicRef.filing_url}>公司申报原文</SafeExternalLink>
                  </>
                )}
                {publicRef.benchmark_source_url && (
                  <>
                    {" "}
                    ·{" "}
                    <SafeExternalLink url={publicRef.benchmark_source_url}>
                      基准价格序列
                    </SafeExternalLink>
                  </>
                )}
              </p>
            )}
            <small>
              观测日：{publicRef.observed_at || "不可用"} · 单位：
              {publicRef.unit === "ratio" ? "%（底层小数）" : publicRef.unit || "不可用"}
            </small>
            <small>
              期间：{publicRef.period || "不可用"}
              {publicRef.published_at
                ? ` · 发布：${publicRef.published_at}`
                : " · 源站未提供独立发布日期"}
            </small>
            <small>
              采集：{time(publicRef.retrieved_at, "尚无成功采集")} · 最近检查：
              {time(publicRef.last_checked_at)}
            </small>
            <small>更新频率：{publicRef.frequency || "未知"}</small>
            <p>{publicRef.method}</p>
            {publicRef.error && <p role="status">{publicRef.error}</p>}
            {cell.basis?.field_key === "tax_rate" && (
              <p>
                财报有效税率不等于法定税率/未来税率指引；尚无可核验的最新官方前瞻税率解析，不将原模型摘要当实时指引。
              </p>
            )}
            {publicRef.inputs && (
              <details>
                <summary>原公式公开输入与日期</summary>
                {Object.entries(publicRef.inputs).map(([key, input]) => (
                  <p key={key}>
                    {key} = {show(input.value, key !== "beta")} · {input.observed_at} ·{" "}
                    {input.source}{" "}
                    {input.source_url && (
                      <SafeExternalLink url={input.source_url}>来源</SafeExternalLink>
                    )}
                  </p>
                ))}
              </details>
            )}
          </>
        )}
        {target?.formula && <p>{target.formula}</p>}
        <details>
          <summary>原模型历史备注（不是实时公开源）</summary>
          <small>{cell.model_basis_status || "原模型C/D列注释，尚未独立原文核验"}</small>
          {cell.basis?.relevant_reason && <p>本字段依据：{cell.basis.relevant_reason}</p>}
          {cell.basis?.relevant_evidence && <p>该行D列：{cell.basis.relevant_evidence}</p>}
          {cell.basis?.attribution && <small>{cell.basis.attribution}</small>}
          {cell.basis?.gap && <p>{cell.basis.gap}</p>}
        </details>
        {!target &&
          !cell.basis?.relevant_reason &&
          !cell.basis?.relevant_evidence &&
          !cell.basis?.gap && <p>需人工核对政策、信用风险和长期假设；不凭央行事件自动改变此项。</p>}
        {item?.evidence?.source_url && (
          <SafeExternalLink url={item.evidence.source_url}>数据来源</SafeExternalLink>
        )}
        <small>
          {item ? `建议更新：${time(item.updated_at, "建议没有时间戳")}` : modelRevisionLabel}
        </small>
        {item && target && (
          <>
            <button
              disabled={conflict}
              onClick={() =>
                onEdit(cell, {
                  value: target.after,
                  reason:
                    `${target.formula}；央行政策参照见本页；` +
                    `来源：${item.evidence?.source_url || "FRED"}；` +
                    `${time(item.updated_at)}`,
                  source: "macro.foundation",
                  suggestion_id: item.suggestion_id,
                })
              }
            >
              采纳到草稿
            </button>
            <button onClick={() => dismiss(item)}>忽略建议</button>
            {conflict && <p>草稿已手改、修订或原件发生变化；保留人工值，不自动覆盖。</p>}
          </>
        )}
      </td>
    </tr>
  );
}
