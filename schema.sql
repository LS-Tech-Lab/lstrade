-- Trader IA 24/7 — esquema para Supabase (Postgres)
-- Corré esto una sola vez en Supabase → SQL Editor → New query → Run.

-- AUDITORÍA (07/09/2026, pedido del usuario): se agrega `module` -- antes
-- esta tabla era una sola serie global que en la práctica solo actualizaba
-- cripto (via close_trade_with_outcome en supabase_db.py/db.py). Ahora cada
-- módulo (cripto/clima/Polymarket/MLB) tiene su propia serie, cada una
-- arrancando en $100 (ver migración add_module_to_equity_history, que
-- agrega esta columna y rescala x0.01 el historial de cripto ya existente,
-- que arrancaba en $10000).
create table if not exists equity_history (
    id bigserial primary key,
    ts timestamptz not null,
    equity double precision not null,
    module text not null default 'crypto'
);

create table if not exists decisions (
    id bigserial primary key,
    ts timestamptz not null,
    symbol text not null,
    signal_type text,
    direction text,
    confidence integer,
    risk_pass boolean,
    risk_detail jsonb,
    plan_detail jsonb,
    decision text,          -- paper_logged / blocked / approved / watchlist / rejected / auto_executed
    order_detail jsonb
);

create table if not exists bot_state (
    key text primary key,
    value text
);

-- Decisiones que ya pasaron riesgo y están esperando tu click en Telegram.
-- message_id es el ID del mensaje de Telegram con los botones — así el
-- webhook sabe a qué operación corresponde tu respuesta.
create table if not exists pending_decisions (
    message_id bigint primary key,
    ts timestamptz not null,
    symbol text not null,
    signal jsonb not null,
    risk_report jsonb not null,
    plan jsonb not null,
    resolved boolean not null default false
);

create index if not exists idx_decisions_ts on decisions (ts desc);
create index if not exists idx_equity_ts on equity_history (ts desc);
create index if not exists idx_equity_module_ts on equity_history (module, ts desc);

-- Posiciones abiertas y su cierre.
-- ACTUALIZADO (auditoría 02/09/2026): este comentario decía que
-- /api/manage_positions cerraba por target/stop fijo y que el trailing
-- stop dinámico solo vivía en modo VPS/local -- eso quedó desactualizado
-- cuando run_cycle() (app.py) empezó a llamar también a
-- position_manager.manage_open_positions() en modo serverless. Ahora
-- /api/manage_positions delega en el mismo PositionManager (ver app.py),
-- así que hay UNA sola implementación de la lógica de cierre/trailing
-- stop compartida entre los dos triggers (cron-job.org → /api/cycle y
-- GitHub Actions → /api/manage_positions), no dos independientes.
--
-- uq_open_trades_symbol: constraint de unicidad a nivel DB, de refuerzo.
-- has_open_trade_for_symbol() en supabase_db.py ya bloquea a nivel
-- aplicación abrir una segunda posición del mismo símbolo, pero es un
-- SELECT-then-INSERT sin lock: dos invocaciones casi simultáneas de
-- /api/cycle (ej. cron-job.org + un workflow_dispatch manual) podrían
-- ambas pasar el chequeo antes de que cualquiera inserte. El índice
-- único convierte ese caso en un error de INSERT explícito en vez de
-- una duplicación silenciosa; supabase_db.py lo atrapa y lo trata como
-- "ya hay posición abierta" (ver add_open_trade()).
create table if not exists open_trades (
    id bigserial primary key,
    symbol text not null,
    direction text not null,
    entry_price double precision not null,
    current_stop double precision not null,
    target_price double precision not null,
    position_size double precision not null,
    order_id text,
    ts_opened timestamptz not null,
    stop_distance double precision,
    -- AUDITORÍA (08/09/2026): antes no quedaba registro de QUÉ setup abrió
    -- cada trade (setup_type/confidence/score, ya calculados por
    -- generate_signal() y descartados apenas se armaba el plan) -- sin esto
    -- era imposible desglosar win rate/expectancy por tipo de setup o nivel
    -- de confianza (el mismo diagnóstico que ya se hizo por categoría en
    -- Polymarket y por componente de probabilidad en MLB). Se propagan acá
    -- y se copian a closed_trades al cerrar (ver close_trade_with_outcome).
    setup_type text,
    confidence integer,
    score double precision,
    -- NUEVO (16/09/2026): ver MIGRACIÓN al final de este archivo.
    decision_id bigint,
    stake_dollars double precision
);

create unique index if not exists uq_open_trades_symbol on open_trades (symbol);

create table if not exists closed_trades (
    id bigserial primary key,
    symbol text not null,
    direction text not null,
    entry_price double precision not null,
    exit_price double precision not null,
    outcome text not null,
    r_multiple double precision,
    setup_type text,
    confidence integer,
    score double precision,
    ts_opened timestamptz not null,
    ts_closed timestamptz not null,
    -- NUEVO (16/09/2026): ver MIGRACIÓN al final de este archivo.
    decision_id bigint,
    stake_dollars double precision,
    pnl_dollars double precision
);

create table if not exists polymarket_signals (
    id bigserial primary key,
    condition_id text not null,
    question text,
    direction text not null,
    token_id text not null,
    entry double precision not null,
    target double precision not null,
    stop double precision not null,
    ts_signaled timestamptz not null,
    outcome text,
    exit_price double precision,
    ts_resolved timestamptz,
    -- 2026-09-02: guardar el score/confidence con el que se generó la señal
    -- (antes se perdía — no había forma de validar con datos reales si las
    -- señales de confianza baja rinden peor que las de confianza alta, solo
    -- se podía especular). Aplicado ya vía migración
    -- add_score_confidence_to_polymarket_signals; este bloque documenta el
    -- estado real de la tabla en Supabase.
    score double precision,
    confidence smallint,
    -- NUEVO (15/09/2026): score compuesto 0-100 (Edge/Liquidez/Confianza/
    -- Ejecución, ver compute_opportunity_score() en
    -- polymarket_signal_engine.py) con el que se rankeó esta señal contra
    -- las demás candidatas del mismo ciclo -- antes solo se guardaba
    -- `score` (la fuerza cruda de ineficiencia/momentum, sin liquidez ni
    -- timing), así que no había forma de comparar con datos reales si el
    -- ranking nuevo elige mejores señales que el viejo. Aplicado vía
    -- migración add_opportunity_score_to_polymarket_signals; este bloque
    -- documenta el estado real de la tabla en Supabase.
    opportunity_score double precision
);

-- Señales de clima con la probabilidad estimada por el modelo (my_prob) —
-- weather_track_results resuelve outcome ('yes'/'no') mirando si el precio
-- del token convergió a ~1 o ~0, y con eso se puede medir calibración real
-- (Brier score) en vez de confiar a ciegas en la estimación.
-- NUEVO (06/09/2026): stop/exit_price -- antes esta tabla no tenía ninguna
-- salida anticipada (a diferencia de polymarket_signals, que sí calculaba
-- stop/target desde el principio): una señal perdedora siempre resolvía
-- -100% del nocional sin importar el precio pagado. outcome='stop' +
-- exit_price es la salida anticipada si el precio cae WEATHER_MLB_STOP_LOSS_PCT
-- (config.py) desde el precio de entrada, antes de que el evento resuelva
-- del todo -- mismo patrón que ya usaba Polymarket genérico.
-- Migración aplicada en Supabase: alter table weather_signals add column
-- if not exists stop double precision; alter table weather_signals add
-- column if not exists exit_price double precision;
create table if not exists weather_signals (
    id bigserial primary key,
    condition_id text not null,
    question text,
    event_title text,
    station_icao text,
    my_prob double precision not null,
    market_price double precision not null,
    ev double precision,
    center_estimate_f double precision,
    sigma double precision,
    yes_token_id text,
    stop double precision,
    exit_price double precision,
    stake_dollars double precision,
    pnl_dollars double precision,
    ts_signaled timestamptz not null,
    outcome text,
    ts_resolved timestamptz
);

-- AUDITORÍA (09/09/2026, pedido del usuario): mismo agregado que en
-- mlb_signals más abajo -- ver comentario ahí (stake_dollars/pnl_dollars
-- reales grabados al resolver, en vez de solo el % de retorno nocional).
-- Migración aplicada en Supabase: alter table weather_signals add column
-- if not exists stake_dollars double precision; alter table weather_signals
-- add column if not exists pnl_dollars double precision.

-- Motor de MLB (04/09/2026, ver mlb_signal_engine.py). A diferencia de
-- weather_signals, `outcome` acá NO es "yes"/"no" -- es "win"/"loss" del
-- LADO QUE SE COMPRÓ (direction/token_id), porque el motor puede tomar
-- cualquiera de los dos equipos según de qué lado esté el EV, no siempre
-- el mismo lado fijo como en clima. Ver resolve_mlb_signal() en
-- supabase_db.py y el comentario equivalente en dashboard/app/page.js.
-- NUEVO (06/09/2026): stop/exit_price, mismo motivo y mismo mecanismo que
-- weather_signals -- ver comentario ahí arriba. outcome='stop' es un
-- tercer valor posible además de 'win'/'loss'.
-- Migración aplicada en Supabase: alter table mlb_signals add column if
-- not exists stop double precision; alter table mlb_signals add column
-- if not exists exit_price double precision;
create table if not exists mlb_signals (
    id bigserial primary key,
    condition_id text not null,
    game_pk bigint,
    question text,
    home_team text,
    away_team text,
    direction text,
    my_prob double precision not null,
    market_price double precision not null,
    ev double precision,
    confidence smallint,
    confidence_penalty double precision,
    token_id text,
    stop double precision,
    exit_price double precision,
    stake_dollars double precision,
    pnl_dollars double precision,
    raw_my_prob double precision,
    model_version text,
    -- NUEVO (24/09/2026): evidencia de ejecutabilidad (ask/bid reales del
    -- book CLOB al generar la señal, fee taker estimada, EV neto contra el
    -- ask) y hora de inicio del partido. Migración aplicada en Supabase
    -- (add_ask_evidence_and_game_start_to_mlb_signals): alter table
    -- mlb_signals add column if not exists ask_at_signal double precision,
    -- bid_at_signal double precision, est_fee_per_share double precision,
    -- ev_at_ask_net double precision, game_start_ts timestamptz.
    ask_at_signal double precision,
    bid_at_signal double precision,
    est_fee_per_share double precision,
    ev_at_ask_net double precision,
    game_start_ts timestamptz,
    ts_signaled timestamptz not null,
    outcome text,
    ts_resolved timestamptz
);

-- AUDITORÍA (09/09/2026, pedido del usuario): el historial de MLB/clima
-- resuelto solo mostraba el % de retorno de una apuesta nocional de $1,
-- sin relación con el tamaño real (½ Kelly, con techo desde ahora --
-- ver MAX_KELLY_STAKE_PCT en config.py) que sí movía el equity simulado
-- del módulo. stake_dollars/pnl_dollars quedan grabados por
-- apply_binary_signal_pnl() en supabase_db.py al resolver cada señal.
-- Migración aplicada en Supabase: alter table mlb_signals add column if
-- not exists stake_dollars double precision; alter table mlb_signals add
-- column if not exists pnl_dollars double precision.
--
-- AUDITORÍA (13/09/2026): ver MODEL_VERSION en mlb_signal_engine.py --
-- hash corto de las constantes activas del modelo al momento de generar
-- cada señal, para que el dashboard pueda agrupar/calibrar por versión
-- sin ir a buscar el commit y hardcodear una fecha de corte en route.js
-- cada vez que se ajusta una constante (ya pasó dos veces: el clip de
-- probabilidad del 09/09 y el ajuste de pitcher_edge del 12/09). Filas
-- anteriores a esta migración quedan con model_version=NULL -- el
-- dashboard las agrupa aparte como "legacy / sin versión registrada".
-- Migración aplicada en Supabase: alter table mlb_signals add column if
-- not exists model_version text;
--
-- AUDITORÍA (09/09/2026, pedido del usuario -- backtest de calibración):
-- my_prob ahora se recorta a Config.MLB_PROB_CLIP_MIN/MAX (40-60%, única
-- banda validada como calibrada) antes de operar -- ver generate_mlb_signal()
-- en mlb_signal_engine.py. raw_my_prob guarda la probabilidad SIN
-- recortar, en paralelo, para seguir midiendo calibración de 60-100% sin
-- arriesgar plata en ella (la muestra actual, 13/10/3 señales por
-- bucket, es insuficiente para confirmar qué tan mal está calibrado esa
-- zona -- hacen falta ~50-70 señales por bucket para un ±10pp confiable).
-- Migración aplicada en Supabase: alter table mlb_signals add column if
-- not exists raw_my_prob double precision.

create index if not exists idx_mlb_signals_resolved on mlb_signals (ts_resolved desc) where outcome is not null;


create table if not exists indicator_snapshots (
    id bigserial primary key,
    symbol text not null,
    ts timestamptz not null,
    price double precision,
    rsi double precision,
    atr_pct double precision,
    volume_ratio double precision,
    volatility double precision,
    momentum double precision,
    trend_align double precision,
    trend_bias text
);

create table if not exists polymarket_notify_state (
    condition_id text primary key,
    direction text not null,
    score double precision not null,
    ts timestamptz not null
);

create index if not exists idx_closed_trades_ts on closed_trades (ts_closed desc);
create index if not exists idx_polymarket_signals_outcome on polymarket_signals (outcome);
create index if not exists idx_weather_signals_outcome on weather_signals (outcome);
create index if not exists idx_indicator_snapshots_symbol_ts on indicator_snapshots (symbol, ts desc);

-- FIX: los índices simples en `outcome` de arriba no calzan con las queries
-- reales de dashboard/app/api/data/route.js, que filtran por
-- outcome IS NULL / IS NOT NULL Y ADEMÁS ordenan por ts_signaled/ts_resolved.
-- Con solo el índice en `outcome`, Postgres igual tiene que ordenar el
-- resultado a mano. Un índice parcial cubre filtro + orden en un solo paso.
-- Con el volumen actual (cientos de filas) no se nota, pero es gratis
-- prevenirlo ahora que ya se identificó el patrón exacto de acceso.
create index if not exists idx_polymarket_signals_open on polymarket_signals (ts_signaled desc) where outcome is null;
create index if not exists idx_polymarket_signals_resolved on polymarket_signals (ts_resolved desc) where outcome is not null;
create index if not exists idx_weather_signals_open on weather_signals (ts_signaled desc) where outcome is null;
create index if not exists idx_weather_signals_resolved on weather_signals (ts_resolved desc) where outcome is not null;

-- MIGRACIÓN (08/09/2026): open_trades/closed_trades ya existen en producción
-- con datos (61 trades cerrados de cripto al momento de este cambio) -- las
-- columnas de arriba en el CREATE TABLE solo aplican a una base nueva. Estas
-- ALTER TABLE son la forma real de que lleguen a Supabase; son idempotentes
-- y no rompen nada si ya se corrieron antes. Los trades cerrados ANTES de
-- este cambio quedan con setup_type/confidence/score en NULL -- el
-- diagnóstico por dimensión (analyze_crypto_setups.py) los cuenta aparte.
alter table open_trades add column if not exists setup_type text;
alter table open_trades add column if not exists confidence integer;
alter table open_trades add column if not exists score double precision;
alter table closed_trades add column if not exists setup_type text;
alter table closed_trades add column if not exists confidence integer;
alter table closed_trades add column if not exists score double precision;

create index if not exists idx_closed_trades_setup_type on closed_trades (setup_type);

-- MIGRACIÓN (16/09/2026, pedido del usuario): Cripto tenía dos registros sin
-- vincular -- la bitácora de decisiones (`decisions`, todo lo que evalúa el
-- motor, incluidas señales bloqueadas por riesgo) y las operaciones reales
-- (`open_trades`/`closed_trades`), sin ninguna columna que conectara una
-- decisión con el trade que originó, y sin "historial reciente" en el
-- dashboard como sí tienen MLB/Polymarket/Clima. decision_id vincula ambas
-- tablas; stake_dollars/pnl_dollars en closed_trades es el mismo fix que ya
-- se había aplicado en Polymarket el 15/09/2026 (pnl_dollars se calculaba
-- en close_trade_with_outcome() para mover el equity, pero nunca se
-- guardaba en la fila).
alter table open_trades add column if not exists decision_id bigint;
alter table open_trades add column if not exists stake_dollars double precision;
alter table closed_trades add column if not exists decision_id bigint;
alter table closed_trades add column if not exists stake_dollars double precision;
alter table closed_trades add column if not exists pnl_dollars double precision;

create index if not exists idx_open_trades_decision_id on open_trades (decision_id);
create index if not exists idx_closed_trades_decision_id on closed_trades (decision_id);

-- 2026-12-15: 1 fila por símbolo (la más reciente) para el dashboard. Antes
-- se pedían las últimas 50 filas, que con 14 símbolos son ~3,5 ciclos.
-- security_invoker: respeta los permisos/RLS del que consulta.
create or replace view latest_indicator_snapshots
with (security_invoker = true) as
select distinct on (symbol) *
from indicator_snapshots
order by symbol, ts desc;

-- 2026-12-15: retención de telemetría. La llama app.py una vez por día
-- (_maybe_prune). p_dry_run=true solo cuenta lo que borraría.
create or replace function public.prune_telemetry(
  p_snapshot_days int default 30,
  p_notify_days int default 14,
  p_dry_run boolean default false
) returns jsonb
language plpgsql
security invoker
set search_path = public
as $$
declare
  v_snap bigint := 0;
  v_notify bigint := 0;
  r record;
  v_ts timestamptz;
  v_json jsonb;
  v_cutoff timestamptz := now() - make_interval(days => p_notify_days);
begin
  if p_dry_run then
    select count(*) into v_snap from indicator_snapshots
      where ts < now() - make_interval(days => p_snapshot_days);
  else
    delete from indicator_snapshots where ts < now() - make_interval(days => p_snapshot_days);
    get diagnostics v_snap = row_count;
  end if;

  for r in select key, value from bot_state where key like 'poly\_notify\_%' loop
    begin
      v_json := r.value::jsonb;
      if jsonb_typeof(v_json -> 'ts') = 'number' then
        v_ts := to_timestamp((v_json ->> 'ts')::double precision);
      else
        v_ts := (v_json ->> 'ts')::timestamptz;
      end if;
      if v_ts is not null and v_ts < v_cutoff then
        if not p_dry_run then
          delete from bot_state where key = r.key;
        end if;
        v_notify := v_notify + 1;
      end if;
    exception when others then
      null;
    end;
  end loop;

  return jsonb_build_object('dry_run', p_dry_run, 'indicator_snapshots', v_snap, 'poly_notify_keys', v_notify);
end;
$$;


-- ─────────────────────────────────────────────────────────────────────
-- NUEVO (17/12/2026, pedido del usuario): módulo Kalshi (cripto, SIMULADO).
-- Una fila por señal: se guarda el modelo (my_prob, model_prob_yes, sigma), lo que
-- cuesta entrar (market_price = ask del lado comprado, fee_per_contract y
-- eff_price = ask + comisión, que es el precio que usa apply_binary_signal_pnl)
-- y el resultado. Un mercado (ticker) tiene como mucho una señal. RLS activado
-- sin políticas, como el resto: solo accede la clave de servicio.
-- Migración aplicada en Supabase: add_kalshi_signals_table.
-- ─────────────────────────────────────────────────────────────────────
create table if not exists kalshi_signals (
    id bigserial primary key,
    ticker text not null,
    event_ticker text,
    series_ticker text,
    asset text,                       -- BTC | ETH
    market_kind text,                 -- up15m | ladder
    title text,
    strike_type text,
    floor_strike double precision,
    cap_strike double precision,
    direction text not null,          -- lado comprado: YES | NO
    my_prob double precision not null,        -- prob. (ya encogida hacia el mercado) de que gane el lado comprado
    model_prob_yes double precision,          -- prob. SÍ del modelo puro
    market_price double precision not null,   -- ask del lado comprado
    fee_per_contract double precision,
    eff_price double precision not null,      -- ask + comisión
    ev_net double precision,
    spot double precision,
    sigma_per_min double precision,
    minutes_left double precision,
    close_time timestamptz,
    model_version text,
    ts_signaled timestamptz not null default now(),
    outcome text,                     -- win | loss | void
    ts_resolved timestamptz,
    expiration_value text,
    stake_dollars double precision,
    pnl_dollars double precision
);
create unique index if not exists kalshi_signals_ticker_key on kalshi_signals (ticker);
create index if not exists kalshi_signals_open_idx on kalshi_signals (ts_signaled) where outcome is null;
create index if not exists kalshi_signals_resolved_idx on kalshi_signals (ts_resolved desc) where outcome is not null;
alter table kalshi_signals enable row level security;
-- Base del equity del módulo (arranca en $20 como el resto); se inserta una sola vez.
insert into equity_history (ts, equity, module)
select now(), 20, 'kalshi'
where not exists (select 1 from equity_history where module = 'kalshi');


-- ─────────────────────────────────────────────────────────────────────
-- Migración aplicada en Supabase: add_kalshi_shadow.
-- ─────────────────────────────────────────────────────────────────────
-- NUEVO (18/12/2026): modo sombra de Kalshi. Registra el modelo y el precio de los
-- mercados EVALUADOS (no solo los operados) para medir si el modelo le gana al mercado
-- sin el sesgo de selección de kalshi_signals. Una fila por (ticker, bucket de tiempo).
create table if not exists kalshi_shadow (
    id bigserial primary key,
    ticker text not null,
    bucket integer not null,          -- floor(minutos_restantes / 5 (15M) | 15 (escalera))
    event_ticker text,
    series_ticker text,
    asset text,
    market_kind text,                 -- up15m | ladder
    strike_type text,
    floor_strike double precision,
    cap_strike double precision,
    spot double precision,
    sigma_per_min double precision,
    minutes_left double precision,
    model_prob_yes double precision not null,   -- modelo puro, sin encoger hacia el mercado
    yes_bid double precision,
    yes_ask double precision,
    no_ask double precision,
    mid double precision,
    decision text,                    -- traded | motivo de descarte (sin_edge, spread, ...)
    close_time timestamptz,
    ts_logged timestamptz not null default now(),
    result text,                      -- yes | no (cuando Kalshi liquida)
    expiration_value text,
    ts_resolved timestamptz
);
create unique index if not exists kalshi_shadow_ticker_bucket_key on kalshi_shadow (ticker, bucket);
create index if not exists kalshi_shadow_unresolved_idx on kalshi_shadow (close_time) where result is null;
create index if not exists kalshi_shadow_logged_idx on kalshi_shadow (ts_logged);
alter table kalshi_shadow enable row level security;

-- Resumen de calibración para el dashboard: Brier del modelo vs. el mercado (punto medio)
-- vs. la mezcla que usa el bot, desacuerdos modelo-mercado y buckets de probabilidad.
-- Las filas del mismo ticker están correlacionadas: "tickers" es el tamaño de muestra real.
create or replace function kalshi_shadow_summary(p_days integer default 14, p_weight double precision default 0.6)
returns jsonb language sql stable as $fn$
with r as (
  select *, case when result = 'yes' then 1.0 else 0.0 end as y,
         p_weight * model_prob_yes + (1 - p_weight) * mid as blend,
         model_prob_yes - mid as gap
  from kalshi_shadow
  where result in ('yes','no') and mid is not null
    and ts_logged >= now() - make_interval(days => p_days)
)
select jsonb_build_object(
  'total', (select jsonb_build_object('n', count(*), 'tickers', count(distinct ticker),
              'brier_model', avg(power(model_prob_yes - y, 2)), 'brier_market', avg(power(mid - y, 2)),
              'brier_blend', avg(power(blend - y, 2)), 'freq_yes', avg(y)) from r),
  'by_kind', (select coalesce(jsonb_agg(to_jsonb(k) order by k.market_kind), '[]'::jsonb) from (
      select market_kind, count(*) as n, count(distinct ticker) as tickers,
             avg(power(model_prob_yes - y, 2)) as brier_model, avg(power(mid - y, 2)) as brier_market,
             avg(power(blend - y, 2)) as brier_blend
      from r group by market_kind) k),
  'disagreement', (select coalesce(jsonb_agg(to_jsonb(d) order by d.ord), '[]'::jsonb) from (
      select case when gap >= 0.08 then 1 when gap <= -0.08 then 3 else 2 end as ord,
             case when gap >= 0.08 then 'modelo > mercado (≥8 pts)'
                  when gap <= -0.08 then 'modelo < mercado (≥8 pts)' else 'de acuerdo (<8 pts)' end as grupo,
             count(*) as n, count(distinct ticker) as tickers, avg(model_prob_yes) as avg_model,
             avg(mid) as avg_market, avg(y) as freq_yes
      from r group by 1, 2) d),
  'buckets', (select coalesce(jsonb_agg(to_jsonb(b) order by b.bucket), '[]'::jsonb) from (
      select least(floor(model_prob_yes * 10), 9)::int as bucket, count(*) as n,
             avg(model_prob_yes) as avg_model, avg(mid) as avg_market, avg(y) as freq_yes
      from r group by 1) b)
);
$fn$;


-- ─────────────────────────────────────────────────────────────────────
-- Auditoría de números (19/12/2026). Migraciones ya aplicadas en Supabase:
--   polymarket_observed_exit, kalshi_shadow_features, crypto_excursions_and_regime.
-- ─────────────────────────────────────────────────────────────────────

-- Polymarket: precio realmente observado al detectar el cruce de stop/target (el P&L del módulo
-- sigue usando exit_price, el nivel). Permite medir cuánto optimiza la simulación (saltos/gaps).
alter table polymarket_signals
  add column if not exists observed_exit_price double precision,   -- punto medio del libro al detectar el cruce
  add column if not exists observed_exit_bid double precision;     -- mejor bid en ese momento (lo que se podía vender)
create or replace view polymarket_exit_realism with (security_invoker = true) as
select id, outcome, entry, stop, target, exit_price, observed_exit_price, observed_exit_bid, ts_resolved,
  (exit_price - entry) / nullif(entry - stop, 0) as r_ideal,
  (observed_exit_price - entry) / nullif(entry - stop, 0) as r_observado_mid,
  (observed_exit_bid - entry) / nullif(entry - stop, 0) as r_observado_bid
from polymarket_signals
where outcome is not null and observed_exit_price is not null;

-- Kalshi: variables del spot y del libro en cada fila de sombra, para probar qué predice el
-- resultado más allá del precio del mercado.
alter table kalshi_shadow
  add column if not exists ret_5m double precision, add column if not exists ret_15m double precision,
  add column if not exists ret_60m double precision, add column if not exists ret_240m double precision,
  add column if not exists sigma_short double precision, add column if not exists sigma_long double precision,
  add column if not exists btc_ret_15m double precision, add column if not exists btc_ret_60m double precision,
  add column if not exists yes_bid_size double precision, add column if not exists yes_ask_size double precision,
  add column if not exists last_price double precision, add column if not exists volume_24h double precision,
  add column if not exists open_interest double precision;
create or replace view kalshi_shadow_features with (security_invoker = true) as
select id, ticker, event_ticker, market_kind, asset, minutes_left, model_prob_yes, mid, yes_bid, yes_ask,
  case when result = 'yes' then 1.0 when result = 'no' then 0.0 end as y,
  case when result = 'yes' then 1.0 when result = 'no' then 0.0 end - mid as residuo,
  model_prob_yes - mid as gap_modelo,
  ret_5m, ret_15m, ret_60m, ret_240m, sigma_short, sigma_long,
  sigma_short / nullif(sigma_long, 0) as ratio_vol, btc_ret_15m, btc_ret_60m,
  (yes_bid_size - yes_ask_size) / nullif(yes_bid_size + yes_ask_size, 0) as desequilibrio_libro,
  last_price - mid as ultimo_vs_medio, volume_24h, open_interest,
  extract(hour from ts_logged)::int as hora_utc, extract(dow from ts_logged)::int as dia_semana,
  decision, ts_logged
from kalshi_shadow where result in ('yes', 'no');

-- Cripto: extremos de precio desde la apertura (MFE/MAE al cerrar) y régimen de BTC al entrar.
alter table open_trades
  add column if not exists max_price double precision, add column if not exists min_price double precision,
  add column if not exists btc_bias text, add column if not exists btc_momentum double precision;
alter table closed_trades
  add column if not exists mfe_r double precision, add column if not exists mae_r double precision,
  add column if not exists max_price double precision, add column if not exists min_price double precision,
  add column if not exists btc_bias text, add column if not exists btc_momentum double precision;
create or replace view crypto_trade_excursions with (security_invoker = true) as
select id, symbol, direction, setup_type, outcome, r_multiple, mfe_r, mae_r, btc_bias, btc_momentum,
  ts_opened, ts_closed, extract(epoch from (ts_closed - ts_opened)) / 3600.0 as horas
from closed_trades where mfe_r is not null;

-- NUEVO (20/12/2026): comisión taker de Polymarket. fee_rate_bps_at_signal = tasa que reporta el CLOB
-- (GET /fee-rate) al emitir la señal, solo auditoría. polymarket_net_r = R bruto y comisión estimada
-- (rate 0.05: entrada taker + stop taker; target maker) para el análisis neto. Ya aplicada vía MCP.
alter table public.polymarket_signals add column if not exists fee_rate_bps_at_signal double precision;

create or replace view public.polymarket_net_r as
select
  s.id, s.ts_signaled, s.ts_resolved, s.outcome, s.entry, s.stop, s.target, s.exit_price,
  s.fee_rate_bps_at_signal,
  (s.exit_price - s.entry) / nullif(s.entry - s.stop, 0) as r_gross,
  0.05 * s.entry * (1 - s.entry) / nullif(s.entry - s.stop, 0) as fee_r_entry_005,
  case when s.outcome = 'stop'
       then 0.05 * s.exit_price * (1 - s.exit_price) / nullif(s.entry - s.stop, 0)
       else 0 end as fee_r_exit_taker_005
from public.polymarket_signals s
where s.outcome in ('stop', 'target') and s.exit_price is not null and s.entry > s.stop;

-- NUEVO (23/12/2026): comisión del mercado (CLOB GET /clob-markets/{condition_id}, campo fd = {r, e, to}; tbf)
-- y extremos de precio (punto medio) mientras la señal está abierta, para backtestear reglas de
-- "asegurar ganancia". fee_rate_bps_at_signal (20/12) queda sin uso: /fee-rate devuelve un parámetro de firma
-- (1000 bps en las 48 señales medidas), no la comisión efectiva. Ya aplicada vía MCP.
alter table public.polymarket_signals
  add column if not exists fee_rate_r double precision,
  add column if not exists fee_exponent double precision,
  add column if not exists taker_base_fee_bps double precision,
  add column if not exists max_price_seen double precision,
  add column if not exists min_price_seen double precision;

-- NUEVO (26/12/2026): sombra de BTC "Up or Down" 15 min en Polymarket (modelo del repo robot-polymarket).
-- Una fila = una observación modelo vs mercado de un contrato; y = 1 (UP) / 0 (DOWN) al resolverse.
-- btc15m_brier agrega por contrato (usar por contrato, no por fila: las filas del mismo contrato se
-- correlacionan). Ya aplicada vía MCP (btc15m_polymarket_shadow).
create table if not exists public.btc15m_shadow (
  id bigserial primary key,
  ts timestamptz not null default now(),
  slug text not null,
  condition_id text,
  t_start bigint not null,
  t_end bigint not null,
  elapsed_s double precision,
  price_to_beat double precision,
  ptb_source text,
  spot double precision,
  sigma_min double precision,
  vol_mult double precision,
  model_p_up double precision,
  bid_up double precision, ask_up double precision,
  bid_down double precision, ask_down double precision,
  mid_up double precision,
  fee_rate double precision, fee_exponent double precision,
  ev_up_net double precision, ev_down_net double precision,
  y smallint,
  resolved_at timestamptz
);
create index if not exists btc15m_shadow_slug_idx on public.btc15m_shadow (slug, ts);
create index if not exists btc15m_shadow_open_idx on public.btc15m_shadow (t_end) where y is null;

create or replace view public.btc15m_brier as
select slug,
  avg(power(model_p_up - y, 2)) as brier_model,
  avg(power(mid_up - y, 2)) as brier_market,
  avg(power(0.2 * model_p_up + 0.8 * mid_up - y, 2)) as brier_mix20,
  count(*) as n_obs
from public.btc15m_shadow
where y is not null and model_p_up is not null and mid_up is not null
group by slug;


-- Paper trading Polymarket BTC Up/Down 15m (módulo equity btc15m)
create table if not exists public.btc15m_signals (
  id bigserial primary key,
  slug text not null,
  condition_id text,
  token_id text,
  side text not null,
  my_prob double precision not null,
  model_p_up double precision,
  market_price double precision not null,
  fee_per_share double precision,
  eff_price double precision not null,
  ev_net double precision,
  spot double precision,
  price_to_beat double precision,
  sigma_min double precision,
  remaining_s double precision,
  t_start bigint,
  t_end bigint,
  close_time timestamptz,
  model_version text,
  confidence_tier text,
  ts_signaled timestamptz not null default now(),
  outcome text,
  ts_resolved timestamptz,
  stake_dollars double precision,
  pnl_dollars double precision
);
create unique index if not exists btc15m_signals_open_slug_uidx
  on public.btc15m_signals (slug) where outcome is null;
