"use client";

import { PerformanceCard, RowCarousel, RowField, formatDateTime, formatMoney, parseTs } from "../shared";

const signed = (v, digits = 2) =>
  v == null || Number.isNaN(Number(v)) ? null : `${Number(v) >= 0 ? "+" : ""}${Number(v).toFixed(digits)}`;

function normalizeOutcome(o) {
  return String(o || "").toLowerCase();
}

function computeBn15mStats(rows) {
  const valid = (rows || []).filter((r) => {
    const o = normalizeOutcome(r.outcome);
    return o === "win" || o === "loss";
  });
  if (!valid.length) {
    return { n: 0, win_rate: null, avg_ev: null, pnl_total: null };
  }
  const wins = valid.filter((r) => normalizeOutcome(r.outcome) === "win").length;
  const pnls = valid.map((r) => r.pnl_dollars).filter((p) => p != null);
  const evs = valid.map((r) => r.ev_net).filter((e) => e != null);
  return {
    n: valid.length,
    win_rate: (wins / valid.length) * 100,
    avg_ev: evs.length ? evs.reduce((a, b) => a + b, 0) / evs.length : null,
    pnl_total: pnls.length ? pnls.reduce((a, b) => a + b, 0) : null,
  };
}

function buildStatCards(stats) {
  if (!stats || stats.n === 0) return null;
  return [
    { label: "Señales", value: stats.n },
    {
      label: "Win rate",
      value: stats.win_rate != null ? stats.win_rate.toFixed(0) : null,
      suffix: "%",
      tone: stats.win_rate >= 55 ? "ok" : stats.win_rate < 45 ? "fail" : undefined,
    },
    {
      label: "EV medio",
      value: stats.avg_ev != null ? signed(stats.avg_ev, 3) : null,
    },
    {
      label: "PnL $",
      value: stats.pnl_total != null ? signed(stats.pnl_total, 2) : null,
      tone: stats.pnl_total >= 0 ? "ok" : "fail",
    },
  ];
}

function OpenRows({ rows }) {
  if (!rows?.length) {
    return <p className="empty">Sin señales paper abiertas en Binance 15m.</p>;
  }
  return (
    <RowCarousel
      items={rows}
      keyExtractor={(r) => r.id || `${r.slug}-${r.ts_signaled}`}
      renderFields={(r) => (
        <>
          <RowField label="Slug">{r.slug || "—"}</RowField>
          <RowField label="Lado">
            <span className="badge badge-live">{r.side || "—"}</span>
          </RowField>
          <RowField label="Ask">{r.market_price != null ? Number(r.market_price).toFixed(3) : "—"}</RowField>
          <RowField label="EV">{r.ev_net != null ? signed(r.ev_net, 3) : "—"}</RowField>
          <RowField label="p modelo">{r.my_prob != null ? `${(Number(r.my_prob) * 100).toFixed(0)}%` : "—"}</RowField>
          <RowField label="Stake">{r.stake_dollars != null ? formatMoney(r.stake_dollars) : "$1"}</RowField>
          <RowField label="Tier">{r.confidence_tier || "—"}</RowField>
          <RowField label="Señal">{formatDateTime(parseTs(r.ts_signaled))}</RowField>
          <RowField label="Cierra">{r.t_end ? formatDateTime(new Date(Number(r.t_end) * 1000)) : "—"}</RowField>
        </>
      )}
    />
  );
}

function ResolvedRows({ rows }) {
  if (!rows?.length) {
    return <p className="empty">Todavía no hay cierres paper. Aparecen cuando termina la ventana 15m.</p>;
  }
  return (
    <RowCarousel
      items={rows}
      keyExtractor={(r) => r.id || `${r.slug}-r`}
      renderFields={(r) => {
        const o = normalizeOutcome(r.outcome);
        const tone = o === "win" ? "ok" : o === "loss" ? "fail" : "";
        return (
          <>
            <RowField label="Slug">{r.slug || "—"}</RowField>
            <RowField label="Lado">{r.side || "—"}</RowField>
            <RowField label="Resultado">
              <span className={tone}>{(r.outcome || "—").toString().toUpperCase()}</span>
            </RowField>
            <RowField label="PnL">
              <span className={r.pnl_dollars >= 0 ? "ok" : "fail"}>
                {r.pnl_dollars != null ? signed(r.pnl_dollars, 3) : "—"}
              </span>
            </RowField>
            <RowField label="Ask">{r.market_price != null ? Number(r.market_price).toFixed(3) : "—"}</RowField>
            <RowField label="EV">{r.ev_net != null ? signed(r.ev_net, 3) : "—"}</RowField>
            <RowField label="Final">{r.final_price != null ? `$${Number(r.final_price).toFixed(0)}` : "—"}</RowField>
            <RowField label="Cerrado">{formatDateTime(parseTs(r.ts_resolved))}</RowField>
          </>
        );
      }}
    />
  );
}

export default function Binance15mTab({ data }) {
  const open = data.bn15m_open || [];
  const resolved = data.bn15m_resolved || [];
  const stats = data.bn15m_stats || computeBn15mStats(resolved);
  const loadError = data.bn15m_load_error;

  return (
    <>
      <div className="plain-summary">
        Binance Prediction · BTC Up/Down 15m · <strong>paper</strong> (sin órdenes reales). Stake ~$1.
        Requiere <code>BN15M_ENABLED</code> + API keys Binance y crons{" "}
        <code>/api/binance15m_cycle</code> · <code>/api/binance15m_resolve</code>.
      </div>
      {loadError && (
        <p className="page-note">
          No se pudo leer <code>bn15m_signals</code>: {loadError}. ¿Corriste la migración SQL?
        </p>
      )}
      <PerformanceCard
        title="Rendimiento — Binance 15m paper"
        subtitle="Win/loss sobre señales paper resueltas (proxy BTCUSDT inicio vs fin)."
        emptyMessage="Sin señales resueltas todavía en este módulo."
        statCards={buildStatCards(stats)}
      />
      <div className="card">
        <h2>Abiertas ({open.length})</h2>
        <p className="card-subtitle">Señales paper vivas hasta el cierre de la ventana 15m.</p>
        <OpenRows rows={open} />
      </div>
      <div className="card">
        <h2>Historial reciente</h2>
        <p className="card-subtitle">Últimos cierres paper (WIN / LOSS / VOID).</p>
        <ResolvedRows rows={resolved} />
      </div>
    </>
  );
}
