import { NextRequest, NextResponse } from "next/server";

type RouteParams = { params: Promise<{ path: string[] }> };

function resolveBackendUrl(pathSegments: string[], search: string): string | null {
  const base = process.env.INTERNAL_API_URL?.trim().replace(/\/$/, "");
  if (!base) return null;
  const joined = pathSegments.map((s) => encodeURIComponent(s)).join("/");
  return `${base}/api/v1/${joined}${search}`;
}

async function forward(request: NextRequest, context: RouteParams): Promise<NextResponse> {
  const { path } = await context.params;
  const targetUrl = resolveBackendUrl(path, request.nextUrl.search);

  if (!targetUrl) {
    return NextResponse.json(
      {
        type: "https://reconflow.dev/errors/backend-not-configured",
        title: "Live Backend Not Configured",
        status: 503,
        detail: "INTERNAL_API_URL is not configured. Switch to Sandbox mode or start Docker Compose.",
      },
      { status: 503, headers: { "content-type": "application/problem+json" } }
    );
  }

  const headers = new Headers();
  const authorization = request.headers.get("authorization");
  if (authorization?.startsWith("Bearer ")) headers.set("Authorization", authorization);
  const correlationId = request.headers.get("x-correlation-id");
  if (correlationId) {
    headers.set("X-Correlation-ID", correlationId);
  }
  const contentType = request.headers.get("content-type");
  if (contentType) {
    headers.set("Content-Type", contentType);
  }

  const init: RequestInit = {
    redirect: "error",
    method: request.method,
    headers,
    cache: "no-store",
  };

  if (request.method !== "GET" && request.method !== "HEAD") {
    init.body = await request.arrayBuffer();
  }

  try {
    const upstream = await fetch(targetUrl, init);
    const bodyText = await upstream.text();
    const outHeaders = new Headers();
    outHeaders.set("Cache-Control", "no-store");
    const upstreamType = upstream.headers.get("content-type");
    const upstreamCorr = upstream.headers.get("x-correlation-id");
    if (upstreamType) outHeaders.set("content-type", upstreamType);
    if (upstreamCorr) outHeaders.set("X-Correlation-ID", upstreamCorr);

    return new NextResponse(bodyText, {
      status: upstream.status,
      headers: outHeaders,
    });
  } catch (err) {
    const detail = err instanceof Error ? err.message : "Upstream connection error";
    return NextResponse.json(
      {
        type: "https://reconflow.dev/errors/upstream-unreachable",
        title: "ReconFlow Backend Unreachable",
        status: 502,
        detail,
      },
      { status: 502, headers: { "content-type": "application/problem+json" } }
    );
  }
}

export async function GET(request: NextRequest, context: RouteParams): Promise<NextResponse> {
  return forward(request, context);
}

export async function POST(request: NextRequest, context: RouteParams): Promise<NextResponse> {
  return forward(request, context);
}
