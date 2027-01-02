-- Retorno neto por dólar a precio ejecutable y criterio para pasar a dinero real.
create or replace view public.rendimiento_operaciones with (security_invoker = true) as
select 'mlb' as modulo, coalesce(model_version, '?') as version,
       case when model_version like 'legacy%' then 'historico' else 'actual' end as era,
       ((case when outcome = 'win' then 1 when outcome = 'loss' then 0 else exit_price end)
         - ask_at_signal - coalesce(est_fee_per_share, 0))
         / (ask_at_signal + coalesce(est_fee_per_share, 0)) as retorno_neto
from public.mlb_signals
where ask_at_signal > 0 and (outcome in ('win', 'loss') or (outcome = 'stop' and exit_price is not null))
union all
-- Comisión taker 0.05*p*(1-p) en entrada y salida. Solo salidas con bid observado.
select 'polymarket', 'polymarket', coalesce(execution_mode, 'historico'),
       (x.salida - x.compra - 0.05 * x.salida * (1 - x.salida) - 0.05 * x.compra * (1 - x.compra))
         / (x.compra + 0.05 * x.compra * (1 - x.compra))
from public.polymarket_signals p
cross join lateral (select coalesce(p.fill_price, p.entry) as compra, p.observed_exit_bid as salida) x
where p.outcome in ('target', 'stop') and p.execution_mode is distinct from 'rejected'
  and x.compra > 0 and x.compra < 1 and x.salida > 0 and x.salida < 1
union all
select m, coalesce(v, '?'), 'actual', ((lower(o) = 'win')::int - e) / e
from (
  select 'btc15m' m, model_version v, outcome o, eff_price e from public.btc15m_signals
  union all select 'bn15m', model_version, outcome, eff_price from public.bn15m_signals
  union all select 'kalshi', model_version, outcome, eff_price from public.kalshi_signals
) b
where lower(o) in ('win', 'loss') and e > 0;

create or replace view public.rendimiento_ejecutable with (security_invoker = true) as
select modulo, version, era, count(*) as operaciones,
       avg(retorno_neto) as retorno_medio,
       avg(retorno_neto) - 2 * stddev_samp(retorno_neto) / sqrt(count(*)) as limite_inferior,
       coalesce(era <> 'historico' and count(*) >= 100
         and avg(retorno_neto) - 2 * stddev_samp(retorno_neto) / sqrt(count(*)) > 0, false) as apto_dinero_real
from public.rendimiento_operaciones
group by modulo, version, era;

revoke all on public.rendimiento_operaciones, public.rendimiento_ejecutable from anon, authenticated;
