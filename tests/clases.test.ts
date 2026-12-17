import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { construir, nombresDeClases } from '../scripts/construir-clase.mjs';
import { prepararClase } from '../src/lib/prepararClase.ts';

// Comprueba cada clase generada desde clases-src/: que el HTML subido esté al día con su origen y que cumpla lo que pide la plataforma y la accesibilidad básica.
const nombres: string[] = nombresDeClases();
assert.ok(nombres.length >= 1, 'debe haber al menos una clase en clases-src/clases/');

for (const n of nombres) {
  const { html, total, layout } = await construir(n);
  const subido = readFileSync(new URL(`../clases/${n}.html`, import.meta.url), 'utf8');
  const donde = `${n}.html`;

  // 1. El archivo de clases/ es exactamente lo que se construye hoy (si falla: node scripts/construir-clase.mjs ${n}).
  assert.equal(subido, html, `${donde}: está desactualizado; ejecuta «node scripts/construir-clase.mjs ${n}» y sube el resultado`);

  // 2. Lo que exige la plataforma (api/clase.ts y prepararClase).
  const prep = prepararClase(html);
  assert.equal(prep.html, html, `${donde}: prepararla de nuevo no debe cambiar nada`);
  assert.deepEqual(prep.problemas, [], `${donde}: ${prep.problemas.join(' ')}`);
  assert.ok(prep.guardaDiapositiva, `${donde}: debe guardar la diapositiva en la dirección (#N)`);
  assert.doesNotMatch(html, /\bfetch\(|XMLHttpRequest|<script[^>]+src=/i, `${donde}: no puede conectarse ni cargar scripts`);

  // 3. Metadatos.
  assert.match(html, /<html lang="es"/, `${donde}: falta lang`);
  for (const m of ['description', 'author', 'date', 'unidad-curricular', 'viewport']) {
    assert.match(html, new RegExp(`<meta name="${m}" content="[^"]+"`), `${donde}: falta meta ${m}`);
  }
  assert.match(html, /<title>[^<]+<\/title>/, `${donde}: falta título`);

  // 4. Estructura y controles con nombre accesible (según el layout).
  if (layout === 'slide') {
    const secciones = html.match(/<section class="s[ "][^>]*>/g) ?? [];
    assert.equal(secciones.length, total, `${donde}: el número de diapositivas no coincide`);
    assert.equal((html.match(/<h1\b/g) ?? []).length, 1, `${donde}: debe haber un solo h1`);
    assert.equal((html.match(/<h[12] id="t\d+"/g) ?? []).length, total, `${donde}: cada diapositiva necesita su título`);
    assert.ok(secciones.every((s) => /aria-labelledby="t\d+"/.test(s)), `${donde}: diapositiva sin aria-labelledby`);
    assert.match(html, /<main id="clase">/, `${donde}: falta <main>`);
    assert.match(html, /<nav class="nav" aria-label=/, `${donde}: falta <nav> con nombre`);
    assert.equal((html.match(/<li><a href="#\d+">/g) ?? []).length, total, `${donde}: el índice debe tener un enlace por diapositiva`);
  } else if (layout === 'vistas') {
    assert.ok(total >= 2, `${donde}: debe declarar al menos 2 diapositivas con add(...)`);
    for (const [etq, re] of [['<head', /<head\b/g], ['<title', /<title\b/g], ['<meta charset', /<meta charset/g], ['<meta viewport', /<meta name="viewport"/g], ['<style', /<style\b/g]] as const) {
      assert.equal((html.match(re) ?? []).length, 1, `${donde}: debe haber una sola etiqueta ${etq}`);
    }
    assert.match(html, /<main id="main">/, `${donde}: falta <main>`);
    for (const id of ['bPrev', 'bNext', 'bIdx', 'bTheme', 'clk']) assert.match(html, new RegExp(`id="${id}"`), `${donde}: falta el control #${id}`);
    assert.match(html, /history\.replaceState/, `${donde}: debe guardar la diapositiva en la dirección`);
    assert.doesNotMatch(html, /Math\.random|\bfetch\(/, `${donde}: no debe usar azar ni conexiones`);
  } else {
    const secciones = html.match(/<section class="slide[ "][^>]*>/g) ?? [];
    assert.equal(secciones.length, total, `${donde}: el número de diapositivas no coincide`);
    assert.ok(secciones.every((s) => /aria-label="Diapositiva \d+: [^"]+"/.test(s) && /data-titulo="[^"]+"/.test(s)), `${donde}: diapositiva sin nombre`);
    assert.match(html, /<main class="stage" id="stage">/, `${donde}: falta <main>`);
    assert.equal((html.match(/<button type="button" class="it" data-act="go"/g) ?? []).length, total, `${donde}: el índice debe tener un botón por diapositiva`);
    assert.equal((html.match(/data-act="go" data-i="\d+" aria-label="Ir a la diapositiva/g) ?? []).length, total, `${donde}: la barra de progreso debe nombrar cada diapositiva`);
    assert.match(html, /role="dialog" aria-modal="true" aria-label=/, `${donde}: el índice debe ser un diálogo con nombre`);
    assert.doesNotMatch(html, /setItem\('bd56-theme'/, `${donde}: debe guardar el tema en la clave unificada clase-tema`);
  }
  for (const b of html.match(/<button\b[^>]*>[\s\S]*?<\/button>/g) ?? []) {
    const texto = b.replace(/<[^>]+>/g, '').trim();
    assert.ok(texto || /aria-label="[^"]+"/.test(b), `${donde}: botón sin nombre: ${b.slice(0, 80)}`);
  }
  for (const c of html.match(/<(?:select|input type="text")\b[^>]*>/g) ?? []) assert.match(c, /aria-label="[^"]+"/, `${donde}: campo sin nombre: ${c.slice(0, 80)}`);
  assert.doesNotMatch(html, /\sonclick=/, `${donde}: no uses onclick en línea`);

  // 5. Los datos que viajan dentro del script no pueden cerrar el script.
  assert.equal((html.match(/<\/script>/g) ?? []).length, (html.match(/<script\b/g) ?? []).length, `${donde}: un texto contiene «</script>»`);

  // 6. ids únicos.
  const ids = [...html.matchAll(/\sid="([^"]+)"/g)].map((m) => m[1]);
  assert.equal(new Set(ids).size, ids.length, `${donde}: hay ids repetidos`);
}
console.log(`clases: ${nombres.length} clase(s) generada(s) OK (${nombres.join(', ')})`);
