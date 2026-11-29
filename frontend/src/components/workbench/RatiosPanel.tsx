"use client";

import { useState } from "react";
import { Calculation, CaseName, formatted } from "./types";
import styles from "./workbench.module.css";

export function RatiosPanel({
  calculation,
  scenario,
}: {
  calculation: Calculation | null;
  scenario: CaseName;
}) {
  const rows = calculation?.cases[scenario].ratios || [];
  const [phonePeriod, setPhonePeriod] = useState("");
  const selectedPeriod = rows.some((row) => row.period === phonePeriod)
    ? phonePeriod
    : rows[0]?.period;
  if (!rows.length) return null;
  return (
    <section>
      <h2>财务比率</h2>
      <p>按当前情景报表计算；缺少分子、正分母或期初余额时保留空值。</p>
      <label className={styles.mobileView}>
        查看比率期间
        <select
          aria-label="手机财务比率期间"
          value={selectedPeriod ?? ""}
          onChange={(event) => setPhonePeriod(event.target.value)}
        >
          {rows.map((row) => (
            <option key={row.period} value={row.period}>
              {row.period}
            </option>
          ))}
        </select>
      </label>
      <div className={styles.tableScroll}>
        <table aria-label="财务比率" className="phone-period-table">
          <thead>
            <tr>
              <th>指标 / 计算口径</th>
              {rows.map((row) => (
                <th
                  key={row.period}
                  data-mobile-hidden={row.period !== selectedPeriod ? "true" : undefined}
                >
                  {row.period}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {Object.keys(rows[0].metrics).map((name) => (
              <tr key={name}>
                <th>
                  {name}
                  <p>{rows[0].metrics[name].formula}</p>
                </th>
                {rows.map((row) => (
                  <td
                    key={row.period}
                    data-mobile-hidden={row.period !== selectedPeriod ? "true" : undefined}
                  >
                    {formatted(row.metrics[name].value, row.metrics[name].unit === "%" ? "%" : "")}
                    {row.metrics[name].value != null && row.metrics[name].unit === "x" ? "x" : ""}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
