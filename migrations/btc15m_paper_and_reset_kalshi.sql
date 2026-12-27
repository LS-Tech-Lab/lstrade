-- Paper trading Polymarket BTC 15m + reinicio historial Kalshi
-- Ejecutar en Supabase SQL editor (una vez).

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
  ts_signaled timestamptz not null default now(),
  outcome text,
  ts_resolved timestamptz,
  stake_dollars double precision,
  pnl_dollars double precision
);
create unique index if not exists btc15m_signals_open_slug_uidx
  on public.btc15m_signals (slug) where outcome is null;
create index if not exists btc15m_signals_open_idx
  on public.btc15m_signals (ts_signaled) where outcome is null;
alter table public.btc15m_signals enable row level security;

insert into equity_history (ts, equity, module)
select now(), 10.0, 'btc15m'
where not exists (select 1 from equity_history where module = 'btc15m');

insert into bot_state (key, value)
values ('equity_reset_ts_btc15m', now()::text)
on conflict (key) do update set value = excluded.value;

-- REINICIO Kalshi
delete from kalshi_signals;
delete from kalshi_shadow;
delete from equity_history where module = 'kalshi';
insert into bot_state (key, value)
values ('equity_reset_ts_kalshi', now()::text)
on conflict (key) do update set value = excluded.value;
