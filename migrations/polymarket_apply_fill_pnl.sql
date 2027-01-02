-- Suma al equity de un módulo el P&L en dólares de un fill paper (02/01/2027).
-- Ejecutar UNA vez en Supabase -> SQL Editor, antes de desplegar.
create or replace function public.apply_fill_pnl(p_module text, p_pnl double precision, p_default double precision)
returns double precision
language plpgsql
set search_path = public
as $$
declare
  v_equity double precision;
begin
  perform pg_advisory_xact_lock(hashtext('fill_pnl:' || p_module));
  select equity into v_equity from equity_history where module = p_module order by ts desc, id desc limit 1;
  v_equity := coalesce(v_equity, p_default) + p_pnl;
  insert into equity_history (ts, equity, module) values (clock_timestamp(), v_equity, p_module);
  return v_equity;
end;
$$;

revoke all on function public.apply_fill_pnl(text, double precision, double precision) from public, anon, authenticated;
grant execute on function public.apply_fill_pnl(text, double precision, double precision) to service_role;
