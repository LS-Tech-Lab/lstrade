"use client";

import { useEffect, useState } from "react";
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


const SKIP_LABEL = {
  sin_edge: "Sin ventaja neta suficiente",
  ventana_de_tiempo: "Fuera de ventana de entrada",
  muy_temprano: "Demasiado pronto en el tramo",
  sin_price_to_beat: "Aún no hay TWAP inicial (price to beat)",
  sin_volatilidad: "Volatilidad no calculable",
  contrato_no_encontrado: "Contrato no encontrado en Gamma",
  max_open: "Tope de señales abiertas",
  ya_hay_señal_en_este_contrato: "Ya hay señal paper en este contrato",
  disabled: "Módulo desactivado",
  spot_stale: "Spot BTC desactualizado",
  sin_contrato: "Sin contrato",
  precio_fuera_rango: "Ask fuera de rango",
  spread_alto: "Spread demasiado amplio",
  ev_bajo: "EV bajo el umbral",
  sin_ask: "Sin ask en el libro",
};

function fmtUsd(n) {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return `$${Number(n).toLocaleString("en-US", { maximumFractionDigits: 0 })}`;
}
function fmtPct(n, digits = 0) {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return `${(Number(n) * 100).toFixed(digits)}%`;
}
function fmtCents(n, digits = 1) {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return `${(Number(n) * 100).toFixed(digits)}¢`;
}
function fmtMin(s) {
  if (s === null || s === undefined) return "—";
  const m = Math.max(0, Number(s)) / 60;
  return `${m.toFixed(1)} min`;
}

function SideMini({ label, side }) {
  if (!side) {
    return (
      <div className="row-field">
        <span className="row-field-label">{label}</span>
        <span className="row-field-value">—</span>
      </div>
    );
  }
  const ok = side.pass;
  return (
    <div className="row-field">
      <span className="row-field-label">{label}</span>
      <span className={`row-field-value ${ok ? "ok" : ""}`}>
        p {fmtPct(side.prob)} · ask {fmtCents(side.ask, 0)} · EV {side.ev_net == null ? "—" : fmtCents(side.ev_net)}
        {ok ? " · pasa" : side.blockers?.length ? ` · ${side.blockers[0]}` : ""}
      </span>
    </div>
  );
}

function LiveEvalCard() {
  const [live, setLive] = useState(null);
  const [err, setErr] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    let timer;
    async function tick() {
      try {
        const res = await fetch("/api/btc15m_status", { cache: "no-store" });
        const body = await res.json();
        if (!cancelled) {
          setLive(body);
          setErr(body.status === "error" ? (body.detail || "error") : null);
          setLoading(false);
        }
      } catch (e) {
        if (!cancelled) {
          setErr(e.message || "fetch failed");
          setLoading(false);
        }
      }
      if (!cancelled) timer = setTimeout(tick, 20000);
    }
    tick();
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, []);

  const remaining = live?.remaining_s;
  const tEnd = live?.t_end;
  const progress =
    live?.t_start && live?.t_end
      ? Math.min(100, Math.max(0, ((Date.now() / 1000 - live.t_start) / (live.t_end - live.t_start)) * 100))
      : null;

  const signalText = live?.would_trade
    ? `COMPRAR ${live.side}`
    : live?.has_open_on_slug
      ? `ABIERTA · ${live.open_on_slug?.side || live.side || "—"}`
      : live?.skip_reason
        ? "SIN ENTRADA"
        : loading
          ? "Cargando…"
          : "—";

  const signalClass = live?.would_trade ? "ok" : live?.has_open_on_slug ? "" : "fail";
  const why =
    live?.would_trade
      ? `Edge neto ${fmtCents(live.ev_net)} · stake $${live.stake_usd ?? 1}`
      : SKIP_LABEL[live?.skip_reason] || live?.skip_reason || live?.detail || (loading ? "Consultando backend…" : err || "—");

  const dist =
    live?.spot != null && live?.price_to_beat != null
      ? live.spot - live.price_to_beat
      : null;

  return (
    <div className="card">
      <div className="card-head">
        <div>
          <h2>Señal actual · BTC 15m</h2>
          <p className="card-subtitle">
            Evaluación en vivo del contrato Polymarket (paper). Misma lógica que el cycle; no abre órdenes desde el panel.
          </p>
        </div>
        <span className={`status ${live?.enabled === false ? "halted" : "online"}`}>
          {live?.enabled === false ? "Off" : loading ? "…" : "En vivo"}
        </span>
      </div>

      {err && !live?.slug && (
        <p className="empty" role="status">No se pudo cargar el estado: {err}</p>
      )}

      <div style={{ marginTop: 12 }}>
        <div className="lab" style={{ fontSize: 12, color: "var(--text-2)", marginBottom: 4 }}>
          Decisión del modelo
        </div>
        <div className={signalClass} style={{ fontSize: "clamp(28px, 5vw, 40px)", fontWeight: 700, lineHeight: 1.1 }}>
          {signalText}
        </div>
        <p className="card-subtitle" style={{ marginTop: 6 }}>{why}</p>
      </div>

      <div className="row-fields" style={{ marginTop: 14, display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(140px, 1fr))", gap: "10px 18px" }}>
        <div className="row-field">
          <span className="row-field-label">Contrato</span>
          <span className="row-field-value" style={{ fontSize: 13 }}>
            {live?.slug ? (
              <a href={live.polymarket_url || `https://polymarket.com/event/${live.slug}`} target="_blank" rel="noreferrer">
                {live.slug.replace("btc-updown-15m-", "…")}
              </a>
            ) : "—"}
          </span>
        </div>
        <div className="row-field">
          <span className="row-field-label">Quedan</span>
          <span className="row-field-value">{fmtMin(remaining)}</span>
        </div>
        <div className="row-field">
          <span className="row-field-label">Spot</span>
          <span className="row-field-value">{fmtUsd(live?.spot)}</span>
        </div>
        <div className="row-field">
          <span className="row-field-label">A superar (TWAP)</span>
          <span className="row-field-value">{fmtUsd(live?.price_to_beat)}</span>
        </div>
        <div className="row-field">
          <span className="row-field-label">Distancia</span>
          <span className={`row-field-value ${dist == null ? "" : dist >= 0 ? "ok" : "fail"}`}>
            {dist == null ? "—" : `${dist >= 0 ? "+" : ""}${dist.toFixed(0)}`}
          </span>
        </div>
        <div className="row-field">
          <span className="row-field-label">σ / min</span>
          <span className="row-field-value">{live?.sigma_bp_min != null ? `${live.sigma_bp_min} bp` : "—"}</span>
        </div>
        <div className="row-field">
          <span className="row-field-label">P(UP) modelo</span>
          <span className="row-field-value">{fmtPct(live?.model_p_up)}</span>
        </div>
        <div className="row-field">
          <span className="row-field-label">P(UP) mezclada</span>
          <span className="row-field-value">{fmtPct(live?.blended_p_up)}</span>
        </div>
        <div className="row-field">
          <span className="row-field-label">Mid UP / DOWN</span>
          <span className="row-field-value">{fmtPct(live?.mid_up, 0)} / {fmtPct(live?.mid_down, 0)}</span>
        </div>
      </div>

      {progress != null && (
        <div style={{ marginTop: 14 }}>
          <div className="lab" style={{ fontSize: 12, color: "var(--text-2)", marginBottom: 6 }}>
            Tramo 15 min · cierra {tEnd ? new Date(tEnd * 1000).toLocaleTimeString() : "—"}
          </div>
          <div style={{ height: 8, borderRadius: 6, background: "var(--border, #222a33)", overflow: "hidden" }}>
            <div style={{ width: `${progress}%`, height: "100%", background: "var(--acc, #3d8bfd)", borderRadius: 6 }} />
          </div>
        </div>
      )}

      <div style={{ marginTop: 14, display: "grid", gap: 6 }}>
        <SideMini label="Lado UP" side={live?.up} />
        <SideMini label="Lado DOWN" side={live?.down} />
      </div>

      <p className="card-subtitle" style={{ marginTop: 12, fontSize: 12 }}>
        Abiertas {live?.open_count ?? "—"}/{live?.max_open ?? "—"} · stake ${live?.stake_usd ?? 1} · {live?.model_version || "—"}
        {live?.ts ? ` · ${new Date(live.ts).toLocaleTimeString()}` : ""}
      </p>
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

      <LiveEvalCard />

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
