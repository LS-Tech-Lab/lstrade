"use client";

import { Fragment, useEffect, useId, useRef, useState } from "react";

// ────────────────────────────────────────────────────────────────────
// Diccionario en español simple. Centraliza las explicaciones de los
// términos técnicos (RSI, expectancy, profit factor, etc.) para que no
// queden regadas por todo el archivo, y para que alguien sin experiencia
// en trading pueda entender cada número sin tener que buscarlo aparte.
// ────────────────────────────────────────────────────────────────────

// ── Utilidades de presentación compartidas ──────────────────────────
// Un solo locale para fechas/horas (antes se mezclaba el del navegador con
// "es-ES"/"en-US" según la pantalla).
export const APP_LOCALE = "es-ES";
export function formatDateTime(d) {
  if (!d || Number.isNaN(d.getTime())) return "—";
  return d.toLocaleString(APP_LOCALE, { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
}
export function formatTime(d) {
  if (!d || Number.isNaN(d.getTime())) return "—";
  return d.toLocaleTimeString(APP_LOCALE, { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

// Iconos SVG (estilo Lucide, 24x24, trazo) en lugar de emojis: se ven igual
// en todos los sistemas, heredan el color del texto y se pueden etiquetar.
const ICON_PATHS = {
  check: <polyline points="20 6 9 17 4 12" />,
  x: (<><line x1="18" y1="6" x2="6" y2="18" /><line x1="6" y1="6" x2="18" y2="18" /></>),
  "check-circle": (<><circle cx="12" cy="12" r="10" /><polyline points="8 12 11 15 16 9" /></>),
  "x-circle": (<><circle cx="12" cy="12" r="10" /><line x1="15" y1="9" x2="9" y2="15" /><line x1="9" y1="9" x2="15" y2="15" /></>),
  ban: (<><circle cx="12" cy="12" r="10" /><line x1="4.9" y1="4.9" x2="19.1" y2="19.1" /></>),
  stop: (<><polygon points="7.86 2 16.14 2 22 7.86 22 16.14 16.14 22 7.86 22 2 16.14 2 7.86 7.86 2" /><line x1="12" y1="8" x2="12" y2="12" /><line x1="12" y1="16" x2="12.01" y2="16" /></>),
  alert: (<><path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z" /><line x1="12" y1="9" x2="12" y2="13" /><line x1="12" y1="17" x2="12.01" y2="17" /></>),
  circle: <circle cx="12" cy="12" r="10" />,
};
export function Icon({ name, size = 14, label, className = "" }) {
  return (
    <svg
      className={`icon ${className}`}
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2.25"
      strokeLinecap="round"
      strokeLinejoin="round"
      role={label ? "img" : undefined}
      aria-label={label || undefined}
      aria-hidden={label ? undefined : true}
      focusable="false"
    >
      {ICON_PATHS[name]}
    </svg>
  );
}

// Reemplaza los emojis de estado de un texto por iconos SVG (el texto que
// los acompaña, p. ej. "GANADA", ya dice lo mismo, así que son decorativos;
// 🚫 y ⚠️ llevan etiqueta porque no tienen texto propio).
const EMOJI_ICON = {
  "✅": ["check-circle", "ok", null],
  "🛑": ["stop", "fail", null],
  "❌": ["x-circle", "fail", null],
  "⚪": ["circle", "muted", null],
  "🚫": ["ban", "muted", "Categoría excluida"],
  "⚠️": ["alert", "warn", "Pocas muestras"],
  "⚠": ["alert", "warn", "Pocas muestras"],
  "⛔": ["stop", "fail", null],
};
export function WithIcons({ text }) {
  if (typeof text !== "string") return text ?? null;
  const parts = text.split(/(✅|🛑|❌|⚪|🚫|⚠️|⚠|⛔)/u);
  return parts.map((p, i) => {
    const m = EMOJI_ICON[p];
    return m ? <Icon key={i} name={m[0]} className={m[1]} label={m[2]} /> : <Fragment key={i}>{p}</Fragment>;
  });
}

export const GLOSSARY = [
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

// AUDITORÍA (06/09/2026): mismo problema que en los mensajes de Telegram de
// Cripto (ver format_utils.py en el repo Python) — .toFixed(6) fijo hacía
// que un precio de BTC se viera como "67234.891234" en vez de algo legible.
// Decimales adaptados a la magnitud del precio, igual que ya hacía
// IndicatorCard con toLocaleString (acá se centraliza para reusar en las
// tablas de posiciones, que usaban toFixed(6) directo sin pasar por eso).
export function formatPrice(price) {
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

export function formatMoney(price) {
  return price === null || price === undefined ? "—" : `$${formatPrice(price)}`;
}

// AUDITORÍA (09/09/2026, pedido del usuario): $ real ganado/perdido por
// señal (stake_dollars/pnl_dollars, grabados por apply_binary_signal_pnl
// en supabase_db.py al resolver) -- distinto del "Retorno" en % que ya
// mostraban las tablas de MLB/clima, que es sobre una apuesta nocional de
// $1 y no refleja el tamaño real (½ Kelly con techo) que sí mueve el
// equity del módulo.
export function formatPnlDollars(value) {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  const sign = value > 0 ? "+" : value < 0 ? "-" : "";
  return `${sign}$${formatPrice(Math.abs(value))}`;
}

export function directionLabel(dir) {
  if (dir === "LONG") return "Compra";
  if (dir === "SHORT") return "Venta";
  if (dir === "YES") return "SÍ";
  if (dir === "NO") return "NO";
  return dir || "—";
}

// Insignia "(?)" con una explicación corta al pasar el mouse o al tocarla
// en pantallas táctiles (usa :focus además de :hover, ver globals.css).
export function Info({ text, wide }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  const id = useId();
  useEffect(() => {
    if (!open) return undefined;
    const onDown = (e) => { if (ref.current && !ref.current.contains(e.target)) setOpen(false); };
    const onKey = (e) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("pointerdown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);
  return (
    <span className={`info-badge${open ? " open" : ""}`} ref={ref}>
      <button
        type="button"
        className="info-btn"
        aria-label="Más información"
        aria-expanded={open}
        aria-describedby={id}
        onClick={() => setOpen((o) => !o)}
      >
        ?
      </button>
      <span id={id} role="tooltip" className={`info-tooltip${wide ? " wide" : ""}`}>{text}</span>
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
export function parseTs(ts) {
  if (ts === null || ts === undefined) return null;
  return typeof ts === "string" ? new Date(ts) : new Date(ts * 1000);
}

// Formatea un timestamp (ver parseTs) en fecha corta, para el tooltip
// del gráfico de equity.
export function formatChartDate(ts) {
  return parseTs(ts).toLocaleString(APP_LOCALE, {
    day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit",
  });
}

// Gráfico de equity — el elemento central del panel: es lo primero que
// alguien quiere ver ("¿cómo viene la plata?"), así que es el único lugar
// donde el dashboard se permite un poco de espectáculo (relleno con
// degradé, cuadrícula, tooltip al pasar el dedo/mouse). El resto del panel
// se mantiene deliberadamente tranquilo alrededor de esto.
export function EquityChart({ points, riskContext }) {
  const [hoverIdx, setHoverIdx] = useState(null);
  const fillId = `equityFill${useId().replace(/:/g, "")}`;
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
    ? `desde el último reinicio a $20 (${startDate.toLocaleDateString(APP_LOCALE, { day: "2-digit", month: "2-digit" })}${runDays !== null ? `, ${runDays} día${runDays === 1 ? "" : "s"}` : ""})`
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
        role="img"
        aria-label={`Evolución del equity: de $${first.toFixed(2)} a $${last.toFixed(2)} (${positive ? "+" : "-"}${Math.abs(changePct).toFixed(2)}%) en ${points.length} puntos. Con el foco, usá las flechas izquierda y derecha para recorrer los valores.`}
        tabIndex={0}
        onKeyDown={(e) => {
          if (e.key === "ArrowLeft") { e.preventDefault(); setHoverIdx((i) => Math.max(0, (i === null ? points.length - 1 : i) - 1)); }
          else if (e.key === "ArrowRight") { e.preventDefault(); setHoverIdx((i) => Math.min(points.length - 1, (i === null ? points.length - 1 : i) + 1)); }
          else if (e.key === "Home") { e.preventDefault(); setHoverIdx(0); }
          else if (e.key === "End") { e.preventDefault(); setHoverIdx(points.length - 1); }
          else if (e.key === "Escape") setHoverIdx(null);
        }}
        onBlur={() => setHoverIdx(null)}
      >
        <defs>
          <linearGradient id={fillId} x1="0" y1="0" x2="0" y2="1">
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
        <polygon points={areaPoints} fill={`url(#${fillId})`} className="equity-area" />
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
      <div className="sr-only" aria-live="polite">
        {hover ? `${formatChartDate(hover.ts)}: $${hover.equity.toFixed(2)}` : ""}
      </div>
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
export function EquityCard({ title, subtitle, points, riskContext }) {
  return (
    <div className="card">
      <h2>{title}</h2>
      <p className="card-subtitle">{subtitle}</p>
      <EquityChart points={points} riskContext={riskContext} />
    </div>
  );
}

export function StatCard({ label, value, suffix = "", tone, info, barPct, wide }) {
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
export function PerformanceCard({ title, subtitle, emptyMessage, statCards }) {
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

// Resumen en una sola frase, en español llano — pensado para alguien que
// abre el panel por primera vez y solo quiere saber "¿cómo va esto?" sin
// tener que interpretar cada número por separado.
export function PlainSummary({ halted, haltReason, stats, label, windowLabel }) {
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
export function useCarouselNav() {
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
export function CarouselNav({ count, active, goTo, maxDots = 10 }) {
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
export function RowField({ label, value, tone }) {
  return (
    <div className="row-field">
      <span className="row-field-label">{label}</span>
      <span className={`row-field-value ${tone || ""}`}>{value == null ? "—" : typeof value === "string" ? <WithIcons text={value} /> : value}</span>
    </div>
  );
}

// NUEVO: reemplaza la tabla ancha (que en mobile se convertía en una lista
// vertical larga, una tarjeta debajo de la otra) por un carrusel horizontal
// de tarjetas — una por fila, con scroll lateral, flechas y puntos, igual
// que el carrusel de indicadores. Así la página no se alarga tanto hacia
// abajo sin importar cuántas filas haya.
export function RowCarousel({ items, keyExtractor, renderFields, emptyMessage, maxDots }) {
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
export function DimensionTable({ byDimension, dimensionLabel = "Grupo", emptyMessage }) {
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

// NUEVO (07/09/2026): tarjeta de calibración -- responde "cuando el modelo
// dice que algo tiene 65% de probabilidad, ¿de verdad pasa cerca del 65%
// de las veces?". Es distinto de win rate/retorno: esos miden si ganaste
// plata, esto mide si el número de probabilidad en sí es honesto. Pensada
// para reusarse con cualquier motor que guarde "my_prob" (MLB y, desde
// 08/09/2026, también Clima -- mismo cálculo que weather_calibration_summary()
// en supabase_db.py, ahora conectado vía computeWeatherCalibration() en
// route.js).
export function CalibrationCard({ title, subtitle, calibration, emptyMessage }) {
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

export function Glossary() {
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

// NUEVO (28/09/2026, pedido del usuario): mismo selector de ventana de
// tiempo que usa PolymarketTab, reutilizado en Cripto, MLB y Clima
// (ver computeByWindow en api/data/route.js).
export function WindowSelect({ byWindow, value, onChange }) {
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
