import { NextRequest, NextResponse } from "next/server";

export const dynamic = "force-dynamic";

const METHODS_WITHOUT_BODY = new Set(["GET", "HEAD"]);

function backendUrl(request: NextRequest, path: string[] = []) {
  const base = (process.env.BREAD_BACKEND_URL || "http://127.0.0.1:8000").replace(/\/$/, "");
  const suffix = path.map((part) => encodeURIComponent(part)).join("/");
  return `${base}/api${suffix ? `/${suffix}` : ""}${request.nextUrl.search}`;
}

async function proxy(
  request: NextRequest,
  context: { params: { path?: string[] } },
) {
  const headers = new Headers(request.headers);
  headers.delete("host");
  headers.delete("connection");
  headers.delete("content-length");

  let response: Response;
  try {
    response = await fetch(backendUrl(request, context.params.path), {
      method: request.method,
      headers,
      body: METHODS_WITHOUT_BODY.has(request.method) ? undefined : await request.arrayBuffer(),
      cache: "no-store",
      signal: AbortSignal.timeout(170000),
    });
  } catch {
    return NextResponse.json({ detail: "本地计算服务暂时无法连接或请求超时；未修改已保存模型。" }, { status: 502 });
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
