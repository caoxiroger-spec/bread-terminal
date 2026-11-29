import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, renderHook } from "@testing-library/react";
import { useCallback, useState } from "react";
import { usePolling } from "./usePolling";

function setVisibility(value: DocumentVisibilityState) {
  Object.defineProperty(document, "visibilityState", {
    configurable: true,
    get: () => value,
  });
  document.dispatchEvent(new Event("visibilitychange"));
}

describe("usePolling", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    Object.defineProperty(document, "visibilityState", {
      configurable: true,
      get: () => "visible",
    });
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("pauses while hidden and refreshes immediately when visible again", async () => {
    const callback = vi.fn();
    renderHook(() => usePolling(callback, 1000, true));
    await act(async () => { await Promise.resolve(); });
    expect(callback).toHaveBeenCalledTimes(1);

    await act(async () => { await vi.advanceTimersByTimeAsync(1000); });
    expect(callback).toHaveBeenCalledTimes(2);

    await act(async () => { setVisibility("hidden"); });
    await act(async () => { await vi.advanceTimersByTimeAsync(5000); });
    expect(callback).toHaveBeenCalledTimes(2);

    await act(async () => {
      setVisibility("visible");
      await Promise.resolve();
    });
    expect(callback).toHaveBeenCalledTimes(3);
  });

  it("does not start a timer when disabled", async () => {
    const callback = vi.fn();
    renderHook(() => usePolling(callback, 1000, false));
    await act(async () => { await vi.advanceTimersByTimeAsync(3000); });
    expect(callback).not.toHaveBeenCalled();
  });

  it("waits for the interval when immediate is false", async () => {
    const callback = vi.fn();
    renderHook(() => usePolling(callback, 1000, true, { immediate: false }));
    await act(async () => { await Promise.resolve(); });
    expect(callback).not.toHaveBeenCalled();
    await act(async () => { await vi.advanceTimersByTimeAsync(1000); });
    expect(callback).toHaveBeenCalledTimes(1);
  });

  it("does not start a concurrent tick when a request is still in flight", async () => {
    let release!: () => void;
    let holdFirst = true;
    const callback = vi.fn(() => {
      if (holdFirst) {
        holdFirst = false;
        return new Promise<void>((resolve) => {
          release = resolve;
        });
      }
      return Promise.resolve();
    });
    renderHook(() => usePolling(callback, 1000, true));
    await act(async () => { await Promise.resolve(); });
    expect(callback).toHaveBeenCalledTimes(1);

    await act(async () => { setVisibility("hidden"); });
    await act(async () => {
      setVisibility("visible");
      await Promise.resolve();
    });
    expect(callback).toHaveBeenCalledTimes(1);

    await act(async () => {
      release();
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(callback).toHaveBeenCalledTimes(2);

    await act(async () => { await vi.advanceTimersByTimeAsync(1000); });
    expect(callback).toHaveBeenCalledTimes(3);
  });

  it("ignores a late response after ticker or path changes", async () => {
    let releaseOld!: (value: string) => void;
    const fetchQuote = vi.fn((ticker: string) => {
      if (ticker === "NVDA") {
        return new Promise<string>((resolve) => {
          releaseOld = resolve;
        });
      }
      return Promise.resolve("AAPL-PRICE");
    });

    function useQuote(ticker: string) {
      const [quote, setQuote] = useState<string | null>(null);
      const load = useCallback(async ({ isStale }: { isStale: () => boolean }) => {
        const value = await fetchQuote(ticker);
        if (!isStale()) {
          setQuote(value);
        }
      }, [ticker]);
      usePolling(load, 15_000, true);
      return quote;
    }

    const { result, rerender } = renderHook(
      ({ ticker }) => useQuote(ticker),
      { initialProps: { ticker: "NVDA" } },
    );
    await act(async () => { await Promise.resolve(); });
    expect(fetchQuote).toHaveBeenCalledWith("NVDA");
    expect(result.current).toBeNull();

    rerender({ ticker: "AAPL" });
    await act(async () => { await Promise.resolve(); });
    expect(result.current).toBe("AAPL-PRICE");

    await act(async () => {
      releaseOld("NVDA-PRICE");
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(result.current).toBe("AAPL-PRICE");
  });
});
