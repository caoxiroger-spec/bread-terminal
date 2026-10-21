"use client";

import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import PlaceholderPage from "@/components/layout/PlaceholderPage";
import { getDefaultTicker } from "@/utils/ticker";

const ROUTE_MAP: Record<string, string> = {
  dcf: "dcf",
  sensitivity: "sensitivity",
  "scenario-matrix": "scenario-matrix",
  scenario: "scenario-matrix",
  "cross-check": "cross-check",
  "ai-research": "ai",
  ai: "ai",
  financials: "financials",
  guidance: "guidance",
  x: "x",
  "x-insights": "x",
  export: "export",
  comparables: "cross-check",
};

const LABELS: Record<string, string> = {
  dcf: "DCF 估值模型",
  sensitivity: "敏感性分析",
  "scenario-matrix": "情景实验室",
  "cross-check": "交叉验证",
  "ai-research": "AI 研究助手",
  financials: "财务报表",
  guidance: "管理层指引",
  x: "X Insights",
  export: "Excel 导出",
  comparables: "可比公司分析",
};

function formatTitle(slug: string[]): string {
  if (!slug.length) return "页面";
  const key = slug.join("/").toLowerCase();
  return LABELS[key] ?? LABELS[slug[0]] ?? slug.join(" / ");
}

export default function FallbackRoute({ params }: { params: { slug: string[] } }) {
  const router = useRouter();
  const [ready, setReady] = useState(false);
  const title = useMemo(() => formatTitle(params.slug), [params.slug]);
  const path = "/" + params.slug.join("/");
  const target = ROUTE_MAP[params.slug[0]?.toLowerCase() ?? ""];

  useEffect(() => {
    if (!target || !params.slug.length) {
      setReady(true);
      return;
    }
    const ticker = getDefaultTicker();
    const dest = `/company/${ticker}/${target}`;
    router.replace(dest);
  }, [params.slug, router, target]);

  if (target && !ready) {
    return (
      <div className="min-h-[calc(100vh-3.5rem)] flex items-center justify-center px-6">
        <div className="panel max-w-md w-full p-6 text-center">
          <div className="text-sm font-semibold text-terminal-text mb-1">正在打开 {title}</div>
          <div className="text-xs text-terminal-muted">将跳转到当前默认公司的对应模块。</div>
        </div>
      </div>
    );
  }

  return (
    <PlaceholderPage
      title={title}
      subtitle={`${title}暂未独立提供全局入口。可以先从公司页进入对应模块。`}
      path={path}
    />
  );
}
