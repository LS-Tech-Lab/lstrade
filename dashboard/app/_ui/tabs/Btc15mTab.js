"use client";

import { useState } from "react";
import {
  CalibrationCard,
  EquityCard,
  PerformanceCard,
  RowCarousel,
  RowField,
  WindowSelect,
  WithIcons,
  formatDateTime,
  formatMoney,
  formatPnlDollars,
  parseTs,
} from "../shared";

// Pestaña BTC Up/Down 15 min (Polymarket, paper). Sustituye a Kalshi.
// Resolución: TWAP 60s Chainlink BTC/USD. Equity módulo btc15m ($10, stake $1).

const SIDE_LABEL = { UP: "UP", DOWN: "DOWN" };
const signed = (v, digits = 1, suffix = "") =>
  v === null || v === undefined ? null : `${v >= 0 ? "+" : ""}${v.toFixed(digits)}${suffix}`;

function buildStatCards(stats) {
  if (!stats || stats.n === 0) return null;
  const gap =
    stats.avg_return_pct !== null && stats.avg_ev_promised_pct !== null
      ? stats.avg_return_pct - stats.avg_ev_promised_pct
      : null;
  return [
    { label: "Señales resueltas", value: stats.n },
    {
      label: "Acertadas",
      value: stats.win_rate?.toFixed(1),
      suffix: "%",
      tone: stats.win_rate >= 50 ? "ok" : "fail",
      barPct: stats.win_rate,
      info: "Porcentaje de veces que el lado comprado (UP o DOWN) ganó al resolver el contrato.",
    },
    {
      label: "Retorno real por $",
      value: signed(stats.avg_return_pct),
      suffix: "%",
      tone: stats.avg_return_pct >= 0 ? "ok" : "fail",
      info: "Promedio ganado/perdido por dólar apostado (ask + comisión taker de Polymarket).",
    },
    {
      label: "EV prometido por $",
      value: signed(stats.avg_ev_promised_pct),
      suffix: "%",
      tone: stats.avg_ev_promised_pct >= 0 ? "ok" : "fail",
      info: "Ventaja neta que el modelo estimaba al entrar (prob − precio efectivo).",
    },
    {
      label: "Real − prometido",
      value: signed(gap),
      suffix: "%",
      tone: gap === null ? null : gap >= 0 ? "ok" : "fail",
      info: "Si queda negativo de forma sostenida, el modelo no tiene ventaja real.",
    },
    {
      label: "P&L total",
      value: stats.pnl_total !== null && stats.pnl_total !== undefined ? formatMoney(stats.pnl_total) : null,
      tone: stats.pnl_total >= 0 ? "ok" : "fail",
      info: "Suma de stake_dollars / pnl_dollars del capital simulado (piso $1 por señal).",
    },
    {
      label: "Brier score",
      value: stats.brier_score !== null && stats.brier_score !== undefined ? stats.brier_score.toFixed(3) : null,
      info: "Error cuadrático de la probabilidad del lado comprado. Más bajo = mejor calibrado (0 = perfecto).",
    },
  ];
}

function OpenTable({ rows }) {
  return (
    <RowCarousel
      items={rows}
      keyExtractor={(r) => r.id}
      emptyMessage="Sin señales BTC 15m abiertas ahora mismo."
      renderFields={(r) => (
        <>
          <RowField label="Contrato" value={r.slug || "—"} />
          <RowField label="Lado" value={SIDE_LABEL[r.side] || r.side} />
          <RowField label="Prob." value={r.my_prob != null ? `${(r.my_prob * 100).toFixed(0)}%` : "—"} />
          <RowField label="Entró a" value={r.eff_price != null ? `$${(r.eff_price).toFixed(3)}` : "—"} />
          <RowField label="EV neto" tone={r.ev_net >= 0 ? "ok" : "fail"} value={r.ev_net != null ? signed(r.ev_net * 100, 1, "¢") : "—"} />
          <RowField
            label="Spot / a superar"
            value={
              r.spot != null && r.price_to_beat != null
                ? `${Number(r.spot).toLocaleString("en-US", { maximumFractionDigits: 0 })} / ${Number(r.price_to_beat).toLocaleString("en-US", { maximumFractionDigits: 0 })}`
                : "—"
            }
          />
          <RowField label="Quedan" value={r.remaining_s != null ? `${(r.remaining_s / 60).toFixed(1)} min` : "—"} />
          <RowField label="Señal" value={r.ts_signaled ? formatDateTime(parseTs(r.ts_signaled)) : "—"} />
        </>
      )}
    />
  );
}

function ResolvedTable({ rows }) {
  return (
    <RowCarousel
      items={rows}
      keyExtractor={(r) => r.id}
      emptyMessage="Todavía no hay señales BTC 15m resueltas."
      renderFields={(r) => {
        const won = r.outcome === "win";
        const isVoid = r.outcome === "void";
        const badgeClass = won ? "result-win" : isVoid ? "result-stop" : "result-loss";
        const badgeText = won ? "✅ GANÓ" : isVoid ? "⚪ ANULADA" : "❌ PERDIÓ";
        const ret =
          r.eff_price > 0 ? (won ? ((1 - r.eff_price) / r.eff_price) * 100 : -100) : null;
        return (
          <>
            <RowField label="Contrato" value={r.slug || "—"} />
            <RowField label="Lado" value={SIDE_LABEL[r.side] || r.side} />
            <RowField label="Resultado" tone={won ? "ok" : "fail"} value={<span className={`result-badge ${badgeClass}`}><WithIcons text={badgeText} /></span>} />
            <RowField label="Prob." value={r.my_prob != null ? `${(r.my_prob * 100).toFixed(0)}%` : "—"} />
            <RowField label="Entró a" value={r.eff_price != null ? `$${Number(r.eff_price).toFixed(3)}` : "—"} />
            <RowField label="Retorno" tone={ret >= 0 ? "ok" : "fail"} value={ret != null ? signed(ret, 0, "%") : "—"} />
            <RowField label="P&L" tone={r.pnl_dollars > 0 ? "ok" : r.pnl_dollars < 0 ? "fail" : ""} value={formatPnlDollars(r.pnl_dollars)} />
            <RowField label="Resuelto" value={r.ts_resolved ? formatDateTime(parseTs(r.ts_resolved)) : "—"} />
          </>
        );
      }}
    />
  );
}

function Breakdown({ rows }) {
  if (!rows || rows.length === 0) {
    return <p className="empty">Sin desglose todavía.</p>;
  }
  return (
    <div className="table-wrap">
      <table className="data-table">
        <thead>
          <tr>
            <th>Segmento</th>
            <th>N</th>
            <th>Win %</th>
            <th>Retorno / $</th>
            <th>P&L</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={`${r.dimension}-${r.value}`}>
              <td>
                {r.dimension === "side" ? "Lado" : r.dimension}: <strong>{SIDE_LABEL[r.value] || r.value}</strong>
              </td>
              <td>{r.n}</td>
              <td>{r.win_rate != null ? `${r.win_rate.toFixed(0)}%` : "—"}</td>
              <td className={r.avg_return_pct >= 0 ? "ok" : "fail"}>
                {r.avg_return_pct != null ? signed(r.avg_return_pct, 1, "%") : "—"}
              </td>
              <td>{r.pnl_total != null ? formatMoney(r.pnl_total) : "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function LiveRulesCard() {
  return (
    <div className="card">
      <h2>Reglas del mercado</h2>
      <p className="card-subtitle">
        Polymarket · Bitcoin Up or Down · 15 minutos. Paper trading (sin órdenes on-chain).
      </p>
      <ul style={{ margin: "8px 0 0", paddingLeft: 20, lineHeight: 1.55, color: "var(--text-2)", fontSize: 14 }}>
        <li>
          <strong>UP</strong> si el TWAP 60s de Chainlink BTC/USD al <em>final</em> del rango es ≥ al TWAP al{" "}
          <em>inicio</em> (<code>price_to_beat</code>). Si no, <strong>DOWN</strong>.
        </li>
        <li>
          Fuente de resolución:{" "}
          <a href="https://data.chain.link/streams/btc-usd-twap-60s-streams" target="_blank" rel="noreferrer">
            Chainlink BTC/USD TWAP 60s
          </a>
          — no el spot de exchanges.
        </li>
        <li>
          Entrada: compra al <strong>ask</strong> del CLOB si EV neto ≥ umbral (prob. modelo − precio − fee).
        </li>
        <li>
          Capital del módulo: <strong>$10</strong> · apuesta piso <strong>$1</strong> · máx. señales abiertas configurables.
        </li>
        <li>Una señal por contrato; se mantiene hasta la resolución oficial (hold-to-resolution).</li>
      </ul>
    </div>
  );
}

export default function Btc15mTab({ data }) {
  const [selectedWindow, setSelectedWindow] = useState("historico");
  const byWindow = data.btc15m_by_window || [];
  const selectedWin = byWindow.find((w) => w.window === selectedWindow) || byWindow[0];
  const stats = selectedWin ? selectedWin.stats : (data.btc15m_stats || { n: 0 });
  const calibration = selectedWin ? selectedWin.calibration : (data.btc15m_calibration || { n: 0, buckets: [] });

  return (
    <>
      <div className="card">
        <h2>BTC 15m · Polymarket (paper)</h2>
        <p className="card-subtitle">
          Sustituye al módulo Kalshi. Opera en papel los contratos <code>btc-updown-15m-*</code> de Polymarket:
          estima P(UP) con volatilidad de 1 min y el TWAP efectivo de Chainlink, mezcla con el mid del libro y
          compra UP o DOWN cuando hay ventaja neta tras comisión. Equity propio del módulo (arranque $10).
        </p>
      </div>

      <LiveRulesCard />

      <WindowSelect byWindow={byWindow} value={selectedWindow} onChange={setSelectedWindow} />
      <PerformanceCard
        title={`Rendimiento — BTC 15m${selectedWin ? ` · ${selectedWin.label}` : ""}`}
        subtitle="Retorno por dólar con comisión incluida. Clave: «Real − prometido»; si es negativo de forma sostenida, el modelo no tiene edge."
        emptyMessage="Sin señales resueltas todavía — las métricas aparecen al liquidar los primeros contratos de 15 min."
        statCards={buildStatCards(stats)}
      />
      <CalibrationCard
        title="Calibración — BTC 15m"
        subtitle="Agrupa por la probabilidad del lado comprado y compara con la frecuencia real de aciertos."
        emptyMessage="Todavía no hay señales resueltas para calibrar."
        calibration={calibration}
      />

      <EquityCard
        title="Equity — BTC 15m"
        subtitle="Capital simulado del módulo (arranque $10, stake piso $1)."
        points={data.equity_btc15m}
      />

      <div className="card">
        <h2>Desglose por lado</h2>
        <p className="card-subtitle">¿La ventaja está en UP, en DOWN, o en ninguno?</p>
        <Breakdown rows={data.btc15m_breakdown} />
      </div>

      <div className="card">
        <h2>Señales abiertas ({data.btc15m_open?.length || 0})</h2>
        <p className="card-subtitle">Contratos en curso con posición paper abierta (hold hasta resolución).</p>
        <OpenTable rows={data.btc15m_open} />
      </div>
      <div className="card">
        <h2>Historial reciente</h2>
        <ResolvedTable rows={data.btc15m_resolved} />
      </div>
    </>
  );
}
