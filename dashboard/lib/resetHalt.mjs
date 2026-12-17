// NUEVO (16/12/2026): lógica del botón "Reiniciar bot" del dashboard.
// Vive aparte de la ruta para poder probarla sin red (ver test/resetHalt.test.mjs).
//
// Escribe en bot_state con la clave de servicio (el dashboard ya la usa para
// leer), así no hace falta exponer CRON_SECRET en el navegador. La sesión la
// valida el middleware (todas las rutas, /api/* incluido); la ruta además
// comprueba el origen de la request.
import { CRYPTO_BASE_RESET_TS, CRYPTO_RESET_STATE_KEY, laterTs } from "./equityReset.mjs";

export const DEFAULT_KILL_PCT = 15;

const round2 = (n) => Math.round(n * 100) / 100;

async function stateValue(supabase, key) {
  const { data, error } = await supabase.from("bot_state").select("value").eq("key", key).maybeSingle();
  if (error) throw new Error(`bot_state.${key}: ${error.message}`);
  return data ? data.value : null;
}

// rebaseline=true: reinicia la base del drawdown al equity ACTUAL (inserta una
// fila base en equity_history y mueve el corte). Es lo que hace falta cuando el
// drawdown sigue por encima del límite: sin eso el kill switch vuelve a
// dispararse en el primer ciclo.
export async function resetHalt({ supabase, rebaseline = false, killPct = DEFAULT_KILL_PCT, now = new Date() }) {
  const halted = await stateValue(supabase, "trading_halted");
  if (halted !== "1") {
    return { status: 409, body: { ok: false, code: "not_halted", error: "El bot no está en halt." } };
  }

  const resetTs = laterTs(CRYPTO_BASE_RESET_TS, await stateValue(supabase, CRYPTO_RESET_STATE_KEY));
  const [peakRes, lastRes] = await Promise.all([
    supabase.from("equity_history").select("equity").eq("module", "crypto").gte("ts", resetTs).order("equity", { ascending: false }).limit(1),
    supabase.from("equity_history").select("equity").eq("module", "crypto").order("ts", { ascending: false }).limit(1),
  ]);
  if (peakRes.error || lastRes.error) {
    throw new Error(`equity_history: ${(peakRes.error || lastRes.error).message}`);
  }
  const peak = peakRes.data && peakRes.data[0] ? peakRes.data[0].equity : null;
  const last = lastRes.data && lastRes.data[0] ? lastRes.data[0].equity : null;
  const ddPct = peak && last != null && peak > 0 ? round2(((peak - last) / peak) * 100) : 0;

  if (!rebaseline && ddPct >= killPct) {
    return {
      status: 409,
      body: {
        ok: false,
        code: "drawdown_still_over",
        dd_pct: ddPct,
        kill_pct: killPct,
        error: `El drawdown actual (${ddPct}%) sigue por encima del límite (${killPct}%): sin reiniciar el pico, el bot se volvería a detener en el primer ciclo.`,
      },
    };
  }

  const nowIso = now.toISOString();
  if (rebaseline) {
    if (last == null) {
      return { status: 409, body: { ok: false, code: "no_equity", error: "No hay equity registrado para usar como base." } };
    }
    const ins = await supabase.from("equity_history").insert({ module: "crypto", equity: last, ts: nowIso });
    if (ins.error) throw new Error(`equity_history insert: ${ins.error.message}`);
    const up = await supabase.from("bot_state").upsert({ key: CRYPTO_RESET_STATE_KEY, value: nowIso }, { onConflict: "key" });
    if (up.error) throw new Error(`bot_state upsert: ${up.error.message}`);
  }

  // El halt se limpia AL FINAL: si algo falla antes, el bot sigue detenido (lado seguro).
  const rows = [
    { key: "trading_halted", value: "0" },
    { key: "halt_reason", value: "" },
    { key: "halt_notified", value: "0" },
    { key: "halt_ts", value: "" },
    { key: "halt_reminder_ts", value: "0" },
    { key: "last_halt_reset", value: JSON.stringify({ ts: nowIso, by: "dashboard", rebaseline, dd_pct: ddPct, equity: last }) },
  ];
  const clr = await supabase.from("bot_state").upsert(rows, { onConflict: "key" });
  if (clr.error) throw new Error(`bot_state upsert: ${clr.error.message}`);

  return { status: 200, body: { ok: true, rebaseline, dd_pct: ddPct, equity: last, reset_ts: rebaseline ? nowIso : resetTs } };
}
