import { describe, expect, it } from "vitest";
import { readResearchResponse, researchErrorMessage } from "@/utils/aiResearch";

describe("readResearchResponse", () => {
  it("returns JSON when the response is ok", async () => {
    const response = new Response(JSON.stringify({ ok: true, answer: "yes" }), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
    await expect(readResearchResponse(response)).resolves.toEqual({ ok: true, answer: "yes" });
  });

  it("throws the error body when res.ok is false", async () => {
    const response = new Response(JSON.stringify({ error: { message: "模型不在免费白名单内" } }), {
      status: 403,
      headers: { "Content-Type": "application/json" },
    });
    await expect(readResearchResponse(response)).rejects.toThrow("模型不在免费白名单内");
  });

  it("throws when the error body is not valid JSON", async () => {
    const response = new Response("<html>fail</html>", {
      status: 502,
      headers: { "Content-Type": "text/html" },
    });
    await expect(readResearchResponse(response)).rejects.toThrow("响应不是有效 JSON");
  });
});

describe("researchErrorMessage", () => {
  it("prefers structured error fields and falls back to the status", () => {
    expect(researchErrorMessage({ message: "额度耗尽" }, 429)).toBe("额度耗尽");
    expect(researchErrorMessage({ detail: "unauthorized" }, 401)).toBe("unauthorized");
    expect(researchErrorMessage({}, 500)).toBe("AI 研究请求失败 (500)");
  });
});
