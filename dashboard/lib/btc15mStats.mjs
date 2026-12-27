// Estadísticas del módulo Polymarket BTC Up/Down 15m (paper).
// Filas de btc15m_signals: side UP|DOWN, my_prob, eff_price, ev_net, outcome, stake/pnl.

const settled = (rows) =>
  (rows || []).filter((r) => (r.outcome === "win" || r.outcome === "loss") && r.eff_price > 0);

export function btc15mReturnPct(row) {
  if (!row || !(row.eff_price > 0)) return null;
  if (row.outcome === "win") return ((1 - row.eff_price) / row.eff_price) * 100;
  if (row.outcome === "loss") return -100;
  return null;
}

const mean = (xs) => (xs.length ? xs.reduce((s, x) => s + x, 0) / xs.length : null);

export function computeBtc15mStats(rows) {
  const valid = settled(rows);
  if (valid.length === 0) {
    return {
      n: 0,
      win_rate: null,
      avg_return_pct: null,
      avg_ev_promised_pct: null,
      pnl_total: null,
      brier_score: null,
    };
  }
  const returns = valid.map(btc15mReturnPct);
  const promised = valid
    .filter((r) => r.ev_net !== null && r.ev_net !== undefined)
    .map((r) => (r.ev_net / r.eff_price) * 100);
  const pnls = valid.map((r) => r.pnl_dollars).filter((p) => p !== null && p !== undefined);
  const brier = valid
    .filter((r) => r.my_prob !== null && r.my_prob !== undefined)
    .map((r) => Math.pow(r.my_prob - (r.outcome === "win" ? 1 : 0), 2));
  return {
    n: valid.length,
    win_rate: (valid.filter((r) => r.outcome === "win").length / valid.length) * 100,
    avg_return_pct: mean(returns),
    avg_ev_promised_pct: mean(promised),
    pnl_total: pnls.length ? pnls.reduce((s, p) => s + p, 0) : null,
    brier_score: mean(brier),
  };
}

export function computeBtc15mCalibration(rows, bucketSize = 0.1) {
  const valid = settled(rows).filter((r) => r.my_prob !== null && r.my_prob !== undefined);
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
        capped: false,
      })),
  };
}

export function computeBtc15mBreakdown(rows) {
  const groups = {};
  for (const r of settled(rows)) {
    for (const key of [`side:${r.side || "?"}`]) {
      (groups[key] ||= []).push(r);
    }
  }
  return Object.entries(groups).map(([key, rs]) => {
    const [dimension, value] = key.split(":");
    return { dimension, value, ...computeBtc15mStats(rs) };
  });
}
