// Layout «presentacion»: marco con cabecera (reloj y tema), barra de progreso, escenario escalado y pie.
// Las diapositivas, la barra de progreso y el índice salen ya escritos en el HTML; los ejercicios se pintan en el navegador.
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { esc } from './componentes.mjs';

// JSON seguro dentro de <script>: sin "<" ni separadores de línea.
const json = (o) => JSON.stringify(o).replace(/</g, '\\u003c').replace(/\u2028/g, '\\u2028').replace(/\u2029/g, '\\u2029');

export function construirPresentacion({ d, nombre, css, src, hojaFuentes }) {
  const SL = d.diapositivas, BLK = d.bloques, C = d.config, m = d.meta, N = SL.length;
  if (!Array.isArray(SL) || N < 2) throw new Error(`${nombre}: faltan las diapositivas.`);
  for (const [k, s] of SL.entries()) {
    if (!BLK[s.b]) throw new Error(`${nombre}: la diapositiva ${k + 1} usa el bloque «${s.b}», que no está en «bloques».`);
    if (!s.title || !s.body) throw new Error(`${nombre}: a la diapositiva ${k + 1} le falta título o contenido.`);
  }
  for (const id of Object.keys(d.ejercicios ?? {})) {
    if (!SL.some((s) => s.body.includes(`id="act-${id}"`))) throw new Error(`${nombre}: el ejercicio «${id}» no aparece en ninguna diapositiva.`);
  }

  const secciones = SL.map((s, i) =>
    `<section class="slide" id="sl-${i}" data-b="${esc(s.b)}" data-titulo="${esc(s.title)}" aria-label="Diapositiva ${i + 1}: ${esc(s.title)}">` +
    `<div class="wm" aria-hidden="true">${i + 1}</div>` +
    (i === 0 ? '' : `<div class="head"><span class="chip">${esc(BLK[s.b].n)}</span><h2 class="title">${s.title}</h2></div>`) +
    `<div class="body">${s.body}</div></section>`).join('\n');

  const progreso = SL.map((s, i) =>
    `<button type="button" data-act="go" data-i="${i}" aria-label="Ir a la diapositiva ${i + 1}: ${esc(s.title)}" title="${i + 1}. ${esc(s.title)}"></button>`).join('');

  let indice = '<h3>Índice <button class="tb" type="button" id="idxclose" aria-label="Cerrar índice">✕</button></h3>', ultimo = '';
  SL.forEach((s, i) => {
    if (s.b !== ultimo) { indice += `<div class="grp">${esc(BLK[s.b].n)}</div>`; ultimo = s.b; }
    indice += `<button type="button" class="it" data-act="go" data-i="${i}"><span>${i + 1}</span>${s.title}</button>`;
  });

  const datos = `const CONFIG = ${json(C)};\nconst BLK = ${json(BLK)};\nconst EXD = ${json(d.ejercicios)};\nconst CASES = ${json(d.casos)};\nconst TAGN = ${json(d.etiquetasCaso)};`;
  const motor = readFileSync(join(src, 'runtime-presentacion', 'motor.js'), 'utf8').trim();

  const html = `<!DOCTYPE html>
<!-- Generado con scripts/construir-clase.mjs desde clases-src/clases/${nombre}.data.js. No editar a mano: cambia el origen y vuelve a construir. -->
<html lang="${esc(m.idioma ?? 'es')}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="color-scheme" content="light dark">
<title>${esc(m.titulo)}</title>
<meta name="description" content="${esc(m.descripcion)}">
<meta name="author" content="${esc(m.autor)}">
<meta name="date" content="${esc(m.fecha)}">
<meta name="unidad-curricular" content="${esc(m.unidad)}">
<script>
(function(){
  var t=null; try{ t=localStorage.getItem('clase-tema')||localStorage.getItem('bd56-theme')||localStorage.getItem('tema'); }catch(e){}
  if(t!=='dark'&&t!=='light'){t=(window.matchMedia&&matchMedia('(prefers-color-scheme: dark)').matches)?'dark':'light';}
  document.documentElement.setAttribute('data-theme',t);
})();
</script>
<style>
${css}
</style>
${hojaFuentes}
</head>
<body>
<div class="app" id="app">
  <header class="top">
    <div class="brand"><b>${esc(C.materia)}</b> · ${esc(C.codigo)}</div>
    <span class="secchip" id="sec">${esc(BLK[SL[0].b].n)}</span>
    <span class="spacer"></span>
    <button class="tb clock" id="clock" type="button" aria-label="Reloj de clase: tocar para iniciar o pausar" title="Reloj de clase (tocar para iniciar o pausar)">▶ 00:00</button>
    <button class="tb" id="clockreset" type="button" aria-label="Reiniciar reloj de clase" title="Reiniciar reloj">↺</button>
    <button class="tb" id="theme" type="button" aria-label="Cambiar tema claro u oscuro">☾ Oscuro</button>
    <button class="tb" id="idxbtn" type="button" aria-haspopup="dialog" aria-label="Abrir índice">☰ Índice</button>
  </header>
  <div class="progress" id="progress" role="navigation" aria-label="Progreso de la presentación">${progreso}</div>
  <main class="stage" id="stage">
${secciones}
  </main>
  <footer class="foot">
    <button class="tb" id="prev" type="button" aria-label="Diapositiva anterior">←</button>
    <span class="count" id="count" aria-live="polite">1 / ${N}</span>
    <button class="tb" id="next" type="button" aria-label="Diapositiva siguiente">→</button>
    <span class="hintk">Teclas ← → · I para el índice</span>
  </footer>
</div>
<div class="idx" id="idx" role="dialog" aria-modal="true" aria-label="Índice de diapositivas"><nav id="idxnav">${indice}</nav></div>

<script>
${datos}

${motor}
</script>
</body>
</html>
`;
  return { html, total: N, titulo: m.titulo };
}
