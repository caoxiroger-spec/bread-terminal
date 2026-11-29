"use client";

import { useCallback, useEffect, useState } from "react";
import { usePolling } from "@/hooks/usePolling";
import { request } from "./types";

export function useData<T>(path: string, polling = false) {
  const [data, setData] = useState<T | null>(null),
    [error, setError] = useState("");
  const load = useCallback(
    async (tick?: { isStale: () => boolean }) => {
      try {
        const value = await request<T>(path);
        if (tick?.isStale()) return;
        setData(value);
        setError("");
      } catch (e) {
        if (tick?.isStale()) return;
        setError(e instanceof Error ? e.message : "数据不可用");
      }
    },
    [path],
  );
  useEffect(() => {
    setData(null);
    setError("");
  }, [path]);
  useEffect(() => {
    if (polling) {
      return;
    }
    let live = true;
    void load({ isStale: () => !live });
    return () => {
      live = false;
    };
  }, [load, polling]);
  usePolling(load, 15_000, polling);
  return { data, error };
}
