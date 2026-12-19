// Ejecutar: node --test test/kalshiShadow.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { shadowVerdict, whoWasRight, shadowBucketsForCard } from "../lib/kalshiShadow.mjs";

test("veredicto: sin datos", () => {
  assert.equal(shadowVerdict(null).code, "sin_datos");
  assert.equal(shadowVerdict({ n: 0, tickers: 0 }).code, "sin_datos");
});

test("veredicto: modelo, mercado o empate según el Brier", () => {
  assert.equal(shadowVerdict({ tickers: 500, brier_model: 0.20, brier_market: 0.22 }).code, "modelo");
  assert.equal(shadowVerdict({ tickers: 500, brier_model: 0.24, brier_market: 0.22 }).code, "mercado");
  assert.equal(shadowVerdict({ tickers: 500, brier_model: 0.221, brier_market: 0.22 }).code, "empate");
});

test("veredicto: avisa si la muestra es chica", () => {
  const v = shadowVerdict({ tickers: 40, brier_model: 0.24, brier_market: 0.22 });
  assert.equal(v.small, true);
  assert.match(v.text, /no es concluyente/);
  assert.equal(shadowVerdict({ tickers: 400, brier_model: 0.24, brier_market: 0.22 }).small, false);
});

test("quién tuvo razón en un desacuerdo", () => {
  assert.equal(whoWasRight({ avg_model: 0.70, avg_market: 0.50, freq_yes: 0.52 }), "mercado");
  assert.equal(whoWasRight({ avg_model: 0.70, avg_market: 0.50, freq_yes: 0.68 }), "modelo");
  assert.equal(whoWasRight({ avg_model: 0.70, avg_market: 0.50, freq_yes: 0.60 }), "empate");
  assert.equal(whoWasRight({ avg_model: 0.7, avg_market: 0.5, freq_yes: null }), "—");
});

test("buckets al formato de CalibrationCard", () => {
  const out = shadowBucketsForCard([{ bucket: 2, n: 5, avg_model: 0.25, avg_market: 0.3, freq_yes: 0.2 }]);
  assert.deepEqual(out, [{ range: "20-30%", n: 5, avg_predicted: 0.25, actual_freq: 0.2, capped: false }]);
  assert.deepEqual(shadowBucketsForCard(undefined), []);
});
