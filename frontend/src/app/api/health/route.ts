import { NextResponse } from "next/server";

export async function GET(): Promise<NextResponse> {
  const internalUrl = process.env.INTERNAL_API_URL?.trim();
  if (!internalUrl) {
    return NextResponse.json({
      ok: true,
      mode: "sandbox",
      backendReachable: false,
    });
  }

  try {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 1800);
    const res = await fetch(`${internalUrl.replace(/\/$/, "")}/api/v1/health`, {
      signal: controller.signal,
      cache: "no-store",
    });
    clearTimeout(timer);
    const details = res.ok ? await res.json() : {};

    return NextResponse.json({
      ok: true,
      mode: res.ok ? "live" : "sandbox",
      requiresAuth: details.access === "authenticated",
      backendReachable: res.ok,
    });
  } catch {
    return NextResponse.json({
      ok: true,
      mode: "sandbox",
      backendReachable: false,
    });
  }
}
