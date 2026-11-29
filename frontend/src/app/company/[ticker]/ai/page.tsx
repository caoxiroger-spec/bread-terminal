"use client";

import { useParams } from "next/navigation";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { apiUrl } from "@/services/api";
import { SafeExternalLink } from "@/utils/SafeExternalLink";
import { safeExternalUrl } from "@/utils/url";
import { readResearchResponse } from "@/utils/aiResearch";
import { parseSseData, takeSseBlocks } from "@/utils/sse";

type AiError = { code?: string; message?: string };

type LlmStatus = {
  provider?: string;
  model?: string;
  base_url?: string;
  configured?: boolean;
  ai_configured?: boolean;
  free_models?: string[];
  supported_providers?: string[];
  reason?: AiError | null;
};

type Usage = { prompt_tokens?: number; completion_tokens?: number; total_tokens?: number };

type SourceRef = {
  source_id?: string;
  title?: string;
  url?: string;
  source?: string;
  published_at?: string;
};

type Citation = { source_id?: string; claim?: string };

type Answer = {
  fundamental_change?: string;
  valuation_change?: string;
  market_sentiment?: string;
  dcf_assumption_change?: string;
  key_risks?: string[];
  catalysts?: string[];
  citations?: Citation[];
  data_unavailable_fields?: string[];
  raw?: unknown;
};

type ResearchResult = {
  ticker?: string;
  question?: string;
  provider?: string;
  model?: string;
  ai_configured?: boolean;
  ok?: boolean;
  answer?: Answer | null;
  answer_raw?: string | null;
  parse_error?: string | null;
  usage?: Usage | null;
  sources?: SourceRef[];
  computed?: Record<string, unknown>;
  missing?: string[];
  context_available?: Record<string, unknown>;
  error?: AiError | null;
  message?: string;
  generated_at?: string;
};

// 错误码 -> 明确的中文提示(区分配置缺失 / 鉴权 / 限流 / 额度 / 超时)
const ERROR_HINTS: Record<string, string> = {
  missing_config: "缺少配置:请在服务端 .env 设置 LLM_API_KEY 后重启后端。",
  unsupported_provider: "Provider 不支持:当前仅支持 zhipu(智谱 GLM)与 mock。",
  model_not_allowed: "模型不在免费白名单内,已拒绝调用,不会回退到付费模型。",
  auth_failed: "鉴权失败:请检查 LLM_API_KEY 是否正确或已过期。",
  rate_limited: "触发限流(429):请稍后重试。",
  quota_exhausted: "额度耗尽:请检查智谱账户余额或资源包,本服务不会自动切换付费模型。",
  timeout: "请求超时:模型响应过慢,请稍后重试或简化问题。",
  empty_response: "模型返回空内容,请重试。",
  upstream_error: "模型服务暂时不可用,请稍后重试。",
  internal_error: "服务端处理失败,请稍后重试。",
};

const SECTION_LABELS: Array<[keyof Answer, string]> = [
  ["fundamental_change", "基本面变化"],
  ["valuation_change", "估值变化"],
  ["market_sentiment", "市场情绪"],
  ["dcf_assumption_change", "DCF 假设变化"],
];

function isAbort(reason: unknown): boolean {
  return typeof reason === "object" && reason !== null && (reason as { name?: string }).name === "AbortError";
}

function asText(value: unknown): string {
  if (value === null || value === undefined) return "";
  if (typeof value === "string") return value;
  return JSON.stringify(value, null, 2);
}

function asList(value: unknown): string[] {
  if (!Array.isArray(value)) return value ? [asText(value)] : [];
  return value.map((item) => (typeof item === "string" ? item : asText(item)));
}

export default function AIPage() {
  const { ticker } = useParams<{ ticker: string }>();
  const [question, setQuestion] = useState("为什么该公司的估值最近发生变化?");
  const [result, setResult] = useState<ResearchResult | null>(null);
  const [status, setStatus] = useState<LlmStatus | null>(null);
  const [loading, setLoading] = useState(false);
  const [stage, setStage] = useState<string>("");
  const [streamText, setStreamText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [cancelled, setCancelled] = useState(false);
  const [useStream, setUseStream] = useState(true);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  // 加载模型名与连接状态(不发起模型调用)
  useEffect(() => {
    let alive = true;
    fetch(apiUrl("/ai/status"))
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (alive && data) setStatus(data as LlmStatus);
      })
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, []);

  const applyResult = useCallback((data: ResearchResult) => {
    setResult(data);
    if (data.error?.message) {
      setError(null);
    }
  }, []);

  const applySsePayload = (
    payload: { type?: string; text?: string; stage?: string; data?: ResearchResult },
    streamed: string,
  ) => {
    let nextStreamed = streamed;
    let result: ResearchResult | undefined;
    if (payload.type === "delta" && payload.text) {
      nextStreamed = streamed + payload.text;
      setStreamText(nextStreamed);
    } else if (payload.type === "status" && payload.stage) {
      setStage(payload.stage);
    } else if (payload.type === "result" && payload.data) {
      result = payload.data;
    } else if (payload.type === "error" && payload.data) {
      result = payload.data;
    }
    return { streamed: nextStreamed, result };
  };

  const callStream = async (signal: AbortSignal): Promise<ResearchResult | null> => {
    const res = await fetch(apiUrl("/ai/research/stream"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ticker, question }),
      signal,
    });
    const contentType = res.headers.get("content-type") ?? "";
    if (!res.ok || !res.body || !contentType.includes("text/event-stream")) {
      return null; // 触发非流式回退
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let final: ResearchResult | null = null;
    let streamed = "";
    const consume = (chunk: string, flush: boolean) => {
      const taken = takeSseBlocks(chunk, flush);
      for (const block of taken.blocks) {
        const payload = parseSseData(block) as {
          type?: string; text?: string; stage?: string; data?: ResearchResult;
        } | undefined;
        if (!payload) continue;
        const applied = applySsePayload(payload, streamed);
        streamed = applied.streamed;
        if (applied.result) final = applied.result;
      }
      return taken.rest;
    };
    for (;;) {
      const { value, done } = await reader.read();
      if (done) {
        buffer += decoder.decode();
        consume(buffer, true);
        break;
      }
      buffer = consume(buffer + decoder.decode(value, { stream: true }), false);
    }
    return final;
  };

  const callOnce = async (signal: AbortSignal): Promise<ResearchResult> => {
    const res = await fetch(apiUrl("/ai/research"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ticker, question }),
      signal,
    });
    return readResearchResponse<ResearchResult>(res);
  };

  const ask = async () => {
    if (!question.trim() || !ticker) {
      setError("请先输入研究问题。");
      return;
    }
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setLoading(true);
    setError(null);
    setCancelled(false);
    setResult(null);
    setStreamText("");
    setStage(useStream ? "connecting" : "requesting");
    try {
      let data: ResearchResult | null = null;
      if (useStream) {
        try {
          data = await callStream(controller.signal);
        } catch (reason) {
          if (isAbort(reason)) throw reason;
          data = null; // 流式失败 -> 回退到一次性请求
        }
      }
      if (!data) {
        setStage("requesting");
        data = await callOnce(controller.signal);
      }
      applyResult(data);
    } catch (reason) {
      if (isAbort(reason)) {
        setCancelled(true);
      } else {
        setResult(null);
        setError(reason instanceof Error ? reason.message : "AI 研究请求失败。");
      }
    } finally {
      setLoading(false);
      setStage("");
      abortRef.current = null;
    }
  };

  const cancel = () => {
    abortRef.current?.abort();
  };

  const blocked = Boolean(result && (result.error || result.ai_configured === false));
  const answer = result?.answer ?? null;
  const usage = result?.usage ?? null;

  return (
    <div className="phone-ai space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold">AI Investment Research</h1>
        <Link
          href={`/company/${encodeURIComponent(String(ticker ?? ""))}`}
          className="text-sm text-blue-400"
        >
          ← 返回概览
        </Link>
      </div>

      {/* 模型名称与连接状态 */}
      <div className="panel flex flex-wrap items-center gap-x-6 gap-y-2 p-4 text-sm">
        <span className="text-terminal-muted">Provider</span>
        <span className="font-mono">{status?.provider ?? "…"}</span>
        <span className="text-terminal-muted">Model</span>
        <span className="font-mono">{status?.model || "—"}</span>
        <span className="text-terminal-muted">连接状态</span>
        {status?.configured ? (
          <span className="rounded bg-emerald-500/15 px-2 py-0.5 text-emerald-300">配置就绪</span>
        ) : (
          <span className="rounded bg-amber-500/15 px-2 py-0.5 text-amber-300">未配置</span>
        )}
        {status?.free_models && status.free_models.length > 0 && (
          <>
            <span className="text-terminal-muted">免费白名单</span>
            <span className="font-mono text-xs">{status.free_models.join(", ")}</span>
          </>
        )}
      </div>

      {status?.reason?.message && (
        <div className="panel border-amber-500/30 p-4 text-sm text-amber-200">
          {status.reason.message}
          {status.reason.code && (
            <span className="ml-2 font-mono text-xs text-terminal-muted">({status.reason.code})</span>
          )}
        </div>
      )}

      <div className="panel p-4">
        <div className="phone-ai-question flex gap-3">
          <textarea
            aria-label="研究问题" rows={3}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && (e.metaKey || e.ctrlKey) && !loading) {e.preventDefault(); void ask();}
            }}
            className="flex-1 rounded border border-terminal-border bg-terminal-panel px-3 py-2 text-sm text-terminal-text"
          />
          <button onClick={ask} disabled={loading} className="btn btn-primary disabled:opacity-50">
            {loading ? "分析中..." : "提问"}
          </button>
          {loading && (
            <button onClick={cancel} className="btn disabled:opacity-50">
              取消
            </button>
          )}
        </div>
        <p className="mt-2 text-xs text-terminal-muted">支持多行问题；点击提问，或使用 Ctrl / ⌘ + Enter。</p>
        <div className="phone-ai-options mt-2 flex items-center gap-4 text-xs text-terminal-muted">
          <label className="flex cursor-pointer items-center gap-1">
            <input
              type="checkbox"
              checked={useStream}
              onChange={(e) => setUseStream(e.target.checked)}
              disabled={loading}
            />
            流式输出
          </label>
          <span>
            研究依据：财务数据、Excel 假设与版本差异、DCF 计算结果、市场价格与股票新闻(含来源与发布时间)。
          </span>
        </div>
      </div>

      {loading && (
        <div className="panel p-4 text-sm text-terminal-muted">
          {stage === "gathering_context" && "正在汇总财务 / DCF / 新闻数据…"}
          {stage === "generating" && "模型正在生成回答…"}
          {(stage === "connecting" || stage === "requesting") && "正在请求模型…"}
          {stage === "checking_configuration" && "正在检查配置…"}
          {streamText && (
            <pre className="mt-3 max-h-72 overflow-auto whitespace-pre-wrap font-mono text-xs text-terminal-text">
              {streamText}
            </pre>
          )}
        </div>
      )}

      {cancelled && !loading && (
        <div className="panel p-4 text-sm text-terminal-muted">已取消本次请求。</div>
      )}

      {error && <div className="panel border-red-500/30 p-4 text-sm text-red-300">{error}</div>}

      {result && blocked && (
        <div className="panel border-red-500/30 p-4 text-sm">
          <p className="font-medium text-red-300">
            {result.error?.message || result.message || "AI 研究未完成。"}
          </p>
          {result.error?.code && (
            <p className="mt-2 text-terminal-muted">
              {ERROR_HINTS[result.error.code] ?? "请检查服务端 LLM 配置。"}
              <span className="ml-2 font-mono text-xs">({result.error.code})</span>
            </p>
          )}
        </div>
      )}

      {result && !blocked && (
        <div className="space-y-4">
          <div className="panel p-4 text-sm">
            <div className="mb-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-terminal-muted">
              <span className="font-mono">
                {result.provider} / {result.model || "—"}
              </span>
              {result.generated_at && <span>{new Date(result.generated_at).toLocaleString()}</span>}
              {result.parse_error && <span className="text-amber-300">{result.parse_error}</span>}
            </div>

            {SECTION_LABELS.map(([key, label]) =>
              answer && answer[key] ? (
                <div key={String(key)} className="mb-4">
                  <h2 className="mb-1 font-semibold text-terminal-text">{label}</h2>
                  <p className="whitespace-pre-wrap text-terminal-muted">{asText(answer[key])}</p>
                </div>
              ) : null,
            )}

            {answer && (answer.key_risks || answer.catalysts) && (
              <div className="grid gap-4 md:grid-cols-2">
                {answer.key_risks && (
                  <div>
                    <h2 className="mb-1 font-semibold text-terminal-text">关键风险</h2>
                    <ul className="list-disc space-y-1 pl-5 text-terminal-muted">
                      {asList(answer.key_risks).map((item, index) => (
                        <li key={index}>{item}</li>
                      ))}
                    </ul>
                  </div>
                )}
                {answer.catalysts && (
                  <div>
                    <h2 className="mb-1 font-semibold text-terminal-text">潜在催化</h2>
                    <ul className="list-disc space-y-1 pl-5 text-terminal-muted">
                      {asList(answer.catalysts).map((item, index) => (
                        <li key={index}>{item}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            )}

            {answer?.data_unavailable_fields && asList(answer.data_unavailable_fields).length > 0 && (
              <div className="mt-4">
                <h2 className="mb-1 font-semibold text-amber-300">数据缺失(模型未获取到)</h2>
                <ul className="list-disc space-y-1 pl-5 text-terminal-muted">
                  {asList(answer.data_unavailable_fields).map((item, index) => (
                    <li key={index}>{item}</li>
                  ))}
                </ul>
              </div>
            )}

            {answer?.raw !== undefined && !answer.fundamental_change && (
              <pre className="mt-3 whitespace-pre-wrap font-mono text-xs text-terminal-muted">
                {asText(answer.raw)}
              </pre>
            )}
          </div>

          {answer?.citations && answer.citations.length > 0 && (
            <div className="panel p-4 text-sm">
              <h2 className="mb-2 font-semibold text-terminal-text">引用来源</h2>
              <ul className="space-y-1 text-terminal-muted">
                {answer.citations.map((citation, index) => {
                  const source = result.sources?.find((item) => item.source_id === citation.source_id);
                  return (
                    <li key={index} className="flex flex-wrap gap-2">
                      <span className="font-mono text-xs text-terminal-muted">
                        [{citation.source_id}]
                      </span>
                      <span className="flex-1">{citation.claim}</span>
                      {safeExternalUrl(source?.url) ? (
                        <SafeExternalLink url={source?.url} className="text-blue-400 underline">
                          {source?.source || source?.title || "原始来源"}
                        </SafeExternalLink>
                      ) : (
                        <span className="text-amber-300 text-xs">来源不可用</span>
                      )}
                    </li>
                  );
                })}
              </ul>
            </div>
          )}

          {result.sources && result.sources.length > 0 && (
            <div className="panel p-4 text-sm">
              <h2 className="mb-2 font-semibold text-terminal-text">本次使用的新闻来源</h2>
              <ul className="space-y-1 text-terminal-muted">
                {result.sources.map((source, index) => (
                  <li key={index} className="flex flex-wrap gap-2">
                    <span className="font-mono text-xs">[{source.source_id}]</span>
                    <span className="flex-1">{source.title}</span>
                    <span className="text-xs">{source.published_at}</span>
                    {safeExternalUrl(source.url) ? (
                      <SafeExternalLink url={source.url} className="text-blue-400 underline">
                        原文
                      </SafeExternalLink>
                    ) : null}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {result.computed && Object.keys(result.computed).length > 0 && (
            <div className="panel p-4 text-sm">
              <h2 className="mb-2 font-semibold text-terminal-text">
                后端计算的 DCF 结果(权威值,模型仅作解释)
              </h2>
              <pre className="max-h-80 overflow-auto whitespace-pre-wrap font-mono text-xs text-terminal-muted">
                {JSON.stringify(result.computed, null, 2)}
              </pre>
            </div>
          )}

          <div className="panel p-4 text-xs text-terminal-muted">
            <div>
              用量(接口真实返回):
              {usage
                ? ` 输入 ${usage.prompt_tokens ?? "—"} / 输出 ${usage.completion_tokens ?? "—"} / 合计 ${usage.total_tokens ?? "—"} tokens`
                : " 接口未返回用量数据"}
            </div>
            <div className="mt-1">平台剩余额度不由本接口提供,此处不做展示。</div>
            {result.missing && result.missing.length > 0 && (
              <div className="mt-1 text-amber-300">
                上下文中缺失的数据:{result.missing.join(", ")}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
