"use client";

import { useEffect, useRef } from "react";

export function usePolling(
  callback: () => void | Promise<void>,
  intervalMs: number,
  enabled: boolean = true,
): void {
  const saved = useRef(callback);
  saved.current = callback;

  useEffect(() => {
    if (!enabled) {
      return;
    }
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;

    const clearTimer = () => {
      if (timer !== undefined) {
        clearTimeout(timer);
        timer = undefined;
      }
    };

    const visible = () => document.visibilityState !== "hidden";

    const tick = async () => {
      if (cancelled || !visible()) {
        return;
      }
      try {
        await saved.current();
      } finally {
        if (!cancelled && visible()) {
          timer = setTimeout(() => {
            void tick();
          }, intervalMs);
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
      clearTimer();
      void tick();
    };

    document.addEventListener("visibilitychange", onVisibility);
    if (visible()) {
      void tick();
    }
    return () => {
      cancelled = true;
      clearTimer();
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [callback, intervalMs, enabled]);
}
