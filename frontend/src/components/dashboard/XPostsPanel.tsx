"use client";

import { useEffect, useState } from "react";
import { BadgeCheck, Heart, MessageCircle, Share2, ExternalLink } from "lucide-react";
import type { XPost } from "@/types";

interface Props {
  posts?: XPost[];
  ticker?: string;
}

function relTime(iso?: string | number) {
  if (iso == null) return "";
  const ms = typeof iso === "number" ? iso * 1000 : new Date(iso).getTime();
  const diff = Date.now() - ms;
  const m = Math.floor(diff / 60000);
  if (m < 1) return "now";
  if (m < 60) return `${m}m`;
  const h = Math.floor(m / 60);
  if (h < 24) return `${h}h`;
  return `${Math.floor(h / 24)}d`;
}

export default function XPostsPanel({ posts = [], ticker = "NVDA" }: Props) {
  const [filter, setFilter] = useState<"all" | "bullish" | "bearish" | "neutral">("all");
  const [sort, setSort] = useState<"relevance" | "followers" | "time">("relevance");
  const [mounted, setMounted] = useState(false);
  useEffect(() => setMounted(true), []);

  const filtered = posts.filter((p) => {
    if (filter === "all") return true;
    if (filter === "bullish") return p.sentiment === "positive";
    if (filter === "bearish") return p.sentiment === "negative";
    return p.sentiment === "neutral";
  });

  const sorted = [...filtered].sort((a, b) => {
    if (sort === "followers") return (b.author?.followers ?? 0) - (a.author?.followers ?? 0);
    if (sort === "time") {
      const ta = typeof a.created_at === "number" ? a.created_at * 1000 : new Date(a.created_at ?? 0).getTime();
      const tb = typeof b.created_at === "number" ? b.created_at * 1000 : new Date(b.created_at ?? 0).getTime();
      return tb - ta;
    }
    return (b.confidence ?? 0) - (a.confidence ?? 0);
  });

  const sentimentBadge = (sentiment?: string) => {
    if (sentiment === "bullish" || sentiment === "positive") {
      return <span className="text-xxs px-1.5 py-0.5 rounded bg-terminal-positive/10 text-terminal-positive font-semibold">Bullish</span>;
    }
    if (sentiment === "bearish" || sentiment === "negative") {
      return <span className="text-xxs px-1.5 py-0.5 rounded bg-terminal-negative/10 text-terminal-negative font-semibold">Bearish</span>;
    }
    return <span className="text-xxs px-1.5 py-0.5 rounded bg-terminal-muted/10 text-terminal-muted font-semibold">Neutral</span>;
  };

  return (
    <div className="panel">
      <div className="panel-header">
        <span>Social Insights ({ticker})</span>
        <span className="text-xxs text-terminal-muted">{sorted.length} posts</span>
      </div>
      <div className="p-3 border-b border-terminal-border flex flex-wrap gap-2">
        {(["all", "bullish", "bearish", "neutral"] as const).map((f) => (
          <button
            key={f}
            onClick={() => setFilter(f)}
            className={`px-2 py-1 rounded text-xxs font-semibold capitalize transition-colors ${
              filter === f ? "bg-terminal-accent text-white" : "bg-terminal-bg text-terminal-muted hover:text-terminal-text"
            }`}
          >
            {f}
          </button>
        ))}
        <select
          value={sort}
          onChange={(e) => setSort(e.target.value as any)}
          className="ml-auto bg-terminal-bg border border-terminal-border rounded text-xxs text-terminal-text px-2 py-1"
        >
          <option value="relevance">Sort by Relevance</option>
          <option value="followers">Sort by Followers</option>
          <option value="time">Sort by Time</option>
        </select>
      </div>
      <div className="max-h-[620px] overflow-y-auto p-3 space-y-3">
        {sorted.length === 0 && (
          <div className="text-center text-xs text-terminal-muted py-8">No X posts available.</div>
        )}
        {sorted.map((post, idx) => (
          <div key={post.id ?? idx} className="p-3 rounded-lg border border-terminal-border bg-terminal-bg hover:border-terminal-accent/50 transition-colors">
            <div className="flex items-start gap-2.5 mb-2">
              <div className="w-8 h-8 rounded-full bg-terminal-accent/20 text-terminal-accent flex items-center justify-center text-xs font-bold shrink-0">
                {(post.author?.name ?? "X")[0].toUpperCase()}
              </div>
              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-1">
                  <span className="text-xs font-bold text-terminal-text truncate">{post.author?.name ?? "Unknown"}</span>
                  {post.author?.verified && <BadgeCheck className="w-3 h-3 text-terminal-accent" />}
                  {post.author?.category && (
                    <span className="text-xxs px-1 py-0.5 rounded bg-terminal-panelHover text-terminal-muted capitalize">
                      {post.author.category}
                    </span>
                  )}
                </div>
                <div className="text-xxs text-terminal-muted">
                  @{post.author?.handle ?? "..."} • {(post.author?.followers ?? 0).toLocaleString()} followers • {mounted ? relTime(post.created_at) : ""}
                </div>
              </div>
              <div className="flex flex-col items-end gap-1">
                {sentimentBadge(post.sentiment)}
                <span className="text-xxs text-terminal-muted">{Math.round((post.confidence ?? 0) * 100)}% confidence</span>
              </div>
            </div>
            <p className="text-xs text-terminal-text leading-relaxed mb-2">{post.text}</p>
            {post.topics && post.topics.length > 0 && (
              <div className="flex flex-wrap gap-1 mb-2">
                {post.topics.map((t) => (
                  <span key={t} className="text-xxs px-1.5 py-0.5 rounded bg-terminal-panelHover text-terminal-accent">
                    #{t}
                  </span>
                ))}
              </div>
            )}
            <div className="flex items-center gap-4 text-xxs text-terminal-muted">
              <span className="flex items-center gap-1"><Heart className="w-3 h-3" /> {post.engagement?.likes ?? 0}</span>
              <span className="flex items-center gap-1"><MessageCircle className="w-3 h-3" /> {post.engagement?.replies ?? 0}</span>
              <span className="flex items-center gap-1"><Share2 className="w-3 h-3" /> {post.engagement?.retweets ?? 0}</span>
              {post.url && (
                <a href={post.url} target="_blank" rel="noreferrer" className="ml-auto flex items-center gap-0.5 text-terminal-accent hover:underline">
                  View <ExternalLink className="w-3 h-3" />
                </a>
              )}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
