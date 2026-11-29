"use client";

import { SafeExternalLink } from "@/utils/SafeExternalLink";
import styles from "./foundation.module.css";
import { show } from "./foundationFormat";
import type { Foundation } from "./foundationTypes";

type Point = Foundation["rates"]["ust10y"];
type Fed = Foundation["rates"]["fed_funds"];

export function MacroRatesCard({ currency, rf, fed }: { currency: string; rf: Point | null | undefined; fed: Fed }) {
  return (
    <div className={styles.macro}>
      <article>
        <strong>
          {currency === "USD"
            ? "美国10年期国债"
            : currency === "CNY"
              ? "中国10年期国债"
              : "对应币种10Y"}
        </strong>
        <b>{show(rf?.value, true)}</b>
        <small>
          {rf?.source || "无可用来源"} · 观测 {rf?.date || "不可用"}
        </small>
        {currency === "USD" && (
          <SafeExternalLink
            url={
              rf?.source?.includes("Treasury")
                ? "https://home.treasury.gov/resource-center-data-chart-center/interest-rates"
                : "https://fred.stlouisfed.org/series/DGS10"
            }
          >
            利率原始来源
          </SafeExternalLink>
        )}
        <p>
          {rf?.error ||
            (currency !== "USD" && !rf
              ? "本币国债曲线不可用，未套用美债"
              : "Rf以模型币种为准；不会用中国10Y替代美元Rf")}
        </p>
      </article>
      <article>
        <strong>联邦基金目标区间（政策参照）</strong>
        <b>
          {show(fed?.lower, true)} – {show(fed?.upper, true)}
        </b>
        <small>FRED DFEDTARL / DFEDTARU · {fed?.date || "观测时间不可用"}</small>
        <SafeExternalLink url="https://fred.stlouisfed.org/series/DFEDTARU">
          政策利率来源
        </SafeExternalLink>
        <p>{fed?.error || "政策利率不等于长期无风险利率；不按降息幅度机械修改Rf"}</p>
      </article>
    </div>
  );
}
