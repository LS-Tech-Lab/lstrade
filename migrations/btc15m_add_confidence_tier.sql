-- Añadir columna confidence_tier a btc15m_signals (usada por btc15m-manual-v3)
alter table public.btc15m_signals
  add column if not exists confidence_tier text;
