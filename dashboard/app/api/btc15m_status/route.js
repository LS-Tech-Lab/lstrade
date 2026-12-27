import { NextResponse } from "next/server";

// Proxy same-origin → backend lstrade (evita CORS). Solo lectura.
export const dynamic = "force-dynamic";
export const revalidate = 0;

const DEFAULT_BACKEND = "https://lstrade.vercel.app";

export async function GET() {
  const base = (process.env.LSTRADE_API_URL || process.env.BACKEND_URL || DEFAULT_BACKEND).replace(/\/$/, "");
  const secret = process.env.CRON_SECRET || process.env.LSTRADE_CRON_SECRET || "";
  const headers = { Accept: "application/json" };
  // El endpoint de status es público en el backend; el Bearer es opcional.
  if (secret) headers.Authorization = `Bearer ${secret}`;

  try {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 20_000);
    const res = await fetch(`${base}/api/btc15m_status`, {
      headers,
      cache: "no-store",
      signal: ctrl.signal,
    });
    clearTimeout(timer);
    const text = await res.text();
    let body;
    try {
      body = JSON.parse(text);
    } catch {
      body = { status: "error", detail: `backend no-JSON (${res.status})`, raw: text.slice(0, 200) };
    }
    return NextResponse.json(body, {
      status: res.ok ? 200 : res.status,
      headers: { "Cache-Control": "no-store" },
    });
  } catch (e) {
    const msg = e && e.name === "AbortError" ? "timeout backend" : (e && e.message) || "fetch failed";
    return NextResponse.json({ status: "error", detail: msg }, { status: 502, headers: { "Cache-Control": "no-store" } });
  }
}
