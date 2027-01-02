-- Cierra accesos con la clave pública (anon) detectados el 02/01/2027.
-- Ejecutar en Supabase -> SQL Editor, DESPUÉS de confirmar que Vercel usa la clave service_role.
alter table public.btc15m_shadow enable row level security;
alter view public.btc15m_brier set (security_invoker = true);
alter view public.polymarket_net_r set (security_invoker = true);

do $$
declare f regprocedure;
begin
  for f in
    select p.oid::regprocedure from pg_proc p join pg_namespace n on n.oid = p.pronamespace
    where n.nspname = 'public' and p.proname in ('apply_binary_signal_pnl', 'apply_r_multiple_pnl')
  loop
    execute format('revoke all on function %s from public, anon, authenticated', f);
    execute format('grant execute on function %s to service_role', f);
  end loop;
end $$;
