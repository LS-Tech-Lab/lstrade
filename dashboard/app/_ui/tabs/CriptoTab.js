"use client";

import { Fragment, useEffect, useRef, useState } from "react";
import { DimensionTable, EquityCard, GLOSSARY, Glossary, Icon, Info, PerformanceCard, PlainSummary, RowCarousel, RowField, WindowSelect, WithIcons, directionLabel, formatDateTime, formatMoney, formatPnlDollars, formatTime, parseTs } from "../shared";

// Traduce los códigos internos (los mismos que usa el motor en Python) a
// una frase corta y clara — evita que alguien sin contexto tenga que
// adivinar qué significa "paper_logged_no_telegram".
function decisionLabel(code) {
  const map = {
    auto_executed: "Ejecutada automáticamente",
    approved: "Aprobada por vos",
    rejected: "Rechazada por vos",
    blocked: "Bloqueada por riesgo",
    paper_logged: "Registrada (modo papel)",
    paper_logged_no_telegram: "Registrada (papel, sin Telegram)",
    pending_approval: "Esperando tu aprobación",
    watchlist: "En observación",
  };
  return map[code] || code;
}

// Estado en palabras simples para un valor de RSI — mismos umbrales que
// signal_engine.py (78 sobrecompra, 22 sobreventa) para que lo que se ve
// acá coincida con lo que el bot realmente filtra.
function rsiState(value) {
  if (value === null || value === undefined) return { text: "Sin datos", tone: "" };
  if (value > 78) return { text: "Sobrecomprado — riesgo de corrección", tone: "fail" };
  if (value < 22) return { text: "Sobrevendido — riesgo de rebote", tone: "fail" };
  if (value > 65 || value < 35) return { text: "Acercándose al extremo", tone: "warn" };
  return { text: "En rango neutral", tone: "ok" };
}

// El bot guarda un snapshot por símbolo en cada ciclo — el cron externo
// (cron-job.org) hoy dispara /api/cycle cada ~10 minutos, así que un
// snapshot recién guardado siempre debería tener pocos minutos. Si algo
// se rompe en el medio (cron caído, símbolo con error, un método que
// falta como pasó con record_indicator_snapshot), el dato queda "clavado"
// sin ningún error visible — la única señal de que algo anda mal es que
// deja de cambiar. Esto lo hace explícito en vez de exigir que alguien
// note "che, esto no varía desde ayer".
const FRESHNESS_WARN_MINUTES = 20;

// 2x el intervalo esperado del cron
const FRESHNESS_FAIL_MINUTES = 60;

// 6x — casi seguro que el cron dejó de correr

function freshnessState(ts) {
  if (!ts) return { minutes: null, text: "Sin datos", tone: "" };
  const minutes = (Date.now() - parseTs(ts).getTime()) / 60000;
  if (minutes >= FRESHNESS_FAIL_MINUTES) {
    return { minutes, text: `Sin actualizar hace ${Math.round(minutes)} min — revisá el cron`, tone: "fail" };
  }
  if (minutes >= FRESHNESS_WARN_MINUTES) {
    return { minutes, text: `Desactualizado (${Math.round(minutes)} min)`, tone: "warn" };
  }
  return { minutes, text: minutes < 1 ? "Al día" : `Hace ${Math.round(minutes)} min`, tone: "ok" };
}

// Arma el texto del tooltip de "Trades cerrados" con el detalle de POR QUÉ
// se cerró cada operación (ver breakdown en computeStats, route.js) --
// separado de win_rate/profit_factor para que se entienda que salir por
// stop no siempre es sinónimo de perder (ver trailing_partial).
function buildCryptoBreakdownText(breakdown) {
  if (!breakdown) return null;
  const fmtR = (r) => (r >= 0 ? `+${r.toFixed(1)}` : r.toFixed(1));
  const parts = [];
  if (breakdown.target.n > 0) {
    parts.push(`${breakdown.target.n} por target fijo (${fmtR(breakdown.target.sum_r)}R, salida diseñada del sistema)`);
  }
  if (breakdown.full_stop.n > 0) {
    parts.push(`${breakdown.full_stop.n} por stop completo (${fmtR(breakdown.full_stop.sum_r)}R)`);
  }
  if (breakdown.trailing_partial.n > 0) {
    parts.push(`${breakdown.trailing_partial.n} por trailing stop que cerraron en verde (${fmtR(breakdown.trailing_partial.sum_r)}R)`);
  }
  if (breakdown.breakeven.n > 0) {
    parts.push(`${breakdown.breakeven.n} en punto de equilibrio (0R, stop movido a la entrada)`);
  }
  return parts.length > 0 ? `Motivo de cierre: ${parts.join("; ")}.` : null;
}

function buildCryptoStatCards(stats, showProfitFactor) {
  if (!stats || stats.n === 0) return null;
  const winTone = stats.win_rate >= 50 ? "ok" : "fail";
  const breakdownText = buildCryptoBreakdownText(stats.breakdown);
  const cards = [
    { label: "Trades cerrados", value: stats.n, info: breakdownText || undefined, wide: true },
    { label: "Win rate", value: stats.win_rate?.toFixed(1), suffix: "%", tone: winTone, barPct: stats.win_rate,
      info: GLOSSARY.find(([k]) => k === "Win rate")[1] },
  ];
  if (stats.expectancy_r !== undefined && stats.expectancy_r !== null) {
    cards.push({ label: "Expectancy", value: stats.expectancy_r >= 0 ? `+${stats.expectancy_r.toFixed(2)}` : stats.expectancy_r.toFixed(2), suffix: "R",
      tone: stats.expectancy_r >= 0 ? "ok" : "fail", info: GLOSSARY.find(([k]) => k === "Expectancy (R)")[1] });
  }
  if (showProfitFactor && stats.profit_factor !== null && stats.profit_factor !== undefined) {
    cards.push({ label: "Profit factor", value: stats.profit_factor.toFixed(2), info: GLOSSARY.find(([k]) => k === "Profit factor")[1] });
  }
  return cards;
}

function RsiBar({ value }) {
  if (value === null || value === undefined) return <div className="empty">Sin datos de RSI todavía.</div>;
  const pct = Math.max(0, Math.min(100, value));
  const state = rsiState(value);
  return (
    <div className="rsi-block">
      <div className="rsi-bar-wrap">
        <div className="rsi-bar-track">
          <div className={`rsi-bar-fill ${state.tone}`} style={{ width: `${pct}%` }} />
          <div className="rsi-bar-marker" style={{ left: "22%" }} />
          <div className="rsi-bar-marker" style={{ left: "78%" }} />
        </div>
        <div className={`rsi-bar-value ${state.tone}`}>{value.toFixed(1)}</div>
      </div>
      <div className={`rsi-state ${state.tone}`}>{state.text}</div>
    </div>
  );
}

function IndicatorCard({ symbol, snapshot }) {
  const [open, setOpen] = useState(false);
  if (!snapshot) {
    return (
      <div className="indicator-card">
        <div className="indicator-symbol">{symbol}</div>
        <p className="empty">Todavía no hay snapshot — aparece en el próximo ciclo.</p>
      </div>
    );
  }
  const isLong = snapshot.trend_bias === "LONG";
  const biasTone = isLong ? "ok" : "fail";
  const freshness = freshnessState(snapshot.ts);
  // En móvil la tarjeta muestra lo esencial (símbolo, precio, RSI) y el resto
  // se despliega con "Ver detalle"; en pantallas grandes se ve todo siempre.
  return (
    <div className={`indicator-card${open ? " open" : ""}`}>
      <div className="indicator-header">
        <div className="indicator-symbol">{symbol}</div>
        <span className={`bias-badge ${biasTone}`}>{isLong ? "▲ Alcista" : "▼ Bajista"}</span>
      </div>
      <div className="indicator-price">
        {snapshot.price !== null ? formatMoney(snapshot.price) : "—"}
      </div>
      <div className="indicator-row">
        <span className="label">RSI (14)</span>
        <RsiBar value={snapshot.rsi} />
      </div>
      <div className="indicator-extra">
      <div className="indicator-mini-grid">
        <div>
          <span className="label">Momentum</span>
          <div className={snapshot.momentum >= 0 ? "ok" : "fail"}>
            {snapshot.momentum !== null ? `${(snapshot.momentum * 100).toFixed(2)}%` : "—"}
          </div>
        </div>
        <div>
          <span className="label">Volatilidad</span>
          <div>{snapshot.volatility !== null ? `${(snapshot.volatility * 100).toFixed(2)}%` : "—"}</div>
        </div>
        <div>
          <span className="label">ATR</span>
          <div>{snapshot.atr_pct !== null ? `${snapshot.atr_pct.toFixed(2)}%` : "—"}</div>
        </div>
        <div>
          <span className="label">Vol. ratio</span>
          <div>{snapshot.volume_ratio !== null ? `${snapshot.volume_ratio.toFixed(2)}x` : "—"}</div>
        </div>
      </div>
      <div className="indicator-ts">
        <span className={`freshness-dot ${freshness.tone}`} />
        <span className={freshness.tone === "" ? "" : freshness.tone}>{freshness.text}</span>
        <span className="indicator-ts-sep">·</span>
        {formatTime(parseTs(snapshot.ts))}
      </div>
      </div>
      <button type="button" className="indicator-toggle" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        {open ? "Ocultar detalle" : "Ver detalle"}
      </button>
    </div>
  );
}

// NUEVO: detalle expandible de los checks de riesgo dentro de cada tarjeta
// de la bitácora. Antes la tarjeta solo mostraba "Bloqueada" sin decir cuál
// filtro falló — el dato completo (risk_detail.checks, con label + ok/fail
// por cada chequeo: spread, exposición, drawdown, volatilidad, correlación,
// circuit breaker) ya venía en la respuesta de la API pero no se usaba acá.
function RiskChecklist({ detail }) {
  const checks = detail?.checks;
  if (!checks || checks.length === 0) return null;
  return (
    <details className="risk-detail">
      <summary>Ver detalle del riesgo</summary>
      <ul className="risk-detail-list">
        {checks.map((c, i) => (
          <li key={i} className={c.ok ? "ok" : "fail"}>
            <span className="risk-detail-icon"><Icon name={c.ok ? "check" : "x"} /><span className="sr-only">{c.ok ? "Cumple" : "No cumple"}</span></span>
            <span>{c.label}</span>
          </li>
        ))}
      </ul>
    </details>
  );
}

// NUEVO: % de riesgo y de objetivo, más el ratio R:B, calculados a partir de
// entry/stop/target que ya vienen guardados en open_trades — antes la
// tarjeta mostraba los tres precios pelados y había que hacer la cuenta a
// mano para saber qué tan lejos está el stop o si el setup vale la pena.
function riskRewardStats(entry, stop, target) {
  if (!entry) return null;
  const riskPct = (Math.abs(entry - stop) / entry) * 100;
  const rewardPct = (Math.abs(target - entry) / entry) * 100;
  const rr = riskPct > 0 ? rewardPct / riskPct : null;
  return { riskPct, rewardPct, rr };
}

function CryptoOpenTable({ rows }) {
  return (
    <RowCarousel
      items={rows}
      keyExtractor={(r) => r.id}
      emptyMessage="Sin posiciones cripto abiertas ahora mismo."
      renderFields={(r) => {
        const rrStats = riskRewardStats(r.entry_price, r.current_stop, r.target_price);
        return (
          <>
            <RowField label="Símbolo" value={r.symbol} />
            <RowField label="Dirección" value={directionLabel(r.direction)} />
            <RowField label="Entrada" value={formatMoney(r.entry_price)} />
            <RowField
              label="Target"
              value={rrStats ? `${formatMoney(r.target_price)} (+${rrStats.rewardPct.toFixed(1)}%)` : formatMoney(r.target_price)}
              tone="ok"
            />
            <RowField
              label="Stop"
              value={rrStats ? `${formatMoney(r.current_stop)} (-${rrStats.riskPct.toFixed(1)}%)` : formatMoney(r.current_stop)}
              tone="fail"
            />
            <RowField label="Ratio R:B" value={rrStats?.rr ? `1 : ${rrStats.rr.toFixed(2)}` : "—"} />
            <RowField label="Tamaño" value={r.position_size?.toFixed(6)} />
            <RowField label="Abierta" value={formatDateTime(parseTs(r.ts_opened))} />
          </>
        );
      }}
    />
  );
}

// NUEVO (16/09/2026, pedido del usuario): Cripto tenía bitácora de
// decisiones (por qué) y posiciones abiertas, pero ningún "historial
// reciente" de trades ya cerrados como sí tienen MLB/Polymarket/Clima —
// mismo patrón que MlbResolvedTable, adaptado al vocabulario de cripto
// (outcome es "target"/"stop", no "win"/"loss"/"void") y con el P&L real
// que ahora sí se guarda (ver close_trade_with_outcome en supabase_db.py/db.py).
function CryptoResolvedTable({ rows }) {
  if (!rows || rows.length === 0) {
    return <p className="empty">Todavía no hay trades de Cripto cerrados.</p>;
  }
  return (
    <RowCarousel
      items={rows}
      keyExtractor={(r) => r.id}
      emptyMessage="Todavía no hay trades de Cripto cerrados."
      renderFields={(r) => {
        // FIX (18/09/2026): antes "isWin" salía de outcome === "target",
        // igual que el bug ya corregido el 08/09 en computeStats (route.js)
        // para el win_rate agregado -- un trade que cierra por trailing
        // stop en verde (outcome="stop" con r_multiple>0) se mostraba acá
        // como derrota (badge rojo "TOCÓ STOP"), aunque el win rate de
        // arriba ya lo contaba bien como ganancia. Ahora el veredicto
        // (color/tone) sale del signo de r_multiple, igual que route.js;
        // outcome solo decide el texto informativo del motivo de salida.
        const isWin = r.r_multiple !== null && r.r_multiple !== undefined && r.r_multiple > 0;
        const badgeClass = isWin ? "result-win" : "result-loss";
        const badgeText = r.outcome === "target"
          ? "✅ TOCÓ TARGET"
          : (isWin ? "✅ STOP EN GANANCIA" : "🛑 TOCÓ STOP");
        return (
          <>
            <RowField label="Símbolo" value={r.symbol} />
            <RowField label="Dirección" value={directionLabel(r.direction)} />
            <RowField label="Entrada" value={formatMoney(r.entry_price)} />
            <RowField label="Salida" value={formatMoney(r.exit_price)} />
            <RowField label="R-múltiplo" tone={r.r_multiple > 0 ? "ok" : r.r_multiple < 0 ? "fail" : ""}
              value={r.r_multiple !== null && r.r_multiple !== undefined ? `${r.r_multiple >= 0 ? "+" : ""}${r.r_multiple.toFixed(2)}R` : "—"} />
            <RowField label="P&L real" tone={r.pnl_dollars > 0 ? "ok" : r.pnl_dollars < 0 ? "fail" : ""}
              value={r.pnl_dollars !== null && r.pnl_dollars !== undefined ? formatPnlDollars(r.pnl_dollars) : "—"} />
            <RowField label="Arriesgado" value={r.stake_dollars ? formatMoney(r.stake_dollars) : "—"} />
            <RowField label="Resultado" tone={isWin ? "ok" : "fail"} value={
              <span className={`result-badge ${badgeClass}`}><WithIcons text={badgeText} /></span>
            } />
            <RowField label="Cerrada" value={r.ts_closed ? formatDateTime(parseTs(r.ts_closed)) : "—"} />
          </>
        );
      }}
    />
  );
}

// NUEVO: carrusel horizontal para las tarjetas de indicadores. Antes era
// una grilla que en mobile terminaba siendo una lista vertical larga —
// se vuelve incómodo apenas se agregan más símbolos en SYMBOLS (.env).
// Es scroll nativo con snap (sin librerías). Cada tarjeta ocupa el 100%
// del ancho disponible (mobile y escritorio) para que se vea siempre
// completa y no cortada por la tarjeta vecina asomando al costado;
// las flechas y los puntos de abajo son la forma de moverse entre ellas.
function IndicatorGrid({ symbols, indicatorsBySymbol }) {
  return (
    <div className="indicator-grid">
      {symbols.map((symbol) => (
        <IndicatorCard key={symbol} symbol={symbol} snapshot={indicatorsBySymbol[symbol]} />
      ))}
    </div>
  );
}

// NUEVO (16/12/2026): botón "Reiniciar bot" del banner de HALT. Llama a
// POST /api/reset_halt (ver lib/resetHalt.mjs). Si el drawdown sigue sobre el
// límite, el servidor lo rechaza y se ofrece reiniciar también el pico: sin
// eso el kill switch volvería a dispararse en el primer ciclo.
function ResetHaltButton({ onReload }) {
  const [phase, setPhase] = useState("idle"); // idle | confirm | busy | done
  const [msg, setMsg] = useState("");
  const [needsRebaseline, setNeedsRebaseline] = useState(false);

  async function send(rebaseline) {
    setPhase("busy");
    setMsg("");
    try {
      const res = await fetch("/api/reset_halt", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ rebaseline }),
      });
      const json = await res.json().catch(() => ({}));
      if (res.ok && json.ok) {
        setPhase("done");
        setMsg(rebaseline ? "Bot reiniciado con una nueva base de drawdown." : "Bot reiniciado.");
        if (onReload) { onReload(); setTimeout(onReload, 6000); } // el payload se cachea ~5 s en el servidor
        return;
      }
      if (json.code === "drawdown_still_over") setNeedsRebaseline(true);
      setPhase("confirm");
      setMsg(json.error || "No se pudo reiniciar el bot.");
    } catch {
      setPhase("confirm");
      setMsg("No se pudo contactar al servidor.");
    }
  }

  if (phase === "done") return <div className="halt-reset halt-reset-ok" role="status">{msg}</div>;
  if (phase === "idle") {
    return (
      <div className="halt-reset">
        <button type="button" className="halt-btn" onClick={() => setPhase("confirm")}>Reiniciar bot</button>
      </div>
    );
  }
  return (
    <div className="halt-reset">
      <p className="halt-reset-text">
        {needsRebaseline
          ? "El drawdown sigue sobre el límite. Para poder operar hay que reiniciar también el pico de equity: la base pasa a ser el equity actual."
          : "¿Reiniciar el bot? Volverá a abrir operaciones en el próximo ciclo."}
      </p>
      {msg && <p className="halt-reset-error" role="alert">{msg}</p>}
      <div className="halt-actions">
        <button type="button" className="halt-btn" disabled={phase === "busy"} onClick={() => send(needsRebaseline)}>
          {phase === "busy" ? "Reiniciando…" : needsRebaseline ? "Reiniciar bot y pico de equity" : "Confirmar reinicio"}
        </button>
        <button type="button" className="halt-btn ghost" disabled={phase === "busy"} onClick={() => { setPhase("idle"); setMsg(""); setNeedsRebaseline(false); }}>
          Cancelar
        </button>
      </div>
    </div>
  );
}


const CRYPTO_SKIP_LABEL = {
  volumen_bajo: "Volumen bajo",
  rsi_sobrecompra: "RSI sobrecompra",
  rsi_sobreventa: "RSI sobreventa",
  mtf_contra: "MTF en contra",
  btc_bias_contra: "Sesgo BTC en contra",
  score_bajo: "Score bajo (tras costes)",
  dato_raro_mad: "Dato raro (MAD)",
  pocas_velas: "Pocas velas",
  indicadores_incompletos: "Indicadores incompletos",
  short_no_permitido: "SHORT no permitido",
  sin_setup: "Sin setup",
};

function CryptoSkipCard({ tally, lastCycle }) {
  const rows = Object.entries(tally || {})
    .filter(([k]) => !k.startsWith("_"))
    .map(([reason, n]) => ({ reason, n: Number(n) || 0 }))
    .sort((a, b) => b.n - a.n);
  const max = Math.max(...rows.map((r) => r.n), 1);
  return (
    <div className="card">
      <h2>Por qué no entra (cripto)</h2>
      <p className="card-subtitle">
        Motivos de descarte acumulados por ciclo (bot_state). Sirve para ver si el motor está demasiado estricto o si faltan datos.
        {lastCycle?.ts && (
          <> Último ciclo: {lastCycle.status}{lastCycle.symbol ? ` · ${lastCycle.symbol}` : ""} · {new Date(lastCycle.ts).toLocaleString()}.</>
        )}
      </p>
      {rows.length === 0 ? (
        <p className="empty">Todavía no hay descartes registrados (espera 1–2 ciclos tras el deploy).</p>
      ) : (
        <div style={{ display: "grid", gap: 8, marginTop: 10 }}>
          {rows.slice(0, 12).map((r) => (
            <div key={r.reason}>
              <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13 }}>
                <span>{CRYPTO_SKIP_LABEL[r.reason] || r.reason}</span>
                <span>{r.n}</span>
              </div>
              <div style={{ height: 6, borderRadius: 4, background: "var(--border, #222)", overflow: "hidden" }}>
                <div style={{ width: `${(r.n / max) * 100}%`, height: "100%", background: "var(--acc, #3d8bfd)", borderRadius: 4 }} />
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export default function CriptoTab({ data, onReload }) {
  const [selectedWindow, setSelectedWindow] = useState("historico");
  const byWindow = data.crypto_by_window || [];
  const selectedWin = byWindow.find((w) => w.window === selectedWindow) || byWindow[0];
  const indicatorsBySymbol = Object.fromEntries((data.indicators || []).map((s) => [s.symbol, s]));
  // Símbolos a mostrar: unión de lo configurado (inferido de los snapshots
  // recibidos) y lo que aparece en la bitácora, así no queda un símbolo
  // fuera solo porque nunca tuvo señal de trading.
  const symbols = Array.from(
    new Set([...(data.indicators || []).map((s) => s.symbol), ...data.decisions.map((d) => d.symbol)])
  );
  const staleSymbols = symbols.filter((s) => {
    const f = freshnessState(indicatorsBySymbol[s]?.ts);
    return f.tone === "warn" || f.tone === "fail";
  });
  return (
    <>
      {data.halted && (
        <div className="stale-banner fail" role="alert">
          <Icon name="stop" /> <span>Bot en HALT{data.halted_since ? ` desde ${formatDateTime(new Date(data.halted_since))}` : ""}
          {data.halt_reason ? ` — ${data.halt_reason}` : ""}. No opera hasta un reinicio manual.</span>
          <ResetHaltButton onReload={onReload} />
        </div>
      )}
      {staleSymbols.length > 0 && (
        <div className="stale-banner" role="alert">
          <Icon name="alert" /> <span>{staleSymbols.length > 3 && staleSymbols.length === symbols.length ? `Los ${symbols.length} símbolos` : staleSymbols.join(", ")} no se {staleSymbols.length > 1 ? "actualizan" : "actualiza"} desde hace rato
          {data.last_cycle
            ? ` — último ciclo: ${data.last_cycle.status || "?"} (${formatDateTime(new Date(data.last_cycle.ts))}). `
            : " — puede que el cron externo no esté corriendo. "}
          {data.last_cycle && data.last_cycle.status === "halted"
            ? "El ciclo corre pero está en halt."
            : data.last_cycle && ["error", "exchange_error", "config_error"].includes(data.last_cycle.status)
              ? "El ciclo está fallando: revisá los logs."
              : ""}</span>
        </div>
      )}
      {/* En halt el aviso rojo de arriba ya lo dice (y trae el botón de reinicio). */}
      {!data.halted && <PlainSummary halted={data.halted} haltReason={data.halt_reason} stats={data.stats} label="cripto" />}
      <CryptoSkipCard tally={data.crypto_skip_tally} lastCycle={data.crypto_last_cycle} />
      <WindowSelect byWindow={byWindow} value={selectedWindow} onChange={setSelectedWindow} />
      <PerformanceCard title={`Rendimiento${selectedWin ? ` — ${selectedWin.label}` : ""}`}
        emptyMessage="Sin trades cerrados todavía en esta ventana — las métricas aparecen cuando haya resultados reales."
        statCards={buildCryptoStatCards(selectedWin ? selectedWin.stats : data.stats, true)} />
      <EquityCard title="Equity"
        subtitle="Evolución del capital simulado del módulo cripto."
        points={data.equity}
        riskContext={data.equity_crypto_drawdown} />
      <div className="card">
        <h2>Mercado ahora</h2>
        <p className="card-subtitle">Estado actual de cada símbolo que sigue el bot. No implica que vaya a operar; los términos se explican en el glosario, al final.</p>
        {symbols.length > 0 ? (
          <IndicatorGrid symbols={symbols} indicatorsBySymbol={indicatorsBySymbol} />
        ) : (
          <p className="empty">
            Esperando el primer ciclo exitoso — las tarjetas aparecen solas apenas se guarde el primer snapshot.
          </p>
        )}
      </div>
      <div className="card">
        <h2>Posiciones abiertas</h2>
        <p className="card-subtitle">Operaciones abiertas que todavía no llegaron a su target ni a su stop.</p>
        <CryptoOpenTable rows={data.crypto_open} />
      </div>
      <div className="card">
        <h2>Historial reciente</h2>
        <p className="card-subtitle">Los últimos trades cerrados, con el monto arriesgado y el P&L real.</p>
        <CryptoResolvedTable rows={data.crypto_resolved} />
      </div>
      <div className="card">
        <h2>Bitácora de decisiones</h2>
        <p className="card-subtitle">Cada señal detectada y qué decidió hacer el bot con ella.</p>
        <RowCarousel
          items={data.decisions}
          keyExtractor={(d) => d.id}
          emptyMessage="Todavía no hay decisiones registradas."
          renderFields={(d) => (
            <>
              <RowField label="Fecha" value={formatDateTime(parseTs(d.ts))} />
              <RowField label="Símbolo" value={d.symbol} />
              <RowField label="Señal" value={d.signal_type || "—"} />
              <RowField label="Dirección" value={directionLabel(d.direction)} />
              <RowField label="Confianza" value={d.confidence ? <span role="img" aria-label={`${d.confidence} de 5`}>{"★".repeat(d.confidence)}</span> : "—"} />
              <RowField label="Riesgo" value={d.risk_pass ? "OK" : "Bloqueada"} tone={d.risk_pass ? "ok" : "fail"} />
              <RowField label="Decisión" value={decisionLabel(d.decision)} tone={`decision-${d.decision}`} />
              <RiskChecklist detail={d.risk_detail} />
            </>
          )}
        />
      </div>
      <div className="card">
        <h2>Rendimiento por confianza</h2>
        <p className="card-subtitle">La confianza (1–5) que el motor asignó a cada trade, agrupada para ver si un valor más alto predice mejor resultado. No es una probabilidad calculada.</p>
        <DimensionTable byDimension={data.crypto_stats_by_confidence} dimensionLabel="Confianza"
          emptyMessage="Todavía no hay trades cerrados con confianza registrada — la columna es nueva, se llena con los próximos cierres." />
        <p className="card-subtitle" style={{ marginTop: 16 }}>Por tipo de setup (RUPTURA, PULLBACK, …)</p>
        <DimensionTable byDimension={data.crypto_stats_by_setup} dimensionLabel="Setup"
          emptyMessage="Sin trades con setup_type todavía." />
        {data.crypto_edge_audit && data.crypto_edge_audit.n > 0 && (
          <p className="card-subtitle" style={{ marginTop: 12 }}>
            Auditoría score→resultado: n={data.crypto_edge_audit.n}
            {data.crypto_edge_audit.avg_r != null && ` · avg R ${data.crypto_edge_audit.avg_r >= 0 ? "+" : ""}${data.crypto_edge_audit.avg_r.toFixed(2)}`}
            {data.crypto_edge_audit.sign_hit_rate != null && ` · acierto de signo ${data.crypto_edge_audit.sign_hit_rate.toFixed(0)}%`}
          </p>
        )}
      </div>
      <Glossary />
    </>
  );
}
