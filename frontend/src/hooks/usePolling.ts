"use client";

import { useEffect, useRef } from "react";

export type PollingTick = {
  isStale: () => boolean;
  signal: AbortSignal;
};

export type PollingOptions = {
  immediate?: boolean;
};

export function usePolling(
  callback: (tick: PollingTick) => void | Promise<void>,
  intervalMs: number,
  enabled: boolean = true,
  options?: PollingOptions,
): void {
  const saved = useRef(callback);
  saved.current = callback;
  const immediate = options?.immediate !== false;

  useEffect(() => {
    if (!enabled) {
      return;
    }
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let inFlight = false;
    let pendingVisibleRefresh = false;
    let controller: AbortController | undefined;

    const clearTimer = () => {
      if (timer !== undefined) {
        clearTimeout(timer);
        timer = undefined;
      }
    };

    const visible = () => document.visibilityState !== "hidden";

    const scheduleNext = () => {
      clearTimer();
      if (!cancelled && visible()) {
        timer = setTimeout(() => {
          void tick();
        }, intervalMs);
      }
    };

    const tick = async () => {
      if (cancelled || !visible() || inFlight) {
        return;
      }
      inFlight = true;
      controller = new AbortController();
      const signal = controller.signal;
      const isStale = () => cancelled || signal.aborted;
      try {
        await saved.current({ isStale, signal });
      } finally {
        inFlight = false;
        if (cancelled) {
          return;
        }
        if (pendingVisibleRefresh && visible()) {
          pendingVisibleRefresh = false;
          void tick();
          return;
        }
        if (visible()) {
          scheduleNext();
        }
      }
    };

    const onVisibility = () => {
      if (cancelled) {
        return;
      }
      if (!visible()) {
        clearTimer();
        return;
      }
      if (inFlight) {
        pendingVisibleRefresh = true;
        return;
      }
      clearTimer();
      void tick();
    };

    document.addEventListener("visibilitychange", onVisibility);
    if (visible()) {
      if (immediate) {
        void tick();
      } else {
        scheduleNext();
      }
    }
    return () => {
      cancelled = true;
      pendingVisibleRefresh = false;
      clearTimer();
      controller?.abort();
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [callback, intervalMs, enabled, immediate]);
}
