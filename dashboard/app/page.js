"use client";
import { Fragment, useEffect, useRef, useState } from "react";

// DESACTIVADO (22/09/2026): módulo de clima apagado en el backend
// (Config.WEATHER_ANALYSIS_ENABLED en config.py) por bajo rendimiento y
// consumo de recursos -- se oculta también el tab acá para no confundir
// con datos que ya no se actualizan con señales nuevas (las señales viejas
// siguen resolviéndose vía /api/weather_track_results hasta agotarse, ver
// comentario en app.py). El componente WeatherTab y sus datos NO se
// borraron -- solo se dejan de mostrar. Para reactivar: volver esta
// constante a true (y reactivar WEATHER_ANALYSIS_ENABLED + los cron-jobs
// de clima en cron-job.org).
const DASHBOARD_SHOW_WEATHER_TAB = false;

// ────────────────────────────────────────────────────────────────────
// Diccionario en español simple. Centraliza las explicaciones de los
// términos técnicos (RSI, expectancy, profit factor, etc.) para que no
// queden regadas por todo el archivo, y para que alguien sin experiencia
// en trading pueda entender cada número sin tener que buscarlo aparte.
// ────────────────────────────────────────────────────────────────────
const GLOSSARY = [
  [ "Win rate", "De cada 100 operaciones cerradas, cuántas terminaron con resultado positivo (R > 0) -- sin importar si salieron por target o por un trailing stop que alcanzó a cerrar en verde." ],
  [ "Expectancy (R)", "Ganancia o pérdida promedio por operación, medida en 'múltiplos de riesgo' (R). +0.30R significa que, en promedio, cada operación gana un 30% de lo que se arriesgó en ella." ],
  [ "Profit factor", "Cuánto se ganó por cada $1 que se perdió, sumando TODAS las operaciones con resultado positivo contra TODAS las operaciones con resultado negativo. Un valor de 1.50 significa que por cada dólar perdido se ganaron $1.50. Por debajo de 1.0 el sistema pierde dinero en conjunto." ],
  [ "RSI", "Mide si un precio subió o bajó demasiado rápido en los últimos períodos. Arriba de 72 se considera 'sobrecomprado' (riesgo de corrección a la baja); debajo de 28, 'sobrevendido' (riesgo de rebote al alza)." ],
  [ "Momentum", "Cuánto cambió el precio en las últimas velas. Positivo = viene subiendo, negativo = viene bajando." ],
  [ "Volatilidad", "Qué tan bruscos son los movimientos de precio recientes. Más alto = movimientos más erráticos." ],
  [ "ATR", "Rango de movimiento típico de cada vela, en porcentaje del precio. Sirve como referencia de qué tan 'ancho' se mueve el mercado ahora mismo." ],
  [ "Vol. ratio", "Actividad de compra/venta comparada con lo normal. 1.0x = actividad normal, 2.0x = el doble de lo habitual." ],
  [ "Tendencia (bias)", "Hacia dónde apunta el precio en el mediano plazo, comparando dos promedios móviles. Alcista = viene subiendo, bajista = viene bajando." ],
  [ "Mi probabilidad", "Qué probabilidad le calcula el modelo del bot a que un bucket de temperatura ocurra, en base a los pronósticos (NWS, METAR, TAF) de la estación. Se compara contra el precio de mercado para ver si hay ventaja." ],
  [ "EV (valor esperado)", "La ventaja que ve el bot entre su probabilidad estimada y el precio de mercado, antes de tomar la señal. EV +15% significa que el bot cree que el mercado está subvalorando ese resultado en un 15%." ],
  [ "Retorno promedio (clima)", "Ganancia o pérdida promedio por señal de clima resuelta, si se hubiera apostado $1 a 'SI' al precio de mercado del momento. -100% significa perder toda la apuesta." ],
  [ "Brier score", "Qué tan calibrada estuvo la probabilidad del modelo contra lo que realmente pasó, en cada señal resuelta (clima o MLB). 0 = predicciones perfectas, 0.25 = tan bueno como tirar una moneda, 1 = siempre confiado y siempre equivocado." ],
  [ "Retorno promedio (MLB)", "Ganancia o pérdida promedio por señal de MLB resuelta, si se hubiera apostado $1 al lado (equipo) que eligió el modelo, al precio de mercado del momento. -100% significa que ese equipo perdió." ],
  [ "Retorno promedio (Polymarket)", "Ganancia o pérdida promedio por señal de Polymarket resuelta, comparando el precio de entrada contra el precio de salida (target o stop). No es lo mismo que el R-múltiplo: acá lo que importa es cuánto rindió el dinero puesto, no cuánto se arriesgó." ],
  [ "R-múltiple", "Cuántas veces el riesgo inicial se ganó o perdió. +1.5R significa que se ganó 1.5 veces lo que se arriesgó. -1R significa que se perdió todo el riesgo." ]
];

// Traduce los códigos internos (los mismos que usa el motor en Python) a
// una frase corta y clara — evita que alguien sin contexto tenga que
// adivinar qué significa "paper_logged_no_telegram".
function decisionLabel(code) {
  const map = {
    auto_executed: "Ejecutada automáticamente",
    approved: "Aprobada por vos",
    rejected: "Rechazada por vos",
    blocked: "Bloqueada por riesgo",
    paper_logged: "Registrada (modo papel)",
    paper_logged_no_telegram: "Registrada (papel, sin Telegram)",
    pending_approval: "Esperando tu aprobación",
    watchlist: "En observación",
  };
  return map[code] || code;
}

// AUDITORÍA (06/09/2026): mismo problema que en los mensajes de Telegram de
// Cripto (ver format_utils.py en el repo Python) — .toFixed(6) fijo hacía
// que un precio de BTC se viera como "67234.891234" en vez de algo legible.
// Decimales adaptados a la magnitud del precio, igual que ya hacía
// IndicatorCard con toLocaleString (acá se centraliza para reusar en las
// tablas de posiciones, que usaban toFixed(6) directo sin pasar por eso).
function formatPrice(price) {
  if (price === null || price === undefined || Number.isNaN(price)) return "—";
  const abs = Math.abs(price);
  const decimals = abs >= 1000 ? 2 : abs >= 1 ? 4 : abs >= 0.01 ? 6 : 8;
  // FIX (18/09/2026, auditoría, menor): "undefined" como locale usa el del
  // navegador de quien mira el dashboard -- en un locale que usa "." como
  // separador de miles, "$2.524" se leía como 2 con decimales en vez de
  // 2524. Locale fijo en "en-US" para que el formato no dependa de quién
  // esté mirando.
  return Number(price).toLocaleString("en-US", { maximumFractionDigits: decimals, minimumFractionDigits: 2 });
}

function formatMoney(price) {
  return price === null || price === undefined ? "—" : `$${formatPrice(price)}`;
}

// AUDITORÍA (09/09/2026, pedido del usuario): $ real ganado/perdido por
// señal (stake_dollars/pnl_dollars, grabados por apply_binary_signal_pnl
// en supabase_db.py al resolver) -- distinto del "Retorno" en % que ya
// mostraban las tablas de MLB/clima, que es sobre una apuesta nocional de
// $1 y no refleja el tamaño real (½ Kelly con techo) que sí mueve el
// equity del módulo.
function formatPnlDollars(value) {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  const sign = value > 0 ? "+" : value < 0 ? "-" : "";
  return `${sign}$${formatPrice(Math.abs(value))}`;
}

function directionLabel(dir) {
  if (dir === "LONG") return "Compra";
  if (dir === "SHORT") return "Venta";
  if (dir === "YES") return "SÍ";
  if (dir === "NO") return "NO";
  return dir || "—";
}

// Estado en palabras simples para un valor de RSI — mismos umbrales que
// signal_engine.py (78 sobrecompra, 22 sobreventa) para que lo que se ve
// acá coincida con lo que el bot realmente filtra.
function rsiState(value) {
  if (value === null || value === undefined) return { text: "Sin datos", tone: "" };
  if (value > 78) return { text: "Sobrecomprado — riesgo de corrección", tone: "fail" };
  if (value < 22) return { text: "Sobrevendido — riesgo de rebote", tone: "fail" };
  if (value > 65 || value < 35) return { text: "Acercándose al extremo", tone: "warn" };
  return { text: "En rango neutral", tone: "ok" };
}

// El bot guarda un snapshot por símbolo en cada ciclo — el cron externo
// (cron-job.org) hoy dispara /api/cycle cada ~10 minutos, así que un
// snapshot recién guardado siempre debería tener pocos minutos. Si algo
// se rompe en el medio (cron caído, símbolo con error, un método que
// falta como pasó con record_indicator_snapshot), el dato queda "clavado"
// sin ningún error visible — la única señal de que algo anda mal es que
// deja de cambiar. Esto lo hace explícito en vez de exigir que alguien
// note "che, esto no varía desde ayer".
const FRESHNESS_WARN_MINUTES = 20;   // 2x el intervalo esperado del cron
const FRESHNESS_FAIL_MINUTES = 60;   // 6x — casi seguro que el cron dejó de correr

function freshnessState(ts) {
  if (!ts) return { minutes: null, text: "Sin datos", tone: "" };
  const minutes = (Date.now() - parseTs(ts).getTime()) / 60000;
  if (minutes >= FRESHNESS_FAIL_MINUTES) {
    return { minutes, text: `Sin actualizar hace ${Math.round(minutes)} min — revisá el cron`, tone: "fail" };
  }
  if (minutes >= FRESHNESS_WARN_MINUTES) {
    return { minutes, text: `Desactualizado (${Math.round(minutes)} min)`, tone: "warn" };
  }
  return { minutes, text: minutes < 1 ? "Al día" : `Hace ${Math.round(minutes)} min`, tone: "ok" };
}

// Insignia "(?)" con una explicación corta al pasar el mouse o al tocarla
// en pantallas táctiles (usa :focus además de :hover, ver globals.css).
function Info({ text, wide }) {
  return (
    <span className="info-badge" tabIndex={0} role="note" aria-label={text}>
      ? <span className={`info-tooltip${wide ? " wide" : ""}`}>{text}</span>
    </span>
  );
}

// NUEVO: desde el commit "Change timestamps to ISO 8601 format in Supabase
// DB" (1 sep), supabase_db.py guarda los ts nuevos como string ISO 8601
// (timestamptz nativo de Postgres) en vez de segundos unix. Pero las filas
// más viejas en la base todavía tienen el formato anterior (número). Este
// helper soporta los dos: string → new Date() lo parsea directo; número →
// se asume que sigue siendo segundos unix, así que se multiplica por 1000.
// Todo el dashboard debe usar esto en vez de `new Date(x * 1000)` a mano.
function parseTs(ts) {
  if (ts === null || ts === undefined) return null;
  return typeof ts === "string" ? new Date(ts) : new Date(ts * 1000);
}

// Formatea un timestamp (ver parseTs) en fecha corta, para el tooltip
// del gráfico de equity.
function formatChartDate(ts) {
  return parseTs(ts).toLocaleString(undefined, {
    day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit",
  });
}

// Gráfico de equity — el elemento central del panel: es lo primero que
// alguien quiere ver ("¿cómo viene la plata?"), así que es el único lugar
// donde el dashboard se permite un poco de espectáculo (relleno con
// degradé, cuadrícula, tooltip al pasar el dedo/mouse). El resto del panel
// se mantiene deliberadamente tranquilo alrededor de esto.
function EquityChart({ points, riskContext }) {
  const [hoverIdx, setHoverIdx] = useState(null);
  if (!points || points.length < 2) {
    return <div className="empty">Todavía no hay suficiente historial de equity.</div>;
  }
  const values = points.map((p) => p.equity);
  const min = Math.min(...values);
  const max = Math.min(...values) === Math.max(...values) ? min + 1 : Math.max(...values);
  const w = 640, h = 200, padX = 4, padTop = 14, padBottom = 24;
  const xAt = (i) => padX + (i / (points.length - 1)) * (w - padX * 2);
  const yAt = (v) => padTop + (1 - (v - min) / (max - min)) * (h - padTop - padBottom);
  const linePoints = points.map((p, i) => `${xAt(i)},${yAt(p.equity)}`).join(" ");
  const areaPoints = `${xAt(0)},${h - padBottom} ${linePoints} ${xAt(points.length - 1)},${h - padBottom}`;
  const first = values[0];
  const last = values[values.length - 1];
  const changePct = first !== 0 ? ((last - first) / Math.abs(first)) * 100 : 0;
  const positive = changePct >= 0;
  const hover = hoverIdx !== null ? points[hoverIdx] : null;

  // FIX (07/10/2026, pedido del usuario): el texto decía "desde el inicio del
  // historial", pero la serie ya arranca en el último reinicio a $20 de cada
  // módulo (ver EQUITY_RESET_TS_BY_MODULE en api/data/route.js) -- los
  // puntos anteriores se excluyen. Se muestra la fecha de ese reinicio y
  // cuántos días lleva la corrida, para que el % no parezca de más tiempo.
  const startDate = parseTs(points[0].ts);
  const endDate = parseTs(points[points.length - 1].ts);
  const runDays = startDate && endDate ? Math.max(0, Math.round((endDate - startDate) / 86400000)) : null;
  const sinceLabel = startDate
    ? `desde el último reinicio a $20 (${startDate.toLocaleDateString(undefined, { day: "2-digit", month: "2-digit" })}${runDays !== null ? `, ${runDays} día${runDays === 1 ? "" : "s"}` : ""})`
    : "desde el inicio del historial";

  // NUEVO (15/09/2026, pedido del usuario -- "mejorar los gráficos de
  // equity"): peak móvil punto a punto (el máximo visto hasta cada
  // índice) y la zona "underwater" entre ese peak y el valor real, para
  // que el drawdown se vea de un vistazo en vez de tener que restar a
  // mano con el tooltip. Mismo concepto que usa risk_manager.py para el
  // throttle de tamaño de cripto (ver drawdown_risk_multiplier), acá
  // aplicado de forma genérica a las 4 series de equity.
  let peakSoFar = -Infinity;
  const runningPeak = values.map((v) => (peakSoFar = Math.max(peakSoFar, v)));
  const peakLinePoints = points.map((p, i) => `${xAt(i)},${yAt(runningPeak[i])}`).join(" ");
  const underwaterPoints = `${linePoints} ${points.map((p, i) => `${xAt(points.length - 1 - i)},${yAt(runningPeak[points.length - 1 - i])}`).join(" ")}`;

  function handleMove(clientX, svgEl) {
    const rect = svgEl.getBoundingClientRect();
    const relX = ((clientX - rect.left) / rect.width) * w;
    let nearest = 0, best = Infinity;
    points.forEach((p, i) => {
      const d = Math.abs(xAt(i) - relX);
      if (d < best) { best = d; nearest = i; }
    });
    setHoverIdx(nearest);
  }

  const gridLines = [0.25, 0.5, 0.75];
  return (
    <div className="equity-chart-wrap">
      <div className="equity-chart-header">
        <div className="equity-value">${last.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</div>
        <div className={`equity-change ${positive ? "ok" : "fail"}`}>
          {positive ? "▲ " : "▼ "} {Math.abs(changePct).toFixed(2)}% {sinceLabel}
        </div>
      </div>
      {/* NUEVO (15/09/2026): contexto del throttle de drawdown en vivo --
          solo se pasa riskContext para cripto (ver EquityCard más abajo).
          FIX (15/09/2026, mismo día): el texto ya NO dice "bloquea señales
          nuevas" -- otra sesión en paralelo reemplazó el bloqueo binario
          por un throttle continuo de tamaño de posición el mismo día (ver
          drawdown_risk_multiplier() en risk_manager.py) mientras se
          armaba este gráfico. "ok" acá significa "sin throttle todavía"
          (dd_pct por debajo de throttle_start_pct), no "no bloqueado". */}
      {riskContext && riskContext.current_dd_pct !== null && (
        <div className={`equity-risk-context ${riskContext.current_dd_pct > riskContext.throttle_start_pct ? "fail" : "ok"}`}>
          Drawdown actual (últimos {riskContext.window_days}d): {riskContext.current_dd_pct.toFixed(1)}%
          {riskContext.current_dd_pct > riskContext.throttle_start_pct
            ? ` — riesgo de posiciones nuevas reducido a ${(riskContext.risk_mult * 100).toFixed(0)}%`
            : ` (el throttle empieza a reducir tamaño a partir de ${riskContext.throttle_start_pct}%)`}
        </div>
      )}
      <svg
        viewBox={`0 0 ${w} ${h}`}
        className="equity-chart"
        preserveAspectRatio="none"
        onMouseMove={(e) => handleMove(e.clientX, e.currentTarget)}
        onMouseLeave={() => setHoverIdx(null)}
        onTouchMove={(e) => { if (e.touches[0]) handleMove(e.touches[0].clientX, e.currentTarget); }}
        onTouchEnd={() => setHoverIdx(null)}
      >
        <defs>
          <linearGradient id="equityFill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="var(--accent)" stopOpacity="0.32" />
            <stop offset="100%" stopColor="var(--accent)" stopOpacity="0" />
          </linearGradient>
        </defs>
        {gridLines.map((g) => {
          const y = padTop + g * (h - padTop - padBottom);
          const value = max - g * (max - min);
          return (
            <g key={g}>
              <line x1={padX} x2={w - padX} y1={y} y2={y} className="equity-grid-line" />
              {/* NUEVO (15/09/2026, pedido del usuario): antes el valor de
                  cada línea de grilla solo se veía al hacer hover en algún
                  punto cercano -- ahora queda como referencia pasiva sin
                  necesidad de tocar/pasar el mouse. */}
              <text x={w - padX - 4} y={y - 3} className="equity-grid-label" textAnchor="end">
                ${value.toLocaleString(undefined, { maximumFractionDigits: 0 })}
              </text>
            </g>
          );
        })}
        <polygon points={underwaterPoints} className="equity-underwater" />
        <polygon points={areaPoints} fill="url(#equityFill)" className="equity-area" />
        <polyline points={peakLinePoints} fill="none" className="equity-peak-line" />
        <polyline points={linePoints} fill="none" stroke="var(--accent)" strokeWidth="2.25"
          strokeLinejoin="round" strokeLinecap="round" className="equity-line" />
        {hover && (
          <g className="equity-hover">
            <line x1={xAt(hoverIdx)} x2={xAt(hoverIdx)} y1={padTop} y2={h - padBottom} className="equity-crosshair" />
            <circle cx={xAt(hoverIdx)} cy={yAt(hover.equity)} r="4" className="equity-hover-dot" />
          </g>
        )}
        {!hover && (
          <circle cx={xAt(points.length - 1)} cy={yAt(last)} r="4" className="equity-hover-dot equity-hover-dot-static" />
        )}
      </svg>
      {hover && (
        <div
          className="equity-tooltip"
          style={{ left: `${(xAt(hoverIdx) / w) * 100}%` }}
        >
          <div className="equity-tooltip-value">${hover.equity.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</div>
          {hoverIdx > 0 && (() => {
            // AUDITORÍA (09/09/2026, pedido del usuario -- "saltos" raros
            // en el equity): antes el tooltip solo mostraba el valor y la
            // fecha de ese punto, sin decir cuánto cambió respecto al
            // anterior -- para ver si un salto puntual era razonable había
            // que restar a mano entre dos hovers. Ahora se muestra el
            // delta ($ y %) contra el punto inmediatamente anterior de esa
            // misma serie.
            const prev = points[hoverIdx - 1].equity;
            const deltaDollars = hover.equity - prev;
            const deltaPct = prev !== 0 ? (deltaDollars / Math.abs(prev)) * 100 : null;
            const deltaPositive = deltaDollars >= 0;
            return (
              <div className={`equity-tooltip-delta ${deltaPositive ? "ok" : "fail"}`}>
                {deltaPositive ? "▲" : "▼"} {formatPnlDollars(deltaDollars)}
                {deltaPct !== null ? ` (${deltaPositive ? "+" : ""}${deltaPct.toFixed(1)}%)` : ""} vs. punto anterior
              </div>
            );
          })()}
          <div className="equity-tooltip-date">{formatChartDate(hover.ts)}</div>
        </div>
      )}
    </div>
  );
}

// Tarjeta de equity reutilizable — AUDITORÍA (13/09/2026, pedido del
// usuario): antes las 4 series de equity (cripto/clima/Polymarket/MLB)
// vivían todas agrupadas en un selector de pestañas dentro del tab Cripto
// (EquityModuleTabs, ver historial en git). Eso hacía que para ver el
// equity de MLB, por ejemplo, hubiera que ir al tab Cripto y tocar otra
// pestaña ahí adentro -- confuso, porque el equity de MLB no tiene nada
// que ver con cripto. Ahora cada tab (CriptoTab/WeatherTab/MlbTab/
// PolymarketTab) muestra directamente el gráfico de SU propio módulo, acá
// mismo donde vive el resto de sus métricas.
function EquityCard({ title, subtitle, points, riskContext }) {
  return (
    <div className="card">
      <h2>{title}</h2>
      <p className="card-subtitle">{subtitle}</p>
      <EquityChart points={points} riskContext={riskContext} />
    </div>
  );
}

function StatCard({ label, value, suffix = "", tone, info, barPct, wide }) {
  return (
    <div className={`stat-card ${tone || ""}`}>
      <div className="stat-label">
        {label}
        {info && <Info text={info} wide={wide} />}
      </div>
      <div className="stat-value">{value === null || value === undefined ? "—" : `${value}${suffix}`}</div>
      {barPct !== undefined && (
        <div className="stat-bar-track">
          <div className={`stat-bar-fill ${tone || ""}`} style={{ width: `${Math.max(0, Math.min(100, barPct))}%` }} />
        </div>
      )}
    </div>
  );
}

// Interfaz compartida para las 4 tarjetas de "Performance — X (señales/trades
// resueltos)" (Cripto, Polymarket, Clima, MLB) y para cualquier módulo nuevo
// que se agregue (ver captura del 06/09/2026: antes cada módulo tenía su
// propio componente de carcasa -- StatsRow para Cripto/Polymarket,
// WeatherStatsRow y MlbStatsRow casi idénticos entre sí -- y quedaban
// visualmente distintos por accidente, no por una diferencia real de
// datos. Ahora la carcasa (título, subtítulo, grilla, estado vacío) vive
// acá una sola vez; cada módulo solo arma su propia lista de métricas
// (ver buildCryptoStatCards / buildPolymarketStatCards / buildWeatherStatCards
// / buildMlbStatCards más abajo) porque los números que tiene sentido
// mostrar sí son distintos (Cripto/Polymarket tienen entry/target/stop y
// R-múltiplo; Clima/MLB son una apuesta simple a "SI" con Brier score).
function PerformanceCard({ title, subtitle, emptyMessage, statCards }) {
  if (!statCards || statCards.length === 0) {
    return (
      <div className="card">
        <h2>{title}</h2>
        <p className="empty">{emptyMessage}</p>
      </div>
    );
  }
  return (
    <div className="card">
      <h2>{title}</h2>
      {subtitle && <p className="card-subtitle">{subtitle}</p>}
      <div className="stats-grid">
        {statCards.map((sc) => (
          <StatCard key={sc.label} {...sc} />
        ))}
      </div>
    </div>
  );
}

// Arma el texto del tooltip de "Trades cerrados" con el detalle de POR QUÉ
// se cerró cada operación (ver breakdown en computeStats, route.js) --
// separado de win_rate/profit_factor para que se entienda que salir por
// stop no siempre es sinónimo de perder (ver trailing_partial).
function buildCryptoBreakdownText(breakdown) {
  if (!breakdown) return null;
  const fmtR = (r) => (r >= 0 ? `+${r.toFixed(1)}` : r.toFixed(1));
  const parts = [];
  if (breakdown.target.n > 0) {
    parts.push(`${breakdown.target.n} por target fijo (${fmtR(breakdown.target.sum_r)}R, salida diseñada del sistema)`);
  }
  if (breakdown.full_stop.n > 0) {
    parts.push(`${breakdown.full_stop.n} por stop completo (${fmtR(breakdown.full_stop.sum_r)}R)`);
  }
  if (breakdown.trailing_partial.n > 0) {
    parts.push(`${breakdown.trailing_partial.n} por trailing stop que cerraron en verde (${fmtR(breakdown.trailing_partial.sum_r)}R)`);
  }
  if (breakdown.breakeven.n > 0) {
    parts.push(`${breakdown.breakeven.n} en punto de equilibrio (0R, stop movido a la entrada)`);
  }
  return parts.length > 0 ? `Motivo de cierre: ${parts.join("; ")}.` : null;
}

function buildCryptoStatCards(stats, showProfitFactor) {
  if (!stats || stats.n === 0) return null;
  const winTone = stats.win_rate >= 50 ? "ok" : "fail";
  const breakdownText = buildCryptoBreakdownText(stats.breakdown);
  const cards = [
    { label: "Trades cerrados", value: stats.n, info: breakdownText || undefined, wide: true },
    { label: "Win rate", value: stats.win_rate?.toFixed(1), suffix: "%", tone: winTone, barPct: stats.win_rate,
      info: GLOSSARY.find(([k]) => k === "Win rate")[1] },
  ];
  if (stats.expectancy_r !== undefined && stats.expectancy_r !== null) {
    cards.push({ label: "Expectancy", value: stats.expectancy_r >= 0 ? `+${stats.expectancy_r.toFixed(2)}` : stats.expectancy_r.toFixed(2), suffix: "R",
      tone: stats.expectancy_r >= 0 ? "ok" : "fail", info: GLOSSARY.find(([k]) => k === "Expectancy (R)")[1] });
  }
  if (showProfitFactor && stats.profit_factor !== null && stats.profit_factor !== undefined) {
    cards.push({ label: "Profit factor", value: stats.profit_factor.toFixed(2), info: GLOSSARY.find(([k]) => k === "Profit factor")[1] });
  }
  return cards;
}

// FIX (06/09/2026): antes el card de Polymarket solo tenía win_rate (ver
// computePolymarketStats en route.js) -- se agrega retorno promedio y
// expectancy ahora que el backend los calcula, para que quede a la misma
// profundidad que Clima/MLB (4 tarjetas) en vez de 2.
function buildPolymarketStatCards(stats) {
  if (!stats || stats.n === 0) return null;
  const winTone = stats.win_rate >= 50 ? "ok" : "fail";
  const retTone = stats.avg_return_pct >= 0 ? "ok" : "fail";
  const expTone = stats.expectancy_r >= 0 ? "ok" : "fail";
  return [
    { label: "Señales resueltas", value: stats.n },
    { label: "Win rate", value: stats.win_rate?.toFixed(1), suffix: "%", tone: winTone, barPct: stats.win_rate,
      info: GLOSSARY.find(([k]) => k === "Win rate")[1] },
    { label: "Retorno promedio", value: stats.avg_return_pct !== null && stats.avg_return_pct !== undefined
        ? (stats.avg_return_pct >= 0 ? `+${stats.avg_return_pct.toFixed(1)}` : stats.avg_return_pct.toFixed(1)) : null,
      suffix: "%", tone: retTone, info: GLOSSARY.find(([k]) => k === "Retorno promedio (Polymarket)")[1] },
    { label: "Expectancy", value: stats.expectancy_r !== null && stats.expectancy_r !== undefined
        ? (stats.expectancy_r >= 0 ? `+${stats.expectancy_r.toFixed(2)}` : stats.expectancy_r.toFixed(2)) : null,
      suffix: "R", tone: expTone, info: GLOSSARY.find(([k]) => k === "Expectancy (R)")[1] },
  ];
}

function buildWeatherStatCards(stats) {
  if (!stats || stats.n === 0) return null;
  const winTone = stats.win_rate >= 50 ? "ok" : "fail";
  const retTone = stats.avg_return_pct >= 0 ? "ok" : "fail";
  const brierTone = stats.brier_score !== null ? (stats.brier_score <= 0.25 ? "ok" : "fail") : "";
  return [
    { label: "Señales resueltas", value: stats.n },
    { label: "Acertadas (SI)", value: stats.win_rate?.toFixed(1), suffix: "%", tone: winTone, barPct: stats.win_rate,
      info: "Porcentaje de buckets de temperatura que efectivamente ocurrieron." },
    { label: "Retorno promedio", value: stats.avg_return_pct !== null ? (stats.avg_return_pct >= 0 ? `+${stats.avg_return_pct.toFixed(1)}` : stats.avg_return_pct.toFixed(1)) : null,
      suffix: "%", tone: retTone, info: GLOSSARY.find(([k]) => k === "Retorno promedio (clima)")[1] },
    { label: "Brier score", value: stats.brier_score !== null ? stats.brier_score.toFixed(3) : null, tone: brierTone,
      info: GLOSSARY.find(([k]) => k === "Brier score")[1] },
  ];
}

function buildMlbStatCards(stats) {
  if (!stats || stats.n === 0) return null;
  const winTone = stats.win_rate >= 50 ? "ok" : "fail";
  const retTone = stats.avg_return_pct >= 0 ? "ok" : "fail";
  const brierTone = stats.brier_score !== null ? (stats.brier_score <= 0.25 ? "ok" : "fail") : "";
  return [
    { label: "Señales resueltas", value: stats.n },
    { label: "Acertadas", value: stats.win_rate?.toFixed(1), suffix: "%", tone: winTone, barPct: stats.win_rate,
      info: "Porcentaje de veces que el equipo/lado elegido por el modelo efectivamente ganó." },
    { label: "Retorno promedio", value: stats.avg_return_pct !== null ? (stats.avg_return_pct >= 0 ? `+${stats.avg_return_pct.toFixed(1)}` : stats.avg_return_pct.toFixed(1)) : null,
      suffix: "%", tone: retTone, info: GLOSSARY.find(([k]) => k === "Retorno promedio (MLB)")[1] },
    { label: "Brier score", value: stats.brier_score !== null ? stats.brier_score.toFixed(3) : null, tone: brierTone,
      info: GLOSSARY.find(([k]) => k === "Brier score")[1] },
  ];
}

// Resumen en una sola frase, en español llano — pensado para alguien que
// abre el panel por primera vez y solo quiere saber "¿cómo va esto?" sin
// tener que interpretar cada número por separado.
function PlainSummary({ halted, haltReason, stats, label, windowLabel }) {
  let text;
  let tone = "";
  if (halted) {
    text = `El bot está detenido${haltReason ? ` (motivo: ${haltReason})` : ""}. No va a abrir operaciones nuevas hasta que se reactive.`;
    tone = "fail";
  } else if (!stats || stats.n === 0) {
    text = `Todavía no hay operaciones de ${label} cerradas — el desempeño real se podrá evaluar apenas se cierre la primera.`;
  } else {
    const positive = stats.expectancy_r === undefined || stats.expectancy_r === null || stats.expectancy_r >= 0;
    text = `De ${stats.n} operaciones de ${label} cerradas${windowLabel ? ` (${windowLabel.toLowerCase()})` : ""}, el ${stats.win_rate.toFixed(0)}% fueron ganadoras.`
      + (stats.expectancy_r !== undefined && stats.expectancy_r !== null
        ? (positive
          ? " En promedio, el sistema está ganando por operación."
          : " En promedio, el sistema está perdiendo por operación — vale la pena revisar la estrategia.")
        : "");
    tone = positive ? "ok" : "fail";
  }
  return <div className={`plain-summary ${tone}`}>{text}</div>;
}

function Tabs({ active, onChange }) {
  return (
    <div className="tabs">
      <button className={`tab ${active === "cripto" ? "active" : ""}`} onClick={() => onChange("cripto")}>
        Cripto
      </button>
      <button className={`tab ${active === "polymarket" ? "active" : ""}`} onClick={() => onChange("polymarket")}>
        Polymarket
      </button>
      {DASHBOARD_SHOW_WEATHER_TAB && (
        <button className={`tab ${active === "clima" ? "active" : ""}`} onClick={() => onChange("clima")}>
          Clima
        </button>
      )}
      <button className={`tab ${active === "mlb" ? "active" : ""}`} onClick={() => onChange("mlb")}>
        MLB
      </button>
    </div>
  );
}

function RsiBar({ value }) {
  if (value === null || value === undefined) return <div className="empty">Sin datos de RSI todavía.</div>;
  const pct = Math.max(0, Math.min(100, value));
  const state = rsiState(value);
  return (
    <div className="rsi-block">
      <div className="rsi-bar-wrap">
        <div className="rsi-bar-track">
          <div className={`rsi-bar-fill ${state.tone}`} style={{ width: `${pct}%` }} />
          <div className="rsi-bar-marker" style={{ left: "22%" }} />
          <div className="rsi-bar-marker" style={{ left: "78%" }} />
        </div>
        <div className={`rsi-bar-value ${state.tone}`}>{value.toFixed(1)}</div>
      </div>
      <div className={`rsi-state ${state.tone}`}>{state.text}</div>
    </div>
  );
}

function IndicatorCard({ symbol, snapshot }) {
  if (!snapshot) {
    return (
      <div className="indicator-card">
        <div className="indicator-symbol">{symbol}</div>
        <p className="empty">Todavía no hay snapshot — aparece en el próximo ciclo.</p>
      </div>
    );
  }
  const isLong = snapshot.trend_bias === "LONG";
  const biasTone = isLong ? "ok" : "fail";
  const freshness = freshnessState(snapshot.ts);
  return (
    <div className={`indicator-card ${freshness.tone === "fail" ? "stale-fail" : freshness.tone === "warn" ? "stale-warn" : ""}`}>
      <div className="indicator-header">
        <div className="indicator-symbol">{symbol}</div>
        <span className={`bias-badge ${biasTone}`}>{isLong ? "▲ Alcista" : "▼ Bajista"}</span>
      </div>
      <div className="indicator-price">
        {snapshot.price !== null ? `$${Number(snapshot.price).toLocaleString(undefined, { maximumFractionDigits: 6 })}` : "—"}
      </div>
      <div className="indicator-row">
        <span className="label">RSI (14) <Info text={GLOSSARY.find(([k]) => k === "RSI")[1]} /></span>
        <RsiBar value={snapshot.rsi} />
      </div>
      <div className="indicator-mini-grid">
        <div>
          <span className="label">Momentum <Info text={GLOSSARY.find(([k]) => k === "Momentum")[1]} /></span>
          <div className={snapshot.momentum >= 0 ? "ok" : "fail"}>
            {snapshot.momentum !== null ? `${(snapshot.momentum * 100).toFixed(2)}%` : "—"}
          </div>
        </div>
        <div>
          <span className="label">Volatilidad <Info text={GLOSSARY.find(([k]) => k === "Volatilidad")[1]} /></span>
          <div>{snapshot.volatility !== null ? `${(snapshot.volatility * 100).toFixed(2)}%` : "—"}</div>
        </div>
        <div>
          <span className="label">ATR <Info text={GLOSSARY.find(([k]) => k === "ATR")[1]} /></span>
          <div>{snapshot.atr_pct !== null ? `${snapshot.atr_pct.toFixed(2)}%` : "—"}</div>
        </div>
        <div>
          <span className="label">Vol. ratio <Info text={GLOSSARY.find(([k]) => k === "Vol. ratio")[1]} /></span>
          <div>{snapshot.volume_ratio !== null ? `${snapshot.volume_ratio.toFixed(2)}x` : "—"}</div>
        </div>
      </div>
      <div className="indicator-ts">
        <span className={`freshness-dot ${freshness.tone}`} />
        <span className={freshness.tone === "" ? "" : freshness.tone}>{freshness.text}</span>
        <span className="indicator-ts-sep">·</span>
        {parseTs(snapshot.ts).toLocaleTimeString()}
      </div>
    </div>
  );
}

// NOTA (05/09/2026): TableScroll (wrapper de scroll horizontal para
// <table>) se sacó de acá -- clima y MLB eran los últimos dos módulos que
// todavía usaban tablas HTML crudas; ahora los cuatro (cripto, Polymarket,
// clima, MLB) comparten el mismo carrusel de tarjetas (RowCarousel más
// abajo), que ya resuelve el mismo problema de forma más legible en mobile.

// NUEVO: hook compartido por todos los carruseles (indicadores, posiciones
// abiertas, bitácora de decisiones). Centraliza el cálculo de "qué tarjeta
// está a la vista" (para los puntos/flechas) y el scroll programático al
// hacer click en una flecha o un punto — antes esta lógica estaba duplicada
// solo para el carrusel de indicadores.
function useCarouselNav() {
  const containerRef = useRef(null);
  const [active, setActive] = useState(0);
  // FIX: antes esto corría sin throttle en CADA evento "scroll" — con
  // scroll-behavior: smooth (ver goTo) eso dispara decenas de re-renders
  // seguidos por un solo desplazamiento. Se agenda a lo sumo un cálculo por
  // frame con requestAnimationFrame; si ya hay uno pendiente, los eventos
  // intermedios se ignoran.
  const rafRef = useRef(null);
  function handleScroll() {
    if (rafRef.current !== null) return;
    rafRef.current = requestAnimationFrame(() => {
      rafRef.current = null;
      const el = containerRef.current;
      if (!el || el.children.length === 0) return;
      const cardWidth = el.children[0].offsetWidth + 12; // + gap
      setActive(Math.round(el.scrollLeft / cardWidth));
    });
  }
  function goTo(i) {
    const el = containerRef.current;
    if (!el || !el.children.length) return;
    const idx = Math.max(0, Math.min(el.children.length - 1, i));
    const target = el.children[idx];
    // FIX (15/09/2026, pedido del usuario): scrollIntoView() deja que el
    // navegador elija qué ancestros scrollear para traer el elemento a
    // la vista -- en mobile esto puede terminar moviendo la PÁGINA
    // entera en vez de (o además de) el carrusel, específicamente al
    // tocar las flechas ‹ › (que llaman a goTo -- scroll programático).
    // Los fixes anteriores de touch-action/overscroll-behavior-x NO
    // cubrían este caso porque esos solo rigen gestos táctiles de
    // deslizar, no scrollIntoView(). Se reemplaza por scrollTo()
    // directamente sobre containerRef (el propio track del carrusel),
    // calculado con getBoundingClientRect() para no depender de la
    // cadena de offsetParent -- así el scroll nunca puede salirse del
    // contenedor del carrusel hacia un ancestro.
    const delta = target.getBoundingClientRect().left - el.getBoundingClientRect().left;
    el.scrollTo({ left: el.scrollLeft + delta, behavior: "smooth" });
  }
  useEffect(() => () => {
    if (rafRef.current !== null) cancelAnimationFrame(rafRef.current);
  }, []);
  return { containerRef, active, handleScroll, goTo };
}

// NUEVO: flechas + puntos (o contador, si hay muchos elementos) debajo de
// cualquier carrusel horizontal. Antes solo existían los puntos, que no
// alcanzan para "adelante/atrás" sin deslizar con el dedo — esto agrega
// una forma explícita de navegar, y con más de `maxDots` elementos (p.ej.
// la bitácora de decisiones puede tener decenas) evita una fila de puntos
// imposible de leer, mostrando "3 / 47" en su lugar.
function CarouselNav({ count, active, goTo, maxDots = 10 }) {
  if (count <= 1) return null;
  return (
    <div className="carousel-nav">
      <button type="button" className="carousel-arrow" onClick={() => goTo(active - 1)}
        disabled={active === 0} aria-label="Anterior">‹</button>
      {count <= maxDots ? (
        <div className="carousel-dots">
          {Array.from({ length: count }).map((_, i) => (
            <button key={i} type="button" className={`carousel-dot ${i === active ? "active" : ""}`}
              aria-label={`Ir a la tarjeta ${i + 1}`} onClick={() => goTo(i)} />
          ))}
        </div>
      ) : (
        <span className="carousel-counter">{active + 1} / {count}</span>
      )}
      <button type="button" className="carousel-arrow" onClick={() => goTo(active + 1)}
        disabled={active === count - 1} aria-label="Siguiente">›</button>
    </div>
  );
}

// NUEVO: fila de una tarjeta (etiqueta arriba, valor abajo) — mismo patrón
// visual que antes usaban las filas de tabla apiladas en mobile (data-label),
// ahora reutilizado dentro de una tarjeta de carrusel.
function RowField({ label, value, tone }) {
  return (
    <div className="row-field">
      <span className="row-field-label">{label}</span>
      <span className={`row-field-value ${tone || ""}`}>{value ?? "—"}</span>
    </div>
  );
}

// NUEVO: detalle expandible de los checks de riesgo dentro de cada tarjeta
// de la bitácora. Antes la tarjeta solo mostraba "Bloqueada" sin decir cuál
// filtro falló — el dato completo (risk_detail.checks, con label + ok/fail
// por cada chequeo: spread, exposición, drawdown, volatilidad, correlación,
// circuit breaker) ya venía en la respuesta de la API pero no se usaba acá.
function RiskChecklist({ detail }) {
  const checks = detail?.checks;
  if (!checks || checks.length === 0) return null;
  return (
    <details className="risk-detail">
      <summary>Ver detalle del riesgo</summary>
      <ul className="risk-detail-list">
        {checks.map((c, i) => (
          <li key={i} className={c.ok ? "ok" : "fail"}>
            <span className="risk-detail-icon">{c.ok ? "✓" : "✕"}</span>
            <span>{c.label}</span>
          </li>
        ))}
      </ul>
    </details>
  );
}

// NUEVO: reemplaza la tabla ancha (que en mobile se convertía en una lista
// vertical larga, una tarjeta debajo de la otra) por un carrusel horizontal
// de tarjetas — una por fila, con scroll lateral, flechas y puntos, igual
// que el carrusel de indicadores. Así la página no se alarga tanto hacia
// abajo sin importar cuántas filas haya.
function RowCarousel({ items, keyExtractor, renderFields, emptyMessage, maxDots }) {
  const { containerRef, active, handleScroll, goTo } = useCarouselNav();
  if (!items || items.length === 0) {
    return <p className="empty">{emptyMessage}</p>;
  }
  return (
    <div className="row-carousel">
      <div className="row-carousel-track" ref={containerRef} onScroll={handleScroll}>
        {items.map((item) => (
          <div className="row-card" key={keyExtractor(item)}>
            {renderFields(item)}
          </div>
        ))}
      </div>
      <CarouselNav count={items.length} active={active} goTo={goTo} maxDots={maxDots} />
    </div>
  );
}

// NUEVO: % de riesgo y de objetivo, más el ratio R:B, calculados a partir de
// entry/stop/target que ya vienen guardados en open_trades — antes la
// tarjeta mostraba los tres precios pelados y había que hacer la cuenta a
// mano para saber qué tan lejos está el stop o si el setup vale la pena.
function riskRewardStats(entry, stop, target) {
  if (!entry) return null;
  const riskPct = (Math.abs(entry - stop) / entry) * 100;
  const rewardPct = (Math.abs(target - entry) / entry) * 100;
  const rr = riskPct > 0 ? rewardPct / riskPct : null;
  return { riskPct, rewardPct, rr };
}

function CryptoOpenTable({ rows }) {
  return (
    <RowCarousel
      items={rows}
      keyExtractor={(r) => r.id}
      emptyMessage="Sin posiciones cripto abiertas ahora mismo."
      renderFields={(r) => {
        const rrStats = riskRewardStats(r.entry_price, r.current_stop, r.target_price);
        return (
          <>
            <RowField label="Símbolo" value={r.symbol} />
            <RowField label="Dirección" value={directionLabel(r.direction)} />
            <RowField label="Entrada" value={formatMoney(r.entry_price)} />
            <RowField
              label="Target"
              value={rrStats ? `${formatMoney(r.target_price)} (+${rrStats.rewardPct.toFixed(1)}%)` : formatMoney(r.target_price)}
              tone="ok"
            />
            <RowField
              label="Stop"
              value={rrStats ? `${formatMoney(r.current_stop)} (-${rrStats.riskPct.toFixed(1)}%)` : formatMoney(r.current_stop)}
              tone="fail"
            />
            <RowField label="Ratio R:B" value={rrStats?.rr ? `1 : ${rrStats.rr.toFixed(2)}` : "—"} />
            <RowField label="Tamaño" value={r.position_size?.toFixed(6)} />
            <RowField label="Abierta" value={parseTs(r.ts_opened).toLocaleString()} />
          </>
        );
      }}
    />
  );
}

// NUEVO (16/09/2026, pedido del usuario): Cripto tenía bitácora de
// decisiones (por qué) y posiciones abiertas, pero ningún "historial
// reciente" de trades ya cerrados como sí tienen MLB/Polymarket/Clima —
// mismo patrón que MlbResolvedTable, adaptado al vocabulario de cripto
// (outcome es "target"/"stop", no "win"/"loss"/"void") y con el P&L real
// que ahora sí se guarda (ver close_trade_with_outcome en supabase_db.py/db.py).
function CryptoResolvedTable({ rows }) {
  if (!rows || rows.length === 0) {
    return <p className="empty">Todavía no hay trades de Cripto cerrados.</p>;
  }
  return (
    <RowCarousel
      items={rows}
      keyExtractor={(r) => r.id}
      emptyMessage="Todavía no hay trades de Cripto cerrados."
      renderFields={(r) => {
        // FIX (18/09/2026): antes "isWin" salía de outcome === "target",
        // igual que el bug ya corregido el 08/09 en computeStats (route.js)
        // para el win_rate agregado -- un trade que cierra por trailing
        // stop en verde (outcome="stop" con r_multiple>0) se mostraba acá
        // como derrota (badge rojo "TOCÓ STOP"), aunque el win rate de
        // arriba ya lo contaba bien como ganancia. Ahora el veredicto
        // (color/tone) sale del signo de r_multiple, igual que route.js;
        // outcome solo decide el texto informativo del motivo de salida.
        const isWin = r.r_multiple !== null && r.r_multiple !== undefined && r.r_multiple > 0;
        const badgeClass = isWin ? "result-win" : "result-loss";
        const badgeText = r.outcome === "target"
          ? "✅ TOCÓ TARGET"
          : (isWin ? "✅ STOP EN GANANCIA" : "🛑 TOCÓ STOP");
        return (
          <>
            <RowField label="Símbolo" value={r.symbol} />
            <RowField label="Dirección" value={directionLabel(r.direction)} />
            <RowField label="Entrada" value={formatMoney(r.entry_price)} />
            <RowField label="Salida" value={formatMoney(r.exit_price)} />
            <RowField label="R-múltiplo" tone={r.r_multiple > 0 ? "ok" : r.r_multiple < 0 ? "fail" : ""}
              value={r.r_multiple !== null && r.r_multiple !== undefined ? `${r.r_multiple >= 0 ? "+" : ""}${r.r_multiple.toFixed(2)}R` : "—"} />
            <RowField label="P&L real" tone={r.pnl_dollars > 0 ? "ok" : r.pnl_dollars < 0 ? "fail" : ""}
              value={
                r.pnl_dollars !== null && r.pnl_dollars !== undefined
                  ? `${formatPnlDollars(r.pnl_dollars)}${r.stake_dollars ? ` (arriesgado ${formatMoney(r.stake_dollars)})` : ""}`
                  : "—"
              } />
            <RowField label="Resultado" tone={isWin ? "ok" : "fail"} value={
              <span className={`result-badge ${badgeClass}`}>{badgeText}</span>
            } />
            <RowField label="Cerrada" value={r.ts_closed ? parseTs(r.ts_closed).toLocaleString() : "—"} />
          </>
        );
      }}
    />
  );
}

// CAMBIADO: de tabla con scroll horizontal a carrusel de tarjetas — mismo
// lenguaje visual que los indicadores en vivo de cripto (una tarjeta por
// categoría, flechas y puntos para navegar) en vez de una tabla ancha que
// en mobile achicaba el texto o forzaba scroll lateral.
// CAMBIADO (06/09/2026): antes mostraba SIEMPRE las categorías excluidas
// mezcladas en el carrusel (marcadas 🚫) -- el usuario lo reportó como
// ruido visual: Clima/Política/etc. ya están descartadas del indicador
// principal, verlas repetidas acá abajo no aporta nada la mayoría de las
// veces. Se sacan del carrusel por defecto; un toggle chico las trae de
// vuelta para cuando sí hace falta compararlas (ej. decidir si sacar
// alguna del filtro de exclusión).
// NUEVO (08/09/2026): tabla genérica de desglose por dimensión -- misma
// idea que PolymarketCategoryTable() de acá abajo pero sin la lógica de
// categorías excluidas (no aplica ni a confianza de Cripto ni de
// Polymarket). Pensada para reusarse con cualquier dict con shape
// {clave: {n, win_rate, expectancy_r, profit_factor, total_r}} -- hoy
// confidence de Cripto y Polymarket (ver computeStatsByConfidence() /
// computePolymarketStatsByConfidence() en route.js), mañana cualquier
// otra dimensión que se quiera desglosar sin duplicar el componente.
function DimensionTable({ byDimension, dimensionLabel = "Grupo", emptyMessage }) {
  const rows = Object.entries(byDimension || {}).sort((a, b) => b[1].total_r - a[1].total_r);
  if (rows.length === 0) {
    return <p className="empty">{emptyMessage}</p>;
  }
  const maxAbs = Math.max(...rows.map(([, s]) => Math.abs(s.total_r)), 0.01);
  return (
    <RowCarousel
      items={rows}
      keyExtractor={([key]) => key}
      emptyMessage={emptyMessage}
      renderFields={([key, s]) => {
        const tone = s.total_r >= 0 ? "ok" : "fail";
        const barPct = (Math.abs(s.total_r) / maxAbs) * 100;
        return (
          <>
            <RowField label={dimensionLabel} value={`${key}${s.n < 5 ? " ⚠️" : ""}`} />
            <RowField label="n" value={s.n} />
            <RowField label="Win%" value={`${s.win_rate.toFixed(0)}%`} />
            <RowField label="Expectancy" value={`${s.expectancy_r >= 0 ? "+ " : ""}${s.expectancy_r.toFixed(2)}R`} tone={tone} />
            <RowField label="PF" value={s.profit_factor !== null ? s.profit_factor.toFixed(2) : "—"} />
            <RowField
              label="Total R"
              value={
                <div className="cell-bar-wrap">
                  <span>{s.total_r >= 0 ? "+ " : ""}{s.total_r.toFixed(2)}R</span>
                  <div className="cell-bar-track">
                    <div className={`cell-bar-fill ${tone}`} style={{ width: `${barPct}%` }} />
                  </div>
                </div>
              }
              tone={tone}
            />
          </>
        );
      }}
    />
  );
}

function PolymarketCategoryTable({ byCategory, excludedCategories = [] }) {
  const [showExcluded, setShowExcluded] = useState(false);
  const allRows = Object.entries(byCategory || {}).sort((a, b) => b[1].total_r - a[1].total_r);
  const rows = showExcluded ? allRows : allRows.filter(([cat]) => !excludedCategories.includes(cat));
  const hiddenCount = allRows.length - rows.length;
  if (allRows.length === 0) {
    return <p className="empty">Todavía no hay señales resueltas para desglosar por categoría.</p>;
  }
  const maxAbs = Math.max(...rows.map(([, s]) => Math.abs(s.total_r)), 0.01);
  return (
    <>
      {hiddenCount > 0 && (
        <button className="link-toggle" onClick={() => setShowExcluded(true)}>
          + mostrar {hiddenCount} categoría{hiddenCount === 1 ? "" : "s"} excluida{hiddenCount === 1 ? "" : "s"}
        </button>
      )}
      {showExcluded && hiddenCount === 0 && excludedCategories.length > 0 && (
        <button className="link-toggle" onClick={() => setShowExcluded(false)}>
          − ocultar categorías excluidas
        </button>
      )}
      {rows.length === 0 ? (
        <p className="empty">Todas las categorías con señales resueltas están excluidas del filtro — tocá "mostrar" arriba para verlas.</p>
      ) : (
        <RowCarousel
          items={rows}
          keyExtractor={([cat]) => cat}
          emptyMessage="Todavía no hay señales resueltas para desglosar por categoría."
          renderFields={([cat, s]) => {
        const tone = s.total_r >= 0 ? "ok" : "fail";
        const barPct = (Math.abs(s.total_r) / maxAbs) * 100;
        const isExcluded = excludedCategories.includes(cat);
        return (
          <>
            <RowField label="Categoría" value={`${isExcluded ? "🚫 " : ""}${cat}${s.n < 5 ? " ⚠️" : ""}`} />
            <RowField label="n" value={s.n} />
            <RowField label="Win%" value={`${s.win_rate.toFixed(0)}%`} />
            <RowField label="Expectancy" value={`${s.expectancy_r >= 0 ? "+ " : ""}${s.expectancy_r.toFixed(2)}R`} tone={tone} />
            <RowField label="PF" value={s.profit_factor !== null ? s.profit_factor.toFixed(2) : "—"} />
            <RowField
              label="Total R"
              value={
                <div className="cell-bar-wrap">
                  <span>{s.total_r >= 0 ? "+ " : ""}{s.total_r.toFixed(2)}R</span>
                  <div className="cell-bar-track">
                    <div className={`cell-bar-fill ${tone}`} style={{ width: `${barPct}%` }} />
                  </div>
                </div>
              }
              tone={tone}
            />
          </>
        );
          }}
        />
      )}
    </>
  );
}

// CAMBIADO: de tabla con scroll horizontal a carrusel de tarjetas — mismo
// patrón que CryptoOpenTable (posiciones cripto abiertas).
// FIX (06/09/2026): antes esta tabla mostraba todas las señales abiertas
// tal cual venían de Supabase, sin importar la categoría — una señal de
// una categoría ya excluida (ej. Clima, Política) aparecía acá igual,
// aunque el indicador principal y la tabla por categoría ya la tuvieran
// descartada. Mismo patrón de ocultar-con-toggle que PolymarketCategoryTable.
function PolymarketOpenTable({ rows, excludedCategories = [] }) {
  const [showExcluded, setShowExcluded] = useState(false);
  const allRows = rows || [];
  const visibleRows = showExcluded ? allRows : allRows.filter((r) => !excludedCategories.includes(r.category));
  const hiddenCount = allRows.length - visibleRows.length;
  return (
    <>
      {hiddenCount > 0 && (
        <button className="link-toggle" onClick={() => setShowExcluded(true)}>
          + mostrar {hiddenCount} señal{hiddenCount === 1 ? "" : "es"} de categoría{hiddenCount === 1 ? "" : "s"} excluida{hiddenCount === 1 ? "" : "s"}
        </button>
      )}
      {showExcluded && hiddenCount === 0 && excludedCategories.length > 0 && (
        <button className="link-toggle" onClick={() => setShowExcluded(false)}>
          − ocultar categorías excluidas
        </button>
      )}
      <RowCarousel
        items={visibleRows}
        keyExtractor={(r) => r.id}
        emptyMessage="Sin señales de Polymarket abiertas ahora mismo."
        renderFields={(r) => {
          const isExcluded = excludedCategories.includes(r.category);
          return (
            <>
              <RowField label="Mercado" value={`${isExcluded ? "🚫 " : ""}${r.question?.length > 60 ? `${r.question.slice(0, 60)}…` : r.question}`} />
              <RowField label="Dirección" value={directionLabel(r.direction)} />
              <RowField label="Entrada" value={r.entry?.toFixed(3)} />
              <RowField label="Target" value={r.target?.toFixed(3)} tone="ok" />
              <RowField label="Stop" value={r.stop?.toFixed(3)} tone="fail" />
              <RowField label="Enviada" value={parseTs(r.ts_signaled).toLocaleString()} />
            </>
          );
        }}
      />
    </>
  );
}

// ────────────────────────────────────────────────────────────────────
// MEJORADO (Semana 3.5): Historial de señales resueltas de Polymarket
// con métricas de rendimiento detalladas: R-múltiple, retorno %, tiempo
// hasta resolución, precios de entrada/salida.
// ────────────────────────────────────────────────────────────────────
// CAMBIADO: de tabla con scroll horizontal a carrusel de tarjetas — mismo
// patrón que el resto de los carruseles (indicadores, posiciones, bitácora).
// FIX (06/09/2026): mismo problema que PolymarketOpenTable — el historial
// mostraba señales de categorías excluidas sin ningún filtro. Se agrega
// el mismo toggle ocultar/mostrar en vez de un filtro silencioso, para
// no esconder de golpe historial que alguien podría querer revisar.
function PolymarketResolvedTable({ rows, excludedCategories = [] }) {
  const [showExcluded, setShowExcluded] = useState(false);
  if (!rows || rows.length === 0) {
    return <p className="empty">Todavía no hay señales resueltas.</p>;
  }
  const visibleRows = showExcluded ? rows : rows.filter((r) => !excludedCategories.includes(r.category));
  const hiddenCount = rows.length - visibleRows.length;
  const toggle = hiddenCount > 0 ? (
    <button className="link-toggle" onClick={() => setShowExcluded(true)}>
      + mostrar {hiddenCount} señal{hiddenCount === 1 ? "" : "es"} de categoría{hiddenCount === 1 ? "" : "s"} excluida{hiddenCount === 1 ? "" : "s"}
    </button>
  ) : showExcluded && excludedCategories.length > 0 ? (
    <button className="link-toggle" onClick={() => setShowExcluded(false)}>
      − ocultar categorías excluidas
    </button>
  ) : null;
  if (visibleRows.length === 0) {
    return (
      <>
        {toggle}
        <p className="empty">
          {hiddenCount > 0
            ? "Todas las señales resueltas están en categorías excluidas — tocá \"mostrar\" arriba para verlas."
            : "Todavía no hay señales resueltas."}
        </p>
      </>
    );
  }

  // Calcular métricas para cada fila
  const enrichedRows = visibleRows.map((r) => {
    const stopDistance = Math.abs(r.entry - r.stop);
    // FIX (06/09/2026): sin el * direction -- mismo bug que en
    // computePolymarketStats (route.js), ver comentario largo ahí. Sin
    // este fix, una señal NO que efectivamente ganó (llegó a target)
    // mostraba acá un "Retorno" en rojo/negativo contradiciendo la
    // etiqueta "✅ GANÓ" de al lado.
    const rMultiple = stopDistance > 0 && r.exit_price !== null
      ? (r.exit_price - r.entry) / stopDistance
      : null;
    
    const returnPct = r.entry > 0 && r.exit_price !== null
      ? ((r.exit_price - r.entry) / r.entry) * 100
      : null;
    
    const tsSignaled = r.ts_signaled ? parseTs(r.ts_signaled) : null;
    const tsResolved = r.ts_resolved ? parseTs(r.ts_resolved) : null;
    const timeToResolve = tsSignaled && tsResolved
      ? (tsResolved.getTime() - tsSignaled.getTime()) / (1000 * 60 * 60) // horas
      : null;
    
    return { ...r, rMultiple, returnPct, timeToResolve };
  });

  return (
    <>
      {toggle}
      <RowCarousel
      items={enrichedRows}
      keyExtractor={(r) => r.id}
      emptyMessage="Todavía no hay señales resueltas."
      renderFields={(r) => {
        const isWin = r.outcome === "target";
        const isExcluded = excludedCategories.includes(r.category);
        const rTone = r.rMultiple !== null ? (r.rMultiple >= 0 ? "ok" : "fail") : "";
        const retTone = r.returnPct !== null ? (r.returnPct >= 0 ? "ok" : "fail") : "";
        return (
          <>
            <RowField label="Mercado" value={`${isExcluded ? "🚫 " : ""}${r.question?.length > 60 ? `${r.question.slice(0, 60)}…` : r.question}`} />
            <RowField label="Dirección" value={directionLabel(r.direction)} />
            <RowField label="Entrada" value={r.entry?.toFixed(3)} />
            <RowField label="Salida" value={r.exit_price?.toFixed(3)} />
            <RowField label="R-Múltiple" tone={rTone}
              value={r.rMultiple !== null ? `${r.rMultiple >= 0 ? "+" : ""}${r.rMultiple.toFixed(2)}R` : "—"} />
            <RowField label="Retorno" tone={retTone}
              value={r.returnPct !== null ? `${r.returnPct >= 0 ? "+" : ""}${r.returnPct.toFixed(1)}%` : "—"} />
            <RowField label="P&L real" tone={r.pnl_dollars > 0 ? "ok" : r.pnl_dollars < 0 ? "fail" : ""}
              value={
                r.pnl_dollars !== null && r.pnl_dollars !== undefined
                  ? `${formatPnlDollars(r.pnl_dollars)}${r.stake_dollars ? ` (apostado ${formatMoney(r.stake_dollars)})` : ""}`
                  : "—"
              } />
            <RowField label="Tiempo"
              value={r.timeToResolve !== null
                ? (r.timeToResolve < 24 ? `${r.timeToResolve.toFixed(1)}h` : `${(r.timeToResolve / 24).toFixed(1)}d`)
                : "—"} />
            <RowField label="Resultado" tone={isWin ? "ok" : "fail"} value={
              <span className={isWin ? "result-badge result-win" : "result-badge result-loss"}>
                {isWin ? "✅ GANADA" : "❌ PERDIDA"}
              </span>
            } />
          </>
        );
      }}
      />
    </>
  );
}

// NUEVO: retorno simulado por señal de clima resuelta — mismo cálculo que
// weatherReturnPct() en api/data/route.js (no comparten código porque uno
// corre en el servidor y este en el cliente, mismo patrón que
// CATEGORY_RULES/categorize más arriba). Comprar "SI" a market_price:
// si resuelve 'yes' se cobra $1 (retorno = 1/precio - 1), si resuelve
// 'no' se pierde toda la apuesta (-100%). outcome='stop' (06/09/2026):
// salida anticipada por stop-loss, retorno real contra exit_price en vez
// de -100 fijo -- ver mismo comentario en route.js.
function weatherReturnPct(row) {
  if (!row.outcome || !row.market_price || row.market_price <= 0) return null;
  if (row.outcome === "yes") return ((1 - row.market_price) / row.market_price) * 100;
  if (row.outcome === "stop") {
    if (row.exit_price === null || row.exit_price === undefined) return -100;
    return ((row.exit_price - row.market_price) / row.market_price) * 100;
  }
  return -100;
}

function WeatherOpenTable({ rows }) {
  return (
    <RowCarousel
      items={rows}
      keyExtractor={(r) => r.id}
      emptyMessage="Sin señales de clima abiertas ahora mismo."
      renderFields={(r) => (
        <>
          <RowField label="Mercado" value={r.question?.length > 60 ? `${r.question.slice(0, 60)}…` : r.question} />
          <RowField label="Estación" value={r.station_icao || "—"} />
          <RowField label="Mi prob." value={r.my_prob !== null && r.my_prob !== undefined ? `${(r.my_prob * 100).toFixed(1)}%` : "—"} />
          <RowField label="Precio mkt" value={r.market_price !== null && r.market_price !== undefined ? `$${r.market_price.toFixed(3)}` : "—"} />
          <RowField label="EV" tone={r.ev >= 0 ? "ok" : "fail"}
            value={r.ev !== null && r.ev !== undefined ? `${r.ev >= 0 ? "+" : ""}${(r.ev * 100).toFixed(1)}%` : "—"} />
          <RowField label="Enviada" value={parseTs(r.ts_signaled).toLocaleString()} />
        </>
      )}
    />
  );
}

// CAMBIADO (05/09/2026): mismo patrón de carrusel que el resto — ver
// comentario de WeatherOpenTable arriba.
function WeatherResolvedTable({ rows }) {
  if (!rows || rows.length === 0) {
    return <p className="empty">Todavía no hay señales de clima resueltas.</p>;
  }
  return (
    <RowCarousel
      items={rows}
      keyExtractor={(r) => r.id}
      emptyMessage="Todavía no hay señales de clima resueltas."
      renderFields={(r) => {
        const ret = weatherReturnPct(r);
        const isWin = r.outcome === "yes";
        const isStop = r.outcome === "stop";
        const badgeClass = isWin ? "result-win" : isStop ? "result-stop" : "result-loss";
        const badgeText = isWin ? "✅ SI OCURRIÓ" : isStop ? "🛑 STOP-LOSS" : "❌ NO OCURRIÓ";
        return (
          <>
            <RowField label="Mercado" value={r.question?.length > 60 ? `${r.question.slice(0, 60)}…` : r.question} />
            <RowField label="Mi prob." value={r.my_prob !== null && r.my_prob !== undefined ? `${(r.my_prob * 100).toFixed(1)}%` : "—"} />
            <RowField label="Precio mkt" value={r.market_price !== null && r.market_price !== undefined ? `$${r.market_price.toFixed(3)}` : "—"} />
            <RowField label="Retorno" tone={ret !== null ? (ret >= 0 ? "ok" : "fail") : ""}
              value={ret !== null ? `${ret >= 0 ? "+" : ""}${ret.toFixed(0)}%` : "—"} />
            <RowField label="P&L real" tone={r.pnl_dollars > 0 ? "ok" : r.pnl_dollars < 0 ? "fail" : ""}
              value={
                r.pnl_dollars !== null && r.pnl_dollars !== undefined
                  ? `${formatPnlDollars(r.pnl_dollars)}${r.stake_dollars ? ` (apostado ${formatMoney(r.stake_dollars)})` : ""}`
                  : "—"
              } />
            <RowField label="Resultado" tone={isWin ? "ok" : "fail"} value={
              <span className={`result-badge ${badgeClass}`}>{badgeText}</span>
            } />
            <RowField label="Resuelta" value={r.ts_resolved ? parseTs(r.ts_resolved).toLocaleString() : "—"} />
          </>
        );
      }}
    />
  );
}

function WeatherTab({ data }) {
  const [selectedWindow, setSelectedWindow] = useState("historico");
  const byWindow = data.weather_by_window || [];
  const selectedWin = byWindow.find((w) => w.window === selectedWindow) || byWindow[0];
  return (
    <>
      <PlainSummary halted={false} stats={data.weather_stats} label="clima" />
      <WindowSelect byWindow={byWindow} value={selectedWindow} onChange={setSelectedWindow} />
      <PerformanceCard title={`Performance — Clima (señales resueltas${selectedWin ? `, ${selectedWin.label}` : ""})`}
        subtitle={'Simulando comprar "SI" al precio de mercado del momento de la señal, $1 nocional por operación.'}
        emptyMessage="Sin señales de clima resueltas todavía — las métricas aparecen cuando el mercado cierre y se pueda comparar con el resultado real."
        statCards={buildWeatherStatCards(selectedWin ? selectedWin.stats : data.weather_stats)} />
      <CalibrationCard title="Calibración — Clima"
        subtitle="Agrupa las señales por el % de probabilidad que les calculó el modelo, y compara contra cuántas veces resolvió 'sí' de verdad ese rango. Si el modelo estuviera bien calibrado, las dos columnas deberían quedar parecidas."
        emptyMessage="Todavía no hay suficientes señales de clima con resultado real (sí/no) para calibrar — los stop-loss no cuentan acá porque no sabemos si el bucket elegido hubiera resuelto 'sí' o 'no' en la realidad."
        calibration={selectedWin ? selectedWin.calibration : data.weather_calibration} />
      <EquityCard title="Equity — Clima"
        subtitle="Evolución del capital simulado de este módulo a lo largo del tiempo (arranca en $20)."
        points={data.equity_weather} />
      <div className="card">
        <h2>Señales abiertas ({data.weather_open?.length || 0})</h2>
        <p className="card-subtitle">Buckets de temperatura que el bot encontró con ventaja y todavía no se resolvieron.</p>
        <WeatherOpenTable rows={data.weather_open} />
      </div>
      <div className="card">
        <h2>Historial reciente</h2>
        <WeatherResolvedTable rows={data.weather_resolved} />
      </div>
      <Glossary />
    </>
  );
}

// NUEVO (04/09/2026): mismo patrón que Clima -- mlb_signal_engine.py es el
// primer draft, todavía sin señales resueltas para calibrar HOME_FIELD_EDGE
// ni PITCHER_ERA_SCALE (ver AUDITORÍA en config.py). Este tab existe para
// poder ir revisando a ojo lo que el motor manda antes de confiar en él.
// outcome='stop' (06/09/2026): mismo agregado que weatherReturnPct arriba.
function mlbReturnPct(row) {
  if (!row.outcome || row.outcome === "void" || !row.market_price || row.market_price <= 0) return null;
  if (row.outcome === "win") return ((1 - row.market_price) / row.market_price) * 100;
  if (row.outcome === "stop") {
    if (row.exit_price === null || row.exit_price === undefined) return -100;
    return ((row.exit_price - row.market_price) / row.market_price) * 100;
  }
  return -100;
}

// CAMBIADO (05/09/2026): de tabla con scroll horizontal a carrusel de
// tarjetas — mismo patrón que Polymarket/Cripto/Clima (ver comentario de
// WeatherOpenTable arriba).
function MlbOpenTable({ rows }) {
  return (
    <RowCarousel
      items={rows}
      keyExtractor={(r) => r.id}
      emptyMessage="Sin señales de MLB abiertas ahora mismo."
      renderFields={(r) => (
        <>
          <RowField label="Partido" value={`${r.away_team} @ ${r.home_team}`} />
          <RowField label="Lado" value={r.direction === "YES" ? r.home_team : r.away_team} />
          <RowField label="Mi prob." value={r.my_prob !== null && r.my_prob !== undefined ? `${(r.my_prob * 100).toFixed(1)}%` : "—"} />
          <RowField label="Precio mkt" value={r.market_price !== null && r.market_price !== undefined ? `$${r.market_price.toFixed(3)}` : "—"} />
          <RowField label="EV" tone={r.ev >= 0 ? "ok" : "fail"}
            value={r.ev !== null && r.ev !== undefined ? `${r.ev >= 0 ? "+" : ""}${(r.ev * 100).toFixed(1)}%` : "—"} />
          <RowField label="Confianza" value={r.confidence !== null && r.confidence !== undefined ? `${r.confidence}/5` : "—"} />
          <RowField label="Enviada" value={parseTs(r.ts_signaled).toLocaleString()} />
        </>
      )}
    />
  );
}

// CAMBIADO (05/09/2026): mismo patrón de carrusel que el resto — ver
// comentario de WeatherOpenTable arriba.
function MlbResolvedTable({ rows }) {
  if (!rows || rows.length === 0) {
    return <p className="empty">Todavía no hay señales de MLB resueltas.</p>;
  }
  return (
    <RowCarousel
      items={rows}
      keyExtractor={(r) => r.id}
      emptyMessage="Todavía no hay señales de MLB resueltas."
      renderFields={(r) => {
        const ret = mlbReturnPct(r);
        const sideTeam = r.direction === "YES" ? r.home_team : r.away_team;
        const isWin = r.outcome === "win";
        const isStop = r.outcome === "stop";
        // FIX (07/09/2026): faltaba el caso "void" (partido cancelado sin
        // jugarse, ver run_mlb_track_results en app.py) -- antes de esto
        // caía en el badge de "❌ PERDIÓ", que no es lo que pasó.
        const isVoid = r.outcome === "void";
        const badgeClass = isWin ? "result-win" : isStop ? "result-stop" : isVoid ? "result-stop" : "result-loss";
        const badgeText = isWin ? `✅ GANÓ (${sideTeam})` : isStop ? `🛑 STOP-LOSS (${sideTeam})`
          : isVoid ? "⚪ PARTIDO CANCELADO" : `❌ PERDIÓ (${sideTeam})`;
        return (
          <>
            <RowField label="Partido" value={`${r.away_team} @ ${r.home_team}`} />
            <RowField label="Lado" value={sideTeam} />
            <RowField label="Mi prob." value={r.my_prob !== null && r.my_prob !== undefined ? `${(r.my_prob * 100).toFixed(1)}%` : "—"} />
            <RowField label="Precio mkt" value={r.market_price !== null && r.market_price !== undefined ? `$${r.market_price.toFixed(3)}` : "—"} />
            <RowField label="Retorno" tone={ret !== null ? (ret >= 0 ? "ok" : "fail") : ""}
              value={ret !== null ? `${ret >= 0 ? "+" : ""}${ret.toFixed(0)}%` : "—"} />
            <RowField label="P&L real" tone={r.pnl_dollars > 0 ? "ok" : r.pnl_dollars < 0 ? "fail" : ""}
              value={
                r.pnl_dollars !== null && r.pnl_dollars !== undefined
                  ? `${formatPnlDollars(r.pnl_dollars)}${r.stake_dollars ? ` (apostado ${formatMoney(r.stake_dollars)})` : ""}`
                  : "—"
              } />
            <RowField label="Resultado" tone={isWin ? "ok" : "fail"} value={
              <span className={`result-badge ${badgeClass}`}>{badgeText}</span>
            } />
            <RowField label="Resuelta" value={r.ts_resolved ? parseTs(r.ts_resolved).toLocaleString() : "—"} />
          </>
        );
      }}
    />
  );
}

// NUEVO (07/09/2026): tarjeta de calibración -- responde "cuando el modelo
// dice que algo tiene 65% de probabilidad, ¿de verdad pasa cerca del 65%
// de las veces?". Es distinto de win rate/retorno: esos miden si ganaste
// plata, esto mide si el número de probabilidad en sí es honesto. Pensada
// para reusarse con cualquier motor que guarde "my_prob" (MLB y, desde
// 08/09/2026, también Clima -- mismo cálculo que weather_calibration_summary()
// en supabase_db.py, ahora conectado vía computeWeatherCalibration() en
// route.js).
function CalibrationCard({ title, subtitle, calibration, emptyMessage }) {
  if (!calibration || calibration.n === 0) {
    return (
      <div className="card">
        <h2>{title}</h2>
        <p className="empty">{emptyMessage}</p>
      </div>
    );
  }
  return (
    <div className="card">
      <h2>{title}</h2>
      {subtitle && <p className="card-subtitle">{subtitle}</p>}
      <div className="calibration-table">
        <div className="calibration-row calibration-head">
          <span>Probabilidad del modelo</span>
          <span>Señales</span>
          <span>Pasó de verdad</span>
        </div>
        {calibration.buckets.map((b) => {
          const gapPts = (b.actual_freq - b.avg_predicted) * 100;
          // Más de 15 puntos de diferencia entre lo que el modelo dijo y lo
          // que pasó en la práctica = desviación que vale la pena mirar,
          // no ruido de pocas muestras (con n chico cualquier bucket puede
          // salirse un poco por azar).
          const relevant = Math.abs(gapPts) > 15 && b.n >= 5;
          return (
            <div className={`calibration-row${b.capped ? " calibration-row-capped" : ""}`} key={b.range}>
              <span>
                {b.range}
                {/* AUDITORÍA (13/09/2026): estas filas no son una probabilidad
                    orgánica del modelo, son señales topeadas por el clip (ver
                    computeMlbCalibration en route.js) -- el aviso evita que se
                    lean como si el modelo hubiera "dicho" un 60% real. */}
                {b.capped && <span className="calibration-capped-note"> — no comparable con un bucket normal</span>}
              </span>
              <span>{b.n}</span>
              <span className={relevant ? (gapPts < 0 ? "fail" : "ok") : ""}>
                {(b.actual_freq * 100).toFixed(0)}%
                {relevant && (
                  <span className="calibration-gap"> ({gapPts > 0 ? "+" : ""}{gapPts.toFixed(0)} pts vs. lo que dijo)</span>
                )}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}

// Rango de fechas legible en español (ej. "9 sept 2026 – 12 sept 2026")
// para un grupo de model_version, a partir de first_seen/last_seen que ya
// vienen calculados por groupMlbByVersion() en route.js.
function formatVersionRangeEs(firstSeen, lastSeen) {
  const fmt = (iso) => iso && new Date(iso).toLocaleDateString("es-ES", { day: "numeric", month: "short", year: "numeric" });
  const start = fmt(firstSeen);
  const end = fmt(lastSeen);
  if (!start) return null;
  return start === end ? start : `${start} – ${end}`;
}

// Una versión del modelo se considera "activa" si tiene al menos una señal
// resuelta en los últimos ACTIVE_VERSION_DAYS días -- se usa para no listar
// para siempre, en el selector, versiones viejas que ya nadie va a mirar
// (ver AUDITORÍA 14/09/2026 más abajo).
const ACTIVE_VERSION_DAYS = 3;
function isVersionActive(v) {
  if (!v || !v.last_seen) return false;
  return (Date.now() - new Date(v.last_seen).getTime()) < ACTIVE_VERSION_DAYS * 86400000;
}

// AUDITORÍA (14/09/2026): antes, cada versión del modelo agregaba un par
// fijo de tarjetas Performance/Calibración al tab de MLB (además del par
// "todas, histórico") -- con 3+ versiones acumuladas el módulo se volvía
// carrusel de scroll larguísimo, la mayoría repitiendo casi la misma
// info. Reemplazado por un selector: se ve un solo par de tarjetas a la
// vez (histórico o una versión puntual), y las versiones sin señales
// resueltas en los últimos ACTIVE_VERSION_DAYS días quedan ocultas del
// selector por defecto (con un toggle para traerlas de vuelta) en vez de
// desaparecer -- no se pierde nada, solo no ocupa espacio hasta que se pide.
function MlbTab({ data }) {
  const byVersion = data.mlb_by_version || [];
  const activeVersions = byVersion.filter(isVersionActive);
  // Si ninguna versión califica como "activa" (ej. históricos muy viejos
  // sin actividad reciente), no tiene sentido ocultar todo -- se arranca
  // mostrando el desglose completo para no dejar el selector vacío.
  const [showAllVersions, setShowAllVersions] = useState(activeVersions.length === 0);
  const visibleVersions = showAllVersions ? byVersion : activeVersions;
  const hiddenCount = byVersion.length - visibleVersions.length;

  const [selectedVersion, setSelectedVersion] = useState("all");
  const [selectedWindow, setSelectedWindow] = useState("historico");
  const mlbByWindow = data.mlb_by_window || [];
  const selectedWin = mlbByWindow.find((w) => w.window === selectedWindow) || mlbByWindow[0];
  useEffect(() => {
    if (selectedVersion !== "all" && !visibleVersions.some((v) => v.model_version === selectedVersion)) {
      setSelectedVersion("all");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [showAllVersions]);

  const versionLabel = (v) => (v.is_legacy ? "legacy (pre-versionado)" : `versión ${v.model_version}`);
  const selected = selectedVersion === "all" ? null : byVersion.find((v) => v.model_version === selectedVersion);
  const totalN = byVersion.reduce((sum, v) => sum + v.n, 0) || data.mlb_stats?.n || 0;

  return (
    <>
      <PlainSummary halted={false} stats={data.mlb_stats} label="MLB" />

      {byVersion.length > 0 && (
        <div className="version-select-row">
          <label className="version-select-label">
            Versión del modelo
            <select
              className="version-select"
              value={selectedVersion}
              onChange={(e) => setSelectedVersion(e.target.value)}
            >
              <option value="all">Todas (histórico) — {totalN} señal{totalN === 1 ? "" : "es"}</option>
              {visibleVersions.map((v) => (
                <option key={v.model_version} value={v.model_version}>
                  {versionLabel(v)} — {v.n} señal{v.n === 1 ? "" : "es"}
                </option>
              ))}
            </select>
          </label>
          {hiddenCount > 0 && !showAllVersions && (
            <button className="link-toggle" onClick={() => setShowAllVersions(true)}>
              + mostrar {hiddenCount} versión{hiddenCount === 1 ? "" : "es"} sin señales en los últimos {ACTIVE_VERSION_DAYS} días
            </button>
          )}
          {showAllVersions && activeVersions.length > 0 && activeVersions.length < byVersion.length && (
            <button className="link-toggle" onClick={() => setShowAllVersions(false)}>
              − ocultar versiones inactivas
            </button>
          )}
        </div>
      )}

      {selected ? (
        <>
          <PerformanceCard title={`Performance — MLB (${versionLabel(selected)})`}
            subtitle={`${selected.n} señal${selected.n === 1 ? "" : "es"} resuelta${selected.n === 1 ? "" : "s"}${formatVersionRangeEs(selected.first_seen, selected.last_seen) ? ` — ${formatVersionRangeEs(selected.first_seen, selected.last_seen)}` : ""}.`}
            emptyMessage="Sin señales de MLB resueltas en esta versión."
            statCards={buildMlbStatCards(selected.stats)} />
          <CalibrationCard title={`Calibración — MLB (${versionLabel(selected)})`}
            subtitle="Mismo cálculo que el histórico general, solo con señales generadas con esta configuración del modelo."
            emptyMessage="Sin señales suficientes en esta versión para calibrar."
            calibration={selected.calibration} />
        </>
      ) : (
        <>
          <WindowSelect byWindow={mlbByWindow} value={selectedWindow} onChange={setSelectedWindow} />
          <PerformanceCard title={`Performance — MLB (todas las versiones${selectedWin ? `, ${selectedWin.label}` : ", histórico"})`}
            subtitle="Simulando apostar $1 nocional al equipo/lado que eligió el modelo, al precio de mercado del momento de la señal. Incluye todas las versiones del modelo — elegí una versión puntual arriba para desglosar."
            emptyMessage="Sin señales de MLB resueltas todavía — las métricas aparecen cuando el partido termine y se pueda comparar con el resultado real."
            statCards={buildMlbStatCards(selectedWin ? selectedWin.stats : data.mlb_stats)} />
          <CalibrationCard title={`Calibración — MLB (todas las versiones${selectedWin ? `, ${selectedWin.label}` : ", histórico"})`}
            subtitle="Agrupa las señales por el % de probabilidad que les calculó el modelo, y compara contra cuántas veces ganó de verdad ese rango. Si el modelo estuviera bien calibrado, las dos columnas deberían quedar parecidas."
            emptyMessage="Todavía no hay suficientes señales de MLB con resultado real (ganó/perdió) para calibrar — los stop-loss y partidos cancelados no cuentan acá porque no sabemos si el lado elegido hubiera ganado."
            calibration={selectedWin ? selectedWin.calibration : data.mlb_calibration} />
        </>
      )}

      <EquityCard title="Equity — MLB"
        subtitle="Evolución del capital simulado de este módulo a lo largo del tiempo (arranca en $20)."
        points={data.equity_mlb} />

      <div className="card">
        <h2>Señales abiertas ({data.mlb_open?.length || 0})</h2>
        <p className="card-subtitle">Partidos de hoy donde el modelo (log5 + localía + pitchers probables) encontró ventaja contra el precio de Polymarket.</p>
        <MlbOpenTable rows={data.mlb_open} />
      </div>
      <div className="card">
        <h2>Historial reciente</h2>
        <MlbResolvedTable rows={data.mlb_resolved} />
      </div>
      <Glossary />
    </>
  );
}

function Glossary() {
  return (
    <details className="glossary card">
      <summary>¿Qué significan estos términos?</summary>
      <dl className="glossary-list">
        {GLOSSARY.map(([term, def]) => (
          <div key={term} className="glossary-item">
            <dt>{term}</dt>
            <dd>{def}</dd>
          </div>
        ))}
      </dl>
    </details>
  );
}

// NUEVO: carrusel horizontal para las tarjetas de indicadores. Antes era
// una grilla que en mobile terminaba siendo una lista vertical larga —
// se vuelve incómodo apenas se agregan más símbolos en SYMBOLS (.env).
// Es scroll nativo con snap (sin librerías). Cada tarjeta ocupa el 100%
// del ancho disponible (mobile y escritorio) para que se vea siempre
// completa y no cortada por la tarjeta vecina asomando al costado;
// las flechas y los puntos de abajo son la forma de moverse entre ellas.
function IndicatorCarousel({ symbols, indicatorsBySymbol }) {
  const { containerRef, active, handleScroll, goTo } = useCarouselNav();
  return (
    <div className="indicator-carousel">
      <div className="indicator-carousel-track" ref={containerRef} onScroll={handleScroll}>
        {symbols.map((symbol) => (
          <IndicatorCard key={symbol} symbol={symbol} snapshot={indicatorsBySymbol[symbol]} />
        ))}
      </div>
      <CarouselNav count={symbols.length} active={active} goTo={goTo} />
    </div>
  );
}

function CriptoTab({ data }) {
  const [selectedWindow, setSelectedWindow] = useState("historico");
  const byWindow = data.crypto_by_window || [];
  const selectedWin = byWindow.find((w) => w.window === selectedWindow) || byWindow[0];
  const indicatorsBySymbol = Object.fromEntries((data.indicators || []).map((s) => [s.symbol, s]));
  // Símbolos a mostrar: unión de lo configurado (inferido de los snapshots
  // recibidos) y lo que aparece en la bitácora, así no queda un símbolo
  // fuera solo porque nunca tuvo señal de trading.
  const symbols = Array.from(
    new Set([...(data.indicators || []).map((s) => s.symbol), ...data.decisions.map((d) => d.symbol)])
  );
  const staleSymbols = symbols.filter((s) => {
    const f = freshnessState(indicatorsBySymbol[s]?.ts);
    return f.tone === "warn" || f.tone === "fail";
  });
  return (
    <>
      <PlainSummary halted={data.halted} haltReason={data.halt_reason} stats={data.stats} label="cripto" />
      <div className="card">
        <h2>Indicadores en vivo</h2>
        <p className="card-subtitle">Cómo está el mercado ahora mismo para cada símbolo que sigue el bot — no implica que vaya a operar.</p>
        {staleSymbols.length > 0 && (
          <div className="stale-banner">
            ⚠ {staleSymbols.join(", ")} no se {staleSymbols.length > 1 ? "actualizan" : "actualiza"} desde hace rato — puede que el cron externo no esté corriendo.
          </div>
        )}
        {symbols.length > 0 ? (
          <IndicatorCarousel symbols={symbols} indicatorsBySymbol={indicatorsBySymbol} />
        ) : (
          <p className="empty">
            Esperando el primer ciclo exitoso — las tarjetas aparecen solas apenas se guarde el primer snapshot.
          </p>
        )}
      </div>
      <WindowSelect byWindow={byWindow} value={selectedWindow} onChange={setSelectedWindow} />
      <PerformanceCard title={`Performance — Cripto (trades cerrados${selectedWin ? `, ${selectedWin.label}` : ""})`}
        emptyMessage="Sin trades cerrados todavía en esta ventana — las métricas aparecen cuando haya resultados reales."
        statCards={buildCryptoStatCards(selectedWin ? selectedWin.stats : data.stats, true)} />
      <div className="card">
        <h2>Performance por confianza</h2>
        <p className="card-subtitle">No es una probabilidad calculada (Cripto no arma una) — es la confianza 1-5 que le puso el motor a cada trade, agrupada para ver si un número más alto de verdad predice mejor resultado. La columna "confidence" recién se empezó a guardar — va a tardar en llenarse.</p>
        <DimensionTable byDimension={data.crypto_stats_by_confidence} dimensionLabel="Confianza"
          emptyMessage="Todavía no hay trades cerrados con confianza registrada — la columna es nueva, se llena con los próximos cierres." />
      </div>
      <div className="card">
        <h2>Posiciones abiertas</h2>
        <p className="card-subtitle">Operaciones en modo papel que el bot ya "abrió" y todavía no llegaron a su target ni a su stop.</p>
        <CryptoOpenTable rows={data.crypto_open} />
      </div>
      <div className="card">
        <h2>Historial reciente</h2>
        <p className="card-subtitle">Los últimos trades ya cerrados (ganaron, perdieron o tocaron stop), con el monto arriesgado y el P&L real.</p>
        <CryptoResolvedTable rows={data.crypto_resolved} />
      </div>
      <EquityCard title="Equity — Cripto"
        subtitle="Evolución del capital simulado de este módulo a lo largo del tiempo (arranca en $20)."
        points={data.equity}
        riskContext={data.equity_crypto_drawdown} />
      <div className="card">
        <h2>Bitácora de decisiones</h2>
        <p className="card-subtitle">Cada vez que el bot detecta una señal, queda registrado acá qué decidió hacer con ella.</p>
        <RowCarousel
          items={data.decisions}
          keyExtractor={(d) => d.id}
          emptyMessage="Todavía no hay decisiones registradas."
          maxDots={8}
          renderFields={(d) => (
            <>
              <RowField label="Fecha" value={parseTs(d.ts).toLocaleString()} />
              <RowField label="Símbolo" value={d.symbol} />
              <RowField label="Señal" value={d.signal_type || "—"} />
              <RowField label="Dirección" value={directionLabel(d.direction)} />
              <RowField label="Confianza" value={d.confidence ? "★".repeat(d.confidence) : "—"} />
              <RowField label="Riesgo" value={d.risk_pass ? "OK" : "Bloqueada"} tone={d.risk_pass ? "ok" : "fail"} />
              <RowField label="Decisión" value={decisionLabel(d.decision)} tone={`decision-${d.decision}`} />
              <RiskChecklist detail={d.risk_detail} />
            </>
          )}
        />
      </div>
      <Glossary />
    </>
  );
}

// NUEVO (28/09/2026, pedido del usuario): mismo selector de ventana de
// tiempo que usa PolymarketTab, reutilizado en Cripto, MLB y Clima
// (ver computeByWindow en api/data/route.js).
function WindowSelect({ byWindow, value, onChange }) {
  if (!byWindow || byWindow.length === 0) return null;
  return (
    <div className="version-select-row">
      <label className="version-select-label">
        Ventana de tiempo
        <select className="version-select" value={value} onChange={(e) => onChange(e.target.value)}>
          {byWindow.map((w) => (
            <option key={w.window} value={w.window}>
              {w.label} — {w.n} {w.n === 1 ? "registro" : "registros"}
            </option>
          ))}
        </select>
      </label>
    </div>
  );
}

// AUDITORÍA (27/09/2026, pedido del usuario): antes esta tarjeta mostraba
// siempre las últimas 200 señales resueltas (tope fijo del código) -- el
// "200" nunca cambiaba aunque el contenido de atrás sí rotara con el
// tiempo, dando la impresión de que el módulo estaba congelado. Reemplazado
// por un selector de ventana (mismo patrón que el selector de versión de
// MLB, ver MlbTab/groupMlbByVersion) con datos reales de
// polymarket_by_window (ver computePolymarketStatsByWindow en
// api/data/route.js).
function PolymarketTab({ data }) {
  const excluded = data.polymarket_excluded_categories || [];
  const byWindow = data.polymarket_by_window || [];
  const [selectedWindow, setSelectedWindow] = useState("historico");
  const selected = byWindow.find((w) => w.window === selectedWindow) || byWindow[0];

  return (
    <>
      {/* FIX (07/10/2026): antes el resumen de arriba usaba siempre
          data.polymarket_stats (total histórico) y no cambiaba al elegir
          otra ventana de tiempo, así que decía una cosa arriba y otra
          en las tarjetas de abajo. Ahora sigue la ventana elegida. */}
      <PlainSummary halted={false} stats={selected?.stats || data.polymarket_stats} label="Polymarket"
        windowLabel={selected?.label} />
      {byWindow.length > 0 && (
        <div className="version-select-row">
          <label className="version-select-label">
            Ventana de tiempo
            <select
              className="version-select"
              value={selectedWindow}
              onChange={(e) => setSelectedWindow(e.target.value)}
            >
              {byWindow.map((w) => (
                <option key={w.window} value={w.window}>
                  {w.label} — {w.n} señal{w.n === 1 ? "" : "es"}
                </option>
              ))}
            </select>
          </label>
        </div>
      )}
      <PerformanceCard title={`Performance — Polymarket (${selected?.label || "sin categorías excluidas"})`}
        subtitle="Retorno comparando precio de entrada contra precio de salida (target o stop); expectancy en R-múltiplos sobre el riesgo inicial."
        emptyMessage="Sin señales resueltas todavía en esta ventana — las métricas aparecen cuando el motor encuentre y cierre alguna."
        statCards={buildPolymarketStatCards(selected?.stats)} />
      {excluded.length > 0 && (
        <p className="card-subtitle">
          Excluidas del indicador de arriba por bajo desempeño: {excluded.join(", ")}.{" "}
          {selected?.stats_all_categories?.n > 0 && (
            <>Con esas categorías incluidas, el win rate real es {selected.stats_all_categories.win_rate.toFixed(1)}%
            {" "}sobre {selected.stats_all_categories.n} señales (misma ventana).</>
          )}
        </p>
      )}
      <div className="card">
        <h2>Performance por categoría</h2>
        <p className="card-subtitle">Categorías activas (no excluidas del filtro). Las excluidas quedan ocultas por defecto — hay un botón para mostrarlas si hace falta compararlas.</p>
        <PolymarketCategoryTable byCategory={data.polymarket_stats_by_category} excludedCategories={excluded} />
      </div>
      <div className="card">
        <h2>Performance por confianza</h2>
        <p className="card-subtitle">Tampoco hay una probabilidad calculada acá (ver Calibración — Clima para el motivo) — es la confianza 1-5 que le puso el motor a cada señal, para ver si un número más alto de verdad predice mejor resultado. Mismas categorías excluidas del filtro de arriba.</p>
        <DimensionTable byDimension={data.polymarket_stats_by_confidence} dimensionLabel="Confianza"
          emptyMessage="Todavía no hay señales resueltas con confianza registrada para desglosar." />
      </div>
      <EquityCard title="Equity — Polymarket"
        subtitle="Evolución del capital simulado de este módulo a lo largo del tiempo (arranca en $20)."
        points={data.equity_polymarket} />
      <div className="card">
        <h2>Señales abiertas ({data.polymarket_open?.length || 0})</h2>
        <p className="card-subtitle">Mercados de predicción que el bot encontró y todavía no se resolvieron.</p>
        <PolymarketOpenTable rows={data.polymarket_open} excludedCategories={excluded} />
      </div>
      <div className="card">
        <h2>Historial reciente</h2>
        <PolymarketResolvedTable rows={data.polymarket_resolved} excludedCategories={excluded} />
      </div>
      <Glossary />
    </>
  );
}

// Nombres técnicos de failed_sections (ver api/data/route.js) traducidos
// a algo legible para el banner.
const SECTION_LABELS = {
  // FIX: estas 4 antes tumbaban todo el panel con un error genérico si
  // fallaban (ver el comentario junto a namedResults en api/data/route.js)
  // — ahora degradan igual que el resto, así que necesitan su label acá.
  equity: "historial de equity (cripto)",
  equity_weather: "historial de equity (clima)",
  equity_polymarket: "historial de equity (Polymarket)",
  equity_mlb: "historial de equity (MLB)",
  decisions: "bitácora de decisiones",
  bot_state: "estado del bot",
  pending: "decisiones pendientes",
  crypto_open: "posiciones cripto abiertas",
  crypto_stats: "estadísticas de cripto",
  polymarket_open: "señales de Polymarket abiertas",
  polymarket_resolved: "historial de Polymarket",
  indicators: "indicadores técnicos",
  weather_open: "señales de clima abiertas",
  weather_resolved: "historial de clima",
  mlb_open: "señales de MLB abiertas",
  mlb_resolved: "historial de MLB",
};

export default function Dashboard() {
  const [data, setData] = useState(null);
  // Error solo de la carga MÁS RECIENTE — si ya había datos de una carga
  // anterior exitosa, un fallo transitorio (timeout, blip de red) ya no
  // borra la pantalla entera; se sigue mostrando el último dato bueno
  // con un aviso de que está desactualizado, en vez de perderlo.
  const [error, setError] = useState("");
  const [tab, setTab] = useState("cripto");
  
  async function load() {
    try {
      const res = await fetch("/api/data", { cache: "no-store" });
      const json = await res.json();
      if (!res.ok) throw new Error(json.error || "No se pudo cargar el panel");
      setData(json);
      setError("");
    } catch (e) {
      setError(e.message);
    }
  }
  
  useEffect(() => {
    load();
    // FIX: antes el setInterval de 15s corría siempre, aunque la pestaña
    // estuviera en background — cada pestaña abierta y olvidada seguía
    // pegándole a /api/data (y de ahí a 11 queries en Supabase) cada 15s
    // sin que nadie la estuviera mirando. Se pausa con
    // document.visibilityState y se relanza (con una carga inmediata, para
    // no esperar hasta el próximo tick de 15s) al volver a la pestaña.
    let id = setInterval(load, 15000);
    function handleVisibility() {
      if (document.visibilityState === "hidden") {
        clearInterval(id);
      } else {
        load();
        id = setInterval(load, 15000);
      }
    }
    document.addEventListener("visibilitychange", handleVisibility);
    return () => {
      clearInterval(id);
      document.removeEventListener("visibilitychange", handleVisibility);
    };
  }, []);
  
  // Sin datos todavía (primera carga) y ya falló: ahí sí no hay nada que
  // mostrar más que el error.
  if (error && !data) {
    return (
      <div className="wrap">
        <p className="error">{error}</p>
      </div>
    );
  }
  
  if (!data) {
    return (
      <div className="wrap">
        <p className="label">Cargando…</p>
      </div>
    );
  }
  
  const failedLabels = (data.failed_sections || []).map((s) => SECTION_LABELS[s] || s);
  
  return (
    <div className="wrap">
      <div className="header">
        <div>
          <h1>Trader IA 24/7</h1>
          <p className="header-subtitle">Panel de control del bot — operaciones en cripto y mercados de predicción</p>
        </div>
        <span className={`status ${data.halted ? "halted" : "online"}`}>
          {data.halted ? `Detenido — ${data.halt_reason}` : "Sistema en línea"}
        </span>
      </div>
      {error && (
        <div className="pending-banner">
          Última actualización falló ({error}) — mostrando el último dato disponible.
        </div>
      )}
      {failedLabels.length > 0 && (
        <div className="pending-banner">
          No se pudo cargar: {failedLabels.join(", ")}. Esas secciones pueden verse vacías o desactualizadas.
        </div>
      )}
      {data.pending.length > 0 && (
        <div className="pending-banner">
          Esperando tu respuesta en Telegram para: {data.pending.map((p) => {
            const minutesAgo = p.ts ? Math.round((Date.now() - parseTs(p.ts).getTime()) / 60000) : null;
            return minutesAgo !== null ? `${p.symbol} (llegó hace ${minutesAgo} min)` : p.symbol;
          }).join(", ")}
        </div>
      )}
      <Tabs active={tab} onChange={setTab} />
      {tab === "cripto" && <CriptoTab data={data} />}
      {tab === "polymarket" && <PolymarketTab data={data} />}
      {DASHBOARD_SHOW_WEATHER_TAB && tab === "clima" && <WeatherTab data={data} />}
      {tab === "mlb" && <MlbTab data={data} />}
    </div>
  );
}
