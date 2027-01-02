-- Volver a medir BTC 15m con lo registrado en la sombra (pegar en el SQL Editor de Supabase).
-- Una apuesta por contrato y regla, con comisión, mantenida hasta la resolución.
-- roi = ganancia media por cada $1 apostado. Con |t| < 2 la diferencia puede ser suerte.
with d as (
  select slug, ts, t_end - extract(epoch from ts) as rem, spot - price_to_beat as dist,
         s.side, s.ask, s.bid, s.mid, case when s.side = 'UP' then y else 1 - y end as win,
         case when s.side = 'UP' then model_p_up else 1 - model_p_up end as pm,
         fee_rate, coalesce(fee_exponent, 1) as fx
  from btc15m_shadow
  cross join lateral (values ('UP', ask_up, bid_up, mid_up),
                             ('DOWN', ask_down, bid_down, 1 - mid_up)) s(side, ask, bid, mid)
  where y is not null and s.ask > 0.01 and s.ask < 0.99
    and ts >= now() - interval '7 days'
), e as (
  select *, ask + coalesce(fee_rate, 0) * power(ask * (1 - ask), fx) as eff,
         case when side = 'UP' then dist else -dist end as a_favor
  from d
), rules as (
  select e.*, r.regla from e cross join lateral (values
    ('actual (MKx)', ask between 0.70 and 0.89 and a_favor >= 20 and rem between 60 and 540
                     and ask - coalesce(bid, ask) <= 0.05),
    ('favorito 55-75', ask between 0.55 and 0.75 and a_favor >= 20 and rem between 180 and 540),
    ('favorito 80-95 al final', ask between 0.80 and 0.95 and a_favor >= 30 and rem between 60 and 300),
    ('ventaja 5c del modelo', pm - ask >= 0.05 and ask between 0.20 and 0.85 and rem between 60 and 540),
    ('barato 15-40', ask between 0.15 and 0.40 and pm - ask >= 0.03 and rem between 180 and 720)
  ) r(regla, cumple) where r.cumple
), primera as (
  select distinct on (regla, slug) * from rules order by regla, slug, ts
)
select regla, count(*) as apuestas,
       round(avg(win)::numeric, 3) as acierto,
       round(avg(eff)::numeric, 3) as costo,
       round(avg(win / eff - 1)::numeric, 4) as roi,
       round((avg(win / eff - 1) / nullif(stddev(win / eff - 1), 0) * sqrt(count(*)))::numeric, 2) as t
from primera group by regla order by roi desc;
