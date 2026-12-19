// NUEVO (18/12/2026): interpretación del resumen del modo sombra de Kalshi
// (función SQL kalshi_shadow_summary). Funciones puras, con test en
// test/kalshiShadow.test.mjs.
//
// Pregunta que responde: ¿el modelo acierta MÁS que el precio de mercado? La métrica es
// el Brier (error cuadrático de la probabilidad; menor = mejor) calculado sobre TODOS los
// mercados evaluados, no solo los operados, así que no tiene sesgo de selección.

export const SMALL_SAMPLE_TICKERS = 100;
const TIE_MARGIN = 0.002; // diferencias de Brier menores a esto son ruido

export function shadowVerdict(total) {
  if (!total || !total.tickers) {
    return { code: "sin_datos", small: true, text: "Todavía no hay mercados resueltos en la sombra: se llena a medida que Kalshi liquida." };
  }
  const small = total.tickers < SMALL_SAMPLE_TICKERS;
  const gap = total.brier_model - total.brier_market; // < 0: el modelo gana
  let code, text;
  if (gap < -TIE_MARGIN) { code = "modelo"; text = "El modelo acierta más que el mercado."; }
  else if (gap > TIE_MARGIN) { code = "mercado"; text = "El mercado acierta más que el modelo."; }
  else { code = "empate"; text = "Modelo y mercado aciertan casi igual."; }
  if (small) text += ` Muestra chica (${total.tickers} mercados): no es concluyente hasta superar unos ${SMALL_SAMPLE_TICKERS}.`;
  return { code, small, text };
}

// Un grupo de desacuerdo: ¿la frecuencia real quedó más cerca de lo que decía el modelo o el mercado?
export function whoWasRight(group) {
  if (!group || group.freq_yes === null || group.freq_yes === undefined) return "—";
  const dModel = Math.abs(group.freq_yes - group.avg_model);
  const dMarket = Math.abs(group.freq_yes - group.avg_market);
  if (Math.abs(dModel - dMarket) < 0.02) return "empate";
  return dModel < dMarket ? "modelo" : "mercado";
}

// Buckets del resumen -> forma que espera CalibrationCard.
export function shadowBucketsForCard(buckets) {
  return (buckets || []).map((b) => ({
    range: `${b.bucket * 10}-${(b.bucket + 1) * 10}%`,
    n: b.n,
    avg_predicted: b.avg_model,
    actual_freq: b.freq_yes,
    capped: false,
  }));
}
