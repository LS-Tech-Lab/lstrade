// Layout «vistas»: cada diapositiva es una función que devuelve su HTML según el estado, y se repinta al interactuar.
// Sirve para clases con votaciones, ejercicios con respuesta, temporizadores, reloj de clase, modo docente y notas.
// El motor es común; el contenido de cada clase es un archivo .contenido.js que usa las piezas del motor.
import { readFileSync, existsSync } from 'node:fs';
import { join } from 'node:path';
import { esc } from './componentes.mjs';

export function construirVistas({ d, nombre, css, src, hojaFuentes }) {
  const m = d.meta;
  const rutaContenido = join(src, 'clases', d.contenido ?? '');
  if (!d.contenido || !existsSync(rutaContenido)) throw new Error(`${nombre}: falta «contenido» (archivo .contenido.js en clases-src/clases/).`);
  const contenido = readFileSync(rutaContenido, 'utf8').trim();
  if (!/\badd\(/.test(contenido)) throw new Error(`${nombre}: el contenido no declara diapositivas con add(...).`);
  const total = (contenido.match(/^add\(/gm) ?? []).length;
  const base = readFileSync(join(src, 'runtime-vistas', 'motor-base.js'), 'utf8').trim();
  const fin = readFileSync(join(src, 'runtime-vistas', 'motor-fin.js'), 'utf8').trim();
  const marca = d.config?.marca ?? m.unidad;

  const html = `<!DOCTYPE html>
<!-- Generado con scripts/construir-clase.mjs desde clases-src/clases/${nombre}.data.js. No editar a mano: cambia el origen y vuelve a construir. -->
<html lang="${esc(m.idioma ?? 'es')}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>${esc(m.titulo)}</title>
<meta name="description" content="${esc(m.descripcion)}">
<meta name="author" content="${esc(m.autor)}">
<meta name="date" content="${esc(m.fecha)}">
<meta name="unidad-curricular" content="${esc(m.unidad)}">
<script>
(function(){
  try{ var t=localStorage.getItem('clase-tema'); if(t==='dark'||t==='light') document.documentElement.setAttribute('data-theme',t); }catch(e){}
})();
</script>
<style>
${css}
</style>
${hojaFuentes}
</head>
<body>
<div id="app">
  <header>
    <div class="top gut">
      <span class="brand">${esc(marca)}</span>
      <span class="part" id="part"></span>
      <span class="sp"></span>
      <button class="ghost" id="clk" title="Reloj de la clase. Toca para iniciar o pausar; doble toque para reiniciar.">00:00 / 135:00</button><button class="ghost" id="bTea" hidden style="display:none" aria-pressed="false" title="Docente: las respuestas se muestran solo cuando tú las reveles">Docente: no</button><button class="ghost" id="bNotes" hidden style="display:none" title="Notas para el docente (tecla N)">Notas</button><button class="ghost" id="bTheme" aria-label="Cambiar entre modo claro y oscuro" title="Modo claro / oscuro">Modo</button><button class="ghost" id="bIdx" aria-label="Ver índice de diapositivas">Índice</button>
    </div>
    <div class="prog" id="prog" aria-hidden="true"></div>
  </header>
  <main id="main"><div class="slide gut" id="slide"></div></main>
  <footer class="pager gut">
    <button class="btn alt nav" id="bPrev" aria-label="Diapositiva anterior">←</button>
    <span class="cnt" id="cnt"></span>
    <button class="btn alt" id="bReset" hidden title="Borra tus respuestas de esta diapositiva y empieza de nuevo">↺ Reiniciar<span class="lg"> ejercicio</span></button>
    <span class="sp"></span>
    <button class="btn nav" id="bNext" aria-label="Diapositiva siguiente">→</button>
  </footer>
</div>
<div class="idx" id="idx" hidden><div id="idxBox"></div></div>
<div class="idx nt" id="nt" hidden><div id="ntBox"></div></div>
<script>
(function(){
${base}

${contenido}

${fin}
})();
</script>
</body>
</html>
`;
  return { html, total, titulo: m.titulo };
}
