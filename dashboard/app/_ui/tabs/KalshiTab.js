"use client";

import { useState } from "react";
import { shadowBucketsForCard, shadowVerdict, whoWasRight } from "../../../lib/kalshiShadow.mjs";
import { CalibrationCard, EquityCard, PerformanceCard, RowCarousel, RowField, WindowSelect, WithIcons, formatDateTime, formatMoney, formatPnlDollars, parseTs } from "../shared";

// NUEVO (17/12/2026, pedido del usuario): pestaña del módulo Kalshi (cripto, SIMULADO).
// Datos: kalshi_signals (ver kalshi_signal_engine.py / kalshi_cycle.py) y lib/kalshiStats.mjs.
// Lo más importante de esta pestaña es "EV prometido vs. retorno real": el modelo promete
// una ventaja por contrato al entrar; si el retorno realizado queda sostenidamente por
// debajo, el modelo no tiene ventaja y el módulo no debería pasar a dinero real.

const KIND_LABEL = { up15m: "Sube/baja 15 min", ladder: "Precio al cierre" };
const DIMENSION_LABEL = { kind: "Tipo de mercado", side: "Lado comprado", asset: "Activo" };
const SIDE_LABEL = { YES: "SÍ", NO: "NO" };

const signed = (v, digits = 1, suffix = "") => (v === null || v === undefined ? null : `${v >= 0 ? "+" : ""}${v.toFixed(digits)}${suffix}`);

function strikeText(r) {
  if (r.strike_type === "between") return `${Number(r.floor_strike).toLocaleString("en-US")} – ${Number(r.cap_strike).toLocaleString("en-US")}`;
  if (r.strike_type === "less" || r.strike_type === "less_or_equal") return `< ${Number(r.cap_strike).toLocaleString("en-US")}`;
  return r.floor_strike !== null && r.floor_strike !== undefined ? `≥ ${Number(r.floor_strike).toLocaleString("en-US")}` : "—";
}

function buildKalshiStatCards(stats) {
  if (!stats || stats.n === 0) return null;
  // Ventaja: lo realizado menos lo prometido. Con pocas señales es ruido: se avisa abajo.
  const gap = stats.avg_return_pct !== null && stats.avg_ev_promised_pct !== null ? stats.avg_return_pct - stats.avg_ev_promised_pct : null;
  return [
    { label: "Señales resueltas", value: stats.n },
    { label: "Acertadas", value: stats.win_rate?.toFixed(1), suffix: "%", tone: stats.win_rate >= 50 ? "ok" : "fail", barPct: stats.win_rate,
      info: "Porcentaje de veces que el lado comprado (SÍ o NO) ganó. Por sí solo dice poco: hay que mirarlo junto al precio pagado." },
    { label: "Retorno real por $", value: signed(stats.avg_return_pct), suffix: "%", tone: stats.avg_return_pct >= 0 ? "ok" : "fail",
      info: "Promedio de lo que se ganó o perdió por cada dólar apostado, ya con la comisión de Kalshi incluida en el precio de entrada." },
    { label: "EV prometido", value: signed(stats.avg_ev_promised_pct), suffix: "%",
      info: "Lo que el modelo esperaba ganar por dólar al entrar. Si el retorno real queda sostenidamente por debajo, el modelo no tiene ventaja." },
    { label: "Real − prometido", value: signed(gap), suffix: " pts", tone: gap === null ? "" : gap >= 0 ? "ok" : "fail",
      info: "Diferencia entre el retorno real y el prometido. Con menos de unas 100 señales es mayormente ruido." },
    { label: "P&L simulado", value: stats.pnl_total === null ? null : formatPnlDollars(stats.pnl_total), tone: stats.pnl_total >= 0 ? "ok" : "fail",
      info: "Ganancia o pérdida en dólares del capital simulado (riesgo fijo por señal, con piso propio de Kalshi)." },
    { label: "Brier score", value: stats.brier_score !== null ? stats.brier_score.toFixed(3) : null, tone: stats.brier_score !== null ? (stats.brier_score <= 0.25 ? "ok" : "fail") : "",
      info: "Error cuadrático de las probabilidades del modelo: 0 es perfecto y 0.25 equivale a tirar una moneda." },
  ];
}

function KalshiOpenTable({ rows }) {
  return (
    <RowCarousel
      items={rows}
      keyExtractor={(r) => r.id}
      emptyMessage="Sin señales de Kalshi abiertas ahora mismo."
      renderFields={(r) => (
        <>
          <RowField label="Mercado" value={`${r.asset || "—"} · ${KIND_LABEL[r.market_kind] || r.market_kind || "—"}`} />
          <RowField label="Umbral" value={strikeText(r)} />
          <RowField label="Lado" value={SIDE_LABEL[r.direction] || r.direction} />
          <RowField label="Mi prob." value={`${(r.my_prob * 100).toFixed(1)}%`} />
          <RowField label="Precio + comisión" value={`$${r.market_price.toFixed(2)} + $${(r.fee_per_contract ?? 0).toFixed(3)}`} />
          <RowField label="EV neto" tone={r.ev_net >= 0 ? "ok" : "fail"} value={`${r.ev_net >= 0 ? "+" : ""}${(r.ev_net * 100).toFixed(1)}¢ por contrato`} />
          <RowField label="Vence" value={r.close_time ? formatDateTime(parseTs(r.close_time)) : "—"} />
        </>
      )}
    />
  );
}

function KalshiResolvedTable({ rows }) {
  return (
    <RowCarousel
      items={rows}
      keyExtractor={(r) => r.id}
      emptyMessage="Todavía no hay señales de Kalshi resueltas."
      renderFields={(r) => {
        const isWin = r.outcome === "win";
        const isVoid = r.outcome === "void";
        const badgeClass = isWin ? "result-win" : isVoid ? "result-stop" : "result-loss";
        const badgeText = isWin ? "✅ GANÓ" : isVoid ? "⚪ ANULADA" : "❌ PERDIÓ";
        return (
          <>
            <RowField label="Mercado" value={`${r.asset || "—"} · ${KIND_LABEL[r.market_kind] || r.market_kind || "—"}`} />
            <RowField label="Umbral" value={strikeText(r)} />
            <RowField label="Lado" value={SIDE_LABEL[r.direction] || r.direction} />
            <RowField label="Mi prob." value={`${(r.my_prob * 100).toFixed(1)}%`} />
            <RowField label="Entró a" value={`$${r.eff_price.toFixed(3)} (con comisión)`} />
            <RowField label="P&L" tone={r.pnl_dollars > 0 ? "ok" : r.pnl_dollars < 0 ? "fail" : ""}
              value={r.pnl_dollars !== null && r.pnl_dollars !== undefined
                ? `${formatPnlDollars(r.pnl_dollars)}${r.stake_dollars ? ` (apostado ${formatMoney(r.stake_dollars)})` : ""}` : "—"} />
            <RowField label="Resultado" tone={isWin ? "ok" : "fail"} value={<span className={`result-badge ${badgeClass}`}><WithIcons text={badgeText} /></span>} />
            <RowField label="Resuelta" value={r.ts_resolved ? formatDateTime(parseTs(r.ts_resolved)) : "—"} />
          </>
        );
      }}
    />
  );
}

function KalshiBreakdown({ rows }) {
  if (!rows || rows.length === 0) return <p className="empty">Todavía no hay señales resueltas para desglosar.</p>;
  const labelOf = (b) => (b.dimension === "kind" ? KIND_LABEL[b.value] : b.dimension === "side" ? SIDE_LABEL[b.value] : b.value) || b.value;
  return (
    <RowCarousel
      items={rows}
      keyExtractor={(b) => `${b.dimension}:${b.value}`}
      emptyMessage="Sin desglose todavía."
      renderFields={(b) => (
        <>
          <RowField label={DIMENSION_LABEL[b.dimension] || b.dimension} value={labelOf(b)} />
          <RowField label="Señales" value={b.n} />
          <RowField label="Acertadas" value={`${b.win_rate.toFixed(0)}%`} />
          <RowField label="Retorno real por $" tone={b.avg_return_pct >= 0 ? "ok" : "fail"} value={`${signed(b.avg_return_pct, 1)}%`} />
          <RowField label="EV prometido" value={b.avg_ev_promised_pct === null ? "—" : `${signed(b.avg_ev_promised_pct, 1)}%`} />
          <RowField label="P&L simulado" tone={b.pnl_total > 0 ? "ok" : b.pnl_total < 0 ? "fail" : ""} value={b.pnl_total === null ? "—" : formatPnlDollars(b.pnl_total)} />
        </>
      )}
    />
  );
}


const WHO_LABEL = { modelo: "El modelo", mercado: "El mercado", empate: "Empate", "—": "—" };
const pct = (v) => (v === null || v === undefined ? "—" : `${(v * 100).toFixed(1)}%`);
const brier = (v) => (v === null || v === undefined ? "—" : v.toFixed(4));

// Modo sombra: compara modelo y mercado sobre TODOS los mercados evaluados, no solo los
// operados. Es la medición sin sesgo de selección que dice si hay algo que mejorar.
function ShadowCard({ shadow }) {
  const total = shadow && shadow.total;
  const verdict = shadowVerdict(total);
  const groups = (shadow && shadow.disagreement) || [];
  return (
    <>
      <div className="card">
        <h2>Modelo vs. mercado (modo sombra)</h2>
        <p className="card-subtitle">
          Mide el modelo contra el precio de Kalshi en todos los mercados que evalúa, también los que no compra.
          Menor error (Brier) es mejor. Cubre los últimos 14 días.
        </p>
        <p className={verdict.code === "modelo" ? "ok" : verdict.code === "mercado" ? "fail" : ""} style={{ fontWeight: 700 }}>{verdict.text}</p>
        {total && total.tickers > 0 && (
          <RowCarousel
            items={[{ id: "total", ...total }, ...((shadow.by_kind || []).map((k) => ({ id: k.market_kind, ...k })))]}
            keyExtractor={(r) => r.id}
            emptyMessage=""
            renderFields={(r) => (
              <>
                <RowField label="Grupo" value={r.id === "total" ? "Todos" : (KIND_LABEL[r.market_kind] || r.market_kind)} />
                <RowField label="Mercados" value={`${r.tickers} (${r.n} registros)`} />
                <RowField label="Error del modelo" value={brier(r.brier_model)} />
                <RowField label="Error del mercado" value={brier(r.brier_market)} />
                <RowField label="Error de la mezcla del bot" value={brier(r.brier_blend)} />
              </>
            )}
          />
        )}
      </div>
      <div className="card">
        <h2>Cuando el modelo y el mercado discrepan</h2>
        <p className="card-subtitle">
          Si el modelo vale la pena, cuando cree algo distinto al mercado la frecuencia real debería acercarse a lo que dijo el modelo.
          Si se acerca al mercado, esas discrepancias son ruido del modelo, y es lo que el bot está comprando.
        </p>
        <RowCarousel
          items={groups}
          keyExtractor={(g) => g.grupo}
          emptyMessage="Todavía no hay mercados resueltos en la sombra."
          renderFields={(g) => (
            <>
              <RowField label="Grupo" value={g.grupo} />
              <RowField label="Mercados" value={g.tickers} />
              <RowField label="Dijo el modelo" value={pct(g.avg_model)} />
              <RowField label="Dijo el mercado" value={pct(g.avg_market)} />
              <RowField label="Pasó de verdad (SÍ)" value={pct(g.freq_yes)} />
              <RowField label="Tuvo razón" value={WHO_LABEL[whoWasRight(g)]} tone={whoWasRight(g) === "modelo" ? "ok" : whoWasRight(g) === "mercado" ? "fail" : ""} />
            </>
          )}
        />
      </div>
      <CalibrationCard title="Calibración del modelo — todos los mercados"
        subtitle="Probabilidad de SÍ que calculó el modelo (sin mezclar con el mercado) frente a cuántas veces fue SÍ de verdad."
        emptyMessage="Todavía no hay mercados resueltos en la sombra."
        calibration={{ n: total ? total.n : 0, buckets: shadowBucketsForCard(shadow && shadow.buckets) }} />
    </>
  );
}

export default function KalshiTab({ data }) {
  const [selectedWindow, setSelectedWindow] = useState("historico");
  const byWindow = data.kalshi_by_window || [];
  const selectedWin = byWindow.find((w) => w.window === selectedWindow) || byWindow[0];
  const stats = selectedWin ? selectedWin.stats : data.kalshi_stats;
  const calibration = selectedWin ? selectedWin.calibration : data.kalshi_calibration;

  return (
    <>
      <div className="card">
        <h2>Kalshi — mercados de cripto (simulado)</h2>
        <p className="card-subtitle">
          Opera en papel los mercados de Kalshi sobre BTC y ETH: ventanas de «¿sube en 15 minutos?» y precios al cierre por hora o por día.
          Estima la probabilidad con la volatilidad reciente y compra el lado (SÍ o NO) con ventaja después de la comisión de Kalshi.
          No envía órdenes ni usa dinero real. Arranca en $20 de capital simulado.
          Desde el 19/12 la operación está en pausa por defecto: el módulo sigue midiendo (tarjetas de «modo sombra») y cierra las señales
          abiertas, pero no abre señales nuevas mientras el modelo no le gane al mercado en esa medición. Si no ves señales nuevas, es por eso.
        </p>
      </div>

      <WindowSelect byWindow={byWindow} value={selectedWindow} onChange={setSelectedWindow} />
      <PerformanceCard title={`Rendimiento — Kalshi${selectedWin ? ` · ${selectedWin.label}` : ""}`}
        subtitle="Retorno por dólar apostado, con la comisión incluida. Lo clave es «Real − prometido»: si queda negativo de forma sostenida, el modelo no tiene ventaja."
        emptyMessage="Sin señales de Kalshi resueltas todavía — las métricas aparecen cuando Kalshi liquide los primeros mercados."
        statCards={buildKalshiStatCards(stats)} />
      <CalibrationCard title="Calibración — Kalshi"
        subtitle="Agrupa las señales por la probabilidad que calculó el modelo para el lado comprado y la compara con cuántas veces ganó de verdad."
        emptyMessage="Todavía no hay señales resueltas para calibrar."
        calibration={calibration} />

      <EquityCard title="Equity — Kalshi"
        subtitle="Evolución del capital simulado de este módulo (arranca en $20)."
        points={data.equity_kalshi} />

      <ShadowCard shadow={data.kalshi_shadow} />

      <div className="card">
        <h2>Desglose por tipo, lado y activo</h2>
        <p className="card-subtitle">Muestra si la ventaja, de existir, está concentrada en un solo segmento. Con pocas señales por grupo, tomalo como orientativo.</p>
        <KalshiBreakdown rows={data.kalshi_breakdown} />
      </div>

      <div className="card">
        <h2>Señales abiertas ({data.kalshi_open?.length || 0})</h2>
        <p className="card-subtitle">Mercados de Kalshi donde el modelo encontró ventaja y todavía no liquidaron.</p>
        <KalshiOpenTable rows={data.kalshi_open} />
      </div>
      <div className="card">
        <h2>Historial reciente</h2>
        <KalshiResolvedTable rows={data.kalshi_resolved} />
      </div>
    </>
  );
}
