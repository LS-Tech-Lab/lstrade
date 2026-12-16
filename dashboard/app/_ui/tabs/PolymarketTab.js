"use client";

import { Fragment, useEffect, useRef, useState } from "react";
import { DimensionTable, EquityCard, GLOSSARY, Glossary, PerformanceCard, PlainSummary, RowCarousel, RowField, WithIcons, directionLabel, formatDateTime, formatMoney, formatPnlDollars, parseTs } from "../shared";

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
          return (
            <>
              <RowField label="Mercado" value={`${isExcluded ? "🚫 " : ""}${r.question?.length > 60 ? `${r.question.slice(0, 60)}…` : r.question}`} />
              <RowField label="Dirección" value={directionLabel(r.direction)} />
              <RowField label="Entrada" value={r.entry?.toFixed(3)} />
              <RowField label="Target" value={r.target?.toFixed(3)} tone="ok" />
              <RowField label="Stop" value={r.stop?.toFixed(3)} tone="fail" />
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
