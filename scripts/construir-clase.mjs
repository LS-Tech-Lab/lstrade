// Construye clases/<nombre>.html a partir de clases-src/clases/<nombre>.data.js (+ runtime, estilos y tema).
// Uso:  node scripts/construir-clase.mjs [nombre ...]      (sin nombre: construye todas)
// El resultado es un solo HTML autocontenido, como exige api/clase.ts (recuadro aislado, sin cargar otros archivos).

import { readFileSync, readdirSync, writeFileSync, existsSync } from 'node:fs';
import { pathToFileURL, fileURLToPath } from 'node:url';
import { join, dirname } from 'node:path';
import { esc, t, plano, diapositiva } from '../clases-src/componentes.mjs';
import { construirPresentacion } from '../clases-src/layout-presentacion.mjs';
import { construirVistas } from '../clases-src/layout-vistas.mjs';

const RAIZ = join(dirname(fileURLToPath(import.meta.url)), '..');
const SRC = join(RAIZ, 'clases-src');
const leer = (...r) => readFileSync(join(SRC, ...r), 'utf8').trim();

const RUNTIME = ['navegacion.js', 'tema.js', 'accesibilidad.js', 'ejercicios.js', 'interactivos.js', 'inicio.js'];
const ESTILOS = ['base.css', 'componentes.css', 'a11y.css'];
const LAYOUTS = ['slide', 'presentacion', 'vistas'];
const HOJA_FUENTES = '<link rel="stylesheet" href="/clases-fuentes/fuentes.css">'; // la misma que pone preparar-clase

/** Tokens sueltos que una clase cambia sobre el tema de su unidad. */
function ajustes(tema) {
  const reglas = (o) => Object.entries(o ?? {}).map(([k, v]) => `${k}:${v}`).join(';');
  const claro = reglas(tema.ajustes), oscuro = reglas(tema.ajustesOscuro);
  let css = '';
  if (claro) css += `:root{${claro}}\n`;
  if (oscuro) css += `@media(prefers-color-scheme:dark){:root:not([data-theme="light"]){${oscuro}}}\n:root[data-theme="dark"]{${oscuro}}\n`;
  return css;
}

export function validar(d, nombre) {
  const falta = (c) => { throw new Error(`${nombre}: falta «${c}» en meta.`); };
  for (const c of ['titulo', 'descripcion', 'autor', 'fecha', 'unidad']) if (!d.meta?.[c]) falta(c);
  if (!d.tema?.base) throw new Error(`${nombre}: falta tema.base (nombre del tema de la unidad).`);
  const layout = d.layout ?? 'slide';
  if (!LAYOUTS.includes(layout)) throw new Error(`${nombre}: el layout «${layout}» no existe. Disponibles: ${LAYOUTS.join(', ')}.`);
  if (layout === 'slide') {
    if (!Array.isArray(d.secciones) || d.secciones.length < 2) throw new Error(`${nombre}: la clase necesita al menos 2 secciones.`);
    if (d.secciones[0].tipo !== 'portada') throw new Error(`${nombre}: la primera sección debe ser la portada.`);
  }
}

export async function construir(nombre) {
  const ruta = join(SRC, 'clases', `${nombre}.data.js`);
  if (!existsSync(ruta)) throw new Error(`No existe ${ruta}`);
  const d = (await import(pathToFileURL(ruta).href)).default;
  validar(d, nombre);
  const temaCss = join(SRC, 'temas', `${d.tema.base}.css`);
  if (!existsSync(temaCss)) throw new Error(`${nombre}: no existe el tema «${d.tema.base}» (clases-src/temas/${d.tema.base}.css).`);

  if (d.layout === 'presentacion') {
    const css = [leer('temas', `${d.tema.base}.css`), leer('estilos', 'presentacion.css'), ajustes(d.tema)].filter(Boolean).join('\n');
    return { ...construirPresentacion({ d, nombre, css, src: SRC, hojaFuentes: HOJA_FUENTES }), layout: 'presentacion' };
  }

  if (d.layout === 'vistas') {
    const css = [leer('temas', `${d.tema.base}.css`), leer('estilos', 'vistas.css'), ajustes(d.tema)].filter(Boolean).join('\n');
    return { ...construirVistas({ d, nombre, css, src: SRC, hojaFuentes: HOJA_FUENTES }), layout: 'vistas' };
  }

  const ctx = {
    n: {}, ejercicio: 0, practica: 0,
    practicas: d.secciones.filter((s) => s.tipo === 'practica').length,
    id(p) { this.n[p] = (this.n[p] ?? 0) + 1; return `${p}${this.n[p]}`; },
  };
  const titulos = [];
  const secciones = d.secciones.map((s, k) => {
    if (s.tipo === 'ejercicio') ctx.ejercicio++;
    if (s.tipo === 'practica') ctx.practica++;
    const pref = s.tipo === 'ejercicio' ? `Ejercicio ${ctx.ejercicio}: ` : s.tipo === 'practica' ? `Práctica ${ctx.practica}: ` : '';
    titulos.push(pref + plano(s.titulo));
    return diapositiva(s, k + 1, ctx);
  });

  const m = d.meta;
  const indice = titulos.map((x, k) => `<li><a href="#${k + 1}">${esc(x)}</a></li>`).join('');
  const css = [leer('temas', `${d.tema.base}.css`), ...ESTILOS.map((f) => leer('estilos', f)), ajustes(d.tema)].filter(Boolean).join('\n');
  const js = RUNTIME.map((f) => leer('runtime', f)).join('\n\n');

  const html = `<!DOCTYPE html>
<!-- Generado con scripts/construir-clase.mjs desde clases-src/clases/${nombre}.data.js. No editar a mano: cambia el origen y vuelve a construir. -->
<html lang="${esc(m.idioma ?? 'es')}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="color-scheme" content="light dark">
<title>${esc(m.titulo)}</title>
<meta name="description" content="${esc(m.descripcion)}">
<meta name="author" content="${esc(m.autor)}">
<meta name="date" content="${esc(m.fecha)}">
<meta name="unidad-curricular" content="${esc(m.unidad)}">
<style>
${css}
</style>${HOJA_FUENTES}
</head><body>
<main id="clase">
${secciones.join('\n\n')}
</main>
<nav class="nav" aria-label="Navegación de la clase"><button type="button" id="anterior" aria-label="Anterior">←</button><div class="bar" id="barra" role="progressbar" aria-label="Avance de la clase" aria-valuemin="1" aria-valuenow="1"><i id="avance"></i></div><span class="t" id="contador"></span><button type="button" id="siguiente" aria-label="Siguiente">→</button><button type="button" id="abrir-indice">Índice</button><button type="button" id="tema" aria-label="Tema oscuro" aria-pressed="false" title="Claro / oscuro">Tema</button></nav>
<dialog id="indice" aria-labelledby="indice-titulo"><div class="indice-caja"><h2 id="indice-titulo">Índice</h2><ol>${indice}</ol><button type="button" class="go" id="cerrar-indice">Cerrar</button></div></dialog>
<div class="sr" id="anuncio" role="status" aria-live="polite" aria-atomic="true"></div>
<script>
(function(){
${js}
})();
</script></body></html>
`;
  return { html, total: secciones.length, titulo: m.titulo, layout: 'slide' };
}

export function nombresDeClases() {
  return readdirSync(join(SRC, 'clases')).filter((f) => f.endsWith('.data.js')).map((f) => f.replace(/\.data\.js$/, ''));
}

// Línea de comandos
if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  const pedidas = process.argv.slice(2);
  const nombres = pedidas.length ? pedidas : nombresDeClases();
  for (const n of nombres) {
    const r = await construir(n);
    writeFileSync(join(RAIZ, 'clases', `${n}.html`), r.html);
    console.log(`✔ clases/${n}.html · ${r.total} diapositivas · ${(Buffer.byteLength(r.html) / 1024).toFixed(1)} KB  (total_diapositivas = ${r.total})`);
  }
}
