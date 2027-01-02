import test from "node:test";
import assert from "node:assert/strict";
import { netPaperRow, isUnfilled } from "../lib/polymarketPaper.mjs";

test("fill paper: usa compra real y salida neta", () => {
  const r = netPaperRow({ execution_mode: "paper", entry: 0.5, exit_price: 0.7, fill_price: 0.52, shares: 2, pnl_dollars: 0.3 });
  assert.equal(r.entry, 0.52);
  assert.ok(Math.abs(r.exit_price - 0.67) < 1e-9);
  assert.equal(r.signal_entry, 0.5);
});

test("señales viejas y rechazadas no se alteran", () => {
  const old = { entry: 0.5, exit_price: 0.7 };
  assert.equal(netPaperRow(old), old);
  assert.equal(isUnfilled({ execution_mode: "rejected" }), true);
  assert.equal(isUnfilled(old), false);
});
