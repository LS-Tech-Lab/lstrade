-- Polymarket paper vs live (Fase 1 — 01/01/2027)
-- Ejecutar UNA vez en Supabase → SQL Editor → Run.
-- Separa el historial de paper (is_paper=1) del live (is_paper=0).

alter table public.polymarket_signals
  add column if not exists is_paper integer not null default 1;

alter table public.polymarket_signals
  add column if not exists stake_dollars double precision;

alter table public.polymarket_signals
  add column if not exists shares double precision;

alter table public.polymarket_signals
  add column if not exists fill_price double precision;

alter table public.polymarket_signals
  add column if not exists execution_mode text;

-- Filas antiguas = solo señales (sin ejecución) → se tratan como paper/legacy en el dashboard.
update public.polymarket_signals
set is_paper = 1
where is_paper is null;

create index if not exists idx_polymarket_signals_is_paper
  on public.polymarket_signals (is_paper);

create index if not exists idx_polymarket_signals_open_paper
  on public.polymarket_signals (ts_signaled desc)
  where outcome is null and is_paper = 1;
