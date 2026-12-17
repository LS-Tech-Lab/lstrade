// Ejecutar: node --test test/
import test from "node:test";
import assert from "node:assert/strict";
import { resetHalt } from "../lib/resetHalt.mjs";
import { laterTs, CRYPTO_BASE_RESET_TS } from "../lib/equityReset.mjs";

// Supabase mínimo en memoria: solo lo que usa resetHalt.
function fakeSupabase({ state = {}, equity = [], failUpsert = false }) {
  const db = { state: { ...state }, equity: [...equity], inserts: [] };
  const from = (table) => {
    const q = { table, filters: [], order: null, lim: null };
    const run = () => {
      let rows = table === "equity_history" ? db.equity.slice() : [];
      for (const f of q.filters) {
        if (f.op === "eq") rows = rows.filter((r) => r[f.col] === f.val);
        if (f.op === "gte") rows = rows.filter((r) => Date.parse(r[f.col]) >= Date.parse(f.val));
      }
      if (q.order) rows.sort((a, b) => (a[q.order.col] < b[q.order.col] ? 1 : -1) * (q.order.asc ? -1 : 1));
      if (q.lim) rows = rows.slice(0, q.lim);
      return rows;
    };
    const chain = {
      select: () => chain,
      eq: (col, val) => { q.filters.push({ op: "eq", col, val }); return chain; },
      gte: (col, val) => { q.filters.push({ op: "gte", col, val }); return chain; },
      order: (col, o) => { q.order = { col, asc: !!(o && o.ascending) }; return chain; },
      limit: (n) => { q.lim = n; return chain; },
      maybeSingle: async () => {
        const key = q.filters.find((f) => f.col === "key").val;
        return { data: key in db.state ? { value: db.state[key] } : null, error: null };
      },
      insert: async (row) => { db.inserts.push({ table, row }); if (table === "equity_history") db.equity.push(row); return { error: null }; },
      upsert: async (rows) => {
        if (failUpsert) return { error: { message: "boom" } };
        for (const r of [].concat(rows)) db.state[r.key] = r.value;
        return { error: null };
      },
      then: (res, rej) => Promise.resolve({ data: run(), error: null }).then(res, rej),
    };
    return chain;
  };
  return { from, db };
}

const eq = (ts, equity) => ({ module: "crypto", ts, equity });
const OVER = [eq("2026-10-11T15:44:05Z", 20.25), eq("2026-11-24T03:09:07Z", 16.89)]; // dd 16.59%
const UNDER = [eq("2026-10-11T15:44:05Z", 20.25), eq("2026-11-24T03:09:07Z", 19.0)]; // dd 6.2%
const HALTED = { trading_halted: "1", halt_reason: "x", halt_ts: "1", halt_reminder_ts: "2", halt_notified: "1" };

test("no está en halt: 409", async () => {
  const { from } = fakeSupabase({ state: { trading_halted: "0" }, equity: OVER });
  const r = await resetHalt({ supabase: { from } });
  assert.equal(r.status, 409);
  assert.equal(r.body.code, "not_halted");
});

test("drawdown sobre el límite y sin rebaseline: se rechaza y NO toca nada", async () => {
  const s = fakeSupabase({ state: HALTED, equity: OVER });
  const r = await resetHalt({ supabase: s });
  assert.equal(r.status, 409);
  assert.equal(r.body.code, "drawdown_still_over");
  assert.equal(r.body.dd_pct, 16.59);
  assert.equal(s.db.state.trading_halted, "1");
  assert.equal(s.db.inserts.length, 0);
});

test("drawdown bajo el límite: reinicia solo el halt, sin tocar el pico", async () => {
  const s = fakeSupabase({ state: HALTED, equity: UNDER });
  const r = await resetHalt({ supabase: s });
  assert.equal(r.status, 200);
  assert.equal(s.db.state.trading_halted, "0");
  assert.equal(s.db.state.halt_reason, "");
  assert.equal(s.db.state.halt_ts, "");
  assert.equal(s.db.state.halt_reminder_ts, "0");
  assert.equal(s.db.state.halt_notified, "0");
  assert.equal(s.db.inserts.length, 0);
  assert.ok(!("equity_reset_ts_crypto" in s.db.state));
});

test("rebaseline: inserta fila base con el equity ACTUAL, mueve el corte y limpia el halt", async () => {
  const s = fakeSupabase({ state: HALTED, equity: OVER });
  const now = new Date("2026-12-17T12:00:00.000Z");
  const r = await resetHalt({ supabase: s, rebaseline: true, now });
  assert.equal(r.status, 200);
  assert.deepEqual(s.db.inserts[0].row, { module: "crypto", equity: 16.89, ts: "2026-12-17T12:00:00.000Z" });
  assert.equal(s.db.state.equity_reset_ts_crypto, "2026-12-17T12:00:00.000Z");
  assert.equal(s.db.state.trading_halted, "0");
  assert.equal(JSON.parse(s.db.state.last_halt_reset).rebaseline, true);
});

test("tras un rebaseline el drawdown se mide desde la nueva base", async () => {
  const s = fakeSupabase({ state: HALTED, equity: OVER });
  await resetHalt({ supabase: s, rebaseline: true, now: new Date("2026-12-17T12:00:00.000Z") });
  s.db.state.trading_halted = "1"; // otro halt posterior
  const r = await resetHalt({ supabase: s }); // sin rebaseline: pico = base nueva (16.89) => dd 0
  assert.equal(r.status, 200);
  assert.equal(r.body.dd_pct, 0);
});

test("si falla una escritura, el halt NO se limpia (lado seguro)", async () => {
  const s = fakeSupabase({ state: HALTED, equity: OVER, failUpsert: true });
  await assert.rejects(() => resetHalt({ supabase: s, rebaseline: true }));
  assert.equal(s.db.state.trading_halted, "1");
});

test("laterTs: gana la más reciente e ignora basura", () => {
  assert.equal(laterTs(CRYPTO_BASE_RESET_TS, "2026-12-17T12:00:00.000Z"), "2026-12-17T12:00:00.000Z");
  assert.equal(laterTs(CRYPTO_BASE_RESET_TS, "2020-01-01T00:00:00Z"), CRYPTO_BASE_RESET_TS);
  assert.equal(laterTs(CRYPTO_BASE_RESET_TS, "basura"), CRYPTO_BASE_RESET_TS);
  assert.equal(laterTs(CRYPTO_BASE_RESET_TS, null), CRYPTO_BASE_RESET_TS);
});
