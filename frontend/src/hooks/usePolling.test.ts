import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, renderHook } from "@testing-library/react";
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
});
