// NUEVO (16/12/2026): corte de reset de equity de cripto.
//
// Antes esta fecha vivía solo como constante en config.py y como copia en
// app/api/data/route.js; cada reset exigía editar y desplegar los dos. Ahora el
// botón de "Reiniciar bot" del dashboard puede reiniciar la base del drawdown
// escribiendo bot_state["equity_reset_ts_crypto"]. Rige la fecha MÁS RECIENTE
// entre esta constante y esa clave (el bot hace lo mismo en
// SupabaseDatabase.equity_reset_ts). Sin la clave, nada cambia.
//
// Debe coincidir con Config.EQUITY_RESET_TS_BY_MODULE["crypto"] en config.py.
export const CRYPTO_BASE_RESET_TS = "2026-10-03T13:21:32.801784+00:00"; // reset 03/10/2026 tras freno por drawdown

export const CRYPTO_RESET_STATE_KEY = "equity_reset_ts_crypto";

// Devuelve el más reciente de dos ISO-8601; ignora el segundo si no es una fecha válida.
export function laterTs(base, override) {
  if (!override) return base;
  const o = Date.parse(override);
  const b = Date.parse(base);
  if (Number.isNaN(o)) return base;
  return o > b ? override : base;
}
