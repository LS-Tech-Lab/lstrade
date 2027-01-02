// Resumen de un vistazo: saldo, resultado reciente, abiertas y avisos por módulo.
// Puro (sin React) para poder probarlo con `node --test`.

const DAY = 86400000;
export const SILENT_DAYS = 7;
export const CYCLE_STALE_MIN = 30;

const parse = (v) => {
  if (v === null || v === undefined || v === "") return null;
  const t = typeof v === "number" ? v * 1000 : Date.parse(v);
  return Number.isFinite(t) ? t : null;
};
const num = (v) => (v === null || v === undefined || v === "" || !Number.isFinite(Number(v)) ? null : Number(v));
const pick = (yes) => String(yes || "").toUpperCase();

// true = ganada, false = perdida, null = empate, anulada o desconocida.
export function won(row) {
  const money = num(row.pnl_dollars) ?? num(row.r_multiple);
  if (money !== null) return money > 0 ? true : money < 0 ? false : null;
  const o = String(row.outcome || "").toLowerCase();
  if (o === "win" || o === "target") return true;
  if (o === "loss" || o === "stop") return false;
  return null;
}

const paperFill = (r) => r.execution_mode === "paper" || r.execution_mode === "live";

const MODULES = [
  { id: "cripto", name: "Cripto", start: 20, equity: "equity", open: "crypto_open", done: "crypto_resolved",
    label: (r) => `${r.direction === "SHORT" ? "Venta" : "Compra"} de ${r.symbol}` },
  { id: "polymarket", name: "Polymarket", start: 20, equity: "equity_polymarket", open: "polymarket_open", done: "polymarket_resolved",
    only: paperFill, label: (r) => r.question },
  { id: "btc15m", name: "BTC 15m", start: 10, equity: "equity_btc15m", open: "btc15m_open", done: "btc15m_resolved",
    label: (r) => `Bitcoin ${pick(r.side) === "UP" ? "sube" : "baja"} en 15 minutos` },
  { id: "bn15m", name: "Binance 15m", start: null, equity: null, open: "bn15m_open", done: "bn15m_resolved",
    label: (r) => `Bitcoin ${pick(r.side) === "UP" ? "sube" : "baja"} en 15 minutos` },
  { id: "mlb", name: "Béisbol (MLB)", start: 20, equity: "equity_mlb", open: "mlb_open", done: "mlb_resolved",
    label: (r) => `${r.away_team} en ${r.home_team}` },
];

export function buildResumen(data, now = Date.now()) {
  const failed = new Set(data.failed_sections || []);
  const attention = [];
  const open = [];

  const modules = MODULES.map((m) => {
    const only = m.only || (() => true);
    const openRows = (data[m.open] || []).filter(only);
    const doneRows = (data[m.done] || []).filter(only);

    let balance = null;
    if (m.equity && !failed.has(m.equity)) {
      const points = data[m.equity] || [];
      balance = points.length ? num(points[points.length - 1].equity) : m.start;
    }
    const change = balance !== null ? balance - m.start : null;

    const results = doneRows.map(won);
    const wins = results.filter((x) => x === true).length;
    const losses = results.filter((x) => x === false).length;
    const net = doneRows.reduce((s, r) => s + (num(r.pnl_dollars) || 0), 0);

    const stamps = [...openRows, ...(data[m.done] || [])]
      .flatMap((r) => [r.ts_signaled, r.ts_opened, r.ts_closed, r.ts_resolved])
      .map(parse)
      .filter((t) => t !== null);
    const last = stamps.length ? Math.max(...stamps) : null;

    let state = "activo";
    if (m.id === "cripto" && data.halted) state = "detenido";
    else if (last === null) state = "sin_datos";
    else if (now - last > SILENT_DAYS * DAY && !openRows.length) state = "callado";

    for (const r of openRows) {
      open.push({ key: `${m.id}-${r.id}`, tab: m.id, module: m.name, label: m.label(r), ts: parse(r.ts_signaled || r.ts_opened) });
    }
    return { id: m.id, name: m.name, start: m.start, balance, change, wins, losses, net, open: openRows.length, last, state };
  });

  if (data.halted) {
    attention.push({ tone: "fail", tab: "cripto", text: `Cripto está detenido${data.halt_reason ? `: ${data.halt_reason}` : ""}. No abre operaciones hasta que lo reinicies.` });
  }
  const cycle = parse(data.last_cycle && data.last_cycle.ts);
  if (cycle !== null && now - cycle > CYCLE_STALE_MIN * 60000) {
    attention.push({ tone: "warn", tab: "cripto", text: `Cripto no revisa el mercado desde hace ${Math.round((now - cycle) / 60000)} minutos. Revisa el cron.` });
  }
  if (data.last_cycle && ["error", "exchange_error", "config_error"].includes(data.last_cycle.status)) {
    attention.push({ tone: "fail", tab: "cripto", text: "La última revisión de cripto falló. Mira los registros en Vercel." });
  }
  for (const p of data.pending || []) {
    attention.push({ tone: "warn", tab: "cripto", text: `${p.symbol} espera tu respuesta en Telegram.` });
  }
  if (failed.size) {
    attention.push({ tone: "warn", tab: null, text: "Parte de los datos no cargó; algunas cifras pueden faltar." });
  }

  const withBalance = modules.filter((m) => m.balance !== null);
  const total = {
    balance: withBalance.reduce((s, m) => s + m.balance, 0),
    start: withBalance.reduce((s, m) => s + m.start, 0),
    modules: withBalance.length,
  };
  total.change = total.balance - total.start;
  // Escala común de las barras (mínimo ±10% para que un cambio chico no parezca enorme).
  const scale = Math.max(0.1, ...withBalance.map((m) => Math.abs(m.change) / m.start));
  open.sort((a, b) => (b.ts || 0) - (a.ts || 0));
  return { total, modules, attention, open, scale };
}
