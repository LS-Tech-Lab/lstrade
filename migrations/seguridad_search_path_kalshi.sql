-- Fija el search_path de la función (aviso 0011 del revisor de Supabase).
alter function public.kalshi_shadow_summary set search_path = public;
