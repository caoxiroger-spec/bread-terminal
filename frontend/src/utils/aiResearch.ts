export function researchErrorMessage(body: unknown, status: number): string {
  const fallback = `AI 研究请求失败 (${status})`;
  if (!body || typeof body !== "object") return fallback;
  const record = body as {
    detail?: unknown;
    message?: unknown;
    error?: { message?: unknown } | null;
  };
  if (typeof record.error?.message === "string" && record.error.message.trim()) {
    return record.error.message;
  }
  if (typeof record.message === "string" && record.message.trim()) {
    return record.message;
  }
  if (typeof record.detail === "string" && record.detail.trim()) {
    return record.detail;
  }
  return fallback;
}

export async function readResearchJson(response: Response): Promise<unknown> {
  try {
    return await response.json();
  } catch {
    throw new Error(`AI 研究请求失败 (${response.status})，响应不是有效 JSON。`);
  }
}

export async function readResearchResponse<T>(response: Response): Promise<T> {
  const body = await readResearchJson(response);
  if (!response.ok) {
    throw new Error(researchErrorMessage(body, response.status));
  }
  return body as T;
}
