"use client";

import { Fragment, useEffect, useMemo, useRef, useState } from "react";
import { DimensionTable, EquityCard, GLOSSARY, Glossary, PerformanceCard, PlainSummary, RowCarousel, RowField, WithIcons, directionLabel, formatDateTime, formatMoney, formatPnlDollars, parseTs } from "../shared";

// NUEVO (01/01/2027): paper vs live — is_paper=0/"0"/false → live;
// 1/"1"/true → paper; null/undefined → legacy (solo alerta).
// Postgres/JSON a veces serializa enteros como string; hay que aceptar ambos.
function rowMode(r) {
  if (r.execution_mode === "rejected") return "rejected";
  const v = r.is_paper;
  if (v === 0 || v === false || v === "0") return "live";
  if (v === 1 || v === true || v === "1") return "paper";
  return "legacy";
}

function matchesModeFilter(r, modeFilter) {
  if (modeFilter === "all") return true;
  const m = rowMode(r);
  if (modeFilter === "live") return m === "live";
  // paper: paper real + legacy (señales sin stake de antes de la Fase 1)
  return m === "paper" || m === "legacy";
}

const EMPTY_STATS = { n: 0, win_rate: null, avg_return_pct: null, expectancy_r: null, profit_factor: null };

function modeBadge(r) {
  const m = rowMode(r);
  if (m === "rejected") return { text: "NO EJECUTADA", className: "mode-badge mode-badge-legacy" };
  if (m === "live") return { text: "LIVE", className: "mode-badge mode-badge-live" };
  if (m === "paper" && (r.stake_dollars != null || r.execution_mode)) {
    return { text: "PAPER", className: "mode-badge mode-badge-paper" };
  }
  if (m === "paper") return { text: "PAPER", className: "mode-badge mode-badge-paper" };
  return { text: "SEÑAL", className: "mode-badge mode-badge-legacy" };
}

// Stats locales a partir de filas resueltas (misma fórmula que route.js).
function computeLocalPolymarketStats(rows) {
  const resolved = (rows || []).filter((r) => r.outcome && r.exit_price !== null && r.exit_price !== undefined);
  if (resolved.length === 0) return { n: 0, win_rate: null, avg_return_pct: null, expectancy_r: null, profit_factor: null };
  const wins = resolved.filter((r) => r.outcome === "target");
  const rMultiples = resolved
    .map((r) => {
      const stopDistance = Math.abs(r.entry - r.stop);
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
          const badge = modeBadge(r);
          return (
            <>
              <RowField label="Modo" value={<span className={badge.className}>{badge.text}</span>} />
              <RowField label="Mercado" value={`${isExcluded ? "🚫 " : ""}${r.question?.length > 60 ? `${r.question.slice(0, 60)}…` : r.question}`} />
              <RowField label="Dirección" value={directionLabel(r.direction)} />
              <RowField label="Entrada" value={r.entry?.toFixed(3)} />
              <RowField label="Target" value={r.target?.toFixed(3)} tone="ok" />
              <RowField label="Stop" value={r.stop?.toFixed(3)} tone="fail" />
              {r.stake_dollars != null && (
                <RowField label="Stake" value={`$${Number(r.stake_dollars).toFixed(2)}`} />
              )}
              <RowField label="Enviada" value={formatDateTime(parseTs(r.ts_signaled))} />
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
        const badge = modeBadge(r);
        return (
          <>
            <RowField label="Modo" value={<span className={badge.className}>{badge.text}</span>} />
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
                <WithIcons text={isWin ? "✅ GANADA" : "❌ PERDIDA"} />
              </span>
            } />
          </>
        );
      }}
      />
    </>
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
export default function PolymarketTab({ data }) {
  const excluded = data.polymarket_excluded_categories || [];
  const byWindow = data.polymarket_by_window || [];
  const [selectedWindow, setSelectedWindow] = useState("historico");
  // NUEVO (01/01/2027): filtro Paper / Live / Todos — historial separado sin pestaña nueva.
  // Default "paper" porque la Fase 1 solo opera en paper ($1).
  const [modeFilter, setModeFilter] = useState("paper");
  const selected = byWindow.find((w) => w.window === selectedWindow) || byWindow[0];

  const openFiltered = useMemo(
    () => (data.polymarket_open || []).filter((r) => matchesModeFilter(r, modeFilter)),
    [data.polymarket_open, modeFilter],
  );
  const resolvedFiltered = useMemo(
    () => (data.polymarket_resolved || []).filter((r) => matchesModeFilter(r, modeFilter)),
    [data.polymarket_resolved, modeFilter],
  );

  // Stats del resumen: NUNCA reutilizar stats globales al filtrar paper/live
  // (antes, si faltaba by_mode, se veían métricas paper al elegir Live).
  const modeStatsFromApi = data.polymarket_stats_by_mode;
  const filteredStats = useMemo(() => {
    if (modeFilter === "all") {
      return selected?.stats || data.polymarket_stats || EMPTY_STATS;
    }
    const key = modeFilter === "live" ? "live" : "paper";
    if (modeStatsFromApi && modeStatsFromApi[key]) {
      return modeStatsFromApi[key];
    }
    // Fallback: solo sobre filas ya filtradas (historial reciente).
    return computeLocalPolymarketStats(resolvedFiltered);
  }, [modeFilter, modeStatsFromApi, selected, data.polymarket_stats, resolvedFiltered]);

  const categoryByMode = data.polymarket_stats_by_category_by_mode;
  const confidenceByMode = data.polymarket_stats_by_confidence_by_mode;
  const filteredCategoryStats = useMemo(() => {
    if (modeFilter === "all") return data.polymarket_stats_by_category || {};
    if (categoryByMode && categoryByMode[modeFilter]) return categoryByMode[modeFilter];
    // Sin desglose por modo del API: no inventar con datos globales (evita
    // mostrar paper en Live). Vacío hasta que haya datos del modo.
    return modeFilter === "live" ? {} : (data.polymarket_stats_by_category || {});
  }, [modeFilter, categoryByMode, data.polymarket_stats_by_category]);

  const filteredConfidenceStats = useMemo(() => {
    if (modeFilter === "all") return data.polymarket_stats_by_confidence || {};
    if (confidenceByMode && confidenceByMode[modeFilter]) return confidenceByMode[modeFilter];
    return modeFilter === "live" ? {} : (data.polymarket_stats_by_confidence || {});
  }, [modeFilter, confidenceByMode, data.polymarket_stats_by_confidence]);

  const modeLabel =
    modeFilter === "paper" ? "Paper" : modeFilter === "live" ? "Live" : "Todos";
  const hasLiveData = (modeStatsFromApi?.live?.n || 0) > 0 || openFiltered.some((r) => rowMode(r) === "live") || resolvedFiltered.some((r) => rowMode(r) === "live");

  return (
    <>
      {/* FIX (07/10/2026): antes el resumen de arriba usaba siempre
          data.polymarket_stats (total histórico) y no cambiaba al elegir
          otra ventana de tiempo, así que decía una cosa arriba y otra
          en las tarjetas de abajo. Ahora sigue la ventana elegida. */}
      <PlainSummary halted={false} stats={filteredStats} label={`Polymarket · ${modeLabel}`}
        windowLabel={selected?.label} />
      <div className="version-select-row version-select-row-multi">
        <label className="version-select-label">
          Modo
          <select
            className="version-select"
            value={modeFilter}
            onChange={(e) => setModeFilter(e.target.value)}
            aria-label="Filtrar por modo paper o live"
          >
            <option value="paper">📄 Paper (simulado)</option>
            <option value="live">⚡ Live (real)</option>
            <option value="all">Todos</option>
          </select>
        </label>
        {byWindow.length > 0 && (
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
        )}
      </div>
      <p className="page-note">
        {modeFilter === "paper" && (
          <>Viendo solo <strong>paper</strong> (simulación con stake ~$1 e historial <code>is_paper=1</code>). Las señales viejas sin ejecución también aparecen acá.</>
        )}
        {modeFilter === "live" && (
          <>Viendo solo <strong>live</strong> (órdenes reales on-chain). Vacío hasta activar <code>POLYMARKET_LIVE_TRADING</code>.</>
        )}
        {modeFilter === "all" && (
          <>Viendo paper + live juntos. Cada fila tiene badge de modo.</>
        )}
      </p>
      <PerformanceCard title={`Rendimiento — ${modeLabel}${selected?.label ? ` · ${selected.label}` : ""}`}
        subtitle="Retorno de entrada a salida (target o stop). Expectancy en R-múltiplos sobre el riesgo inicial."
        emptyMessage="Sin señales resueltas todavía en este filtro — las métricas aparecen cuando el motor encuentre y cierre alguna."
        statCards={buildPolymarketStatCards(filteredStats)} />
      {excluded.length > 0 && modeFilter === "all" && (
        <p className="page-note">
          Excluidas del indicador de arriba por bajo desempeño: {excluded.join(", ")}.{" "}
          {selected?.stats_all_categories?.n > 0 && (
            <>Con esas categorías incluidas, el win rate real es {selected.stats_all_categories.win_rate.toFixed(1)}%
            {" "}sobre {selected.stats_all_categories.n} señales (misma ventana).</>
          )}
        </p>
      )}
      <div className="card">
        <h2>Rendimiento por categoría {modeFilter !== "all" ? `(${modeLabel})` : ""}</h2>
        <p className="card-subtitle">
          {modeFilter === "live" && !hasLiveData
            ? "Sin operaciones live todavía — este desglose se llena cuando haya cierres con is_paper=0."
            : "Categorías del modo seleccionado. Las excluidas por bajo desempeño se pueden mostrar con el botón de abajo."}
        </p>
        <PolymarketCategoryTable byCategory={filteredCategoryStats} excludedCategories={excluded} />
      </div>
      <div className="card">
        <h2>Rendimiento por confianza {modeFilter !== "all" ? `(${modeLabel})` : ""}</h2>
        <p className="card-subtitle">
          {modeFilter === "live" && !hasLiveData
            ? "Sin operaciones live todavía."
            : "Confianza 1–5 asignada por el motor; sirve para ver si un valor más alto predice mejor resultado."}
        </p>
        <DimensionTable byDimension={filteredConfidenceStats} dimensionLabel="Confianza"
          emptyMessage={modeFilter === "live"
            ? "Sin señales live resueltas con confianza registrada."
            : "Todavía no hay señales resueltas con confianza registrada para desglosar."} />
      </div>
      {modeFilter === "live" && !hasLiveData ? (
        <div className="card">
          <h2>Equity — Live</h2>
          <p className="empty">Todavía no hay equity live. La serie actual del módulo es de paper/simulación; se separará cuando haya operaciones reales.</p>
        </div>
      ) : (
        <EquityCard
          title={modeFilter === "live" ? "Equity — Polymarket (serie actual)" : "Equity — Polymarket"}
          subtitle={modeFilter === "live"
            ? "Aún no hay serie de equity solo-live; esto es la curva histórica del módulo (mayoría paper)."
            : "Evolución del capital simulado del módulo."}
          points={modeFilter === "live" ? [] : data.equity_polymarket}
        />
      )}
      <div className="card">
        <h2>Señales abiertas ({openFiltered.length}{modeFilter !== "all" ? ` · ${modeLabel}` : ""})</h2>
        <p className="card-subtitle">Mercados de predicción que el bot encontró y todavía no se resolvieron.</p>
        <PolymarketOpenTable rows={openFiltered} excludedCategories={excluded} />
      </div>
      <div className="card">
        <h2>Historial reciente {modeFilter !== "all" ? `(${modeLabel})` : ""}</h2>
        <PolymarketResolvedTable rows={resolvedFiltered} excludedCategories={excluded} />
      </div>
      <Glossary />
    </>
  );
}
