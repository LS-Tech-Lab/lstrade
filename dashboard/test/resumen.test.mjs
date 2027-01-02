import test from "node:test";
import assert from "node:assert/strict";
import { buildResumen, won } from "../lib/resumen.mjs";

const NOW = Date.parse("2027-01-02T12:00:00Z");

test("saldo, cambio y total salen del último punto de cada módulo", () => {
  const r = buildResumen({ equity: [{ equity: 16 }], equity_polymarket: [{ equity: 20 }, { equity: 23.5 }], equity_btc15m: [], equity_mlb: [{ equity: 23 }] }, NOW);
  const by = Object.fromEntries(r.modules.map((m) => [m.id, m]));
  assert.equal(by.cripto.change, -4);
  assert.equal(by.polymarket.balance, 23.5);
  assert.equal(by.btc15m.balance, 10);
  assert.equal(by.bn15m.balance, null);
  assert.equal(r.total.start, 70);
  assert.ok(Math.abs(r.total.balance - 72.5) < 1e-9);
});

test("Polymarket solo cuenta apuestas compradas", () => {
  const r = buildResumen({
    polymarket_open: [{ id: 1, question: "A", execution_mode: "paper", ts_signaled: "2027-01-02T11:00:00Z" }, { id: 2, question: "B", execution_mode: "rejected" }],
    polymarket_resolved: [{ execution_mode: "rejected", outcome: "target" }, { execution_mode: "paper", pnl_dollars: -0.4 }],
  }, NOW);
  const p = r.modules.find((m) => m.id === "polymarket");
  assert.deepEqual([p.open, p.wins, p.losses], [1, 0, 1]);
  assert.equal(r.open.length, 1);
});

test("estados y avisos", () => {
  const r = buildResumen({ halted: true, halt_reason: "drawdown", mlb_resolved: [{ outcome: "win", ts_resolved: "2026-10-28T00:00:00Z" }], failed_sections: ["equity"] }, NOW);
  assert.equal(r.modules.find((m) => m.id === "cripto").state, "detenido");
  assert.equal(r.modules.find((m) => m.id === "cripto").balance, null);
  assert.equal(r.modules.find((m) => m.id === "mlb").state, "callado");
  assert.equal(r.attention.length, 2);
});

test("ganada o perdida", () => {
  assert.equal(won({ r_multiple: -1 }), false);
  assert.equal(won({ outcome: "WIN" }), true);
  assert.equal(won({ outcome: "void" }), null);
});
