// Ejecutar: node --test test/kalshiStats.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { computeKalshiStats, computeKalshiCalibration, computeKalshiBreakdown, kalshiReturnPct } from "../lib/kalshiStats.mjs";

const row = (o) => ({ outcome: "win", eff_price: 0.5, my_prob: 0.6, ev_net: 0.05, pnl_dollars: 0.25, stake_dollars: 0.25, market_kind: "up15m", direction: "YES", asset: "BTC", ...o });

test("retorno por $ apostado incluye la comisión (eff_price)", () => {
  assert.equal(kalshiReturnPct(row({ eff_price: 0.5 })), 100);
  assert.ok(Math.abs(kalshiReturnPct(row({ eff_price: 0.6 })) - 66.6667) < 0.01);
  assert.equal(kalshiReturnPct(row({ outcome: "loss" })), -100);
  assert.equal(kalshiReturnPct(row({ outcome: "void" })), null);
});

test("stats: ignora void, calcula win rate, EV prometido vs realizado, P&L y Brier", () => {
  const rows = [row({ outcome: "win" }), row({ outcome: "loss", pnl_dollars: -0.25 }), row({ outcome: "void" })];
  const s = computeKalshiStats(rows);
  assert.equal(s.n, 2);
  assert.equal(s.win_rate, 50);
  assert.equal(s.avg_return_pct, 0);                 // +100% y -100%
  assert.ok(Math.abs(s.avg_ev_promised_pct - 10) < 1e-9); // 0.05/0.5
  assert.equal(s.pnl_total, 0);
  assert.ok(Math.abs(s.brier_score - (0.16 + 0.36) / 2) < 1e-9);
});

test("stats vacías", () => {
  assert.equal(computeKalshiStats([]).n, 0);
  assert.equal(computeKalshiStats([row({ outcome: "void" })]).win_rate, null);
});

test("pnl_total ignora filas sin stake (señales no operables)", () => {
  const s = computeKalshiStats([row({ pnl_dollars: null }), row({ pnl_dollars: 0.5 })]);
  assert.equal(s.pnl_total, 0.5);
});

test("calibración por buckets de 10%", () => {
  const rows = [row({ my_prob: 0.62, outcome: "win" }), row({ my_prob: 0.68, outcome: "loss" }), row({ my_prob: 0.30, outcome: "loss" })];
  const c = computeKalshiCalibration(rows);
  assert.equal(c.n, 3);
  const b60 = c.buckets.find((b) => b.range === "60-70%");
  assert.equal(b60.n, 2);
  assert.equal(b60.actual_freq, 0.5);
  assert.equal(c.buckets.find((b) => b.range === "30-40%").n, 1);   // 0.30 exacto cae arriba (epsilon)
});

test("breakdown por tipo, lado y activo", () => {
  const rows = [row({}), row({ market_kind: "ladder", direction: "NO", asset: "ETH", outcome: "loss" })];
  const b = computeKalshiBreakdown(rows);
  assert.equal(b.find((x) => x.dimension === "kind" && x.value === "ladder").n, 1);
  assert.equal(b.find((x) => x.dimension === "side" && x.value === "YES").win_rate, 100);
  assert.equal(b.find((x) => x.dimension === "asset" && x.value === "ETH").win_rate, 0);
});
