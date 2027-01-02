"use client";

import { useEffect, useRef, useState } from "react";
import dynamic from "next/dynamic";
import { Icon, parseTs } from "./_ui/shared";
import CriptoTab from "./_ui/tabs/CriptoTab";
const Btc15mTab = dynamic(() => import("./_ui/tabs/Btc15mTab"), { loading: () => <TabSkeleton /> });
const Binance15mTab = dynamic(() => import("./_ui/tabs/Binance15mTab"), { loading: () => <TabSkeleton /> });
const PolymarketTab = dynamic(() => import("./_ui/tabs/PolymarketTab"), { loading: () => <TabSkeleton /> });
const WeatherTab = dynamic(() => import("./_ui/tabs/WeatherTab"), { loading: () => <TabSkeleton /> });
const MlbTab = dynamic(() => import("./_ui/tabs/MlbTab"), { loading: () => <TabSkeleton /> });

// DESACTIVADO (22/09/2026): módulo de clima apagado en el backend
// (Config.WEATHER_ANALYSIS_ENABLED en config.py) por bajo rendimiento y
// consumo de recursos -- se oculta también el tab acá para no confundir
// con datos que ya no se actualizan con señales nuevas (las señales viejas
// siguen resolviéndose vía /api/weather_track_results hasta agotarse, ver
// comentario en app.py). El componente WeatherTab y sus datos NO se
// borraron -- solo se dejan de mostrar. Para reactivar: volver esta
// constante a true (y reactivar WEATHER_ANALYSIS_ENABLED + los cron-jobs
// de clima en cron-job.org).
const DASHBOARD_SHOW_WEATHER_TAB = false;

const TAB_IDS = ["cripto", "btc15m", "bn15m", "polymarket", ...(DASHBOARD_SHOW_WEATHER_TAB ? ["clima"] : []), "mlb"];
const TAB_LABELS = {
  cripto: "Cripto",
  btc15m: "BTC 15m",
  bn15m: "Binance 15m",
  polymarket: "Polymarket",
  clima: "Clima",
  mlb: "MLB",
};

// Patrón WAI-ARIA de pestañas: tablist/tab/tabpanel, una sola pestaña en el
// orden de tabulación (roving tabindex) y flechas/Home/End para moverse.
function Tabs({ active, onChange }) {
  const refs = useRef({});
  function onKeyDown(e, idx) {
    let next = null;
    if (e.key === "ArrowRight") next = (idx + 1) % TAB_IDS.length;
    else if (e.key === "ArrowLeft") next = (idx - 1 + TAB_IDS.length) % TAB_IDS.length;
    else if (e.key === "Home") next = 0;
    else if (e.key === "End") next = TAB_IDS.length - 1;
    if (next === null) return;
    e.preventDefault();
    onChange(TAB_IDS[next]);
    const el = refs.current[TAB_IDS[next]];
    if (el) el.focus();
  }
  return (
    <div className="tabs" role="tablist" aria-label="Módulos del panel">
      {TAB_IDS.map((id, idx) => (
        <button
          key={id}
          ref={(el) => { refs.current[id] = el; }}
          type="button"
          role="tab"
          id={`tab-${id}`}
          aria-selected={active === id}
          aria-controls="tabpanel"
          tabIndex={active === id ? 0 : -1}
          className={`tab ${active === id ? "active" : ""}`}
          onClick={() => onChange(id)}
          onKeyDown={(e) => onKeyDown(e, idx)}
        >
          {TAB_LABELS[id]}
        </button>
      ))}
    </div>
  );
}

function tabFromHash() {
  if (typeof window === "undefined") return "cripto";
  const h = window.location.hash.replace("#", "");
  return TAB_IDS.includes(h) ? h : "cripto";
}

// Esqueletos de carga: reservan el espacio (sin saltos de layout) y avisan
// a los lectores de pantalla con aria-busy.
function TabSkeleton() {
  return (
    <div className="skeleton-stack" aria-busy="true" aria-label="Cargando contenido">
      <div className="skeleton skeleton-card tall" />
      <div className="skeleton-grid">
        <div className="skeleton skeleton-card" />
        <div className="skeleton skeleton-card" />
        <div className="skeleton skeleton-card" />
        <div className="skeleton skeleton-card" />
      </div>
      <div className="skeleton skeleton-card" />
    </div>
  );
}

function DashboardSkeleton() {
  return (
    <div className="wrap" role="status" aria-live="polite">
      <span className="sr-only">Cargando panel…</span>
      <div className="skeleton skeleton-title" />
      <div className="skeleton skeleton-tabs" />
      <TabSkeleton />
    </div>
  );
}

// Alterna claro/oscuro y recuerda la elección. Sin elección guardada se usa la
// preferencia del sistema (el script de layout.js aplica la guardada antes de
// pintar para evitar el destello).
function ThemeToggle() {
  const [theme, setTheme] = useState("dark");
  useEffect(() => {
    const t = document.documentElement.dataset.theme;
    setTheme(t === "light" || t === "dark" ? t : window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark");
  }, []);
  function toggle() {
    const next = theme === "dark" ? "light" : "dark";
    setTheme(next);
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem("theme", next); } catch { /* sin almacenamiento: solo dura la sesión */ }
  }
  const label = theme === "dark" ? "Cambiar a tema claro" : "Cambiar a tema oscuro";
  return (
    <button type="button" className="icon-btn" onClick={toggle} aria-label={label} title={label}>
      <Icon name={theme === "dark" ? "sun" : "moon"} size={18} />
    </button>
  );
}

// "Actualizado hace X": para un panel en vivo hay que poder ver de un vistazo
// si los datos están al día. Pasa a rojo si pasaron >90 s o la última carga falló.
function FreshnessBadge({ updatedAt, failing }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 5000);
    return () => clearInterval(id);
  }, []);
  if (!updatedAt) return null;
  const secs = Math.max(0, Math.round((now - updatedAt) / 1000));
  const stale = failing || secs > 90;
  const label = secs < 10 ? "ahora" : secs < 60 ? `hace ${secs} s` : `hace ${Math.round(secs / 60)} min`;
  return (
    <span className={`freshness${stale ? " stale" : ""}`} title="Última vez que el servidor generó estos datos">
      <span className="freshness-dot" aria-hidden="true" />
      Actualizado {label}
    </span>
  );
}

// Nombres técnicos de failed_sections (ver api/data/route.js) traducidos
// a algo legible para el banner.
const SECTION_LABELS = {
  // FIX: estas 4 antes tumbaban todo el panel con un error genérico si
  // fallaban (ver el comentario junto a namedResults en api/data/route.js)
  // — ahora degradan igual que el resto, así que necesitan su label acá.
  equity: "historial de equity (cripto)",
  equity_weather: "historial de equity (clima)",
  equity_polymarket: "historial de equity (Polymarket)",
  equity_mlb: "historial de equity (MLB)",
  decisions: "bitácora de decisiones",
  bot_state: "estado del bot",
  pending: "decisiones pendientes",
  crypto_open: "posiciones cripto abiertas",
  crypto_stats: "estadísticas de cripto",
  polymarket_open: "señales de Polymarket abiertas",
  polymarket_resolved: "historial de Polymarket",
  indicators: "indicadores técnicos",
  weather_open: "señales de clima abiertas",
  weather_resolved: "historial de clima",
  mlb_open: "señales de MLB abiertas",
  mlb_resolved: "historial de MLB",
  equity_btc15m: "historial de equity (BTC 15m)",
  btc15m_open: "señales BTC 15m abiertas",
  btc15m_resolved: "historial BTC 15m",
  bn15m_open: "señales Binance 15m abiertas",
  bn15m_resolved: "historial Binance 15m",
};

const POLL_MS = { cripto: 15000, default: 30000 };
const MAX_BACKOFF_MS = 120000;

export default function Dashboard() {
  const [data, setData] = useState(null);
  // Error solo de la carga MÁS RECIENTE — si ya había datos de una carga
  // anterior exitosa, un fallo transitorio (timeout, blip de red) no borra la
  // pantalla; se sigue mostrando el último dato bueno con un aviso.
  const [error, setError] = useState("");
  const [tab, setTab] = useState("cripto");
  const [updatedAt, setUpdatedAt] = useState(null);

  const inFlight = useRef(false);
  const abortRef = useRef(null);
  const lastRaw = useRef("");
  const failures = useRef(0);
  const lastOk = useRef(0);

  function changeTab(id) {
    setTab(id);
    if (typeof window !== "undefined") window.history.replaceState(null, "", `#${id}`);
  }

  async function load() {
    if (inFlight.current) return; // nunca dos cargas a la vez
    inFlight.current = true;
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    const timeout = setTimeout(() => ctrl.abort(), 20000);
    try {
      const res = await fetch("/api/data", { cache: "no-store", signal: ctrl.signal });
      // Sesión vencida: el middleware redirige a /login (HTML, no JSON).
      if (res.redirected && new URL(res.url).pathname.startsWith("/login")) {
        window.location.assign("/login");
        return;
      }
      const text = await res.text();
      let json;
      try { json = JSON.parse(text); } catch { throw new Error("Respuesta inválida del servidor"); }
      if (!res.ok) throw new Error(json.error || "No se pudo cargar el panel");
      failures.current = 0;
      lastOk.current = Date.now();
      setError("");
      const gen = res.headers.get("x-generated-at");
      setUpdatedAt(gen ? new Date(gen).getTime() : Date.now());
      // Si el contenido es idéntico, no se vuelve a renderizar todo el panel.
      if (text !== lastRaw.current) {
        lastRaw.current = text;
        setData(json);
      }
    } catch (e) {
      if (e.name === "AbortError" && !inFlight.current) return;
      failures.current += 1;
      setError(e.name === "AbortError" ? "Tiempo de espera agotado" : e.message);
    } finally {
      clearTimeout(timeout);
      inFlight.current = false;
    }
  }

  // Pestaña inicial desde la URL (#polymarket) y sincronización con "atrás".
  useEffect(() => {
    setTab(tabFromHash());
    const onHash = () => setTab(tabFromHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  // Sondeo: cada 15 s en Cripto (lo más vivo) y cada 30 s en el resto;
  // backoff exponencial si falla (hasta 2 min); en pausa con la pestaña del
  // navegador oculta o sin conexión, y recarga al volver.
  useEffect(() => {
    let cancelled = false;
    let timer = null;
    const base = POLL_MS[tab] || POLL_MS.default;
    const schedule = (delay) => { timer = setTimeout(tick, delay); };
    async function tick() {
      if (cancelled || document.visibilityState === "hidden") return;
      if (navigator.onLine !== false) await load();
      if (!cancelled && document.visibilityState !== "hidden") {
        schedule(Math.min(base * 2 ** Math.min(failures.current, 3), MAX_BACKOFF_MS));
      }
    }
    const sinceOk = Date.now() - lastOk.current;
    schedule(lastOk.current && sinceOk < base ? base - sinceOk : 0);
    const onVisible = () => { if (document.visibilityState === "visible") { clearTimeout(timer); tick(); } };
    const onOnline = () => { failures.current = 0; clearTimeout(timer); tick(); };
    document.addEventListener("visibilitychange", onVisible);
    window.addEventListener("online", onOnline);
    return () => {
      cancelled = true;
      clearTimeout(timer);
      inFlight.current = false;
      if (abortRef.current) abortRef.current.abort();
      document.removeEventListener("visibilitychange", onVisible);
      window.removeEventListener("online", onOnline);
    };
  }, [tab]);

  // El estado de halt también se ve en la pestaña del navegador.
  useEffect(() => {
    if (data) document.title = data.halted ? "(HALT) Trader IA 24/7 — Panel" : "Trader IA 24/7 — Panel";
  }, [data && data.halted]);

  // Sin datos todavía (primera carga) y ya falló: ahí sí no hay nada que
  // mostrar más que el error.
  if (error && !data) {
    return (
      <main className="wrap">
        <p className="error" role="alert">{error}</p>
        <button type="button" onClick={() => { failures.current = 0; load(); }}>Reintentar</button>
      </main>
    );
  }

  if (!data) return <DashboardSkeleton />;

  const failedLabels = (data.failed_sections || []).map((s) => SECTION_LABELS[s] || s);

  return (
    <main className="wrap">
      <div className="header">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true"><Icon name="trend" size={18} /></span>
          <div>
            <h1>Trader IA 24/7</h1>
            <p className="header-subtitle">Cripto y mercados de predicción</p>
          </div>
        </div>
        <div className="header-actions">
          <span className={`status ${data.halted ? "halted" : "online"}`}>
            {data.halted ? "Detenido" : "En línea"}
          </span>
          <FreshnessBadge updatedAt={updatedAt} failing={!!error} />
          <ThemeToggle />
        </div>
      </div>
      {error && (
        <div className="pending-banner" role="status">
          Última actualización falló ({error}) — mostrando el último dato disponible.
        </div>
      )}
      {failedLabels.length > 0 && (
        <div className="pending-banner" role="status">
          No se pudo cargar: {failedLabels.join(", ")}. Esas secciones pueden verse vacías o desactualizadas.
        </div>
      )}
      {data.pending.length > 0 && (
        <div className="pending-banner" role="status">
          Esperando tu respuesta en Telegram para: {data.pending.map((p) => {
            const minutesAgo = p.ts ? Math.round((Date.now() - parseTs(p.ts).getTime()) / 60000) : null;
            return minutesAgo !== null ? `${p.symbol} (llegó hace ${minutesAgo} min)` : p.symbol;
          }).join(", ")}
        </div>
      )}
      <Tabs active={tab} onChange={changeTab} />
      <div role="tabpanel" id="tabpanel" aria-labelledby={`tab-${tab}`}>
        {tab === "cripto" && <CriptoTab data={data} onReload={load} />}
        {tab === "btc15m" && <Btc15mTab data={data} />}
        {tab === "bn15m" && <Binance15mTab data={data} />}
        {tab === "polymarket" && <PolymarketTab data={data} />}
        {DASHBOARD_SHOW_WEATHER_TAB && tab === "clima" && <WeatherTab data={data} />}
        {tab === "mlb" && <MlbTab data={data} />}
      </div>
    </main>
  );
}
