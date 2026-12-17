// Componentes de la presentación «Clases 5 y 6»: tabla (T), explicación en 3 partes (F) y ejercicio guiado (EXS).
// Se ejecutan al construir; devuelven HTML (texto de confianza escrito por quien hace la clase).

export function T(cols, rows, o) {
  o = o || {};
  const rc = o.rc || {};
  let h = '<table class="tbl ' + (o.c || '') + '"' + (o.id ? ' id="' + o.id + '"' : '') + '><thead><tr>';
  cols.forEach(function (c) {
    const n = Array.isArray(c) ? c[0] : c, k = Array.isArray(c) ? c[1] : '';
    h += '<th>' + n + (k ? k.split(' ').map(function (x) { return ' <i class="' + x + '">' + x.toUpperCase() + '</i>'; }).join('') : '') + '</th>';
  });
  h += '</tr></thead><tbody>';
  rows.forEach(function (r, i) {
    h += '<tr class="' + (rc[i] || '') + '">' + r.map(function (x) {
      const f = (typeof x === 'object') ? ' class="flag"' : '';
      return '<td' + f + '>' + (typeof x === 'object' ? x.t : x) + '</td>';
    }).join('') + '</tr>';
  });
  return h + '</tbody></table>';
}
/* Explicación en 3 partes cortas: qué es, ejemplo, cuidado */
export function F(q, e, w) {
  return '<div class="three card">' +
    '<div><span class="lab">Qué es</span><p>' + q + '</p></div>' +
    '<div><span class="lab">Ejemplo</span><p>' + e + '</p></div>' +
    '<div><span class="lab">Cuidado</span><p>' + w + '</p></div></div>';
}
export function EXS(id, o) {
  return '<div class="ex">' +
    '<div class="exl card">' +
      '<h4>Qué hacer</h4><ol>' + o.steps.map(function (s) { return '<li>' + s + '</li>'; }).join('') + '</ol>' +
      '<h4>Ejemplo resuelto</h4>' +
      '<div class="flow"><div><b>Te dan</b><span>' + o.ex[0] + '</span></div><div><b>Te preguntas</b><span>' + o.ex[1] + '</span></div><div><b>Resultado</b><span class="res">' + o.ex[2] + '</span></div></div>' +
      '<div class="done"><b>Listo cuando:</b> ' + o.done + '</div>' +
      '<div class="trow"><button class="btn sm" type="button" data-act="hint" data-t="hint-' + id + '">💡 Pista</button>' +
      '<button class="btn sm timer" type="button" id="tm-' + id + '" data-act="timer" data-ex="' + id + '" aria-label="Temporizador del ejercicio">⏱ 3:00</button>' +
      '<button class="btn sm" type="button" data-act="treset" data-ex="' + id + '" aria-label="Reiniciar temporizador">↺</button></div>' +
      '<div class="hintbox rv" id="hint-' + id + '">' + o.hint + '</div>' +
    '</div>' +
    '<div class="card act" id="act-' + id + '"></div>' +
  '</div>';
}
