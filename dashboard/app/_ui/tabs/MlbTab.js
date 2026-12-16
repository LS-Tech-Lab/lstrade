"use client";

import { Fragment, useEffect, useRef, useState } from "react";
import { CalibrationCard, EquityCard, GLOSSARY, Glossary, PerformanceCard, PlainSummary, RowCarousel, RowField, WindowSelect, WithIcons, formatDateTime, formatMoney, formatPnlDollars, parseTs } from "../shared";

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
          <RowField label="Enviada" value={formatDateTime(parseTs(r.ts_signaled))} />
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
              <span className={`result-badge ${badgeClass}`}><WithIcons text={badgeText} /></span>
            } />
            <RowField label="Resuelta" value={r.ts_resolved ? formatDateTime(parseTs(r.ts_resolved)) : "—"} />
          </>
        );
      }}
    />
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
export default function MlbTab({ data }) {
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
