import { NextResponse } from "next/server";
import { createClient } from "@supabase/supabase-js";
import { DEFAULT_KILL_PCT, resetHalt } from "../../../lib/resetHalt.mjs";

// NUEVO (16/12/2026): botón "Reiniciar bot" del dashboard (pestaña Cripto).
// La sesión la exige el middleware para todas las rutas /api/*; acá además se
// rechaza cualquier POST que no venga del mismo origen (defensa CSRF).
export const dynamic = "force-dynamic";

function sameOrigin(request) {
  const origin = request.headers.get("origin");
  if (!origin) return false; // un fetch POST del navegador siempre lo envía
  try {
    return new URL(origin).host === request.headers.get("host");
  } catch {
    return false;
  }
}

export async function POST(request) {
  if (!sameOrigin(request)) {
    return NextResponse.json({ ok: false, error: "Origen no permitido" }, { status: 403 });
  }
  let body = {};
  try { body = await request.json(); } catch { /* cuerpo vacío = sin reiniciar el pico */ }
  try {
    const supabase = createClient(process.env.SUPABASE_URL, process.env.SUPABASE_SERVICE_KEY);
    const killPct = Number(process.env.MAX_DRAWDOWN_KILL_PCT) || DEFAULT_KILL_PCT;
    const { status, body: out } = await resetHalt({ supabase, rebaseline: body.rebaseline === true, killPct });
    return NextResponse.json(out, { status, headers: { "Cache-Control": "no-store" } });
  } catch (e) {
    console.error("[api/reset_halt]", e && e.message ? e.message : e);
    return NextResponse.json({ ok: false, error: "No se pudo reiniciar el bot" }, { status: 500 });
  }
}
