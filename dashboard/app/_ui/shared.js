"use client";

import { Children, Fragment, useEffect, useId, useRef, useState } from "react";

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
  sun: (<><circle cx="12" cy="12" r="4" /><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M4.93 19.07l1.41-1.41M17.66 6.34l1.41-1.41" /></>),
  moon: <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z" />,
  trend: (<><polyline points="22 7 13.5 15.5 8.5 10.5 2 17" /><polyline points="16 7 22 7 22 13" /></>),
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
  const tipRef = useRef(null);
  const id = useId();
  // Centra el globo sobre el "?" y lo desplaza lo justo para que nunca quede
  // cortado por el borde de la pantalla (importante en móvil).
  const place = () => {
    requestAnimationFrame(() => {
      const tip = tipRef.current;
      if (!tip) return;
      tip.style.setProperty("--tt-shift", "0px");
      const r = tip.getBoundingClientRect();
      const pad = 12;
      let shift = 0;
      if (r.left < pad) shift = pad - r.left;
      else if (r.right > window.innerWidth - pad) shift = window.innerWidth - pad - r.right;
      tip.style.setProperty("--tt-shift", `${shift}px`);
    });
  };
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
    <span className={`info-badge${open ? " open" : ""}`} ref={ref} onMouseEnter={place}>
      <button
        type="button"
        className="info-btn"
        aria-label="Más información"
        aria-expanded={open}
        aria-describedby={id}
        onFocus={place}
        onClick={() => { setOpen((o) => !o); place(); }}
      >
        ?
      </button>
      <span id={id} ref={tipRef} role="tooltip" className={`info-tooltip${wide ? " wide" : ""}`}>{text}</span>
    </span>
  );
}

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
// Rango del eje Y con decimales suficientes (antes "$19, $19, $18" por
// redondear a enteros) y etiquetas en HTML: el SVG se estira al ancho de la
// tarjeta, así que el texto dentro del SVG salía deformado.
function axisFormat(v, range) {
  const d = range < 2 ? 2 : range < 20 ? 1 : 0;
  return `$${v.toFixed(d)}`;
}

export function EquityChart({ points, riskContext }) {
  const [hoverIdx, setHoverIdx] = useState(null);
  if (!points || points.length < 2) {
    return <p className="empty">Todavía no hay suficiente historial para dibujar el gráfico (se necesitan al menos 2 puntos).</p>;
  }
  const W = 1000;
  const H = 300;
  const padY = 14;
  const values = points.map((p) => p.equity);
  // "Máximo previo" acumulado: la línea punteada marca el pico alcanzado hasta cada punto.
  let runMax = -Infinity;
  const peaks = values.map((v) => (runMax = Math.max(runMax, v)));
  const minV = Math.min(...values);
  const maxV = Math.max(...peaks);
  const spread = maxV - minV || Math.max(maxV * 0.02, 0.5);
  const lo = minV - spread * 0.08;
  const hi = maxV + spread * 0.08;
  const xAt = (i) => (i / (points.length - 1)) * W;
  const yAt = (v) => padY + (1 - (v - lo) / (hi - lo)) * (H - padY * 2);
  const linePath = points.map((p, i) => `${i === 0 ? "M" : "L"}${xAt(i).toFixed(1)} ${yAt(p.equity).toFixed(1)}`).join(" ");
  const peakPath = peaks.map((v, i) => `${i === 0 ? "M" : "L"}${xAt(i).toFixed(1)} ${yAt(v).toFixed(1)}`).join(" ");
  const areaPath = `${linePath} L${W} ${H} L0 ${H} Z`;
  const fillId = `equityFill${useId().replace(/:/g, "")}`;
  const first = values[0];
  const last = values[values.length - 1];
  const changePct = first ? ((last - first) / first) * 100 : 0;
  const negative = last < first;
  // La serie arranca en el último reinicio del módulo (ver
  // EQUITY_RESET_TS_BY_MODULE en api/data/route.js): se muestra desde cuándo y
  // cuántos días lleva, para que el % no parezca de un período más largo.
  const startDate = parseTs(points[0].ts);
  const endDate = parseTs(points[points.length - 1].ts);
  const runDays = startDate && endDate ? Math.max(0, Math.round((endDate - startDate) / 86400000)) : null;
  const sinceLabel = startDate
    ? `desde el último reinicio (${startDate.toLocaleDateString(APP_LOCALE, { day: "2-digit", month: "2-digit" })}${runDays !== null ? `, ${runDays} día${runDays === 1 ? "" : "s"}` : ""})`
    : "desde el inicio del historial";
  const ticks = [0, 0.5, 1].map((f) => ({ f, v: hi - f * (hi - lo) }));
  const range = hi - lo;
  const dateOf = (i) => formatChartDate(points[i].ts);

  const hover = hoverIdx !== null ? points[hoverIdx] : null;
  const shown = hoverIdx !== null ? hoverIdx : points.length - 1;
  const dotLeft = (xAt(shown) / W) * 100;
  const dotTop = (yAt(points[shown].equity) / H) * 100;
  const prev = hoverIdx !== null && hoverIdx > 0 ? points[hoverIdx - 1].equity : null;

  function setFromEvent(e) {
    const rect = e.currentTarget.getBoundingClientRect();
    const clientX = e.touches && e.touches.length ? e.touches[0].clientX : e.clientX;
    const ratio = Math.min(1, Math.max(0, (clientX - rect.left) / rect.width));
    setHoverIdx(Math.round(ratio * (points.length - 1)));
  }

  return (
    <div className={`equity-chart-wrap${negative ? " negative" : ""}`}>
      <div className="equity-chart-header">
        <div className="equity-value">${last.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</div>
        <div className={`equity-change ${negative ? "fail" : "ok"}`}>
          {negative ? "▼" : "▲"} {Math.abs(changePct).toFixed(2)}% {sinceLabel}
        </div>
      </div>
      {/* Contexto del throttle de drawdown en vivo (solo se pasa para cripto):
          "ok" = todavía sin throttle (dd_pct por debajo de throttle_start_pct). */}
      {riskContext && riskContext.current_dd_pct !== null && (
        <div className={`equity-risk-context ${riskContext.current_dd_pct > riskContext.throttle_start_pct ? "fail" : "ok"}`}>
          Drawdown actual (últimos {riskContext.window_days}d): {riskContext.current_dd_pct.toFixed(1)}%
          {riskContext.current_dd_pct > riskContext.throttle_start_pct
            ? ` — riesgo de posiciones nuevas reducido a ${(riskContext.risk_mult * 100).toFixed(0)}%`
            : ` (el throttle empieza a reducir tamaño a partir de ${riskContext.throttle_start_pct}%)`}
        </div>
      )}
      <div className="equity-plot">
        <div
          className="equity-canvas"
          onMouseMove={setFromEvent}
          onMouseLeave={() => setHoverIdx(null)}
          onTouchStart={setFromEvent}
          onTouchMove={setFromEvent}
          onTouchEnd={() => setHoverIdx(null)}
        >
          <svg
            className="equity-chart"
            viewBox={`0 0 ${W} ${H}`}
            preserveAspectRatio="none"
            role="img"
            aria-label={`Evolución del equity: de $${first.toFixed(2)} a $${last.toFixed(2)} (${changePct >= 0 ? "+" : "-"}${Math.abs(changePct).toFixed(2)}%) en ${points.length} puntos. Con el foco, usá las flechas izquierda y derecha para recorrer los valores.`}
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
                <stop offset="0%" stopColor="var(--line)" stopOpacity="0.22" />
                <stop offset="100%" stopColor="var(--line)" stopOpacity="0" />
              </linearGradient>
            </defs>
            {ticks.map((t) => (
              <line key={t.f} className="equity-grid-line" x1="0" x2={W} y1={yAt(t.v)} y2={yAt(t.v)} />
            ))}
            <path d={areaPath} fill={`url(#${fillId})`} stroke="none" />
            <path className="equity-peak-line" d={peakPath} />
            <path className="equity-line" d={linePath} />
            {hoverIdx !== null && <line className="equity-crosshair" x1={xAt(hoverIdx)} x2={xAt(hoverIdx)} y1="0" y2={H} />}
          </svg>
          <span className="equity-dot" style={{ left: `${dotLeft}%`, top: `${dotTop}%` }} aria-hidden="true" />
          {hover && (
            <div
              className="equity-tooltip"
              style={{ left: `${dotLeft}%`, transform: dotLeft < 18 ? "translateX(0)" : dotLeft > 82 ? "translateX(-100%)" : "translateX(-50%)" }}
              aria-hidden="true"
            >
              <div className="equity-tooltip-value">${hover.equity.toFixed(2)}</div>
              {prev !== null && (
                <div className={`equity-tooltip-delta ${hover.equity - prev >= 0 ? "ok" : "fail"}`}>
                  {hover.equity - prev >= 0 ? "▲" : "▼"} {formatPnlDollars(hover.equity - prev)}
                </div>
              )}
              <div className="equity-tooltip-date">{formatChartDate(hover.ts)}</div>
            </div>
          )}
        </div>
        <div className="equity-yaxis" aria-hidden="true">
          {ticks.map((t) => (
            <span key={t.f} className="equity-ylabel" style={{ top: `${(yAt(t.v) / H) * 100}%` }}>{axisFormat(t.v, range)}</span>
          ))}
        </div>
      </div>
      <div className="equity-xaxis" aria-hidden="true">
        <span>{dateOf(0)}</span>
        <span>{dateOf(points.length - 1)}</span>
      </div>
      <div className="equity-legend" aria-hidden="true"><i className="equity-legend-dash" /> Línea punteada: máximo alcanzado</div>
      <div className="sr-only" aria-live="polite">{hover ? `${formatChartDate(hover.ts)}: $${hover.equity.toFixed(2)}` : ""}</div>
    </div>
  );
}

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

// ── Tablas de datos ──────────────────────────────────────────────────
// Antes cada lista era un carrusel que mostraba UN registro a la vez (20
// clics para ver 20 trades). Ahora se ven todos de un vistazo en una tabla
// real (en móvil cada fila pasa a ser una tarjeta con etiqueta: valor).
// Se mantiene la interfaz de antes (items / keyExtractor / renderFields):
// las tablas se arman leyendo los <RowField> que devuelve renderFields.
const TABLE_PAGE_SIZE = 10;

const DATE_RE = /^\d{1,2}\/\d{1,2}\/\d{2,4}/;
function isDateLike(v) {
  return typeof v === "string" && DATE_RE.test(v.trim());
}
function isNumericLike(v) {
  if (typeof v === "number") return true;
  if (typeof v === "string") return !isDateLike(v) && v.length <= 28 && /^[\s+\-−–]*\$?\s?\d/.test(v.trim());
  return !!(v && typeof v === "object" && v.props && typeof v.props.className === "string" && v.props.className.includes("cell-bar-wrap"));
}

function extractFields(node) {
  const fields = [];
  const extras = [];
  const walk = (children) => {
    Children.toArray(children).forEach((child) => {
      if (!child || typeof child !== "object") return;
      if (child.type === Fragment) { walk(child.props.children); return; }
      if (child.type === RowField) fields.push({ label: child.props.label, value: child.props.value, tone: child.props.tone });
      else extras.push(child);
    });
  };
  walk(node);
  return { fields, extras };
}

export function RowCarousel({ items, keyExtractor, renderFields, emptyMessage, pageSize = TABLE_PAGE_SIZE }) {
  const [shown, setShown] = useState(pageSize);
  if (!items || items.length === 0) return <p className="empty">{emptyMessage}</p>;
  const parsed = items.map((item) => ({ key: keyExtractor(item), ...extractFields(renderFields(item)) }));
  const labels = [];
  parsed.forEach((p) => p.fields.forEach((f) => { if (!labels.includes(f.label)) labels.push(f.label); }));
  const kinds = labels.map((label) => {
    const vals = parsed.map((p) => (p.fields.find((f) => f.label === label) || {}).value).filter((v) => v != null && v !== "—");
    if (vals.length === 0) return "";
    if (vals.every(isDateLike)) return "date";
    return vals.every(isNumericLike) ? "num" : "";
  });
  const visible = parsed.slice(0, shown);
  return (
    <>
      <div className="table-wrap">
        <table className="data-table">
          <thead>
            <tr>{labels.map((l, i) => <th key={l} scope="col" className={kinds[i]}>{l}</th>)}</tr>
          </thead>
          <tbody>
            {visible.map((p) => (
              <Fragment key={p.key}>
                <tr className={p.extras.length ? "has-extra" : ""}>
                  {labels.map((l, i) => {
                    const f = p.fields.find((x) => x.label === l);
                    const v = f ? f.value : null;
                    return (
                      <td key={l} data-label={l} className={`${kinds[i]} ${(f && f.tone) || ""}`.trim()}>
                        {v == null ? "—" : typeof v === "string" ? <WithIcons text={v} /> : v}
                      </td>
                    );
                  })}
                </tr>
                {p.extras.length > 0 && (
                  <tr className="row-extra"><td className="row-extra-cell" colSpan={labels.length}>{p.extras}</td></tr>
                )}
              </Fragment>
            ))}
          </tbody>
        </table>
      </div>
      {parsed.length > pageSize && (
        <div className="table-more">
          {shown < parsed.length ? (
            <button type="button" className="ghost-btn" onClick={() => setShown((n) => n + pageSize)}>
              Mostrar más ({parsed.length - shown} restantes)
            </button>
          ) : (
            <button type="button" className="ghost-btn" onClick={() => setShown(pageSize)}>Mostrar menos</button>
          )}
        </div>
      )}
    </>
  );
}

export function RowField({ label, value, tone }) {
  return (
    <div className="row-field">
      <span className="row-field-label">{label}</span>
      <span className={`row-field-value ${tone || ""}`}>{value == null ? "—" : typeof value === "string" ? <WithIcons text={value} /> : value}</span>
    </div>
  );
}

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

// Análisis secundario plegado. Solo se monta al abrirlo.
export function More({ title = "Ver análisis detallado", children }) {
  const [open, setOpen] = useState(false);
  return (
    <details className="more" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>{title}</summary>
      {open && children}
    </details>
  );
}

// Lista compacta de operaciones: qué, a qué precio y cuánto dinero, en dos líneas.
const tradeMoney = (v) => `${v > 0.004 ? "+" : v < -0.004 ? "−" : ""}$${Math.abs(v).toFixed(2)}`;
export function TradeList({ items, empty, page = 8 }) {
  const [shown, setShown] = useState(page);
  if (!items || !items.length) return <p className="empty">{empty}</p>;
  return (
    <>
      <ul className="trades">
        {items.slice(0, shown).map((t) => {
          const pnl = t.pnl === null || t.pnl === undefined || t.pnl === "" ? null : Number(t.pnl);
          return (
            <li key={t.key}>
              <span className="trade-what">
                <span>{t.title}</span>
                <small>{[t.detail, t.when ? formatDateTime(parseTs(t.when)) : null].filter(Boolean).join(", ")}</small>
              </span>
              <strong className={pnl > 0.004 ? "ok" : pnl < -0.004 ? "fail" : ""}>
                {pnl === null ? t.note || "" : tradeMoney(pnl)}
              </strong>
            </li>
          );
        })}
      </ul>
      {items.length > shown && (
        <div className="table-more">
          <button type="button" className="ghost-btn" onClick={() => setShown(shown + page)}>Ver más ({items.length - shown})</button>
        </div>
      )}
    </>
  );
}
