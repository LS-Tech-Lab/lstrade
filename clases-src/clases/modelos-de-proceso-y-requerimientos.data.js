// Sistemas I · Modelos de proceso y requerimientos de software: clase con vistas que cambian según lo que se toca
// (votaciones, ejercicios con respuesta, temporizadores, notas del docente con la tecla N y reloj de 135 minutos).
// Se construye con:  node scripts/construir-clase.mjs modelos-de-proceso-y-requerimientos
// El contenido de las diapositivas está en modelos-de-proceso-y-requerimientos.contenido.js (se ejecuta en el navegador).

export default {
  meta: {
    titulo: 'Modelos de Proceso y Requerimientos',
    descripcion: 'Clase de Sistemas I: modelos de proceso (cascada, prototipo, incremental, espiral), Proceso Unificado, enfoque ágil y Scrum, y cómo escribir requerimientos claros, con ejercicios y notas para el docente.',
    autor: 'Ing. Luis Solorzano',
    fecha: '2026-12-16',
    unidad: 'Sistemas I',
    idioma: 'es',
  },
  tema: { base: 'sistemas-i', ajustes: {}, ajustesOscuro: {} },
  layout: 'vistas',
  config: { marca: 'Sistemas I' },
  contenido: 'modelos-de-proceso-y-requerimientos.contenido.js',
};
