-- Binance Prediction BTC Up/Down 15m — paper/señales Fase 1 (01/01/2027)
-- Ejecutar en Supabase SQL Editor.

create table if not exists public.bn15m_signals (
  id bigserial primary key,
  slug text not null,
  market_topic_id text,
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
  venue text default 'binance',
  is_paper int default 1,
  stake_dollars double precision,
  pnl_dollars double precision,
  final_price double precision,
  ts_signaled timestamptz not null default now(),
  outcome text,
  ts_resolved timestamptz
);

create unique index if not exists bn15m_signals_open_slug_uidx
  on public.bn15m_signals (slug) where outcome is null;

create index if not exists bn15m_signals_open_idx
  on public.bn15m_signals (ts_signaled desc) where outcome is null;
