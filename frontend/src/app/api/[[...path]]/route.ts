import { NextRequest, NextResponse } from "next/server";

export const dynamic = "force-dynamic";

const METHODS_WITHOUT_BODY = new Set(["GET", "HEAD"]);
const MAX_BODY_BYTES = 10 * 1024 * 1024;
const STREAM_PATH = "ai/research/stream";
const PROXY_TIMEOUT_MS = 170000;

function backendUrl(request: NextRequest, path: string[] = []) {
  const base = (process.env.BREAD_BACKEND_URL || "http://127.0.0.1:8000").replace(
    /\/$/,
    "",
  );
  const suffix = path.map((part) => encodeURIComponent(part)).join("/");
  return `${base}/api${suffix ? `/${suffix}` : ""}${request.nextUrl.search}`;
}

function isStreamPath(path: string[] = []) {
  return path.join("/") === STREAM_PATH;
}

async function proxy(
  request: NextRequest,
  context: { params: { path?: string[] } },
) {
  const path = context.params.path ?? [];
  const headers = new Headers(request.headers);
  headers.delete("host");
  headers.delete("connection");
  headers.delete("content-length");
  if (!METHODS_WITHOUT_BODY.has(request.method)) {
    const writeToken = (process.env.WRITE_GUARD_TOKEN || process.env.BREAD_WRITE_GUARD_TOKEN || "").trim();
    const writeHeader = (process.env.WRITE_GUARD_HEADER || process.env.BREAD_WRITE_GUARD_HEADER || "X-Bread-Write-Token").trim();
    if (writeToken && writeHeader) {
      headers.set(writeHeader, writeToken);
    }
  }

  let body: ArrayBuffer | undefined;
  if (!METHODS_WITHOUT_BODY.has(request.method)) {
    const declared = request.headers.get("content-length");
    if (declared && Number(declared) > MAX_BODY_BYTES) {
      return NextResponse.json(
        { detail: "请求体超过 10MB 上限" },
        { status: 413 },
      );
    }
    body = await request.arrayBuffer();
    if (body.byteLength > MAX_BODY_BYTES) {
      return NextResponse.json(
        { detail: "请求体超过 10MB 上限" },
        { status: 413 },
      );
    }
  }

  let response: Response;
  try {
    response = await fetch(backendUrl(request, path), {
      method: request.method,
      headers,
      body,
      cache: "no-store",
      signal: isStreamPath(path)
        ? undefined
        : AbortSignal.timeout(PROXY_TIMEOUT_MS),
    });
  } catch {
    return NextResponse.json(
      { detail: "本地计算服务暂时无法连接或请求超时；未修改已保存模型。" },
      { status: 502 },
    );
  }

  const responseHeaders = new Headers(response.headers);
  responseHeaders.delete("connection");
  responseHeaders.delete("content-encoding");
  responseHeaders.delete("content-length");
  responseHeaders.delete("transfer-encoding");

  return new NextResponse(response.body, {
    status: response.status,
    headers: responseHeaders,
  });
}

export const GET = proxy;
export const HEAD = proxy;
export const POST = proxy;
export const PUT = proxy;
export const PATCH = proxy;
export const DELETE = proxy;
