import "@testing-library/jest-dom";
import { afterEach } from "vitest";
import { cleanup } from "@testing-library/react";

// 每个用例后清理 DOM,避免多个 render 的节点残留导致 getByText 命中多个元素
afterEach(() => {
  cleanup();
});

// jsdom 不提供 ResizeObserver,而 recharts 的 ResponsiveContainer 依赖它
class ResizeObserverMock {
  observe(): void {}
  unobserve(): void {}
  disconnect(): void {}
}
if (!(globalThis as { ResizeObserver?: unknown }).ResizeObserver) {
  (globalThis as { ResizeObserver?: unknown }).ResizeObserver = ResizeObserverMock;
}
