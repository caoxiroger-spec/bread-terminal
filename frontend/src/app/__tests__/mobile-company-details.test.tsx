import type { AnchorHTMLAttributes } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import AIPage from "../company/[ticker]/ai/page";

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/services/api", () => ({ api, default: api, apiUrl: (path: string) => "/api" + path }));
vi.mock("next/navigation", () => ({ useParams: () => ({ ticker: "SYNTH" }) }));
vi.mock("next/link", () => ({
  default: (props: AnchorHTMLAttributes<HTMLAnchorElement>) => <a {...props} />,
}));

beforeEach(() => {
  vi.resetAllMocks();
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("uses a labelled multiline research question and does not submit from the phone Return key", async () => {
  const fetchMock = vi.fn(async () => ({
    ok: true,
    json: async () => ({ configured: false, provider: "synthetic" }),
  }));
  vi.stubGlobal("fetch", fetchMock);
  render(<AIPage />);
  await screen.findByText("synthetic");
  const question = screen.getByRole("textbox", { name: "研究问题" });
  expect(question.tagName).toBe("TEXTAREA");
  fireEvent.change(question, { target: { value: "第一行\n第二行" } });
  fireEvent.keyDown(question, { key: "Enter" });
  expect(question).toHaveValue("第一行\n第二行");
  expect(fetchMock).toHaveBeenCalledTimes(1);
  expect(screen.getByRole("button", { name: "提问" })).toBeInTheDocument();
});
