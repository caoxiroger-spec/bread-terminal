"use client";

import { useCallback, useEffect, useState } from "react";
import { Database, RefreshCw, CheckCircle2, XCircle } from "lucide-react";
import { api } from "@/services/api";

interface Providers {
  market_data_provider?: string;
  yahoo_enabled?: boolean;
  x_enabled?: boolean;
  x_configured?: boolean;
  llm_provider?: string;
  sec_enabled?: boolean;
  [key: string]: unknown;
}

function boolValue(v: unknown): boolean {
  if (typeof v === "boolean") return v;
  if (typeof v === "string") return v.toLowerCase() === "true" || v === "1";
  return Boolean(v);
}

export default function SettingsPage() {
  const [providers, setProviders] = useState<Providers | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.get<Providers>("/system/providers");
      setProviders(res);
    } catch (e) {
      setProviders(null);
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const rows: Array<{ label: string; key: string; hint: string; bool?: boolean }> = [
    { label: "市场数据提供商", key: "market_data_provider", hint: "股票行情与公司资料", bool: false },
    { label: "Yahoo Finance", key: "yahoo_enabled", hint: "行情备用通道配置", bool: true },
    { label: "股票新闻", key: "stock_news_sources", hint: "免费 RSS，按股票聚合，不需要 X Token 或 NewsAPI Key", bool: false },
    { label: "Excel 模型接入", key: "excel_model_enabled", hint: "读取本地估值工作簿", bool: true },
    { label: "Excel 目录可访问", key: "excel_model_root_exists", hint: "本机文件系统检查", bool: true },
    { label: "LLM 提供商", key: "llm_provider", hint: "AI 研究问答；mock 不是实际模型服务", bool: false },
    { label: "AI 密钥已配置", key: "llm_configured", hint: "不影响免费新闻摘录与本地 DCF 计算", bool: true },
    { label: "SEC EDGAR", key: "sec_enabled", hint: "美国证监会财报通道", bool: true },
  ];

  return (
    <div className="phone-page phone-settings space-y-6 pr-4">
      <div className="phone-page-heading flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold">Data Sources</h1>
          <p className="text-sm text-terminal-muted mt-1">后端数据源与 AI 提供商配置状态（只读）</p>
        </div>
        <button onClick={load} className="btn btn-outline inline-flex items-center gap-1.5">
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} /> 刷新
        </button>
      </div>

      {error && <div className="panel p-4 text-sm text-red-400">获取配置失败: {error}</div>}

      <div className="panel">
        <div className="panel-header flex items-center gap-2">
          <Database className="w-4 h-4" /> 提供商状态
        </div>
        <div className="divide-y divide-terminal-border/50">
          {rows.map((r) => {
            const raw = providers?.[r.key];
            const val = r.bool ? boolValue(raw) : raw;
            const ok = r.bool ? val : Boolean(raw);
            return (
              <div key={r.key} className="phone-setting-row flex items-center justify-between gap-4 p-4">
                <div className="flex-1">
                  <div className="text-sm font-medium text-terminal-text">{r.label}</div>
                  <div className="text-xs text-terminal-muted">{r.hint}</div>
                </div>
                <div className="text-right">
                  <div className="text-sm font-semibold">{typeof val === "boolean" ? (val ? "启用" : "未启用") : String(val ?? "—")}</div>
                  {r.bool && (
                    <div className={`mt-0.5 inline-flex items-center gap-1 text-xs ${ok ? "text-emerald-400" : "text-red-400"}`}>
                      {ok ? <CheckCircle2 className="w-3 h-3" /> : <XCircle className="w-3 h-3" />}
                      {ok ? "已配置" : "未配置"}
                    </div>
                  )}
                </div>
              </div>
            );
          })}
        </div>
        {!providers && !error && <div className="p-4 text-sm text-terminal-muted">加载中...</div>}
      </div>

      <div className="panel p-4 text-sm text-terminal-muted leading-relaxed space-y-2">
        <div className="text-xs font-semibold text-terminal-text">安全说明</div>
        <p>
          API Key 请在后端 <code className="rounded bg-terminal-panel px-1.5 py-0.5 text-xs">.env</code> 中配置。
          密钥仅保存在服务端，前端永不接触。
        </p>
        <p>
          配置状态不代表外部服务当前可用。实际新闻来源、发布时间和获取结果以股票新闻页为准。
        </p>
      </div>
    </div>
  );
}
