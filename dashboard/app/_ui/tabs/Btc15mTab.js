"use client";

import { useEffect, useMemo, useRef, useState } from "react";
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
import { computeEquityDrawdown, skipTallyToRows } from "../../../lib/btc15mStats.mjs";

const SIDE_LABEL = { UP: "UP", DOWN: "DOWN" };
const signed = (v, digits = 1, suffix = "") =>
  v === null || v === undefined ? null : `${v >= 0 ? "+" : ""}${v.toFixed(digits)}${suffix}`;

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
  sin_probabilidad: "Sin probabilidad modelo",
};

const GATE_CHIP = {
  edge: { label: "Edge", cls: "ok" },
  abierta: { label: "Abierta", cls: "ok" },
  fuera_ventana: { label: "Fuera de ventana", cls: "" },
  sin_ptb: { label: "Sin PTB", cls: "fail" },
  sin_edge: { label: "Sin edge", cls: "fail" },
  datos: { label: "Datos", cls: "fail" },
  max_open: { label: "Max open", cls: "" },
  evaluando: { label: "Evaluando", cls: "" },
};

function fmtUsd(n, d = 0) {
  if (n == null || Number.isNaN(n)) return "—";
  return `$${Number(n).toLocaleString("en-US", { maximumFractionDigits: d })}`;
}
function fmtPct(n, digits = 0) {
  if (n == null || Number.isNaN(n)) return "—";
  return `${(Number(n) * 100).toFixed(digits)}%`;
}
function fmtCents(n, digits = 1) {
  if (n == null || Number.isNaN(n)) return "—";
  return `${(Number(n) * 100).toFixed(digits)}¢`;
}
function fmtCountdown(s) {
  if (s == null) return "—";
  const sec = Math.max(0, Math.floor(Number(s)));
  const m = Math.floor(sec / 60);
  const r = sec % 60;
  return `${m}:${String(r).padStart(2, "0")}`;
}

function buildStatCards(stats) {
  if (!stats || stats.n === 0) return null;
  const gap = stats.edge_gap_pct;
  return [
    { label: "Señales", value: stats.n },
    { label: "Win rate", value: stats.win_rate != null ? stats.win_rate.toFixed(0) : null, suffix: "%", tone: stats.win_rate >= 55 ? "ok" : stats.win_rate < 45 ? "fail" : undefined },
    { label: "Retorno medio", value: stats.avg_return_pct != null ? signed(stats.avg_return_pct, 1) : null, suffix: "%", tone: stats.avg_return_pct >= 0 ? "ok" : "fail" },
    { label: "EV prometido", value: stats.avg_ev_promised_pct != null ? signed(stats.avg_ev_promised_pct, 1) : null, suffix: "%" },
    { label: "Real − prometido", value: gap != null ? signed(gap, 1) : null, suffix: "%", tone: gap == null ? undefined : gap >= 0 ? "ok" : "fail", info: "Si queda negativo de forma sostenida, el modelo no tiene ventaja real." },
    { label: "PnL $", value: stats.pnl_total != null ? signed(stats.pnl_total, 2) : null, tone: stats.pnl_total >= 0 ? "ok" : "fail" },
    { label: "Brier", value: stats.brier_score != null ? stats.brier_score.toFixed(3) : null, info: "Más bajo = mejor calibración de la probabilidad." },
    { label: "Log-loss", value: stats.log_loss != null ? stats.log_loss.toFixed(3) : null },
  ];
}

function BandTable({ title, subtitle, rows }) {
  if (!rows || rows.length === 0) return <p className="empty">Sin datos.</p>;
  const hasAny = rows.some((r) => r.n > 0);
  if (!hasAny) return <p className="empty">Todavía no hay suficientes señales resueltas.</p>;
  return (
    <div className="card">
      <h2>{title}</h2>
      {subtitle && <p className="card-subtitle">{subtitle}</p>}
      <div className="scroll" style={{ overflowX: "auto" }}>
        <table className="data-table">
          <thead>
            <tr>
              <th>Banda</th>
              <th>N</th>
              <th>Win%</th>
              <th>Ret. medio</th>
              <th>Gap</th>
              <th>Brier</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.key || r.label}>
                <td>{r.label}</td>
                <td>{r.n}</td>
                <td>{r.win_rate == null ? "—" : `${r.win_rate.toFixed(0)}%`}</td>
                <td className={r.avg_return_pct >= 0 ? "ok" : r.avg_return_pct < 0 ? "fail" : ""}>
                  {r.avg_return_pct == null ? "—" : signed(r.avg_return_pct, 1, "%")}
                </td>
                <td className={r.edge_gap_pct >= 0 ? "ok" : r.edge_gap_pct < 0 ? "fail" : ""}>
                  {r.edge_gap_pct == null ? "—" : signed(r.edge_gap_pct, 1, "%")}
                </td>
                <td>{r.brier_score == null ? "—" : r.brier_score.toFixed(3)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function EdgeSeriesCard({ series }) {
  if (!series || series.length < 2) {
    return (
      <div className="card">
        <h2>Edge real vs prometido</h2>
        <p className="empty">Se necesita un historial mínimo de señales resueltas.</p>
      </div>
    );
  }
  const W = 320;
  const H = 80;
  const gaps = series.map((s) => s.gap ?? 0);
  const min = Math.min(...gaps, 0);
  const max = Math.max(...gaps, 0);
  const span = max - min || 1;
  const y = (v) => H - ((v - min) / span) * (H - 8) - 4;
  const x = (i) => (i / (series.length - 1)) * (W - 4) + 2;
  const path = series.map((s, i) => `${i === 0 ? "M" : "L"}${x(i).toFixed(1)},${y(s.gap ?? 0).toFixed(1)}`).join(" ");
  const zeroY = y(0);
  return (
    <div className="card">
      <h2>Edge real − prometido (serie)</h2>
      <p className="card-subtitle">Por señal resuelta en orden temporal. Por encima de 0 el modelo cumple o supera lo prometido.</p>
      <svg viewBox={`0 0 ${W} ${H}`} width="100%" height={H} style={{ marginTop: 8 }} aria-hidden>
        <line x1="0" x2={W} y1={zeroY} y2={zeroY} stroke="var(--border, #333)" strokeWidth="1" />
        <path d={path} fill="none" stroke="var(--acc, #3d8bfd)" strokeWidth="2" />
      </svg>
      <p className="card-subtitle" style={{ fontSize: 12 }}>
        Último gap: {signed(series[series.length - 1].gap, 1, "%")} · n={series.length}
      </p>
    </div>
  );
}

function SkipHistogram({ tally }) {
  const rows = skipTallyToRows(tally);
  if (!rows.length) {
    return (
      <div className="card">
        <h2>Por qué no entra</h2>
        <p className="empty">El cycle aún no registró skips (o se reinició el contador).</p>
      </div>
    );
  }
  const max = Math.max(...rows.map((r) => r.n), 1);
  return (
    <div className="card">
      <h2>Por qué no entra</h2>
      <p className="card-subtitle">Histograma de motivos de descarte del cycle (acumulado en bot_state).</p>
      <div style={{ display: "grid", gap: 8, marginTop: 10 }}>
        {rows.map((r) => (
          <div key={r.reason}>
            <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13 }}>
              <span>{SKIP_LABEL[r.reason] || r.reason}</span>
              <span>{r.n}</span>
            </div>
            <div style={{ height: 6, borderRadius: 4, background: "var(--border, #222)", overflow: "hidden" }}>
              <div style={{ width: `${(r.n / max) * 100}%`, height: "100%", background: "var(--acc, #3d8bfd)", borderRadius: 4 }} />
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

function Sparkline({ series, ptb }) {
  if (!series || series.length < 2) return null;
  const W = 280;
  const H = 48;
  const xs = series.map((p) => p.px);
  const min = Math.min(...xs, ptb ?? Infinity);
  const max = Math.max(...xs, ptb ?? -Infinity);
  const span = max - min || 1;
  const y = (v) => H - ((v - min) / span) * (H - 6) - 3;
  const x = (i) => (i / (series.length - 1)) * (W - 2) + 1;
  const path = series.map((p, i) => `${i === 0 ? "M" : "L"}${x(i).toFixed(1)},${y(p.px).toFixed(1)}`).join(" ");
  const ptbY = ptb != null ? y(ptb) : null;
  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" height={H} aria-label="Spot vs price to beat">
      {ptbY != null && <line x1="0" x2={W} y1={ptbY} y2={ptbY} stroke="var(--warn, #f2b23a)" strokeDasharray="4 3" strokeWidth="1" />}
      <path d={path} fill="none" stroke="var(--acc, #3d8bfd)" strokeWidth="1.8" />
    </svg>
  );
}

function Timeline({ live }) {
  if (!live?.t_start || !live?.t_end) return null;
  const now = Date.now() / 1000;
  const a = live.t_start;
  const b = live.t_end;
  const midEntry = a + 60;
  const entryEnd = a + (900 - 180); // rough
  const pct = (t) => Math.min(100, Math.max(0, ((t - a) / (b - a)) * 100));
  return (
    <div style={{ marginTop: 12 }}>
      <div className="lab" style={{ fontSize: 12, color: "var(--text-2)", marginBottom: 6 }}>Timeline del contrato</div>
      <div style={{ position: "relative", height: 10, borderRadius: 6, background: "var(--border, #222)" }}>
        <div style={{ position: "absolute", left: `${pct(midEntry)}%`, width: 2, height: "100%", background: "var(--text-3, #666)" }} title="min elapsed" />
        <div style={{ position: "absolute", left: 0, width: `${pct(now)}%`, height: "100%", background: "var(--acc, #3d8bfd)", borderRadius: 6, opacity: 0.7 }} />
      </div>
      <div style={{ display: "flex", justifyContent: "space-between", fontSize: 11, color: "var(--text-2)", marginTop: 4 }}>
        <span>Inicio</span>
        <span>Entrada típica</span>
        <span>Cierre</span>
      </div>
    </div>
  );
}

function LiveEvalCard({ onOpenSignal }) {
  const [live, setLive] = useState(null);
  const [err, setErr] = useState(null);
  const [loading, setLoading] = useState(true);
  const [nowTs, setNowTs] = useState(() => Date.now() / 1000);
  const prevOpen = useRef(null);

  useEffect(() => {
    const id = setInterval(() => setNowTs(Date.now() / 1000), 1000);
    return () => clearInterval(id);
  }, []);

  useEffect(() => {
    let cancelled = false;
    let timer;
    async function tick() {
      try {
        const res = await fetch("/api/btc15m_status", { cache: "no-store" });
        const body = await res.json();
        if (!cancelled) {
          setLive(body);
          setErr(body.status === "error" ? body.detail || "error" : null);
          setLoading(false);
          const openKey = body.has_open_on_slug ? body.slug : body.would_trade ? `edge:${body.slug}:${body.side}` : null;
          if (openKey && prevOpen.current !== openKey) {
            onOpenSignal && onOpenSignal(body);
          }
          prevOpen.current = openKey;
        }
      } catch (e) {
        if (!cancelled) {
          setErr(e.message || "fetch failed");
          setLoading(false);
        }
      }
      if (!cancelled) timer = setTimeout(tick, 15000);
    }
    tick();
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [onOpenSignal]);

  const remaining =
    live?.t_end != null ? Math.max(0, live.t_end - nowTs) : live?.remaining_s;
  const progress =
    live?.t_start && live?.t_end
      ? Math.min(100, Math.max(0, ((nowTs - live.t_start) / (live.t_end - live.t_start)) * 100))
      : null;

  const gate = live?.gate_label || (live?.would_trade ? "edge" : live?.skip_reason) || "evaluando";
  const chip = GATE_CHIP[gate] || GATE_CHIP.evaluando;

  const signalText = live?.would_trade
    ? `COMPRAR ${live.side}`
    : live?.has_open_on_slug
      ? `ABIERTA · ${live.open_on_slug?.side || live.side || "—"}`
      : loading
        ? "Cargando…"
        : "SIN ENTRADA";

  const signalClass = live?.would_trade || live?.has_open_on_slug ? "ok" : "fail";
  const why = live?.would_trade
    ? `Edge neto ${fmtCents(live.ev_net)} · stake $${live.stake_usd ?? 1}`
    : SKIP_LABEL[live?.skip_reason] || live?.skip_reason || live?.detail || err || "—";

  const dist = live?.distance ?? (live?.spot != null && live?.price_to_beat != null ? live.spot - live.price_to_beat : null);
  const chosenBook = live?.side === "DOWN" ? live?.book_down : live?.book_up;

  return (
    <div className="card">
      <div className="card-head">
        <div>
          <h2>Señal actual · BTC 15m</h2>
          <p className="card-subtitle">
            Evaluación en vivo (paper). Misma lógica que el cycle — no envía órdenes desde el panel.
          </p>
        </div>
        <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          <span className={`status ${chip.cls === "fail" ? "halted" : "online"}`}>{chip.label}</span>
          <span className={`status ${live?.enabled === false ? "halted" : "online"}`}>
            {live?.enabled === false ? "Off" : loading ? "…" : "En vivo"}
          </span>
        </div>
      </div>

      <div style={{ marginTop: 12, display: "flex", flexWrap: "wrap", gap: 12, alignItems: "baseline" }}>
        <div className={signalClass} style={{ fontSize: "clamp(28px, 5vw, 40px)", fontWeight: 700, lineHeight: 1.1 }}>
          {signalText}
        </div>
        {(live?.confidence_tier || live?.would_trade) && live?.confidence_tier && (
          <span style={{ fontSize: 13, fontWeight: 650, padding: "4px 10px", borderRadius: 99, border: "1px solid var(--border)" }}>
            Tier {live.confidence_tier}
          </span>
        )}
        {live?.side && (
          <span
            style={{
              fontSize: 13,
              fontWeight: 650,
              padding: "4px 10px",
              borderRadius: 99,
              border: "1px solid var(--border)",
              color: live.side === "UP" ? "var(--pos)" : "var(--neg)",
            }}
          >
            {live.side}
          </span>
        )}
      </div>
      <p className="card-subtitle" style={{ marginTop: 6 }}>{why}</p>

      <div
        style={{
          marginTop: 14,
          display: "grid",
          gridTemplateColumns: "repeat(auto-fill, minmax(130px, 1fr))",
          gap: "10px 16px",
        }}
      >
        <RowField label="Contrato" value={
          live?.slug ? (
            <a href={live.polymarket_url || `https://polymarket.com/event/${live.slug}`} target="_blank" rel="noreferrer">
              {String(live.slug).replace("btc-updown-15m-", "…")}
            </a>
          ) : "—"
        } />
        <RowField label="Countdown" value={fmtCountdown(remaining)} />
        <RowField label="Spot" value={fmtUsd(live?.spot)} />
        <RowField label="A superar (TWAP)" value={fmtUsd(live?.price_to_beat)} />
        <RowField
          label="Distancia"
          value={dist == null ? "—" : `${dist >= 0 ? "+" : ""}${Number(dist).toFixed(0)}${live?.distance_bps != null ? ` (${signed(live.distance_bps, 1, " bp")})` : ""}`}
        />
        <RowField label="σ / min" value={live?.sigma_bp_min != null ? `${live.sigma_bp_min} bp` : "—"} />
        <RowField label="P(UP) modelo" value={fmtPct(live?.model_p_up)} />
        <RowField label="P(UP) mezclada" value={fmtPct(live?.blended_p_up)} />
        <RowField label="Mid UP / DOWN" value={`${fmtPct(live?.mid_up, 0)} / ${fmtPct(live?.mid_down, 0)}`} />
      </div>

      {chosenBook && (
        <div style={{ marginTop: 12, fontSize: 13 }}>
          <span style={{ color: "var(--text-2)" }}>Libro {live?.side || "ref"} · </span>
          bid {fmtCents(chosenBook.bid, 0)} · ask {fmtCents(chosenBook.ask, 0)}
          {chosenBook.bid != null && chosenBook.ask != null && (
            <span> · spread {fmtCents(chosenBook.ask - chosenBook.bid, 1)}</span>
          )}
        </div>
      )}

      <div style={{ marginTop: 12 }}>
        <div className="lab" style={{ fontSize: 12, color: "var(--text-2)", marginBottom: 4 }}>
          Spot 1m vs price to beat (línea punteada)
        </div>
        <Sparkline series={live?.spot_series} ptb={live?.price_to_beat} />
      </div>

      {progress != null && (
        <div style={{ marginTop: 12 }}>
          <div className="lab" style={{ fontSize: 12, color: "var(--text-2)", marginBottom: 6 }}>
            Tramo 15 min · cierra {live?.t_end ? new Date(live.t_end * 1000).toLocaleTimeString() : "—"} · {fmtCountdown(remaining)}
          </div>
          <div style={{ height: 8, borderRadius: 6, background: "var(--border, #222)", overflow: "hidden" }}>
            <div style={{ width: `${progress}%`, height: "100%", background: "var(--acc, #3d8bfd)", borderRadius: 6 }} />
          </div>
        </div>
      )}
      <Timeline live={live} />

      <div style={{ marginTop: 12, display: "grid", gap: 4, fontSize: 13 }}>
        {["up", "down"].map((k) => {
          const s = live?.[k];
          if (!s) return null;
          return (
            <div key={k}>
              <strong>{s.side}</strong> · p {fmtPct(s.prob)} · ask {fmtCents(s.ask, 0)} · EV {fmtCents(s.ev_net)}
              {s.pass ? <span className="ok"> · pasa</span> : s.blockers?.[0] ? ` · ${s.blockers[0]}` : ""}
            </div>
          );
        })}
      </div>

      <p className="card-subtitle" style={{ marginTop: 12, fontSize: 12 }}>
        Abiertas {live?.open_count ?? "—"}/{live?.max_open ?? "—"} · stake ${live?.stake_usd ?? 1} · equity inicio ${live?.starting_equity ?? 10} · {live?.model_version || "—"}
        {live?.ts ? ` · ${new Date(live.ts).toLocaleTimeString()}` : ""}
      </p>
      <SkipHistogram tally={live?.skip_tally} />
    </div>
  );
}

function EquityModuleCard({ points }) {
  const dd = useMemo(() => computeEquityDrawdown(points), [points]);
  const sub = [
    "Capital paper del módulo (arranque $10, stake piso $1).",
    dd.last != null ? `Ahora ${fmtUsd(dd.last, 2)}.` : null,
    dd.dd_pct != null ? `DD actual ${dd.dd_pct.toFixed(1)}% (máx ${dd.max_dd_pct?.toFixed(1)}%).` : null,
    dd.peak != null ? `Pico ${fmtUsd(dd.peak, 2)}.` : null,
  ].filter(Boolean).join(" ");
  return <EquityCard title="Equity — BTC 15m" subtitle={sub} points={points} />;
}

function OpenTable({ rows }) {
  if (!rows?.length) return <p className="empty">Sin señales BTC 15m abiertas ahora mismo.</p>;
  return (
    <RowCarousel
      rows={rows}
      renderRow={(r) => (
        <WithIcons>
          <RowField label="Lado" value={SIDE_LABEL[r.side] || r.side} />
          <RowField label="Slug" value={r.slug?.replace?.("btc-updown-15m-", "…") || r.slug} />
          <RowField label="Entrada" value={fmtCents(r.market_price ?? r.eff_price, 0)} />
          <RowField label="p modelo" value={fmtPct(r.my_prob)} />
          <RowField label="EV al entrar" value={fmtCents(r.ev_net)} />
          <RowField label="Spot / PTB" value={`${fmtUsd(r.spot)} / ${fmtUsd(r.price_to_beat)}`} />
          <RowField label="σ" value={r.sigma_min != null ? `${(r.sigma_min * 10000).toFixed(1)} bp` : "—"} />
          <RowField label="Restantes" value={r.remaining_s != null ? fmtCountdown(r.remaining_s) : "—"} />
          <RowField label="Señal" value={formatDateTime(parseTs(r.ts_signaled))} />
        </WithIcons>
      )}
    />
  );
}

function ResolvedTable({ rows }) {
  if (!rows?.length) return <p className="empty">Todavía no hay señales BTC 15m resueltas.</p>;
  return (
    <RowCarousel
      rows={rows}
      renderRow={(r) => (
        <WithIcons>
          <RowField label="Lado" value={SIDE_LABEL[r.side] || r.side} />
          <RowField label="Resultado" value={r.outcome} />
          <RowField label="PnL" value={formatPnlDollars(r.pnl_dollars)} />
          <RowField label="Entrada" value={fmtCents(r.eff_price, 1)} />
          <RowField label="p" value={fmtPct(r.my_prob)} />
          <RowField label="Spot/PTB" value={`${fmtUsd(r.spot)} / ${fmtUsd(r.price_to_beat)}`} />
          <RowField label="Resuelto" value={formatDateTime(parseTs(r.ts_resolved))} />
        </WithIcons>
      )}
    />
  );
}

function Breakdown({ rows }) {
  if (!rows?.length) return <p className="empty">Sin desglose todavía.</p>;
  return (
    <div className="scroll" style={{ overflowX: "auto" }}>
      <table className="data-table">
        <thead>
          <tr>
            <th>Lado</th>
            <th>N</th>
            <th>Win%</th>
            <th>Ret.</th>
            <th>Gap</th>
            <th>PnL</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.side}>
              <td>{r.side}</td>
              <td>{r.n}</td>
              <td>{r.win_rate == null ? "—" : `${r.win_rate.toFixed(0)}%`}</td>
              <td>{r.avg_return_pct == null ? "—" : signed(r.avg_return_pct, 1, "%")}</td>
              <td>{r.edge_gap_pct == null ? "—" : signed(r.edge_gap_pct, 1, "%")}</td>
              <td>{r.pnl_total == null ? "—" : signed(r.pnl_total, 2)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function exportCsv(filename, rows) {
  if (!rows?.length) return;
  const keys = Object.keys(rows[0]);
  const esc = (v) => {
    const s = v == null ? "" : String(v);
    return /[" ,\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const lines = [keys.join(","), ...rows.map((r) => keys.map((k) => esc(r[k])).join(","))];
  const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

export default function Btc15mTab({ data }) {
  const [selectedWindow, setSelectedWindow] = useState("historico");
  const [view, setView] = useState("todo"); // todo | vivo | stats | historial
  const [sound, setSound] = useState(false);
  const byWindow = data.btc15m_by_window || [];
  const selectedWin = byWindow.find((w) => w.window === selectedWindow) || byWindow[0];
  const stats = selectedWin ? selectedWin.stats : data.btc15m_stats || { n: 0 };
  const calibration = selectedWin ? selectedWin.calibration : data.btc15m_calibration || { n: 0, buckets: [] };

  useEffect(() => {
    try {
      setSound(localStorage.getItem("btc15m_sound") === "1");
    } catch { /* ignore */ }
  }, []);

  function toggleSound() {
    setSound((v) => {
      const next = !v;
      try {
        localStorage.setItem("btc15m_sound", next ? "1" : "0");
      } catch { /* ignore */ }
      return next;
    });
  }

  const onOpenSignal = useMemo(
    () => (body) => {
      if (!sound) return;
      try {
        const ctx = new (window.AudioContext || window.webkitAudioContext)();
        const o = ctx.createOscillator();
        const g = ctx.createGain();
        o.connect(g);
        g.connect(ctx.destination);
        o.frequency.value = body.would_trade ? 880 : 520;
        g.gain.value = 0.04;
        o.start();
        setTimeout(() => {
          o.stop();
          ctx.close();
        }, 180);
      } catch { /* ignore */ }
    },
    [sound],
  );

  const showLive = view === "todo" || view === "vivo";
  const showStats = view === "todo" || view === "stats";
  const showHist = view === "todo" || view === "historial";

  return (
    <>
      <div className="card">
        <h2>BTC 15m · Polymarket (paper)</h2>
        <p className="card-subtitle">
          Sustituye al módulo Kalshi. Opera en papel los contratos <code>btc-updown-15m-*</code>: estima P(UP) con volatilidad de 1 min
          y el TWAP efectivo de Chainlink, mezcla con el mid del libro y compra UP o DOWN cuando hay ventaja neta tras comisión.
          <strong> Capital del módulo: $10 · apuesta piso $1</strong> (sin órdenes on-chain).
        </p>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginTop: 12 }}>
          {[
            ["todo", "Todo"],
            ["vivo", "En vivo"],
            ["stats", "Análisis"],
            ["historial", "Historial"],
          ].map(([id, lab]) => (
            <button
              key={id}
              type="button"
              className="btn"
              onClick={() => setView(id)}
              style={{
                opacity: view === id ? 1 : 0.7,
                borderColor: view === id ? "var(--acc, #3d8bfd)" : undefined,
              }}
            >
              {lab}
            </button>
          ))}
          <button type="button" className="btn" onClick={toggleSound}>
            Sonido {sound ? "on" : "off"}
          </button>
          <button
            type="button"
            className="btn"
            onClick={() => exportCsv("btc15m_resolved.csv", data.btc15m_resolved || [])}
            disabled={!data.btc15m_resolved?.length}
          >
            Export CSV resueltas
          </button>
          <button
            type="button"
            className="btn"
            onClick={() => exportCsv("btc15m_open.csv", data.btc15m_open || [])}
            disabled={!data.btc15m_open?.length}
          >
            Export CSV abiertas
          </button>
        </div>
      </div>

      <div className="card">
        <h2>Reglas del mercado</h2>
        <p className="card-subtitle">
          UP si el TWAP 60s Chainlink BTC/USD al final del rango es ≥ al TWAP al inicio (<code>price_to_beat</code>). Si no, DOWN.
          Fuente:{" "}
          <a href="https://data.chain.link/streams/btc-usd-twap-60s-streams" target="_blank" rel="noreferrer">
            Chainlink BTC/USD TWAP 60s
          </a>
          . Hold hasta resolución oficial.
        </p>
      </div>

      {showLive && <LiveEvalCard onOpenSignal={onOpenSignal} />}

      {showStats && (
        <>
          <WindowSelect byWindow={byWindow} value={selectedWindow} onChange={setSelectedWindow} />
          <PerformanceCard
            title={`Rendimiento — BTC 15m${selectedWin ? ` · ${selectedWin.label}` : ""}`}
            subtitle="Retorno por dólar apostado. «Real − prometido» negativo de forma sostenida = sin ventaja."
            emptyMessage="Sin señales resueltas todavía — las métricas aparecen al liquidar los primeros contratos de 15 min."
            statCards={buildStatCards(stats)}
          />
          <CalibrationCard
            title="Calibración — BTC 15m"
            subtitle="Probabilidad del lado comprado vs frecuencia real de aciertos."
            emptyMessage="Todavía no hay señales resueltas para calibrar."
            calibration={calibration}
          />
          <EquityModuleCard points={data.equity_btc15m} />
          <EdgeSeriesCard series={data.btc15m_edge_series} />
          <div className="card">
            <h2>Desglose por lado</h2>
            <p className="card-subtitle">¿La ventaja está en UP, en DOWN, o en ninguno?</p>
            <Breakdown rows={data.btc15m_breakdown} />
          </div>
          <BandTable
            title="Por tiempo restante al entrar"
            subtitle="El edge suele cambiar entre el inicio y el final del tramo de 15 min."
            rows={data.btc15m_by_remaining}
          />
          <BandTable
            title="Por banda de precio (ask)"
            subtitle="Hit rate condicional según lo «caro» o «barato» del contrato."
            rows={data.btc15m_by_price}
          />
          <BandTable
            title="Por régimen de volatilidad"
            subtitle="σ realizada 1m en bp/min al entrar."
            rows={data.btc15m_by_sigma}
          />
          <BandTable
            title="Por distancia al TWAP"
            subtitle="|spot − price_to_beat| en basis points al entrar."
            rows={data.btc15m_by_distance}
          />
        </>
      )}

      {showHist && (
        <>
          <div className="card">
            <h2>Señales abiertas ({data.btc15m_open?.length || 0})</h2>
            <p className="card-subtitle">Posición paper abierta (hold hasta resolución).</p>
            <OpenTable rows={data.btc15m_open} />
          </div>
          <div className="card">
            <h2>Historial reciente</h2>
            <ResolvedTable rows={data.btc15m_resolved} />
          </div>
        </>
      )}
    </>
  );
}
