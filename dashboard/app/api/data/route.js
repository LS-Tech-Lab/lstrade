import { NextResponse } from "next/server";
import { createClient } from "@supabase/supabase-js";
import { CRYPTO_BASE_RESET_TS, CRYPTO_RESET_STATE_KEY, laterTs } from "../../../lib/equityReset.mjs";
import {
  computeBtc15mBreakdown,
  computeBtc15mCalibration,
  computeBtc15mStats,
  computeBtc15mByRemaining,
  computeBtc15mByPriceBand,
  computeBtc15mBySigma,
  computeBtc15mByDistance,
  computeBtc15mEdgeSeries,
} from "../../../lib/btc15mStats.mjs";
import { netPaperRow, isUnfilled } from "../../../lib/polymarketPaper.mjs";
import categorySpec from "../../../polymarket_categories.json";

// FIX: sin esto, Next.js puede pre-renderizar este route handler como
// estático (no usa cookies()/headers() ni ninguna otra API dinámica), y
// entonces sirve siempre la MISMA respuesta cacheada del build, sin volver
// a consultar Supabase — el `cache: "no-store"` del fetch en page.js solo
// evita el caché del navegador, no el caché de ejecución del handler en el
// servidor. Por eso el equity (y el resto del dashboard) se veía congelado
// aunque los datos en Supabase sí cambiaban.
export const dynamic = "force-dynamic";

function getClient() {
  return createClient(process.env.SUPABASE_URL, process.env.SUPABASE_SERVICE_KEY);
}

// AUDITORÍA (13/09/2026): mismos defaults que Config.MLB_PROB_CLIP_MIN/MAX
// en config.py (fuente de verdad -- ver AUDITORÍA larga ahí). Se duplican
// acá porque este archivo corre en Next.js/Vercel y no puede importar
// config.py directamente; si se cambia el env var de un lado hay que
// cambiarlo del otro. Usados solo para identificar señales topeadas por el
// clip en computeMlbCalibration (ver más abajo), no para volver a clipear
// nada.
const MLB_PROB_CLIP_MIN = parseFloat(process.env.MLB_PROB_CLIP_MIN || "0.40");
const MLB_PROB_CLIP_MAX = parseFloat(process.env.MLB_PROB_CLIP_MAX || "0.60");

// NUEVO (15/09/2026, pedido del usuario): mismos defaults que
// Config.MAX_DRAWDOWN_PCT/MAX_DRAWDOWN_WINDOW_DAYS/
// DRAWDOWN_THROTTLE_START_PCT/DRAWDOWN_MIN_RISK_MULT en config.py -- mismo
// motivo que MLB_PROB_CLIP_MIN/MAX de arriba (este archivo no puede
// importar config.py). Usados para mostrar en el gráfico de equity de
// cripto el mismo throttle continuo que aplica risk_manager.check() (ver
// drawdown_risk_multiplier() en risk_manager.py) -- ya no bloquea señales,
// reduce el tamaño de la posición de forma progresiva. No se recalcula ni
// se toca ese chequeo desde acá, solo se refleja el mismo número.
const MAX_DRAWDOWN_PCT = parseFloat(process.env.MAX_DRAWDOWN_PCT || "8.0");
const MAX_DRAWDOWN_WINDOW_DAYS = parseFloat(process.env.MAX_DRAWDOWN_WINDOW_DAYS || "7.0");
const DRAWDOWN_THROTTLE_START_PCT = parseFloat(process.env.DRAWDOWN_THROTTLE_START_PCT || "4.0");
const DRAWDOWN_MIN_RISK_MULT = parseFloat(process.env.DRAWDOWN_MIN_RISK_MULT || "0.20");

// Misma fórmula que drawdown_risk_multiplier() en risk_manager.py --
// duplicada acá por el mismo motivo de siempre (Next.js no puede importar
// código Python). Si se toca una, hay que tocar la otra.
function drawdownRiskMultiplier(ddPct) {
  const start = DRAWDOWN_THROTTLE_START_PCT;
  const cap = MAX_DRAWDOWN_PCT;
  const minMult = DRAWDOWN_MIN_RISK_MULT;
  if (ddPct <= start) return 1.0;
  if (ddPct >= cap || cap <= start) return minMult;
  const progress = (ddPct - start) / (cap - start);
  return 1.0 - progress * (1.0 - minMult);
}

// FIX (08/09/2026, auditoría pedida por LS): win_rate y profit_factor
// definían ganador/perdedor por el MOTIVO de cierre (outcome === "target"
// vs "stop") en vez del resultado real de la operación (signo de
// r_multiple). Eso subestimaba los dos números: un trade que sale por
// trailing stop pero cierra en verde (outcome="stop" con r_multiple>0 --
// pasa cuando el stop se mueve a favor tras avanzar el precio, 10 de los
// 58 trades al 08/09) contaba como derrota en win_rate, y no sumaba ni
// como ganancia ni como pérdida en profit_factor (quedaba afuera de
// `wins` por el filtro de outcome, y Math.min(0,r) lo neutralizaba del
// lado de `losses`). Con los 58 trades cerrados al 08/09 esto mostraba
// 34.5% / 1.71 en vez de los 51.7% / 1.93 reales.
// Ahora win/loss se define por el signo de r_multiple (estándar de la
// industria) y se agrega `breakdown` con el detalle por motivo de cierre
// (target / stop completo / breakeven / trailing parcial en verde) para
// que el tooltip del dashboard pueda explicar la composición sin perder
// esa información.
function computeStats(rows) {
  const valid = (rows || []).filter((r) => r.r_multiple !== null && r.r_multiple !== undefined);
  if (valid.length === 0) return { n: 0, win_rate: null, expectancy_r: null, profit_factor: null, breakdown: null };
  const wins = valid.filter((r) => r.r_multiple > 0);
  const losses = valid.filter((r) => r.r_multiple < 0);
  const grossWin = wins.reduce((s, r) => s + r.r_multiple, 0);
  const grossLoss = Math.abs(losses.reduce((s, r) => s + r.r_multiple, 0));

  // Desglose por motivo de cierre — puramente informativo, no altera
  // ninguna de las métricas de arriba.
  const targetHits = valid.filter((r) => r.outcome === "target");
  const fullStops = valid.filter((r) => r.outcome === "stop" && r.r_multiple < -0.5);
  const breakeven = valid.filter((r) => r.outcome === "stop" && Math.abs(r.r_multiple) < 0.01);
  const trailingPartial = valid.filter((r) => r.outcome === "stop" && r.r_multiple > 0.01);
  const sumR = (rows2) => rows2.reduce((s, r) => s + r.r_multiple, 0);

  const avgWin = wins.length ? grossWin / wins.length : null;
  const avgLoss = losses.length ? -(grossLoss / losses.length) : null;
  // Drawdown de equity en R (serie acumulada de r_multiple)
  let peak = 0, maxDd = 0, cum = 0;
  for (const r of valid) {
    cum += r.r_multiple;
    if (cum > peak) peak = cum;
    const dd = peak - cum;
    if (dd > maxDd) maxDd = dd;
  }
  return {
    n: valid.length,
    win_rate: (wins.length / valid.length) * 100,
    expectancy_r: valid.reduce((s, r) => s + r.r_multiple, 0) / valid.length,
    profit_factor: grossLoss > 0 ? grossWin / grossLoss : null,
    avg_win_r: avgWin,
    avg_loss_r: avgLoss,
    payoff_ratio: avgLoss && avgLoss !== 0 && avgWin != null ? Math.abs(avgWin / avgLoss) : null,
    max_dd_r: maxDd,
    total_r: cum,
    breakdown: {
      target: { n: targetHits.length, sum_r: sumR(targetHits) },
      full_stop: { n: fullStops.length, sum_r: sumR(fullStops) },
      breakeven: { n: breakeven.length, sum_r: sumR(breakeven) },
      trailing_partial: { n: trailingPartial.length, sum_r: sumR(trailingPartial) },
    },
  };
}

/** Desglose por tipo de setup (RUPTURA, PULLBACK, …). */
function computeCryptoBySetup(rows) {
  const valid = (rows || []).filter((r) => r.r_multiple !== null && r.r_multiple !== undefined);
  const groups = {};
  for (const r of valid) {
    const k = r.setup_type || r.type || "DESCONOCIDO";
    (groups[k] ||= []).push(r);
  }
  const out = {};
  for (const [k, list] of Object.entries(groups)) {
    out[k] = computeStats(list);
  }
  return out;
}

/** Si hay score al entrar, “edge prometido” vs R realizado (auditoría). */
function computeCryptoEdgeGap(rows) {
  const valid = (rows || []).filter(
    (r) => r.r_multiple != null && r.score != null && !Number.isNaN(Number(r.score))
  );
  if (valid.length < 3) return { n: 0, avg_score: null, avg_r: null, gap: null };
  const avgScore = valid.reduce((s, r) => s + Number(r.score), 0) / valid.length;
  const avgR = valid.reduce((s, r) => s + r.r_multiple, 0) / valid.length;
  // score no está en unidades R; reportamos correlación signo simple
  const sameSign = valid.filter((r) => (Number(r.score) > 0 ? r.r_multiple > 0 : r.r_multiple < 0)).length;
  return {
    n: valid.length,
    avg_score: avgScore,
    avg_r: avgR,
    sign_hit_rate: (sameSign / valid.length) * 100,
  };
}


// Categorías por keywords — leídas de polymarket_categories.json (fuente
// única compartida con polymarket_categories.py). Antes esto era un
// array hardcodeado en paralelo al de Python, con el riesgo de que se
// desincronizaran si alguien tocaba solo un lado; ahora ambos leen el
// mismo JSON y cambiar una regla es un solo edit.
const CATEGORY_RULES = categorySpec.rules.map((r) => [r.name, new RegExp(r.pattern, "i")]);
const FALLBACK_CATEGORY = categorySpec.fallback;

function categorize(question) {
  if (!question) return FALLBACK_CATEGORY;
  for (const [name, pattern] of CATEGORY_RULES) {
    if (pattern.test(question)) return name;
  }
  return FALLBACK_CATEGORY;
}

// Se usa para que el indicador principal (win rate/expectancy/PF de
// arriba) no quede arrastrado por categorías ya identificadas como
// perdedoras — el historial completo sigue disponible sin filtrar en
// polymarket_resolved y en la tabla por categoría, esto solo afecta el
// resumen agregado.
//
// FIX (06/09/2026): default leído de categorySpec.excluded (mismo JSON
// que ya es fuente única de las reglas de categorización) en vez de un
// string hardcodeado acá aparte del que tiene config.py (Python) -- ya
// se habían desincronizado una vez (este default se había quedado sin
// "Clima", agregada del lado de Python el 04/09/2026 y nunca replicada
// acá). Se sigue permitiendo override real por env var
// POLYMARKET_EXCLUDED_CATEGORIES si hace falta cambiarla sin deploy.
const EXCLUDED_CATEGORIES = (
  process.env.POLYMARKET_EXCLUDED_CATEGORIES ||
  categorySpec.excluded.join(",")
).split(",").map((c) => c.trim()).filter(Boolean);

// FIX (06/09/2026): antes esta función solo devolvía {n, win_rate} -- por
// eso el card de arriba de Polymarket mostraba solo 2 métricas contra las
// 4 de Clima/MLB (ver captura del 06/09), aunque más abajo el desglose por
// categoría (computePolymarketStatsByCategory) sí calculaba R-múltiplo
// completo para las mismas señales. Se trae la misma fórmula acá (y la
// misma que ya usa el frontend en PolymarketResolvedTable para
// rMultiple/returnPct por fila) para que el agregado de arriba y el
// detalle de abajo siempre coincidan.
function computePolymarketStats(rows) {
  const resolved = (rows || []).filter((r) => r.outcome && r.exit_price !== null && r.exit_price !== undefined);
  if (resolved.length === 0) return { n: 0, win_rate: null, avg_return_pct: null, expectancy_r: null, profit_factor: null };
  const wins = resolved.filter((r) => r.outcome === "target");
  const rMultiples = resolved
    .map((r) => {
      const stopDistance = Math.abs(r.entry - r.stop);
      // FIX (06/09/2026): sin el * direction -- entry/target/stop siempre
      // vienen en el marco de precio del token que el bot efectivamente
      // compró (target > entry > stop sin importar si direction es YES o
      // NO; confirmado contra datos reales: 464/466 señales cumplen esto).
      // El multiplicador por direction invertía el signo de TODAS las
      // señales NO (228 de 466), convirtiendo wins reales en R negativo y
      // viceversa -- por eso el expectancy agregado daba +0.02R con datos
      // reales que en realidad rendían +0.12R (ver historial de esta
      // conversación, verificado contra polymarket_signals en Supabase).
      if (stopDistance <= 0) return null;
      return (r.exit_price - r.entry) / stopDistance;
    })
    .filter((rm) => rm !== null);
  const returns = resolved.filter((r) => r.entry > 0).map((r) => ((r.exit_price - r.entry) / r.entry) * 100);
  const grossWin = rMultiples.reduce((s, rm) => s + Math.max(0, rm), 0);
  const grossLoss = Math.abs(rMultiples.reduce((s, rm) => s + Math.min(0, rm), 0));
  return {
    n: resolved.length,
    win_rate: (wins.length / resolved.length) * 100,
    avg_return_pct: returns.length > 0 ? returns.reduce((s, r) => s + r, 0) / returns.length : null,
    expectancy_r: rMultiples.length > 0 ? rMultiples.reduce((s, rm) => s + rm, 0) / rMultiples.length : null,
    profit_factor: grossLoss > 0 ? grossWin / grossLoss : null,
  };
}

// NUEVO (08/09/2026, a pedido del usuario tras la calibración de Clima):
// ni Cripto ni Polymarket genérico calculan una probabilidad (my_prob) --
// usan `confidence` (entero 1-5) y `score`, y resuelven por r_multiple o
// target/stop, no por yes/no de mercado. No hay forma de armar una
// calibración de probabilidad literal con esos datos. Lo que sí se puede
// preguntar con lo que hay es la versión equivalente en espíritu: "¿una
// confianza más alta predice de verdad mejor resultado?" -- exactamente
// lo mismo que ya hacía computePolymarketStatsByCategory() de acá abajo,
// pero agrupando por `confidence` en vez de por categoría. Mismo shape de
// resultado ({n, win_rate, expectancy_r, profit_factor, total_r}) para
// poder reusar el mismo componente de tabla en el dashboard.
function computeStatsByConfidence(rows) {
  const byConfidence = {};
  for (const r of rows) {
    if (r.r_multiple === null || r.r_multiple === undefined) continue;
    const key = r.confidence !== null && r.confidence !== undefined ? `Confianza ${r.confidence}` : "Sin dato";
    if (!byConfidence[key]) byConfidence[key] = [];
    byConfidence[key].push(r.r_multiple);
  }
  const result = {};
  for (const [key, rms] of Object.entries(byConfidence)) {
    const n = rms.length;
    const wins = rms.filter((rm) => rm > 0).length;
    const grossWin = rms.reduce((s, rm) => s + Math.max(0, rm), 0);
    const grossLoss = Math.abs(rms.reduce((s, rm) => s + Math.min(0, rm), 0));
    result[key] = {
      n,
      win_rate: (wins / n) * 100,
      expectancy_r: rms.reduce((s, rm) => s + rm, 0) / n,
      profit_factor: grossLoss > 0 ? grossWin / grossLoss : null,
      total_r: rms.reduce((s, rm) => s + rm, 0),
    };
  }
  return result;
}

// Mismo cálculo que computeStatsByConfidence() pero para Polymarket
// genérico -- entry/target/stop/exit_price en vez de r_multiple directo
// (Polymarket no lo guarda como columna, se deriva igual que en
// computePolymarketStatsByCategory()/polymarket_stats_summary()).
function computePolymarketStatsByConfidence(resolvedSignals) {
  const byConfidence = {};
  for (const r of resolvedSignals) {
    const stopDistance = Math.abs(r.entry - r.stop);
    if (stopDistance <= 0) continue;
    const rm = (r.exit_price - r.entry) / stopDistance;
    const key = r.confidence !== null && r.confidence !== undefined ? `Confianza ${r.confidence}` : "Sin dato";
    if (!byConfidence[key]) byConfidence[key] = [];
    byConfidence[key].push({ rm, outcome: r.outcome });
  }
  const result = {};
  for (const [key, entries] of Object.entries(byConfidence)) {
    const n = entries.length;
    const wins = entries.filter((e) => e.outcome === "target").length;
    const grossWin = entries.reduce((s, e) => s + Math.max(0, e.rm), 0);
    const grossLoss = Math.abs(entries.reduce((s, e) => s + Math.min(0, e.rm), 0));
    result[key] = {
      n,
      win_rate: (wins / n) * 100,
      expectancy_r: entries.reduce((s, e) => s + e.rm, 0) / n,
      profit_factor: grossLoss > 0 ? grossWin / grossLoss : null,
      total_r: entries.reduce((s, e) => s + e.rm, 0),
    };
  }
  return result;
}

function computePolymarketStatsByCategory(resolvedSignals) {
  const byCategory = {};
  for (const r of resolvedSignals) {
    const stopDistance = Math.abs(r.entry - r.stop);
    if (stopDistance <= 0) continue;
    const rm = (r.exit_price - r.entry) / stopDistance;
    const cat = categorize(r.question);
    if (!byCategory[cat]) byCategory[cat] = [];
    byCategory[cat].push({ rm, outcome: r.outcome });
  }
  const result = {};
  for (const [cat, entries] of Object.entries(byCategory)) {
    const n = entries.length;
    const wins = entries.filter((e) => e.outcome === "target").length;
    const grossWin = entries.reduce((s, e) => s + Math.max(0, e.rm), 0);
    const grossLoss = Math.abs(entries.reduce((s, e) => s + Math.min(0, e.rm), 0));
    result[cat] = {
      n,
      win_rate: (wins / n) * 100,
      expectancy_r: entries.reduce((s, e) => s + e.rm, 0) / n,
      profit_factor: grossLoss > 0 ? grossWin / grossLoss : null,
      total_r: entries.reduce((s, e) => s + e.rm, 0),
    };
  }
  return result;
}

// NUEVO: stats de Clima. A diferencia de Polymarket genérico, acá no hay
// entry/target/stop — weather_signal_engine.py siempre evalúa comprar el
// lado YES de un bucket de temperatura (ver el comentario largo en
// api/weather_track_results.py), así que el retorno se simula como una
// apuesta de $1 nocional a YES al precio de mercado del momento de la
// señal: si resuelve 'yes' se cobra $1 (ganancia = 1/precio - 1), si
// resuelve 'no' se pierde el 100% de lo apostado.
// Se suma el Brier score porque es la métrica estándar para medir qué tan
// calibrada está una probabilidad estimada contra el resultado real — la
// tabla weather_signals se diseñó justo para esto (ver el comentario en
// schema.sql), pero hasta ahora nada lo calculaba.
// NUEVO (06/09/2026): outcome='stop' -- salida anticipada por stop-loss
// (ver WEATHER_MLB_STOP_LOSS_PCT en config.py y run_weather_track_results
// en app.py). Antes una señal perdedora siempre resolvía -100% del
// nocional sin importar el precio pagado; ahora, si el precio cayó el
// umbral de stop ANTES de que el evento resolviera del todo, se cierra ahí
// y el retorno usa el precio real de salida (exit_price), no -100 fijo.
function weatherReturnPct(row) {
  if (!row.outcome || !row.market_price || row.market_price <= 0) return null;
  if (row.outcome === "yes") return ((1 - row.market_price) / row.market_price) * 100;
  if (row.outcome === "stop") {
    if (row.exit_price === null || row.exit_price === undefined) return -100;
    return ((row.exit_price - row.market_price) / row.market_price) * 100;
  }
  return -100; // "no"
}

function computeWeatherStats(resolvedSignals) {
  const valid = (resolvedSignals || []).filter((r) => r.outcome && r.market_price > 0);
  if (valid.length === 0) return { n: 0, win_rate: null, avg_return_pct: null, brier_score: null };
  const wins = valid.filter((r) => r.outcome === "yes");
  const returns = valid.map(weatherReturnPct).filter((r) => r !== null);
  // outcome='stop' es una salida ANTES de saber el resultado real del
  // evento -- no hay ground truth binario que comparar contra my_prob,
  // así que se excluye del Brier score (sí cuenta para n/win_rate/retorno).
  const brierTerms = valid
    .filter((r) => r.my_prob !== null && r.my_prob !== undefined && r.outcome !== "stop")
    .map((r) => Math.pow(r.my_prob - (r.outcome === "yes" ? 1 : 0), 2));
  return {
    n: valid.length,
    win_rate: (wins.length / valid.length) * 100,
    avg_return_pct: returns.length > 0 ? returns.reduce((s, r) => s + r, 0) / returns.length : null,
    brier_score: brierTerms.length > 0 ? brierTerms.reduce((s, b) => s + b, 0) / brierTerms.length : null,
  };
}

// NUEVO: stats de MLB. A diferencia de Clima (que siempre compra "SI" del
// bucket), mlb_signal_engine.py puede tomar YES o NO según de qué lado
// esté el EV -- por eso `outcome` acá NO es "yes"/"no" del mercado, es
// "win"/"loss" del LADO QUE SE COMPRÓ (ver resolve_mlb_signal en
// supabase_db.py). `market_price` ya es el precio pagado por ese lado
// puntual, así que la fórmula de retorno (1/precio - 1 si ganó, -100% si
// perdió) queda igual que en Clima sin necesidad de saber qué equipo era.
// NUEVO (06/09/2026): mismo agregado de outcome='stop' que weatherReturnPct
// -- ver comentario ahí arriba.
function mlbReturnPct(row) {
  if (!row.outcome || !row.market_price || row.market_price <= 0) return null;
  if (row.outcome === "win") return ((1 - row.market_price) / row.market_price) * 100;
  if (row.outcome === "stop") {
    if (row.exit_price === null || row.exit_price === undefined) return -100;
    return ((row.exit_price - row.market_price) / row.market_price) * 100;
  }
  return -100; // "loss"
}

// AUDITORÍA (12/09/2026, pedido del usuario tras ver el panel de MLB con
// 26.1% de acierto / Brier 0.321 / calibración invertida en 60-90%): esos
// números son reales, pero mlb_stats y mlb_calibration promediaban TODO
// el histórico de mlb_signals sin distinguir de cuándo es cada señal.
// AUDITORÍA (13/09/2026): esto ya pasó DOS veces -- el clip de
// probabilidad del 09/09 y el ajuste de pitcher_edge del 12/09 -- y las
// dos veces hubo que ir a `git log`, encontrar el commit exacto y
// hardcodear una fecha de corte acá (MLB_CALIBRATION_FIX_CUTOFF, ver
// historial de este archivo). El corte por fecha además es frágil por
// diseño: la segunda auditoría del 13/09 tuvo que MOVER el corte porque
// dos fixes relacionados (el clip y el piso de precio) quedaron a 11h de
// distancia y un solo cutoff no podía representar ambos a la vez. Con
// model_version (ver mlb_signal_engine.py, guardado en cada fila desde
// esta misma sesión) el agrupamiento es automático y exacto: cada fila ya
// dice con qué configuración se generó, así que no hace falta -- ni acá
// ni la próxima vez que se toque una constante -- ninguna arqueología de
// git ni ningún cutoff a mano. Las filas anteriores a esta migración no
// tienen model_version (columna no existía todavía) y se agrupan aparte
// como "legacy".
const MLB_LEGACY_VERSION_LABEL = "legacy (sin model_version)";

// Agrupa señales de MLB resueltas por model_version -- reemplaza el
// cutoff hardcodeado de arriba. Cada grupo trae sus propias stats +
// calibración (mismas funciones de siempre, sin cambios), más el rango de
// fechas que cubre para poder mostrarlo en el panel. Se ordena por
// primera aparición (más vieja primero) para que el panel lea como una
// línea de tiempo de versiones del modelo.
// AUDITORÍA (27/09/2026, pedido del usuario): "Performance — Polymarket"
// mostraba siempre las últimas 200 señales resueltas (tope fijo del
// código, ver POLYMARKET_HISTORY_LIMIT) -- el usuario preguntó si estaba
// congelado porque el número "200" nunca cambiaba, aunque el contenido de
// esas 200 sí rotaba con el tiempo. Reemplazado por 4 ventanas reales
// (mismo patrón de selector que ya usa MLB con model_version): total
// histórico, últimos 30 días, últimos 7 días, últimas 24 horas. Cada
// ventana trae tanto las stats "core" (sin categorías excluidas, ver
// EXCLUDED_CATEGORIES) como "todas las categorías", para no perder el pie
// de página que ya existía comparando ambas.
const POLYMARKET_WINDOWS = [
  { key: "historico", label: "Total histórico", days: null },
  { key: "30d", label: "Últimos 30 días", days: 30 },
  { key: "7d", label: "Últimos 7 días", days: 7 },
  { key: "24h", label: "Últimas 24 horas", days: 1 },
];

function computePolymarketStatsByWindow(resolvedSignals, resolvedSignalsCore) {
  const now = Date.now();
  return POLYMARKET_WINDOWS.map(({ key, label, days }) => {
    const cutoff = days !== null ? now - days * 86400000 : null;
    const inWindow = (r) => cutoff === null || (r.ts_resolved && new Date(r.ts_resolved).getTime() >= cutoff);
    const coreRows = resolvedSignalsCore.filter(inWindow);
    const allRows = resolvedSignals.filter(inWindow);
    return {
      window: key,
      label,
      n: coreRows.length,
      stats: computePolymarketStats(coreRows),
      stats_all_categories: computePolymarketStats(allRows),
    };
  });
}

// NUEVO (28/09/2026, pedido del usuario): mismo selector de ventana de
// tiempo que Polymarket (POLYMARKET_WINDOWS: total / 30d / 7d / 24h) para
// Cripto, MLB y Clima. `buildStats(rows)` devuelve los campos que el front
// necesita por ventana (ej. {stats}, o {stats, calibration}).
function computeByWindow(rows, dateField, buildStats) {
  const now = Date.now();
  return POLYMARKET_WINDOWS.map(({ key, label, days }) => {
    const cutoff = days !== null ? now - days * 86400000 : null;
    const inWindow = (r) => cutoff === null || (r[dateField] && new Date(r[dateField]).getTime() >= cutoff);
    const subset = (rows || []).filter(inWindow);
    return { window: key, label, n: subset.length, ...buildStats(subset) };
  });
}

function groupMlbByVersion(resolvedSignals) {
  const groups = {};
  for (const r of resolvedSignals || []) {
    const key = r.model_version || MLB_LEGACY_VERSION_LABEL;
    if (!groups[key]) groups[key] = [];
    groups[key].push(r);
  }
  return Object.entries(groups)
    .map(([version, rows]) => {
      const timestamps = rows
        .map((r) => (r.ts_signaled ? new Date(r.ts_signaled).getTime() : NaN))
        .filter((t) => !Number.isNaN(t));
      return {
        model_version: version,
        is_legacy: version === MLB_LEGACY_VERSION_LABEL,
        n: rows.length,
        first_seen: timestamps.length ? new Date(Math.min(...timestamps)).toISOString() : null,
        last_seen: timestamps.length ? new Date(Math.max(...timestamps)).toISOString() : null,
        stats: computeMlbStats(rows),
        calibration: computeMlbCalibration(rows),
      };
    })
    .sort((a, b) => {
      // Legacy siempre primero (es lo más viejo por definición), después
      // por fecha de primera señal ascendente.
      if (a.is_legacy !== b.is_legacy) return a.is_legacy ? -1 : 1;
      return new Date(a.first_seen || 0) - new Date(b.first_seen || 0);
    });
}

function computeMlbStats(resolvedSignals) {
  // FIX (07/09/2026): se agregó el outcome "void" (partido cancelado sin
  // resultado jugado, ver run_mlb_track_results en app.py) después de que
  // este archivo ya existía -- acá no se lo excluía, así que un partido
  // cancelado se contaba como derrota tanto en win_rate como en Brier
  // (mlbReturnPct también le daba -100% por el fallback genérico). Un
  // partido que nunca se jugó no le suma ni le resta nada al modelo.
  const valid = (resolvedSignals || []).filter((r) => r.outcome && r.outcome !== "void" && r.market_price > 0);
  if (valid.length === 0) return { n: 0, win_rate: null, avg_return_pct: null, brier_score: null };
  const wins = valid.filter((r) => r.outcome === "win");
  const returns = valid.map(mlbReturnPct).filter((r) => r !== null);
  const brierTerms = valid
    .filter((r) => r.my_prob !== null && r.my_prob !== undefined && r.outcome !== "stop")
    .map((r) => Math.pow(r.my_prob - (r.outcome === "win" ? 1 : 0), 2));
  return {
    n: valid.length,
    win_rate: (wins.length / valid.length) * 100,
    avg_return_pct: returns.length > 0 ? returns.reduce((s, r) => s + r, 0) / returns.length : null,
    brier_score: brierTerms.length > 0 ? brierTerms.reduce((s, b) => s + b, 0) / brierTerms.length : null,
  };
}

// NUEVO (07/09/2026): calibración de MLB -- responde "cuando el modelo dice
// que un lado tiene 65% de ganar, ¿de verdad gana cerca del 65% de las
// veces?". Mismo criterio que weather_calibration_summary() en
// supabase_db.py (que existe hace rato pero nunca se conectó a ningún
// endpoint ni al dashboard -- quedó sin forma de verse). Se excluyen "stop"
// y "void": un stop-loss corta la posición antes de que el partido termine,
// así que no sabemos si ese lado realmente hubiera ganado o perdido; un
// void es un partido que no se jugó.
// AUDITORÍA (13/09/2026, pedido del usuario tras ver el bucket "60-70%"
// con 12 señales y 25% de acierto en el panel post-fix): esas 12 señales
// tenían TODAS my_prob === MLB_PROB_CLIP_MAX (0.60) exacto, ninguna con
// una probabilidad real de 60-70%. El floor(my_prob/0.1 + 1e-9) las manda
// ahí porque, bajo la misma convención que arregló el caso de 0.30 el
// 07/09 (0.30 -> bucket "30-40%", no "20-30%"), cualquier valor EXACTO en
// el borde de un bucket cae en el bucket de ARRIBA -- eso es correcto y
// deseado para una probabilidad orgánica de 0.30, pero engañoso para
// my_prob=0.60: ese valor no es "el modelo dijo algo entre 60 y 70%", es
// "el modelo dijo 60% o más y se lo recortó al techo del clip" (ver
// Config.MLB_PROB_CLIP_MIN/MAX, config.py) -- no sabemos si la estimación
// cruda era 61% o 95%. Ajustar el floor para que 0.60 caiga en "50-60%"
// en vez de "60-70%" no arregla esto, solo mueve el mismo problema de
// lugar (y further rompería el caso de 0.30 si se aplica la misma regla
// parejo). La solución real es no mezclarlas con buckets orgánicos: se
// separan las señales con my_prob exactamente en el piso o el techo del
// clip en sus propias filas ("Piso/Techo del clip"), y el resto de los
// buckets de 0.1 sigue con el floor+epsilon de siempre (ver comentario de
// abajo), que sigue siendo correcto para las señales que SÍ caen
// orgánicamente dentro de la banda 40-60%.
function computeMlbCalibration(resolvedSignals, bucketSize = 0.1) {
  const rows = (resolvedSignals || []).filter(
    (r) => (r.outcome === "win" || r.outcome === "loss") && r.my_prob !== null && r.my_prob !== undefined
  );
  if (rows.length === 0) return { n: 0, buckets: [] };

  const isClipped = (p) =>
    Math.abs(p - MLB_PROB_CLIP_MIN) < 1e-9 || Math.abs(p - MLB_PROB_CLIP_MAX) < 1e-9;
  const clippedRows = rows.filter((r) => isClipped(r.my_prob));
  const organicRows = rows.filter((r) => !isClipped(r.my_prob));

  const buckets = {};
  for (const r of organicRows) {
    const actual = r.outcome === "win" ? 1 : 0;
    // FIX (07/09/2026): +1e-9 antes del floor -- sin esto, 0.30/0.1 da
    // 2.9999999999999996 en JS (error de punto flotante normal, no un bug
    // de lógica) y una probabilidad de exactamente 30% caía en el bucket
    // "20-30%" en vez de "30-40%". Ya no aplica a los valores topeados por
    // el clip (filtrados arriba), así que no hay conflicto con la
    // AUDITORÍA de más arriba.
    const key = Math.min(Math.floor(r.my_prob / bucketSize + 1e-9), Math.floor(1 / bucketSize) - 1);
    if (!buckets[key]) buckets[key] = { predicted: [], actual: [] };
    buckets[key].predicted.push(r.my_prob);
    buckets[key].actual.push(actual);
  }
  const bucketRows = Object.keys(buckets)
    .map(Number)
    .sort((a, b) => a - b)
    .map((k) => {
      const b = buckets[k];
      return {
        range: `${(k * bucketSize * 100).toFixed(0)}-${((k + 1) * bucketSize * 100).toFixed(0)}%`,
        n: b.predicted.length,
        avg_predicted: b.predicted.reduce((s, x) => s + x, 0) / b.predicted.length,
        actual_freq: b.actual.reduce((s, x) => s + x, 0) / b.actual.length,
        capped: false,
      };
    });

  // Filas separadas para piso/techo del clip -- mismo formato que un
  // bucket normal (para que CalibrationCard las renderice sin cambios),
  // pero con `capped: true` y una etiqueta explícita en vez de un rango,
  // para que quede claro que no son una probabilidad orgánica.
  const cappedGroups = {};
  for (const r of clippedRows) {
    const label = Math.abs(r.my_prob - MLB_PROB_CLIP_MAX) < 1e-9 ? "max" : "min";
    if (!cappedGroups[label]) cappedGroups[label] = { predicted: [], actual: [] };
    cappedGroups[label].predicted.push(r.my_prob);
    cappedGroups[label].actual.push(r.outcome === "win" ? 1 : 0);
  }
  const cappedRows = ["min", "max"]
    .filter((label) => cappedGroups[label])
    .map((label) => {
      const g = cappedGroups[label];
      const pct = (label === "max" ? MLB_PROB_CLIP_MAX : MLB_PROB_CLIP_MIN) * 100;
      return {
        range: `${pct.toFixed(0)}% (${label === "max" ? "techo" : "piso"} del clip)`,
        n: g.predicted.length,
        avg_predicted: g.predicted.reduce((s, x) => s + x, 0) / g.predicted.length,
        actual_freq: g.actual.reduce((s, x) => s + x, 0) / g.actual.length,
        capped: true,
      };
    });

  return { n: rows.length, buckets: [...bucketRows, ...cappedRows] };
}

// NUEVO (08/09/2026): equivalente de computeMlbCalibration() para Clima --
// mismo cálculo que ya existía en supabase_db.py (weather_calibration_summary)
// pero nunca se había conectado a ningún endpoint ni al dashboard. Acá el
// outcome resuelto es "yes"/"no" (no "win"/"loss" como MLB) y no hay
// concepto de "void" -- un "stop" sí se excluye, por el mismo motivo que en
// MLB: cortar la posición antes de que el mercado cierre no dice si el
// bucket elegido hubiera resuelto "yes" o "no" en la realidad.
function computeWeatherCalibration(resolvedSignals, bucketSize = 0.1) {
  const rows = (resolvedSignals || []).filter(
    (r) => (r.outcome === "yes" || r.outcome === "no") && r.my_prob !== null && r.my_prob !== undefined
  );
  if (rows.length === 0) return { n: 0, buckets: [] };
  const buckets = {};
  for (const r of rows) {
    const actual = r.outcome === "yes" ? 1 : 0;
    const key = Math.min(Math.floor(r.my_prob / bucketSize + 1e-9), Math.floor(1 / bucketSize) - 1);
    if (!buckets[key]) buckets[key] = { predicted: [], actual: [] };
    buckets[key].predicted.push(r.my_prob);
    buckets[key].actual.push(actual);
  }
  const bucketRows = Object.keys(buckets)
    .map(Number)
    .sort((a, b) => a - b)
    .map((k) => {
      const b = buckets[k];
      return {
        range: `${(k * bucketSize * 100).toFixed(0)}-${((k + 1) * bucketSize * 100).toFixed(0)}%`,
        n: b.predicted.length,
        avg_predicted: b.predicted.reduce((s, x) => s + x, 0) / b.predicted.length,
        actual_freq: b.actual.reduce((s, x) => s + x, 0) / b.actual.length,
      };
    });
  return { n: rows.length, buckets: bucketRows };
}

// FIX: las listas de filas "abiertas" (sin resolver todavía) no tenían
// .limit() — en operación normal son chicas (unas pocas posiciones/señales
// esperando resolución), pero si el proceso que las resuelve se traba (cron
// caído, bug en *_track_results.py) crecen sin techo y cada carga del panel
// (cada 15s) traería la tabla entera. 100 es generoso para lo que realmente
// se muestra (el carrusel no pagina más allá de eso de forma usable).
const OPEN_ROWS_LIMIT = 100;
// Equity de Kalshi: la fila base ($20) se inserta con la migración; cualquier fecha anterior sirve.
const BTC15M_EQUITY_SINCE = "2026-12-27T00:00:00+00:00";
// FIX (07/10/2026, pedido del usuario): Supabase/PostgREST devuelve como
// máximo 1000 filas por consulta aunque se pida .limit(20000) o .limit(5000)
// -- el tope del servidor gana en silencio. Con 3063 señales resueltas de
// Polymarket en la base, "Total histórico" mostraba solo las últimas 1000
// (y "Últimos 30 días" también, cuando en realidad hay ~2579). Las ventanas
// de 7 días y 24 horas no se notaban porque caben dentro de las últimas
// 1000. Este helper pide de a 1000 con .range() hasta llegar al límite
// pedido o hasta que no queden más filas. Se ordena también por id para que
// filas con el mismo timestamp no se repitan ni se salten entre páginas.
const SUPABASE_PAGE_SIZE = 1000;
// Tope de seguridad para la serie de equity (filas donde el equity cambió).
const EQUITY_ROWS_LIMIT = 20000;
// OPTIMIZACIÓN (15/12/2026): antes las páginas se pedían una detrás de otra
// (9 viajes seguidos solo para las 8.9k señales resueltas de Polymarket).
// Ahora se piden en "olas" de PAGE_PARALLELISM páginas a la vez; el orden de
// las filas se conserva (se concatena en orden de página) y se corta en la
// primera página incompleta, igual que antes.
const PAGE_PARALLELISM = 4;
async function fetchAllRows(makeQuery, limit) {
  const totalPages = Math.ceil(limit / SUPABASE_PAGE_SIZE);
  let all = [];
  for (let start = 0; start < totalPages; start += PAGE_PARALLELISM) {
    const wave = [];
    for (let p = start; p < Math.min(start + PAGE_PARALLELISM, totalPages); p++) {
      const from = p * SUPABASE_PAGE_SIZE;
      const to = Math.min(from + SUPABASE_PAGE_SIZE, limit) - 1;
      wave.push(Promise.resolve(makeQuery().range(from, to)).then((res) => ({ res, size: to - from + 1 })));
    }
    for (const { res, size } of await Promise.all(wave)) {
      if (res.error) return { data: null, error: res.error };
      const page = res.data || [];
      all = all.concat(page);
      if (page.length < size) return { data: all, error: null };
    }
  }
  return { data: all, error: null };
}

// OPTIMIZACIÓN (15/12/2026): caché en memoria del proceso (compartida entre
// todos los visitantes y pestañas que le pegan a la misma instancia).
//  - Agrupa pedidos concurrentes en una sola consulta (misma promesa).
//  - Las consultas pesadas (historiales completos) se refrescan cada 20-60s
//    en vez de en cada poll de 15s de cada pestaña abierta.
//  - Si el refresco falla y hay un valor anterior bueno, se sigue sirviendo
//    ese (reintenta a los CACHE_RETRY_MS) en vez de tumbar la sección.
const CACHE_RETRY_MS = 5000;
const PAYLOAD_TTL_MS = 5000;
const TTL_CRYPTO_HISTORY_MS = 20000;
const TTL_HISTORY_MS = 60000;
const _cache = globalThis.__lstradeDataCache || (globalThis.__lstradeDataCache = new Map());
function cached(key, ttlMs, loader) {
  const now = Date.now();
  const prev = _cache.get(key);
  if (prev && now - prev.at < ttlMs) return prev.promise;
  const entry = { at: now, value: prev ? prev.value : undefined, hasValue: !!(prev && prev.hasValue), promise: null };
  const fail = (res, err) => {
    console.error(`[api/data] caché "${key}" falló:`, err && err.message ? err.message : err);
    if (entry.hasValue) {
      entry.at = Date.now() - ttlMs + CACHE_RETRY_MS;
      return entry.value;
    }
    if (_cache.get(key) === entry) _cache.delete(key);
    if (res !== undefined) return res;
    throw err;
  };
  entry.promise = Promise.resolve().then(loader).then(
    (res) => {
      if (res && res.error) return fail(res, res.error);
      entry.value = res;
      entry.hasValue = true;
      return res;
    },
    (err) => fail(undefined, err),
  );
  _cache.set(key, entry);
  return entry.promise;
}

// AUDITORÍA (27/09/2026, pedido del usuario): antes se traían solo las
// últimas 200 señales resueltas de Polymarket -- ese "200" es un tope fijo
// del código, no el total real (que sigue creciendo ~90-110/día), así que
// el número que se mostraba en el dashboard nunca cambiaba aunque el
// contenido detrás sí rotara. Se sube el límite para poder calcular
// ventanas de tiempo reales (ver POLYMARKET_WINDOWS/computePolymarketStatsByWindow
// más abajo) en vez de "las últimas N señales" -- con ~100/día esto cubre
// más de 6 meses de historial antes de necesitar subirlo de nuevo.
const POLYMARKET_HISTORY_LIMIT = 20000;

// NUEVO (28/09/2026): antes cripto traía 500 trades y clima/MLB solo las
// últimas 200 señales resueltas -- con MLB resolviendo ~12 señales por hora,
// 200 son un par de días, así que ni "Total histórico" ni 30d/7d serían
// reales. Solo se devuelven 20 filas al front (ver .slice(0, 20) abajo),
// así que subir esto no agranda la respuesta.
const SIGNAL_HISTORY_LIMIT = 5000;
// FIX: antes pedía 200 filas de indicator_snapshots solo para quedarse con
// la más reciente POR SÍMBOLO (ver latestIndicatorsBySymbol abajo) — con 2-3
// símbolos y un snapshot cada ~10 min, 200 filas son ~33h de historial
// descartado en el cliente. 50 sigue dando varias horas de margen sin traer
// de más.
const INDICATOR_SNAPSHOT_LIMIT = 50;

// FIX (15/12/2026): con 14 símbolos, "las últimas 50 filas" son ~3,5 ciclos: un
// símbolo que faltara 4 ciclos desaparecía de las tarjetas en silencio. Ahora
// se usa la vista latest_indicator_snapshots (DISTINCT ON symbol, ver
// schema.sql) = exactamente 1 fila por símbolo. Si la vista no existe todavía,
// cae a la query anterior.
async function fetchLatestIndicators(supabase) {
  const view = await supabase.from("latest_indicator_snapshots").select("*");
  if (!view.error) return view;
  return supabase.from("indicator_snapshots").select("*").order("ts", { ascending: false }).limit(INDICATOR_SNAPSHOT_LIMIT * 4);
}

// AUDITORÍA (13/09/2026, pedido del usuario): el equity de MLB tuvo un pico
// a ~$2.4M entre el 08/09 y el 10/09 (bug de Kelly sin techo, ya corregido
// -- ver MAX_KELLY_STAKE_PCT en config.py) y el usuario lo reseteó a mano a
// $20 el 10/09 10:15 UTC. Esos puntos del pico se dejan en equity_history
// (no se borran, quedan como registro), pero se excluyen de la serie que ve
// el dashboard -- si entraran, el eje Y del gráfico quedaría dominado por
// el pico (todo lo demás se vería pegado a cero) y el "% desde el inicio
// del historial" se calcularía contra un valor previo al reset, no contra
// la base real de $20 vigente desde ese momento.
const MLB_EQUITY_RESET_TS = "2026-09-10T10:15:47.388163+00:00";

// NUEVO (28/09/2026, pedido del usuario): reset de equity a $20 en los 4
// módulos (cripto, clima, Polymarket y MLB) el 27/09 21:21:35 UTC. Igual que
// con MLB el 10/09, las filas previas quedan en equity_history como
// registro pero se excluyen de la serie del dashboard -- antes solo MLB
// tenía este corte (MLB_EQUITY_RESET_TS), así que cripto/clima/Polymarket
// seguían mostrando el historial completo y el "% desde el inicio" contra
// el valor previo al reset. Debe coincidir con Config.EQUITY_RESET_TS en
// config.py (el bot usa ese mismo corte para el peak de drawdown); para un
// próximo reset hay que actualizar los dos.
const EQUITY_RESET_TS = "2026-09-27T21:21:35.472496+00:00";

// NUEVO (28/09/2026, pedido del usuario): reset propio de Polymarket a $20
// (tras el fix de MAX_LOSS_R). Mismo mapa que Config.EQUITY_RESET_TS_BY_MODULE
// en config.py -- actualizar ambos en cada reset.
const EQUITY_RESET_TS_BY_MODULE = {
  polymarket: "2027-01-02T12:17:18.588438+00:00", // reset 02/01/2027
  crypto: CRYPTO_BASE_RESET_TS, // reset 03/10/2026; el botón "Reiniciar bot" puede moverlo vía bot_state (ver lib/equityReset.mjs)
};
const resetTsFor = (module) => EQUITY_RESET_TS_BY_MODULE[module] || EQUITY_RESET_TS;

async function buildPayload() {
  {
    const supabase = getClient();

    // NUEVO (16/12/2026): el botón "Reiniciar bot" puede mover el corte de
    // equity de cripto escribiendo bot_state; rige el más reciente entre este
    // valor y la constante (igual que el bot). Si la consulta falla, se usa la
    // constante: nunca rompe el panel.
    let cryptoResetTs = resetTsFor("crypto");
    try {
      const { data: rs } = await supabase.from("bot_state").select("value").eq("key", CRYPTO_RESET_STATE_KEY).maybeSingle();
      cryptoResetTs = laterTs(cryptoResetTs, rs && rs.value);
    } catch { /* se queda con la constante */ }

    const [
      equityRes,
      equityWeatherRes,
      equityPolymarketRes,
      equityMlbRes,
      cryptoDrawdownPeakRes,
      decisionsRes,
      stateRes,
      pendingRes,
      openTradesRes,
      closedTradesRes,
      polymarketOpenRes,
      polymarketResolvedRes,
      indicatorsRes,
      weatherOpenRes,
      weatherResolvedRes,
      mlbOpenRes,
      mlbResolvedRes,
      btc15mOpenRes,
      btc15mResolvedRes,
      equityBtc15mRes,
      bn15mOpenRes,
      bn15mResolvedRes,
    ] = await Promise.all([
      // FIX (15/09/2026, pedido del usuario): antes esto traía las últimas
      // 200 filas CRUDAS (un snapshot cada ~10min, haya habido trade o no)
      // -- con esa cadencia, 200 filas son apenas ~33h de historial, no el
      // historial completo, y ese techo se va achicando en términos de
      // días a medida que se acumulan más filas. El header del gráfico
      // ("X% desde el inicio del historial") quedaba mintiendo: mostraba
      // el inicio de esas 200 filas, no el inicio real. Se reemplaza por
      // la RPC get_equity_history_changes (ver migración
      // add_get_equity_history_changes_rpc), que devuelve solo las filas
      // donde el equity CAMBIÓ respecto a la fila anterior -- descarta los
      // snapshots planos repetidos sin tocar el rango de tiempo. Con los
      // datos actuales esto reduce cripto de ~2476 filas a ~156, cubriendo
      // el historial completo desde el inicio real en vez de solo ~33h.
      // FIX (14/10/2026, pedido del usuario): el equity de Polymarket "no se
      // movía" en el dashboard ($163.91 mostrado vs ~$380 real). Causa: esta
      // RPC devuelve las filas donde el equity cambió, y desde el reset del
      // 28/09 ya son ~1630 -- PostgREST corta en 1000 en silencio, así que el
      // gráfico terminaba el 08/10 y nunca mostraba lo más reciente. Se
      // pagina con fetchAllRows (la RPC ya ordena por ts ascendente).
      cached(`equity_crypto:${cryptoResetTs}`, TTL_CRYPTO_HISTORY_MS, () => fetchAllRows(() => supabase.rpc("get_equity_history_changes", { p_module: "crypto", p_since: cryptoResetTs }), EQUITY_ROWS_LIMIT)),
      cached("equity_weather", TTL_HISTORY_MS, () => fetchAllRows(() => supabase.rpc("get_equity_history_changes", { p_module: "weather", p_since: EQUITY_RESET_TS }), EQUITY_ROWS_LIMIT)),
      cached("equity_polymarket", TTL_HISTORY_MS, () => fetchAllRows(() => supabase.rpc("get_equity_history_changes", { p_module: "polymarket", p_since: resetTsFor("polymarket") }), EQUITY_ROWS_LIMIT)),
      cached("equity_mlb", TTL_HISTORY_MS, () => fetchAllRows(() => supabase.rpc("get_equity_history_changes", { p_module: "mlb", p_since: EQUITY_RESET_TS > MLB_EQUITY_RESET_TS ? EQUITY_RESET_TS : MLB_EQUITY_RESET_TS }), EQUITY_ROWS_LIMIT)),
      // NUEVO (15/09/2026, pedido del usuario): mismo peak móvil que usa
      // risk_manager.check() (ver peak_equity_window en supabase_db.py)
      // para el throttle de drawdown -- se expone acá para que el gráfico
      // de equity de cripto pueda mostrar el mismo número que usa el bot
      // para decidir cuánto reducir el tamaño de las posiciones nuevas.
      supabase.from("equity_history").select("equity")
        .eq("module", "crypto")
        .gte("ts", new Date(Math.max(Date.now() - MAX_DRAWDOWN_WINDOW_DAYS * 86400000, new Date(cryptoResetTs).getTime())).toISOString())
        .order("equity", { ascending: false }).limit(1),
      supabase.from("decisions").select("*").order("ts", { ascending: false }).limit(30),
      // FIX (15/12/2026): bot_state tiene ~7.600 claves poly_notify_* (estado de
      // notificaciones de Polymarket) y PostgREST corta en 1000 filas: el
      // select("*") podía dejar fuera trading_halted/halt_reason. Se excluyen.
      supabase.from("bot_state").select("*").not("key", "like", "poly_%"),
      supabase.from("pending_decisions").select("*").eq("resolved", false),
      // NUEVO: posiciones cripto abiertas (modo papel) — antes run_cycle()
      // nunca las registraba, así que esta tabla estaba siempre vacía.
      supabase.from("open_trades").select("*").order("ts_opened", { ascending: false }).limit(OPEN_ROWS_LIMIT),
      // NUEVO (08/09/2026): confidence sumado al select -- hacía falta para
      // computeStatsByConfidence() más abajo. setup_type no se pide porque
      // todavía no tiene ningún trade cerrado con ese dato (columna
      // agregada el mismo día que esto).
      // FIX (16/09/2026, pedido del usuario): antes solo traía
      // outcome/r_multiple/confidence (alcanzaba para las stats agregadas,
      // pero no para listar los trades uno por uno) -- se pide la fila
      // completa para poder armar un "Historial reciente" de Cripto igual
      // al de los demás módulos (ver crypto_resolved más abajo), sin perder
      // las stats que ya se calculaban con esta misma query.
      cached("closed_trades", TTL_CRYPTO_HISTORY_MS, () => fetchAllRows(() => supabase.from("closed_trades").select("*").order("ts_closed", { ascending: false }).order("id", { ascending: false }), SIGNAL_HISTORY_LIMIT)),
      // Señales de Polymarket todavía sin resolver — "posiciones abiertas" de ese módulo.
      supabase.from("polymarket_signals").select("*").is("outcome", null).order("ts_signaled", { ascending: false }).limit(OPEN_ROWS_LIMIT),
      // Resueltas: para el historial reciente, las stats por categoría, y
      // ahora también las ventanas de tiempo (ver POLYMARKET_HISTORY_LIMIT).
      cached("polymarket_resolved", TTL_HISTORY_MS, () => fetchAllRows(() => supabase.from("polymarket_signals").select("*").not("outcome", "is", null).order("ts_resolved", { ascending: false }).order("id", { ascending: false }), POLYMARKET_HISTORY_LIMIT)),
      // NUEVO: último snapshot de indicadores por símbolo (ver
      // indicator_snapshots en schema.sql) — antes el dashboard solo podía
      // mostrar RSI/tendencia en los raros ciclos donde hubo señal real.
      fetchLatestIndicators(supabase),
      // NUEVO: señales de Clima — corrían y se guardaban en weather_signals
      // desde hace rato, pero el dashboard nunca las consultaba (a
      // diferencia de Cripto y Polymarket, Clima no tenía ningún tab).
      supabase.from("weather_signals").select("*").is("outcome", null).order("ts_signaled", { ascending: false }).limit(OPEN_ROWS_LIMIT),
      cached("weather_resolved", TTL_HISTORY_MS, () => fetchAllRows(() => supabase.from("weather_signals").select("*").not("outcome", "is", null).order("ts_resolved", { ascending: false }).order("id", { ascending: false }), SIGNAL_HISTORY_LIMIT)),
      // NUEVO: señales de MLB (ver mlb_signal_engine.py / run_mlb_cycle en app.py).
      supabase.from("mlb_signals").select("*").is("outcome", null).order("ts_signaled", { ascending: false }).limit(OPEN_ROWS_LIMIT),
      cached("mlb_resolved", TTL_HISTORY_MS, () => fetchAllRows(() => supabase.from("mlb_signals").select("*").not("outcome", "is", null).order("ts_resolved", { ascending: false }).order("id", { ascending: false }), SIGNAL_HISTORY_LIMIT)),
      // BTC Up/Down 15m Polymarket (paper). Sustituye a Kalshi.
      supabase.from("btc15m_signals").select("*").is("outcome", null).order("ts_signaled", { ascending: false }).limit(OPEN_ROWS_LIMIT),
      cached("btc15m_resolved", TTL_HISTORY_MS, () => fetchAllRows(() => supabase.from("btc15m_signals").select("*").not("outcome", "is", null).order("ts_resolved", { ascending: false }).order("id", { ascending: false }), SIGNAL_HISTORY_LIMIT)),
      cached("equity_btc15m", TTL_HISTORY_MS, () => fetchAllRows(() => supabase.rpc("get_equity_history_changes", { p_module: "btc15m", p_since: BTC15M_EQUITY_SINCE }), EQUITY_ROWS_LIMIT)),
      // NUEVO (01/01/2027): Binance Prediction BTC 15m paper (Fase 1).
      supabase.from("bn15m_signals").select("*").is("outcome", null).order("ts_signaled", { ascending: false }).limit(OPEN_ROWS_LIMIT),
      cached("bn15m_resolved", TTL_HISTORY_MS, () => fetchAllRows(() => supabase.from("bn15m_signals").select("*").not("outcome", "is", null).order("ts_resolved", { ascending: false }).order("id", { ascending: false }), SIGNAL_HISTORY_LIMIT)),
    ]);

    // FIX: antes un fallo puntual en cualquiera de estas 4 (equity_history,
    // decisions, bot_state, pending_decisions) devolvía 500 y tumbaba TODO
    // el panel — incluso sin relación entre sí (equity y pending, por
    // ejemplo, son completamente independientes entre sí y del resto). Ahora
    // se tratan igual que las otras 7 secciones: se listan en
    // failed_sections y el resto del panel sigue funcionando con lo que sí
    // cargó, en vez de una pantalla de error total por un problema parcial.
    const namedResults = {
      equity: equityRes,
      equity_weather: equityWeatherRes,
      equity_polymarket: equityPolymarketRes,
      equity_mlb: equityMlbRes,
      equity_btc15m: equityBtc15mRes,
      btc15m_open: btc15mOpenRes,
      btc15m_resolved: btc15mResolvedRes,
      bn15m_open: bn15mOpenRes,
      bn15m_resolved: bn15mResolvedRes,
      
      crypto_drawdown_peak: cryptoDrawdownPeakRes,
      decisions: decisionsRes,
      bot_state: stateRes,
      pending: pendingRes,
      crypto_open: openTradesRes,
      crypto_stats: closedTradesRes,
      polymarket_open: polymarketOpenRes,
      polymarket_resolved: polymarketResolvedRes,
      indicators: indicatorsRes,
      weather_open: weatherOpenRes,
      weather_resolved: weatherResolvedRes,
      mlb_open: mlbOpenRes,
      mlb_resolved: mlbResolvedRes,
    };
    const failedSections = Object.entries(namedResults)
      .filter(([, res]) => res.error)
      .map(([name, res]) => {
        console.error(`[api/data] fallo cargando "${name}":`, res.error.message);
        return name;
      });

    const stateMap = Object.fromEntries((stateRes.data || []).map((r) => [r.key, r.value]));

    // Un snapshot por símbolo (el más reciente) — la tabla puede tener
    // varias filas históricas por símbolo, acá solo interesa la última.
    const latestIndicatorsBySymbol = {};
    for (const row of indicatorsRes.data || []) {
      if (!latestIndicatorsBySymbol[row.symbol]) latestIndicatorsBySymbol[row.symbol] = row;
    }

    const resolvedSignals = polymarketResolvedRes.error ? [] : (polymarketResolvedRes.data || []).map(netPaperRow);
    const weatherResolved = weatherResolvedRes.error ? [] : (weatherResolvedRes.data || []);
    const mlbResolved = mlbResolvedRes.error ? [] : (mlbResolvedRes.data || []);
    const btc15mResolved = btc15mResolvedRes.error ? [] : (btc15mResolvedRes.data || []);
    // "Core" = sin las categorías excluidas (ver EXCLUDED_CATEGORIES) — es
    // lo que se muestra como indicador principal para que una categoría ya
    // identificada como mala no tape el desempeño real del resto.
    const resolvedSignalsCore = resolvedSignals.filter((r) => !EXCLUDED_CATEGORIES.includes(categorize(r.question)));

    // NUEVO (01/01/2027): stats paper vs live (columna is_paper).
    // is_paper=0 / "0" / false → live; resto (1, "1", null, undefined) → paper/legacy.
    // Importante: Postgres/JSON a veces devuelve strings; === 0 solo no alcanza.
    const isLiveSignal = (r) => {
      const v = r.is_paper;
      return v === 0 || v === false || v === "0";
    };
    // Las filas sin execution_mode son anteriores al paper con fills (02/01/2027).
    const isLegacy = (r) => !r.execution_mode;
    const resolvedPaper = resolvedSignalsCore.filter((r) => !isLiveSignal(r) && !isUnfilled(r) && !isLegacy(r));
    const resolvedLive = resolvedSignalsCore.filter((r) => isLiveSignal(r));
    const resolvedPaperAll = resolvedSignals.filter((r) => !isLiveSignal(r) && !isUnfilled(r) && !isLegacy(r));
    const resolvedLiveAll = resolvedSignals.filter((r) => isLiveSignal(r));
    const polymarketStatsByMode = {
      paper: computePolymarketStats(resolvedPaper),
      live: computePolymarketStats(resolvedLive),
      all: computePolymarketStats(resolvedSignalsCore),
    };
    const polymarketStatsByCategoryByMode = {
      paper: computePolymarketStatsByCategory(resolvedPaperAll),
      live: computePolymarketStatsByCategory(resolvedLiveAll),
      all: computePolymarketStatsByCategory(resolvedSignals),
    };
    const polymarketStatsByConfidenceByMode = {
      paper: computePolymarketStatsByConfidence(resolvedPaper),
      live: computePolymarketStatsByConfidence(resolvedLive),
      all: computePolymarketStatsByConfidence(resolvedSignalsCore),
    };

    // FIX (06/09/2026): EXCLUDED_CATEGORIES solo se aplicaba al indicador
    // agregado (resolvedSignalsCore) y a polymarket_stats_by_category —
    // "Señales abiertas" e "Historial reciente" mandaban las señales tal
    // cual venían de Supabase, sin categoría ni marca de exclusión, así
    // que una categoría excluida (ej. Clima) seguía apareciendo ahí como
    // si el filtro no existiera. Se le agrega `category` a cada fila para
    // que el frontend pueda ocultarlas/marcarlas igual que ya hace en la
    // tabla de performance por categoría.
    const polymarketOpenRows = (polymarketOpenRes.error ? [] : (polymarketOpenRes.data || []))
      .map((r) => ({ ...r, category: categorize(r.question) }));
    const resolvedSignalsWithCategory = resolvedSignals.map((r) => ({ ...r, category: categorize(r.question) }));

    // NUEVO (15/09/2026, pedido del usuario): mismo peak/throttle que usa
    // risk_manager.check() para el gate de drawdown -- el frontend lo usa
    // para mostrar, en el gráfico de equity de cripto, cuánto se está
    // reduciendo el tamaño de las posiciones nuevas por el throttle
    // continuo (ver drawdown_risk_multiplier() en risk_manager.py, que
    // reemplazó el bloqueo binario que había antes hoy mismo). dd_pct y
    // risk_mult se calculan acá con la misma fórmula exacta (ver
    // drawdownRiskMultiplier arriba) porque risk_manager.py no corre en
    // este proceso.
    const cryptoWindowPeak = cryptoDrawdownPeakRes.error ? null : (cryptoDrawdownPeakRes.data?.[0]?.equity ?? null);
    const cryptoLastEquity = equityRes.error || !equityRes.data?.length
      ? null
      : equityRes.data[equityRes.data.length - 1].equity;
    const cryptoDrawdownPct = cryptoWindowPeak && cryptoLastEquity !== null && cryptoWindowPeak > 0
      ? ((cryptoWindowPeak - cryptoLastEquity) / cryptoWindowPeak) * 100
      : null;
    const cryptoRiskMult = cryptoDrawdownPct !== null ? drawdownRiskMultiplier(cryptoDrawdownPct) : null;

    return {
      equity: equityRes.error ? [] : (equityRes.data || []),
      // AUDITORÍA (07/09/2026, pedido del usuario): series de equity por
      // módulo aparte de cripto (ver apply_binary_signal_pnl/
      // apply_r_multiple_pnl en supabase_db.py) -- cada una arranca en $100
      // y solo tiene puntos a partir de la primera señal resuelta de ese
      // módulo, así que pueden llegar vacías por un rato.
      // AUDITORÍA (13/09/2026): base unificada bajada de $100 a $20 (ver
      // mismo comentario en page.js y en supabase_db.py/db.py).
      // FIX (15/09/2026): ya no hace falta .reverse() -- la RPC
      // get_equity_history_changes devuelve orden ascendente directo.
      equity_weather: equityWeatherRes.error ? [] : (equityWeatherRes.data || []),
      equity_polymarket: equityPolymarketRes.error ? [] : (equityPolymarketRes.data || []),
      equity_mlb: equityMlbRes.error ? [] : (equityMlbRes.data || []),
      equity_btc15m: equityBtc15mRes.error ? [] : (equityBtc15mRes.data || []),
      equity_crypto_drawdown: {
        window_days: MAX_DRAWDOWN_WINDOW_DAYS,
        threshold_pct: MAX_DRAWDOWN_PCT,
        throttle_start_pct: DRAWDOWN_THROTTLE_START_PCT,
        min_risk_mult: DRAWDOWN_MIN_RISK_MULT,
        window_peak: cryptoWindowPeak,
        current_dd_pct: cryptoDrawdownPct,
        risk_mult: cryptoRiskMult,
      },
      decisions: decisionsRes.data || [],
      halted: stateMap.trading_halted === "1",
      halt_reason: stateMap.halt_reason || null,
      halted_since: stateMap.halt_ts ? new Date(parseFloat(stateMap.halt_ts) * 1000).toISOString() : null,
      last_cycle: (() => { try { return stateMap.last_cycle ? JSON.parse(stateMap.last_cycle) : null; } catch { return null; } })(),
      crypto_skip_tally: (() => { try { return stateMap.crypto_skip_tally ? JSON.parse(stateMap.crypto_skip_tally) : {}; } catch { return {}; } })(),
      crypto_last_cycle: (() => { try { return stateMap.crypto_last_cycle ? JSON.parse(stateMap.crypto_last_cycle) : null; } catch { return null; } })(),
      pending: pendingRes.data || [],
      // Nombres de las secciones que fallaron al cargar (ver namedResults
      // arriba) — vacío no dice "no hay datos", significa "sí cargó y
      // está vacío". El frontend usa esto para avisar cuáles secciones
      // están mostrando datos viejos/incompletos en vez de "sin datos".
      failed_sections: failedSections,
      // Si las tablas todavía no existen (schema.sql viejo sin correr de
      // nuevo), no rompemos el dashboard — se muestran vacías.
      crypto_open: openTradesRes.error ? [] : (openTradesRes.data || []),
      // NUEVO (16/09/2026, pedido del usuario): "Historial reciente" de
      // Cripto -- mismo patrón que weather_resolved/mlb_resolved
      // (últimos 20 de la misma query que ya se usa para las stats).
      crypto_resolved: closedTradesRes.error ? [] : (closedTradesRes.data || []).slice(0, 20),
      stats: closedTradesRes.error ? { n: 0, win_rate: null, expectancy_r: null, profit_factor: null, breakdown: null }
        : computeStats(closedTradesRes.data),
      // NUEVO (27/09/2026): desglose real por ventana de tiempo -- ver
      // computePolymarketStatsByWindow arriba. polymarket_stats/
      // polymarket_stats_all_categories se dejan apuntando a la ventana
      // "histórico" para no romper PlainSummary ni nada que ya los use.
      polymarket_by_window: polymarketResolvedRes.error ? []
        : computePolymarketStatsByWindow(resolvedSignals, resolvedSignalsCore),
      polymarket_stats: polymarketResolvedRes.error ? { n: 0, win_rate: null, avg_return_pct: null, expectancy_r: null, profit_factor: null }
        : computePolymarketStats(resolvedSignalsCore),
      polymarket_stats_by_mode: polymarketResolvedRes.error
        ? { paper: { n: 0, win_rate: null, avg_return_pct: null, expectancy_r: null }, live: { n: 0, win_rate: null, avg_return_pct: null, expectancy_r: null }, all: { n: 0, win_rate: null, avg_return_pct: null, expectancy_r: null } }
        : polymarketStatsByMode,
      polymarket_stats_all_categories: polymarketResolvedRes.error ? { n: 0, win_rate: null, avg_return_pct: null, expectancy_r: null, profit_factor: null }
        : computePolymarketStats(resolvedSignals),
      polymarket_excluded_categories: EXCLUDED_CATEGORIES,
      polymarket_stats_by_category: computePolymarketStatsByCategory(resolvedSignals),
      // NUEVO (01/01/2027): desgloses filtrados por modo para que el dashboard
      // no muestre métricas paper al elegir Live (y viceversa).
      polymarket_stats_by_category_by_mode: polymarketResolvedRes.error
        ? { paper: {}, live: {}, all: {} }
        : polymarketStatsByCategoryByMode,
      polymarket_stats_by_confidence_by_mode: polymarketResolvedRes.error
        ? { paper: {}, live: {}, all: {} }
        : polymarketStatsByConfidenceByMode,
      polymarket_open: polymarketOpenRows,
      polymarket_resolved: resolvedSignalsWithCategory.slice(0, 20),
      indicators: indicatorsRes.error ? [] : Object.values(latestIndicatorsBySymbol),
      weather_open: weatherOpenRes.error ? [] : (weatherOpenRes.data || []),
      weather_resolved: weatherResolved.slice(0, 20),
      weather_stats: weatherResolvedRes.error ? { n: 0, win_rate: null, avg_return_pct: null, brier_score: null }
        : computeWeatherStats(weatherResolved),
      mlb_open: mlbOpenRes.error ? [] : (mlbOpenRes.data || []),
      mlb_resolved: mlbResolved.slice(0, 20),
      mlb_stats: mlbResolvedRes.error ? { n: 0, win_rate: null, avg_return_pct: null, brier_score: null }
        : computeMlbStats(mlbResolved),
      mlb_calibration: mlbResolvedRes.error ? { n: 0, buckets: [] } : computeMlbCalibration(mlbResolved),
      // NUEVO (13/09/2026): reemplaza mlb_stats_pre_fix/post_fix +
      // mlb_fix_cutoff -- ver AUDITORÍA junto a groupMlbByVersion más
      // arriba. Un array (no un par fijo de campos) porque el número de
      // versiones activas crece cada vez que se toca una constante del
      // modelo, no solo una vez; el frontend itera esto en vez de tener
      // un bloque de JSX por cada fix.
      mlb_by_version: mlbResolvedRes.error ? [] : groupMlbByVersion(mlbResolved),
      weather_calibration: weatherResolvedRes.error ? { n: 0, buckets: [] } : computeWeatherCalibration(weatherResolved),
      // NUEVO (28/09/2026): ventanas de tiempo (ver computeByWindow).
      crypto_by_window: closedTradesRes.error ? [] : computeByWindow(closedTradesRes.data, "ts_closed", (r) => ({ stats: computeStats(r) })),
      // BTC 15m Polymarket paper (ex-Kalshi)
      btc15m_open: btc15mOpenRes.error ? [] : (btc15mOpenRes.data || []),
      btc15m_resolved: btc15mResolved.slice(0, 20),
      btc15m_stats: btc15mResolvedRes.error ? computeBtc15mStats([]) : computeBtc15mStats(btc15mResolved),
      // Binance 15m paper — stats mínimas (win/loss case-insensitive en el tab)
      bn15m_open: bn15mOpenRes.error ? [] : (bn15mOpenRes.data || []),
      bn15m_resolved: bn15mResolvedRes.error ? [] : (bn15mResolvedRes.data || []).slice(0, 20),
      bn15m_load_error: bn15mOpenRes.error?.message || bn15mResolvedRes.error?.message || null,
      btc15m_calibration: btc15mResolvedRes.error ? { n: 0, buckets: [] } : computeBtc15mCalibration(btc15mResolved),
      btc15m_breakdown: btc15mResolvedRes.error ? [] : computeBtc15mBreakdown(btc15mResolved),
      btc15m_by_window: btc15mResolvedRes.error ? [] : computeByWindow(btc15mResolved, "ts_resolved", (r) => ({ stats: computeBtc15mStats(r), calibration: computeBtc15mCalibration(r) })),
      btc15m_by_remaining: btc15mResolvedRes.error ? [] : computeBtc15mByRemaining(btc15mResolved),
      btc15m_by_price: btc15mResolvedRes.error ? [] : computeBtc15mByPriceBand(btc15mResolved),
      btc15m_by_sigma: btc15mResolvedRes.error ? [] : computeBtc15mBySigma(btc15mResolved),
      btc15m_by_distance: btc15mResolvedRes.error ? [] : computeBtc15mByDistance(btc15mResolved),
      btc15m_edge_series: btc15mResolvedRes.error ? [] : computeBtc15mEdgeSeries(btc15mResolved),
      mlb_by_window: mlbResolvedRes.error ? [] : computeByWindow(mlbResolved, "ts_resolved", (r) => ({ stats: computeMlbStats(r), calibration: computeMlbCalibration(r) })),
      weather_by_window: weatherResolvedRes.error ? [] : computeByWindow(weatherResolved, "ts_resolved", (r) => ({ stats: computeWeatherStats(r), calibration: computeWeatherCalibration(r) })),
      crypto_stats_by_confidence: closedTradesRes.error ? {} : computeStatsByConfidence(closedTradesRes.data || []),
      crypto_stats_by_setup: closedTradesRes.error ? {} : computeCryptoBySetup(closedTradesRes.data || []),
      crypto_edge_audit: closedTradesRes.error ? { n: 0 } : computeCryptoEdgeGap(closedTradesRes.data || []),
      polymarket_stats_by_confidence: polymarketResolvedRes.error ? {} : computePolymarketStatsByConfidence(resolvedSignalsCore),
    };
  }
}

export async function GET() {
  try {
    const { payload, generatedAt, ms } = await cached("payload", PAYLOAD_TTL_MS, async () => {
      const t0 = Date.now();
      const built = await buildPayload();
      return { payload: built, generatedAt: new Date().toISOString(), ms: Date.now() - t0 };
    });
    // generated_at va en headers (no en el body) para que el cliente pueda
    // comparar el body y saltarse el re-render cuando no cambió nada.
    return NextResponse.json(payload, {
      headers: {
        "Cache-Control": "no-store",
        "X-Generated-At": generatedAt,
        "Server-Timing": `build;dur=${ms}`,
      },
    });
  } catch (e) {
    return NextResponse.json({ error: String(e) }, { status: 500 });
  }
}
