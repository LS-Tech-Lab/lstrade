"use client";

import { Fragment, useEffect, useRef, useState } from "react";
import { CalibrationCard, EquityCard, GLOSSARY, Glossary, PerformanceCard, PlainSummary, RowCarousel, RowField, WindowSelect, WithIcons, formatDateTime, formatMoney, formatPnlDollars, parseTs } from "../shared";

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
          <RowField label="Enviada" value={formatDateTime(parseTs(r.ts_signaled))} />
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
              <span className={`result-badge ${badgeClass}`}><WithIcons text={badgeText} /></span>
            } />
            <RowField label="Resuelta" value={r.ts_resolved ? formatDateTime(parseTs(r.ts_resolved)) : "—"} />
          </>
        );
      }}
    />
  );
}

export default function WeatherTab({ data }) {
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
