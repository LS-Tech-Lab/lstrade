// Estadísticas amplias — Polymarket BTC Up/Down 15m (paper).

const settled = (rows) =>
  (rows || []).filter((r) => (r.outcome === "win" || r.outcome === "loss") && r.eff_price > 0);

export function btc15mReturnPct(row) {
  if (!row || !(row.eff_price > 0)) return null;
  if (row.outcome === "win") return ((1 - row.eff_price) / row.eff_price) * 100;
  if (row.outcome === "loss") return -100;
  return null;
}

const mean = (xs) => (xs.length ? xs.reduce((s, x) => s + x, 0) / xs.length : null);

function promisedPct(r) {
  if (r.ev_net == null || !(r.eff_price > 0)) return null;
  return (r.ev_net / r.eff_price) * 100;
}

export function computeBtc15mStats(rows) {
  const valid = settled(rows);
  if (valid.length === 0) {
    return {
      n: 0,
      win_rate: null,
      avg_return_pct: null,
      avg_ev_promised_pct: null,
      edge_gap_pct: null,
      pnl_total: null,
      brier_score: null,
      log_loss: null,
    };
  }
  const returns = valid.map(btc15mReturnPct);
  const promised = valid.map(promisedPct).filter((x) => x !== null);
  const pnls = valid.map((r) => r.pnl_dollars).filter((p) => p !== null && p !== undefined);
  const withP = valid.filter((r) => r.my_prob != null);
  const brier = withP.map((r) => Math.pow(r.my_prob - (r.outcome === "win" ? 1 : 0), 2));
  const logLoss = withP.map((r) => {
    const y = r.outcome === "win" ? 1 : 0;
    const p = Math.min(0.999, Math.max(0.001, r.my_prob));
    return -(y * Math.log(p) + (1 - y) * Math.log(1 - p));
  });
  const avgR = mean(returns);
  const avgP = mean(promised);
  return {
    n: valid.length,
    win_rate: (valid.filter((r) => r.outcome === "win").length / valid.length) * 100,
    avg_return_pct: avgR,
    avg_ev_promised_pct: avgP,
    edge_gap_pct: avgR != null && avgP != null ? avgR - avgP : null,
    pnl_total: pnls.length ? pnls.reduce((s, p) => s + p, 0) : null,
    brier_score: mean(brier),
    log_loss: mean(logLoss),
  };
}

export function computeBtc15mCalibration(rows, bucketSize = 0.1) {
  const valid = settled(rows).filter((r) => r.my_prob != null);
  if (valid.length === 0) return { n: 0, buckets: [] };
  const buckets = {};
  for (const r of valid) {
    const key = Math.min(Math.floor(r.my_prob / bucketSize + 1e-9), Math.floor(1 / bucketSize) - 1);
    (buckets[key] ||= { predicted: [], actual: [] });
    buckets[key].predicted.push(r.my_prob);
    buckets[key].actual.push(r.outcome === "win" ? 1 : 0);
  }
  return {
    n: valid.length,
    buckets: Object.keys(buckets)
      .map(Number)
      .sort((a, b) => a - b)
      .map((k) => ({
        range: `${(k * bucketSize * 100).toFixed(0)}-${((k + 1) * bucketSize * 100).toFixed(0)}%`,
        n: buckets[k].predicted.length,
        avg_predicted: mean(buckets[k].predicted),
        actual_freq: mean(buckets[k].actual),
      })),
  };
}

export function computeBtc15mBreakdown(rows) {
  const valid = settled(rows);
  const sides = ["UP", "DOWN"];
  return sides.map((side) => {
    const subset = valid.filter((r) => (r.side || "").toUpperCase() === side);
    return { side, ...computeBtc15mStats(subset) };
  });
}

/** Calibración por minutos restantes al entrar. */
export function computeBtc15mByRemaining(rows) {
  const bands = [
    { key: "1-5", label: "1–5 min", min: 60, max: 300 },
    { key: "5-10", label: "5–10 min", min: 300, max: 600 },
    { key: "10-12", label: "10–12 min", min: 600, max: 720 },
    { key: "other", label: "Otra", min: null, max: null },
  ];
  const valid = settled(rows);
  return bands.map((b) => {
    const subset =
      b.min == null
        ? valid.filter((r) => {
            const s = r.remaining_s;
            if (s == null) return true;
            return !(s >= 60 && s < 720);
          })
        : valid.filter((r) => r.remaining_s != null && r.remaining_s >= b.min && r.remaining_s < b.max);
    return { key: b.key, label: b.label, ...computeBtc15mStats(subset) };
  });
}

/** Hit rate por banda de precio de entrada (ask). */
export function computeBtc15mByPriceBand(rows) {
  const bands = [
    { key: "15-35", label: "15–35¢", min: 0.15, max: 0.35 },
    { key: "35-50", label: "35–50¢", min: 0.35, max: 0.5 },
    { key: "50-65", label: "50–65¢", min: 0.5, max: 0.65 },
    { key: "65-85", label: "65–85¢", min: 0.65, max: 0.85 },
  ];
  const valid = settled(rows);
  return bands.map((b) => {
    const subset = valid.filter((r) => {
      const p = r.market_price ?? r.eff_price;
      return p != null && p >= b.min && p < b.max;
    });
    return { key: b.key, label: b.label, ...computeBtc15mStats(subset) };
  });
}

/** Hit rate por régimen de σ (bp/min). */
export function computeBtc15mBySigma(rows) {
  const bands = [
    { key: "calm", label: "Calma (<8 bp)", max: 0.0008 },
    { key: "mid", label: "Media (8–20 bp)", min: 0.0008, max: 0.002 },
    { key: "hot", label: "Alta (≥20 bp)", min: 0.002 },
  ];
  const valid = settled(rows).filter((r) => r.sigma_min != null);
  return bands.map((b) => {
    const subset = valid.filter((r) => {
      const s = r.sigma_min;
      if (b.min != null && s < b.min) return false;
      if (b.max != null && s >= b.max) return false;
      return true;
    });
    return { key: b.key, label: b.label, ...computeBtc15mStats(subset) };
  });
}

/** Por distancia |spot−PTB| en bps al entrar. */
export function computeBtc15mByDistance(rows) {
  const bands = [
    { key: "near", label: "|dist| < 5 bp", max: 5 },
    { key: "mid", label: "5–20 bp", min: 5, max: 20 },
    { key: "far", label: "≥ 20 bp", min: 20 },
  ];
  const valid = settled(rows).filter((r) => r.spot != null && r.price_to_beat > 0);
  return bands.map((b) => {
    const subset = valid.filter((r) => {
      const d = (Math.abs(r.spot - r.price_to_beat) / r.price_to_beat) * 10000;
      if (b.min != null && d < b.min) return false;
      if (b.max != null && d >= b.max) return false;
      return true;
    });
    return { key: b.key, label: b.label, ...computeBtc15mStats(subset) };
  });
}

/** Serie real vs prometido (por señal resuelta, orden temporal). */
export function computeBtc15mEdgeSeries(rows) {
  return settled(rows)
    .filter((r) => r.ts_resolved)
    .sort((a, b) => new Date(a.ts_resolved) - new Date(b.ts_resolved))
    .map((r) => ({
      ts: r.ts_resolved,
      side: r.side,
      realized: btc15mReturnPct(r),
      promised: promisedPct(r),
      gap: (btc15mReturnPct(r) ?? 0) - (promisedPct(r) ?? 0),
    }));
}

/** Equity DD helpers (cliente). */
export function computeEquityDrawdown(points) {
  const pts = (points || []).filter((p) => p && p.equity != null);
  if (pts.length === 0) return { peak: null, last: null, dd_pct: null, dd_abs: null };
  let peak = -Infinity;
  let maxDd = 0;
  let maxDdAbs = 0;
  for (const p of pts) {
    const e = Number(p.equity);
    if (e > peak) peak = e;
    const ddAbs = peak - e;
    const ddPct = peak > 0 ? (ddAbs / peak) * 100 : 0;
    if (ddPct > maxDd) maxDd = ddPct;
    if (ddAbs > maxDdAbs) maxDdAbs = ddAbs;
  }
  const last = Number(pts[pts.length - 1].equity);
  const curDd = peak > 0 ? ((peak - last) / peak) * 100 : 0;
  return {
    peak,
    last,
    dd_pct: curDd,
    dd_abs: peak - last,
    max_dd_pct: maxDd,
    max_dd_abs: maxDdAbs,
    n: pts.length,
  };
}

export function skipTallyToRows(tally) {
  if (!tally || typeof tally !== "object") return [];
  return Object.entries(tally)
    .filter(([k]) => !k.startsWith("_"))
    .map(([reason, n]) => ({ reason, n: Number(n) || 0 }))
    .sort((a, b) => b.n - a.n);
}
