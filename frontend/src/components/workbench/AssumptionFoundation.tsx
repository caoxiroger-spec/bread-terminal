"use client";
import { useCallback, useEffect, useState } from "react";
import { usePolling, type PollingTick } from "@/hooks/usePolling";
import { Calculation, Cases, CaseName, Cell, Edit, Workbook, request, workbookPath } from "./types";
import styles from "./foundation.module.css";
import { time } from "./foundationFormat";
import type { Foundation, Suggestion } from "./foundationTypes";
import { FieldBasisRow } from "./FieldBasisRow";
import { FomcEventsList } from "./FomcEventsList";
import { MacroRatesCard } from "./MacroRatesCard";

export default function AssumptionFoundation({
  document,
  cases,
  calculation,
  scenario,
  currency,
  onEdit,
}: {
  document: Workbook;
  cases: Cases;
  calculation: Calculation | null;
  scenario: CaseName;
  currency: string;
  onEdit: (cell: Cell, change: Edit & { suggestion_id?: string }) => void;
}) {
  const [data, setData] = useState<Foundation | null>(null),
    [error, setError] = useState("");
  const [busy, setBusy] = useState(false),
    [saved, setSaved] = useState<Calculation | null>(null);
  useEffect(() => {
    let live = true;
    request<Calculation>(workbookPath(document.ticker, "/calculate"), { cases: document.cases })
      .then((value) => {
        if (live) setSaved(value);
      })
      .catch(() => {
        if (live) setSaved(null);
      });
    return () => {
      live = false;
    };
  }, [document.ticker, document.revision]);
  const loadFoundation = useCallback(
    async ({ isStale }: PollingTick) => {
      try {
        const result = await request<Foundation>(workbookPath(document.ticker, "/foundation"));
        if (isStale()) return;
        setData(result);
        setError("");
      } catch (e) {
        if (isStale()) return;
        setError(e instanceof Error ? e.message : "宏观数据不可用");
      }
    },
    [document.ticker, document.revision],
  );
  useEffect(() => {
    setData(null);
  }, [document.ticker, document.revision]);
  usePolling(loadFoundation, 60_000, true);
  const refresh = async () => {
    setBusy(true);
    try {
      setData(await request<Foundation>(`/${document.ticker}/foundation?refresh=true`));
      setError("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "刷新失败，保留上次数据");
    } finally {
      setBusy(false);
    }
  };
  const dismiss = async (item: Suggestion) => {
    try {
      await request(`/${document.ticker}/suggestions/${item.suggestion_id}/dismiss`, {
        note: "假设基础条件：人工忽略",
      });
      setData(
        (previous) =>
          previous && {
            ...previous,
            items: previous.items.map((p) =>
              p.suggestion_id === item.suggestion_id ? { ...p, status: "dismissed" } : p,
            ),
          },
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : "忽略失败");
    }
  };
  const rf =
    currency === "USD" ? data?.rates?.ust10y : currency === "CNY" ? data?.rates?.china_10y : null;
  const fed = data?.rates?.fed_funds;
  const rows = Array.isArray(data?.rows) ? data.rows : [];
  const items = Array.isArray(data?.items) ? data.items : [];
  return (
    <section className={styles.panel} aria-label="假设基础条件">
      <header>
        <div>
          <h2>假设基础条件</h2>
          <p>
            央行政策 → 市场利率 → 可复核建议 →
            人工确认保存。公开源按实际发布频率更新，5分钟短缓存；确定性规则，不调用大模型。
          </p>
        </div>
        <button onClick={refresh} disabled={busy}>
          {busy ? "更新中…" : "刷新宏观数据"}
        </button>
      </header>
      {error && <p role="alert">{error}</p>}
      <MacroRatesCard currency={currency} rf={rf} fed={fed} />
      <p>{data?.policy_rule || "正在读取宏观参照和模型字段…"}</p>
      <p>
        数据获取：{time(data?.retrieved_at, "尚未获取")} · 模型现行值：r{document.revision} ·{" "}
        {data?.revision_note?.display ||
          (document.revision === 0 && !document.updated_at
            ? "尚无已保存修订，因此没有修订时间（当前为原模型 r0）"
            : `最近保存修订：${time(document.updated_at)}`)}{" "}
        · 当前情景 {scenario}。建议不会自动写入草稿或工作簿。
      </p>
      <div className={styles.scroll}>
        <table>
          <thead>
            <tr>
              <th>实际模型字段</th>
              <th>模型现行值</th>
              <th>市场参照 / 建议</th>
              <th>人工调整 / 草稿</th>
              <th>依据、来源与操作</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((cell) => (
              <FieldBasisRow
                key={cell.key}
                cell={cell}
                document={document}
                cases={cases}
                calculation={calculation}
                scenario={scenario}
                saved={saved}
                items={items}
                rf={rf}
                data={data}
                onEdit={onEdit}
                dismiss={dismiss}
              />
            ))}
          </tbody>
        </table>
      </div>
      <p>
        <a href={`/bonds?ticker=${encodeURIComponent(document.ticker)}`}>
          公司债券市场行情与交易所年收益率
        </a>
        仅作为观察债务成本的公开市场参照，不会自动用某一只债券的收益率改写本页融资成本，也不会保存工作簿。
      </p>
      <FomcEventsList events={data?.events} />
    </section>
  );
}
