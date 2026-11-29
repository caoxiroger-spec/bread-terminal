"use client";

import { Children, isValidElement, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import type { PointerEvent as RPointerEvent, ReactElement, ReactNode } from "react";

export interface GridUnits {
  x: number; // 起始列
  y: number; // 起始行
  w: number; // 占列数
  h: number; // 占行数
}

interface Rect {
  x: number;
  y: number;
  w: number;
  h: number;
}

interface WorkspaceGridProps {
  /** 布局持久化唯一键, 如 "overview-AAPL" */
  storageKey: string;
  /** 默认布局(以网格单位计), key 对应每个子元素的 id */
  defaultLayout: Record<string, GridUnits>;
  /** 列数, 默认 3 */
  cols?: number;
  /** 间距 px, 默认 16 */
  gap?: number;
  /** 每行高度 px, 默认 170 */
  rowHeight?: number;
  /** 面板最小宽度 px */
  minW?: number;
  /** 面板最小高度 px */
  minH?: number;
  /** 是否显示重置布局按钮 */
  showReset?: boolean;
  children: ReactNode;
}

/**
 * 可拖拽 / 可调整大小的面板网格。
 * - 子元素必须是带 `id` 的原生 DOM 元素(如 div), 其标题栏需加 `data-drag` 属性才可拖动。
 * - 拖拽/缩放位置自动持久化到 localStorage。
 */
export default function WorkspaceGrid({
  storageKey,
  defaultLayout,
  cols = 3,
  gap = 16,
  rowHeight = 170,
  minW = 320,
  minH = 180,
  showReset = true,
  children,
}: WorkspaceGridProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [containerWidth, setContainerWidth] = useState(1024);
  // 初始 layout 必须与服务端预渲染保持一致，避免 hydration mismatch
  const [layout, setLayout] = useState<Record<string, Rect>>(() => {
    const initial: Record<string, Rect> = {};
    const width = 1024;
    const colW = (width - gap * (cols - 1)) / cols;
    for (const [id, u] of Object.entries(defaultLayout)) {
      initial[id] = {
        x: Math.round(u.x * (colW + gap)),
        y: Math.round(u.y * (rowHeight + gap)),
        w: Math.round(u.w * colW + (u.w - 1) * gap),
        h: Math.round(u.h * rowHeight + (u.h - 1) * gap),
      };
    }
    return initial;
  });
  const [activeId, setActiveId] = useState<string | null>(null);
  const [hoveredId, setHoveredId] = useState<string | null>(null);
  const dragRef = useRef<{ type: "move" | "resize"; id: string; startX: number; startY: number; orig: Rect } | null>(null);

  const unitsToPx = useCallback(
    (units: GridUnits, width: number) => {
      const colW = (width - gap * (cols - 1)) / cols;
      return {
        x: Math.round(units.x * (colW + gap)),
        y: Math.round(units.y * (rowHeight + gap)),
        w: Math.round(units.w * colW + (units.w - 1) * gap),
        h: Math.round(units.h * rowHeight + (units.h - 1) * gap),
      };
    },
    [cols, gap, rowHeight]
  );

  // 初始化布局: 优先读 localStorage, 否则按默认布局换算像素
  useLayoutEffect(() => {
    const el = containerRef.current;
    const width = el && el.clientWidth > 0 ? el.clientWidth : 1024;
    setContainerWidth(width);
    let loaded: Record<string, Rect> | null = null;
    try {
      const raw = localStorage.getItem(`wg-layout:${storageKey}`);
      if (raw) loaded = JSON.parse(raw) as Record<string, Rect>;
    } catch {
      /* ignore */
    }
    if (!loaded) {
      loaded = {};
      for (const [id, u] of Object.entries(defaultLayout)) loaded[id] = unitsToPx(u, width);
    }
    // 兜底: 确保所有 id 都有布局
    for (const id of Object.keys(defaultLayout)) {
      if (!loaded[id]) loaded[id] = unitsToPx(defaultLayout[id], width);
    }
    setLayout(loaded);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [storageKey]);

  // 窗口尺寸变化时保持相对位置(等比换算)
  useEffect(() => {
    const onResize = () => {
      const el = containerRef.current;
      if (!el) return;
      setContainerWidth((prev) => {
        const w = el.clientWidth;
        if (w <= 0 || prev <= 0 || w === prev) return w;
        const ratio = w / prev;
        setLayout((cur) => {
          if (!cur) return cur;
          const next: Record<string, Rect> = {};
          for (const [id, r] of Object.entries(cur)) {
            next[id] = {
              x: Math.round(r.x * ratio),
              y: r.y,
              w: Math.round(r.w * ratio),
              h: r.h,
            };
          }
          return next;
        });
        return w;
      });
    };
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);

  const persist = useCallback(
    (next: Record<string, Rect>) => {
      try {
        localStorage.setItem(`wg-layout:${storageKey}`, JSON.stringify(next));
      } catch {
        /* ignore */
      }
    },
    [storageKey]
  );

  const resetLayout = () => {
    if (!containerWidth) return;
    const next: Record<string, Rect> = {};
    for (const [id, u] of Object.entries(defaultLayout)) next[id] = unitsToPx(u, containerWidth);
    setLayout(next);
    persist(next);
  };

  const handlePointerDown = (e: RPointerEvent<HTMLDivElement>) => {
    // Phone reading mode never starts a drag or resize while swiping a panel.
    if (window.innerWidth <= 900) return;
    const target = e.target as HTMLElement;
    // 拖拽手柄: 显式 data-drag, 或面板标题栏(.panel-header); 缩放手柄: data-resize
    const dragEl = target.closest("[data-drag]") || target.closest(".panel-header");
    const resizeEl = target.closest("[data-resize]");
    if (!dragEl && !resizeEl) return;
    // 标题栏内的交互控件(按钮/链接/输入框)不发起拖拽, 保证其点击仍可用
    if (target.closest("button, a, input, select, textarea, [data-no-drag]")) return;
    if (!layout) return;
    const itemEl = (dragEl || resizeEl)!.closest("[data-item-id]") as HTMLElement | null;
    if (!itemEl) return;
    const id = itemEl.dataset.itemId;
    if (!id) return;
    const orig = layout[id];
    if (!orig) return;
    e.preventDefault();
    dragRef.current = { type: resizeEl ? "resize" : "move", id, startX: e.clientX, startY: e.clientY, orig };
    setActiveId(id);
    document.body.classList.add("select-none");
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
  };

  const handlePointerMove = (e: RPointerEvent<HTMLDivElement>) => {
    const drag = dragRef.current;
    if (!drag || !layout) return;
    const dx = e.clientX - drag.startX;
    const dy = e.clientY - drag.startY;
    const width = containerRef.current?.clientWidth ?? containerWidth;
    setLayout((prev) => {
      if (!prev) return prev;
      const cur = prev[drag.id];
      if (!cur) return prev;
      let next: Rect;
      if (drag.type === "move") {
        next = {
          x: Math.max(0, Math.min(drag.orig.x + dx, width - cur.w)),
          y: Math.max(0, drag.orig.y + dy),
          w: cur.w,
          h: cur.h,
        };
      } else {
        next = {
          x: cur.x,
          y: cur.y,
          w: Math.max(minW, Math.min(drag.orig.w + dx, width - cur.x)),
          h: Math.max(minH, drag.orig.h + dy),
        };
      }
      return { ...prev, [drag.id]: next };
    });
  };

  const endDrag = () => {
    if (!dragRef.current) return;
    dragRef.current = null;
    setActiveId(null);
    document.body.classList.remove("select-none");
    setLayout((prev) => {
      if (prev) persist(prev);
      return prev;
    });
  };

  const items = (Children.toArray(children).filter(isValidElement) as ReactElement[]).filter(
    (child) => typeof child.props.id === "string"
  );

  const containerHeight = Math.max(...Object.values(layout).map((r) => r.y + r.h), 0) + 8;

  return (
    <div
      ref={containerRef}
      className="workspace-grid relative w-full"
      data-phone-layout="reading-stack"
      style={{ height: containerHeight }}
      onPointerDown={handlePointerDown}
      onPointerMove={handlePointerMove}
      onPointerUp={endDrag}
      onPointerCancel={endDrag}
    >
      {items.map((child) => {
        const id = child.props.id as string;
        const rect = layout[id];
        if (!rect) return null;
        return (
          <div
            key={id}
            data-item-id={id}
            className="workspace-item absolute"
            onMouseEnter={() => setHoveredId(id)}
            onMouseLeave={() => setHoveredId((h) => (h === id ? null : h))}
            style={{
              left: rect.x,
              top: rect.y,
              width: rect.w,
              height: rect.h,
              zIndex: activeId === id ? 40 : hoveredId === id ? 30 : 10,
              transition: dragRef.current ? "none" : "left 140ms ease, top 140ms ease, width 140ms ease, height 140ms ease",
            }}
          >
            {child}
            {/* 右下角缩放手柄 */}
            <div
              data-resize
              title="拖动以调整大小"
              className="absolute bottom-1 right-1 z-50 flex h-5 w-5 cursor-se-resize items-end justify-end rounded hover:bg-terminal-accent/10"
              style={{ touchAction: "none" }}
            >
              <div className="mb-1 mr-1 h-2.5 w-2.5 border-b-[3px] border-r-[3px] border-terminal-accent/70 transition-colors hover:border-terminal-accent" />
            </div>
          </div>
        );
      })}
      {showReset && (
        <button
          type="button"
          onClick={resetLayout}
          className="workspace-reset absolute right-0 -top-9 z-20 rounded border border-terminal-border bg-terminal-panel px-2 py-1 text-[11px] text-terminal-muted transition-colors hover:text-terminal-text"
        >
          重置布局
        </button>
      )}
    </div>
  );
}
