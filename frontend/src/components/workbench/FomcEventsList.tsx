"use client";

import { SafeExternalLink } from "@/utils/SafeExternalLink";
import styles from "./foundation.module.css";
import { time } from "./foundationFormat";
import type { Foundation } from "./foundationTypes";

export function FomcEventsList({ events }: { events: Foundation["events"] | undefined }) {
  return (
    <>
      <h2>央行政策与公开指引</h2>
      <p>
        仅展示已公布决议和官方原文；未接入利率期货概率/点阵图结构化预测，不把预期当作已实施政策。人民币模型尚无本地央行结构化事件源，需人工核对，不用美联储替代。
      </p>
      {events?.error && <p>{events.error}</p>}
      {(Array.isArray(events?.items) ? events.items : []).map((event, index) => (
        <article className={styles.event} key={`${event.url}-${index}`}>
          <SafeExternalLink url={event.url}>{event.title}</SafeExternalLink>
          <small>{time(event.published)}</small>
          <p>
            {event.decision?.excerpt ||
              event.description ||
              "暂无可核验的结构化决议，请查看官方原文。"}
          </p>
          <small>官方前瞻指引 / 利率路径请审阅原文；不推断下一次决议。</small>
        </article>
      ))}
    </>
  );
}
