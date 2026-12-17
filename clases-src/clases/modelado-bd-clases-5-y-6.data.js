// Clases 5 y 6 de Modelado de Bases de Datos (BDC313): presentación guiada por el docente, del diagrama a las tablas.
// Se edita este archivo y se construye con:  node scripts/construir-clase.mjs modelado-bd-clases-5-y-6
// Layout «presentacion»: reloj de clase, temporizador por ejercicio y diapositivas escaladas.
// Las diapositivas usan T() (tabla), F() (qué es · ejemplo · cuidado) y EXS() (ejercicio guiado) de componentes-presentacion.mjs.

import { T, F, EXS } from '../componentes-presentacion.mjs';

const CONFIG = {
  materia: 'Modelado de Bases de Datos',
  codigo: 'BDC313',
  docente: 'Ing. Luis Solorzano',
  duracionMin: 135,
  segundosEjercicio: 180      // temporizador de cada ejercicio: 3:00
};

// Bloques de la clase (aparecen en el índice y en la cabecera de cada diapositiva).
const BLK = {
  open: {n: 'Portada'},
  rel:  {n: 'Modelo relacional'},
  er:   {n: 'Del ER a tablas'},
  norm: {n: 'Normalización'},
  ext:  {n: 'ER extendido'},
  fin:  {n: 'Práctica y cierre'}
};

const SL = [];
function add(block, title, body) { SL.push({b: block, title: title, body: body}); }

/* 1 · Portada */
add('open', 'Portada', '<div class="cover">' +
  '<div><p class="mono kick">Trayecto III · ' + CONFIG.codigo + '</p>' +
  '<h1>Modelado de<br>Bases de Datos</h1>' +
  '<p class="sub">Clases 5 y 6 · Del diagrama a las tablas</p>' +
  '<p class="meta"><b>' + CONFIG.docente + '</b></p></div>' +
  '<aside class="card hoy"><h3>Hoy veremos</h3><ol>' +
  '<li>Cómo se guardan los datos en tablas</li>' +
  '<li>Del diagrama ER a las tablas</li>' +
  '<li>Normalizar: un dato, un lugar</li>' +
  '<li>ER extendido: especialización y entidad débil</li></ol></aside></div>');

/* 2 · Paradigmas */
add('rel', 'Hay varias formas de guardar datos',
  '<div class="stack"><div class="pgrid">' +
  '<div class="pcard"><h4>Jerárquico</h4><p>Como carpetas dentro de carpetas.</p></div>' +
  '<div class="pcard"><h4>De red</h4><p>Datos enlazados, como ciudades y carreteras.</p></div>' +
  '<div class="pcard hi"><h4>Relacional ★</h4><p>Tablas unidas por claves. Es el que usamos.</p></div>' +
  '<div class="pcard"><h4>Orientado a objetos</h4><p>Datos y acciones guardados juntos.</p></div>' +
  '<div class="pcard"><h4>Objeto-relacional</h4><p>Tablas con ideas de objetos. Ej.: PostgreSQL.</p></div>' +
  '<div class="pcard"><h4>NoSQL</h4><p>Documentos flexibles, como JSON.</p></div></div>' +
  '<div class="strip"><b>El relacional es el más usado:</b> es simple, usa SQL y cuida que los datos no se contradigan.</div></div>');

/* 3 · Tabla */
add('rel', 'Una tabla guarda una sola cosa',
  '<div class="cols a"><div class="card"><p class="tname">estudiante <span>(tabla)</span></p>' +
  T([['cedula'], ['nombre'], ['carrera']], [['V-1', 'Ana', 'Informática'], ['V-2', 'Pedro', 'Contaduría'], ['V-3', 'Rosa', 'Informática']]) +
  '<p class="note" style="margin-top:12px"><b>Fila</b> = un estudiante.<br><b>Columna</b> = una característica.</p></div>' +
  F('Una tabla guarda los datos de una sola cosa.',
    'La tabla estudiante tiene una fila por cada estudiante.',
    'No mezcles cosas distintas en una tabla.') + '</div>');

/* 4 · PK y FK */
add('rel', 'La PK identifica, la FK conecta',
  '<div class="cols a"><div class="stack">' +
  '<div class="card"><p class="tname">estudiante</p>' + T([['cedula', 'pk'], ['nombre'], ['carrera']], [['V-1', 'Ana', 'Informática'], ['V-2', 'Pedro', 'Contaduría']]) + '</div>' +
  '<div class="arrow" aria-hidden="true">↑ la cédula une las dos tablas</div>' +
  '<div class="card"><p class="tname">uso_equipo</p>' + T([['id', 'pk'], ['cedula', 'fk'], ['codigo_equipo', 'fk'], ['fecha']], [['1', 'V-1', 'PC-01', '06/10'], ['2', 'V-2', 'PC-01', '06/10'], ['3', 'V-1', 'PC-02', '07/10']]) + '</div></div>' +
  F('<b>PK</b>: identifica cada fila y no se repite. <b>FK</b>: copia la PK de otra tabla para unirlas.',
    'cedula es PK en estudiante y FK en uso_equipo.',
    'Una FK debe apuntar a algo que existe.') + '</div>');

/* 5 · Ejercicio 1 */
add('rel', 'Ejercicio 1 · Clasificar tocando', EXS('ex1', {
  steps: ['Mira la columna.', 'Piensa: ¿identifica, apunta a otra tabla o solo describe?', 'Toca la categoría y lee el porqué.'],
  ex: ['estudiante.cedula', '¿Identifica cada fila?', 'Sí → clave primaria'],
  done: 'resolviste los 4 casos.',
  hint: 'Si es copia de la clave de otra tabla, es FK. Si solo describe, es columna normal.'
}));

/* 6 · Regla 1 */
add('er', 'Regla 1 · Cada entidad es una tabla',
  '<div class="cols a"><div class="card">' +
  '<div class="er"><div class="ent">Estudiante<small><span class="u">cédula</span> · nombre · carrera</small></div></div>' +
  '<div class="arrow" aria-hidden="true">↓</div>' +
  '<p class="tname">estudiante</p>' + T([['cedula', 'pk'], ['nombre'], ['carrera']], [['V-1', 'Ana', 'Informática']]) + '</div>' +
  F('Cada entidad del diagrama se vuelve una tabla. El identificador es la PK.',
    'Estudiante pasa a ser la tabla estudiante, con cedula como PK.',
    'Usa nombres claros y en singular.') + '</div>');

/* 7 · Regla 2 */
add('er', 'Regla 2 · En 1:N la FK va en el lado N',
  '<div class="cols a"><div class="card">' +
  '<div class="er"><div class="ent">Equipo</div><div class="lk"><em>1</em></div><div class="dia">recibe</div><div class="lk"><em>N</em></div><div class="ent">Mantenimiento</div></div>' +
  '<div class="stack" style="gap:10px">' +
  '<div><p class="tname">equipo</p>' + T([['codigo', 'pk'], ['marca']], [['PC-01', 'HP']]) + '</div>' +
  '<div><p class="tname">mantenimiento</p>' + T([['id', 'pk'], ['codigo_equipo', 'fk'], ['fecha']], [['1', 'PC-01', '03/11'], ['2', 'PC-01', '09/11']]) + '</div></div></div>' +
  F('En una relación 1:N, la FK va en la tabla del lado N.',
    'Un equipo tiene muchos mantenimientos: mantenimiento lleva codigo_equipo.',
    'Error típico: poner la FK en el lado 1.') + '</div>');

/* 8 · Regla 3 */
add('er', 'Regla 3 · En N:M hay tabla intermedia',
  '<div class="cols a"><div class="card">' +
  '<div class="er"><div class="ent">Estudiante</div><div class="lk"><em>N</em></div><div class="dia">usa</div><div class="lk"><em>M</em></div><div class="ent">Equipo</div></div>' +
  '<p class="note" style="text-align:center;margin-bottom:10px">La relación tiene datos propios: fecha y horas.</p>' +
  '<p class="tname">uso_equipo <span>(tabla intermedia)</span></p>' +
  T([['id', 'pk'], ['cedula', 'fk'], ['codigo_equipo', 'fk'], ['fecha'], ['hora_inicio']], [['1', 'V-1', 'PC-01', '06/10', '08:00'], ['2', 'V-2', 'PC-01', '06/10', '10:00']]) + '</div>' +
  F('En una relación N:M se crea una tabla intermedia con las dos claves.',
    'Estudiante USA Equipo: la tabla uso_equipo guarda quién, cuál equipo, fecha y horas.',
    'La fecha y las horas van en la tabla intermedia.') + '</div>');

/* 9 · Las 4 reglas */
add('er', 'Las 4 reglas en una mirada',
  '<div class="stack"><table class="rt"><thead><tr><th>Caso</th><th>Qué haces</th><th>Ejemplo</th></tr></thead><tbody>' +
  '<tr><td>Entidad</td><td>Se vuelve una tabla.</td><td>Estudiante → estudiante</td></tr>' +
  '<tr><td>Relación 1:N</td><td>La FK va en el lado N.</td><td>mantenimiento lleva codigo_equipo</td></tr>' +
  '<tr><td>Relación N:M</td><td>Se crea una tabla intermedia.</td><td>uso_equipo</td></tr>' +
  '<tr><td>Relación 1:1</td><td>La clave va en una de las dos tablas.</td><td>Persona y su cédula</td></tr>' +
  '</tbody></table>' +
  '<div class="cols"><div class="strip"><b>Truco:</b> lee la relación en los dos sentidos y pregunta «¿cuántos?».</div>' +
  '<div class="strip"><b>Error común:</b> poner la FK en el lado equivocado.</div></div></div>');

/* 10 · Ejercicio 2 */
add('er', 'Ejercicio 2 · Elegir la mejor versión', EXS('ex2', {
  steps: ['Lee la relación.', 'Aplica la regla que corresponde.', 'Toca la versión correcta y lee por qué fallan las otras.'],
  ex: ['Equipo 1:N Mantenimiento', '¿En qué lado va la FK?', 'En mantenimiento (lado N)'],
  done: 'resolviste los 2 casos.',
  hint: 'Una buena versión tiene todas las tablas y la FK en el lugar correcto.'
}));

/* 11 · Datos repetidos */
add('norm', 'Datos repetidos causan problemas',
  '<div class="cols a"><div class="stack"><div class="card"><p class="tname">uso_lab <span>(todo en una sola tabla)</span></p>' +
  T([['cedula'], ['nombre'], ['carrera'], ['equipo'], ['marca'], ['software']],
    [['V-1', 'Ana', 'Informática', 'PC-01', 'HP', 'Word, Python'], ['V-1', 'Ana', 'Informática', 'PC-02', 'Dell', 'Excel'], ['V-2', 'Pedro', 'Contaduría', 'PC-01', 'HP', 'Word, Python'], ['V-1', 'Ana', 'Informática', 'PC-01', 'HP', 'Word, Python']],
    {c: 'norm', id: 'tbl-ana', rc: {0: 'ana', 1: 'ana', 3: 'ana'}}) + '</div>' +
  '<div class="trow"><button class="btn" type="button" data-act="ana">¿Qué filas cambian si Ana cambia de carrera?</button></div>' +
  '<div class="strip rv" id="ana-fb"><b>Tres filas.</b> Si se olvida una, Ana queda con dos carreras distintas.</div></div>' +
  '<div class="stack">' +
  '<div class="an"><h4>Al insertar</h4><p>No puedo registrar un equipo nuevo hasta que alguien lo use.</p></div>' +
  '<div class="an"><h4>Al cambiar</h4><p>Si Ana cambia de carrera, hay que corregir 3 filas.</p></div>' +
  '<div class="an"><h4>Al borrar</h4><p>Si borro el único uso de PC-02, pierdo que es un Dell.</p></div>' +
  '<p class="note"><b>Repetir datos se llama redundancia.</b></p></div></div>');

/* 12 · Ejercicio 3 */
add('norm', 'Ejercicio 3 · Verdadero o falso', EXS('ex3', {
  steps: ['Lee la frase.', 'Decide si es verdadera o falsa.', 'Toca tu respuesta y lee la explicación.'],
  ex: ['«Un dato repetido es riesgoso»', '¿Puede quedar inconsistente?', 'Verdadero'],
  done: 'resolviste las 4 frases.',
  hint: 'Piensa en Ana y sus 3 filas.'
}));

/* 13 · 1FN */
add('norm', '1FN · Una celda, un solo valor',
  '<div class="cols a"><div class="stack">' +
  '<div class="card"><p class="tname">Antes <span>(mal)</span></p>' + T([['equipo'], ['software']], [['PC-01', {t: 'Word, Python'}], ['PC-02', 'Excel']], {c: 'bad'}) + '</div>' +
  '<div class="card"><p class="tname">Después <span>(bien)</span></p>' + T([['equipo', 'fk'], ['software']], [['PC-01', 'Word'], ['PC-01', 'Python'], ['PC-02', 'Excel']]) + '</div></div>' +
  F('1FN: cada celda guarda un solo valor.',
    '«Word, Python» pasa a ser dos filas: una por programa.',
    'Nada de listas separadas por comas en una celda.') + '</div>');

/* 14 · 2FN */
add('norm', '2FN · Depende de toda la clave',
  '<div class="cols a"><div class="stack">' +
  '<div class="card"><p class="tname">Antes <span>(clave: cod_venta + cod_producto)</span></p>' + T([['cod_venta'], ['cod_producto'], ['nombre_producto'], ['cantidad']], [['1', 'P-10', {t: 'Cuaderno'}, '2'], ['2', 'P-10', {t: 'Cuaderno'}, '1']], {c: 'bad'}) + '</div>' +
  '<div class="cols" style="gap:12px"><div class="card" style="padding:12px 14px"><p class="tname">producto</p>' + T([['cod_producto', 'pk'], ['nombre']], [['P-10', 'Cuaderno']]) + '</div>' +
  '<div class="card" style="padding:12px 14px"><p class="tname">detalle_venta</p>' + T([['cod_venta', 'pk'], ['cod_producto', 'pk fk'], ['cantidad']], [['1', 'P-10', '2']]) + '</div></div></div>' +
  F('2FN: cada dato debe depender de toda la clave, no de un pedazo.',
    'El nombre del producto depende solo del producto: va en la tabla producto.',
    'Solo importa cuando la clave tiene varias columnas.') + '</div>');

/* 15 · 3FN */
add('norm', '3FN · Depende solo de la clave',
  '<div class="cols a"><div class="stack">' +
  '<div class="card"><p class="tname">Antes <span>(el coordinador depende de la carrera)</span></p>' + T([['cedula', 'pk'], ['nombre'], ['carrera'], ['coordinador']], [['V-1', 'Ana', 'Informática', {t: 'Prof. Gil'}], ['V-3', 'Rosa', 'Informática', {t: 'Prof. Gil'}]], {c: 'bad'}) + '</div>' +
  '<div class="cols" style="gap:12px"><div class="card" style="padding:12px 14px"><p class="tname">estudiante</p>' + T([['cedula', 'pk'], ['nombre'], ['carrera', 'fk']], [['V-1', 'Ana', 'Informática']]) + '</div>' +
  '<div class="card" style="padding:12px 14px"><p class="tname">carrera</p>' + T([['carrera', 'pk'], ['coordinador']], [['Informática', 'Prof. Gil']]) + '</div></div></div>' +
  F('3FN: cada dato depende solo de la clave, no de otra columna.',
    'El coordinador depende de la carrera, no de la cédula: va en la tabla carrera.',
    'No separes de más: hazlo cuando haya datos repetidos.') + '</div>');

/* 16 · Un dato, un lugar */
add('norm', 'Un dato, un lugar',
  '<div class="stack"><div class="card"><p class="tname">uso_lab → cada columna a su tabla</p>' +
  '<div class="chips" style="gap:8px">' +
  '<span class="tag norm">cedula ①④</span><span class="tag norm">nombre ①</span><span class="tag norm">carrera ①</span>' +
  '<span class="tag norm">equipo ②③④</span><span class="tag norm">marca ②</span><span class="tag norm">software ③</span><span class="tag norm">fecha y hora ④</span></div></div>' +
  '<div class="pgrid" style="grid-template-columns:repeat(2,1fr)">' +
  '<div class="card" style="padding:12px 14px"><p class="tname">① estudiante</p>' + T([['cedula', 'pk'], ['nombre'], ['carrera']], [['V-1', 'Ana', 'Informática']]) + '</div>' +
  '<div class="card" style="padding:12px 14px"><p class="tname">② equipo</p>' + T([['cod_equipo', 'pk'], ['marca']], [['PC-01', 'HP']]) + '</div>' +
  '<div class="card" style="padding:12px 14px"><p class="tname">③ equipo_software</p>' + T([['cod_equipo', 'fk'], ['software']], [['PC-01', 'Word'], ['PC-01', 'Python']]) + '</div>' +
  '<div class="card" style="padding:12px 14px"><p class="tname">④ uso_equipo</p>' + T([['id', 'pk'], ['cedula', 'fk'], ['cod_equipo', 'fk'], ['fecha'], ['hora']], [['1', 'V-1', 'PC-01', '06/10', '08:00']]) + '</div></div>' +
  '<div class="strip"><b>Regla práctica:</b> si un dato describe a una sola cosa, va en la tabla de esa cosa.</div></div>');

/* 17 · Ejercicio 4 */
add('norm', 'Ejercicio 4 · Caza errores', EXS('ex4', {
  steps: ['Lee la tabla.', 'Toca las columnas que NO deberían estar ahí.', 'Si todo está bien, no toques nada. Toca Comprobar.'],
  ex: ['venta(…, nombre_cliente)', '¿Describe a la venta o al cliente?', 'Al cliente: va en cliente'],
  done: 'resolviste los 3 casos. Ojo: uno es trampa.',
  hint: 'Por cada columna pregunta: ¿a qué cosa describe? Si no es a la de la tabla, sobra.'
}));

/* 18 · Especialización */
add('ext', 'Especialización: lo común arriba',
  '<div class="cols a"><div class="card">' +
  '<div class="lvl"><div class="ent sup">Usuario<small><span class="u">cédula</span> · nombre</small></div></div>' +
  '<div class="tri" style="margin:8px auto"></div>' +
  '<div class="lvl"><div class="ent sup">Estudiante<small>carrera</small></div><div class="ent sup">Docente<small>departamento</small></div></div>' +
  '<p class="note" style="margin-top:14px"><b>En tablas:</b> una para Usuario y una por subtipo, con la misma clave.</p></div>' +
  F('Lo común va en un supertipo; lo propio de cada uno, en subtipos que heredan.',
    'Usuario (cédula, nombre) con Estudiante (carrera) y Docente (departamento).',
    'Si no hay datos distintos, basta una columna «tipo».') + '</div>');

/* 19 · Entidad débil */
add('ext', 'Entidad débil: no existe sin otra',
  '<div class="cols a"><div class="card">' +
  '<div class="er"><div class="ent">Equipo</div><div class="lk"><em>1</em></div><div class="dia" style="background:var(--ext)">tiene</div><div class="lk"><em>N</em></div><div class="ent dbl">Mantenimiento</div></div>' +
  '<p class="note" style="text-align:center;margin-bottom:10px">Rectángulo doble = entidad débil</p>' +
  '<p class="tname">mantenimiento</p>' + T([['codigo_equipo', 'pk'], ['numero', 'pk'], ['fecha'], ['descripcion']], [['PC-01', '1', '03/11', 'Limpieza'], ['PC-01', '2', '09/11', 'Disco nuevo']]) + '</div>' +
  F('Una entidad que no existe sin otra.',
    'Un mantenimiento no existe sin su equipo. Se identifica con el código del equipo y un número.',
    'En el curso también vale usar un id propio.') + '</div>');

/* 20 · Objetos */
add('ext', 'Del ER a los objetos',
  '<div class="stack"><table class="rt"><thead><tr><th>En el ER</th><th>En objetos</th><th>La idea</th></tr></thead><tbody>' +
  '<tr><td>Entidad</td><td>Clase</td><td>El molde: Equipo</td></tr>' +
  '<tr><td>Ocurrencia</td><td>Objeto</td><td>Un caso concreto: el equipo PC-01</td></tr>' +
  '<tr><td>Subtipo</td><td>Subclase</td><td>Docente hereda de Usuario</td></tr>' +
  '</tbody></table>' +
  '<div class="strip"><b>Lo nuevo:</b> un objeto, además de datos, sabe hacer cosas (por ejemplo, pasar a mantenimiento). Lo veremos en la próxima clase.</div></div>');

/* 21 · Ejercicio 5 */
add('ext', 'Ejercicio 5 · Elegimos X porque Y', EXS('ex5', {
  steps: ['Toca un ejemplo para cargarlo.', 'Completa la frase con los dos menús.', 'Toca Comprobar.'],
  ex: ['Cliente particular y empresa', '¿Tienen datos distintos?', 'Elegimos especialización porque los subtipos tienen datos distintos'],
  done: 'resolviste los 3 ejemplos.',
  hint: 'Pregunta: ¿tienen datos distintos? ¿depende de otra entidad? ¿solo cambia una etiqueta?'
}));

/* 22 · Decisión */
add('fin', 'Decide: ¿qué hago con esto?',
  '<div class="cases"><div class="stack"><div class="clist" id="clist"></div>' +
  '<p class="note">Antes de tocar un caso, que el grupo adivine.</p></div>' +
  '<div class="card cpanel" id="cpanel" aria-live="polite"></div></div>');

/* 23 · Cierre */
add('fin', 'Cierre',
  '<div class="stack" style="gap:22px"><p class="big">Un dato, <span>un lugar.</span></p>' +
  '<div class="four4">' +
  '<div class="lesson"><i>1</i><span>Cada entidad es una tabla. La PK identifica y la FK conecta.</span></div>' +
  '<div class="lesson"><i>2</i><span>En 1:N la FK va en el lado N. En N:M hay tabla intermedia.</span></div>' +
  '<div class="lesson"><i>3</i><span>Normalizar es dejar cada dato en un solo lugar.</span></div>' +
  '<div class="lesson"><i>4</i><span>Especialización si hay datos distintos; si no, una columna «tipo».</span></div></div>' +
  '</div>');

/* ============================================================
   DATOS DE LOS EJERCICIOS
   ============================================================ */
const CTX = 'Tablas: estudiante(cedula, nombre) · equipo(codigo, marca) · uso_equipo(id, cedula) · mantenimiento(id, codigo_equipo)';
const EXD = {
  ex1: {items: [
    {ctx: CTX, p: '<code>estudiante.cedula</code> es…', o: ['Clave primaria', 'Clave foránea', 'Columna normal'], a: 0, y: 'Identifica a cada estudiante y no se repite.'},
    {ctx: CTX, p: '<code>uso_equipo.cedula</code> es…', o: ['Clave primaria', 'Clave foránea', 'Columna normal'], a: 1, y: 'Copia la cédula de estudiante para saber quién usó el equipo.'},
    {ctx: CTX, p: '<code>equipo.marca</code> es…', o: ['Clave primaria', 'Clave foránea', 'Columna normal'], a: 2, y: 'Solo describe al equipo: no identifica ni apunta a otra tabla.'},
    {ctx: CTX, p: '<code>mantenimiento.codigo_equipo</code> es…', o: ['Clave primaria', 'Clave foránea', 'Columna normal'], a: 1, y: 'Apunta al equipo que recibió el mantenimiento.'}
  ]},
  ex2: {mono: true, items: [
    {p: 'Cliente COMPRA Producto (N:M) con fecha y cantidad. ¿Cuál es el esquema correcto?',
      o: ['cliente, producto y compra(cedula FK, codigo_producto FK)', 'cliente, producto y compra(id PK, cedula FK, codigo_producto FK, fecha, cantidad)', 'cliente(cedula PK, nombre, codigo_producto FK, fecha, cantidad)'],
      a: 1, y: ['Incompleta: faltan la fecha y la cantidad, que son datos de la relación.', 'Correcta: tabla intermedia con las dos FK y los datos de la relación.', 'Error típico: así cada cliente compraría un solo producto.']},
    {p: 'Categoría 1:N Producto. ¿Dónde va la clave foránea?',
      o: ['producto(codigo PK, nombre, codigo_categoria FK)', 'categoria(codigo PK, nombre, codigo_producto FK)', 'producto(codigo PK, nombre) y categoria(codigo PK, nombre)'],
      a: 0, y: ['Correcta: la FK va en el lado N (producto).', 'Error típico: la FK en el lado 1 obligaría a guardar muchos productos en una celda.', 'Incompleta: sin FK las tablas no quedan relacionadas.']}
  ]},
  ex3: {row: true, items: [
    {p: 'Si un dato está repetido en muchas filas, es más fácil equivocarse al cambiarlo.', o: ['Verdadero', 'Falso'], a: 0, y: 'Hay que cambiarlo en todas las filas; si se olvida una, los datos se contradicen.'},
    {p: 'Normalizar significa agregar más columnas a una tabla.', o: ['Verdadero', 'Falso'], a: 1, y: 'Normalizar es organizar las tablas para que cada dato esté en un solo lugar.'},
    {p: 'Guardar «Word, Python» en una sola celda cumple la 1FN.', o: ['Verdadero', 'Falso'], a: 1, y: 'La 1FN pide un solo valor por celda: hay que separarlos en filas.'},
    {p: 'Al borrar el único uso de un equipo se pueden perder los datos de ese equipo.', o: ['Verdadero', 'Falso'], a: 0, y: 'Si todo está en una sola tabla, sí: por eso el equipo debe tener su propia tabla.'}
  ]},
  ex4: {cases: [
    {name: 'venta', toks: [['cod_venta', 0], ['fecha', 0], ['cedula', 0], ['nombre_cliente', 1], ['cod_producto', 0], ['nombre_producto', 1], ['precio', 1]],
      y: 'nombre_cliente describe al cliente; nombre_producto y precio describen al producto. Cada uno va en su tabla.'},
    {name: 'estudiante', toks: [['cedula', 0], ['nombre', 0], ['carrera', 0], ['coordinador_carrera', 1]],
      y: 'El coordinador depende de la carrera, no de la cédula: va en la tabla carrera.'},
    {name: 'equipo', toks: [['codigo', 0], ['marca', 0], ['modelo', 0], ['estado', 0]],
      y: 'Caso trampa: todas las columnas describen al equipo. No hay nada que corregir.'}
  ]},
  ex5: {
    A: ['Especialización', 'Entidad débil', 'Columna «tipo»'],
    B: ['los subtipos tienen datos distintos', 'no existe sin otra entidad', 'solo cambia una etiqueta'],
    items: [
      {s: 'En la papelería hay clientes particulares (cédula, nombre) y empresas (RIF, razón social, contacto).', a: 0, b: 0, y: 'Los dos tipos tienen datos distintos: supertipo Cliente con dos subtipos.'},
      {s: 'Un mantenimiento se registra para un equipo y no tiene sentido sin él.', a: 1, b: 1, y: 'Depende por completo del equipo: entidad débil.'},
      {s: 'Los equipos son «portátil» o «de escritorio», pero guardan los mismos datos.', a: 2, b: 2, y: 'Solo cambia una etiqueta: basta una columna «tipo».'}
    ]
  }
};

const CASES = [
  {t: 'Un estudiante usa muchos equipos y un equipo lo usan muchos estudiantes.', d: 'Tabla intermedia (N:M)', c: 'er', y: 'En los dos sentidos es «muchos»: uso_equipo con las dos FK, la fecha y las horas.'},
  {t: 'Un equipo tiene muchos mantenimientos; cada mantenimiento es de un solo equipo.', d: 'FK en mantenimiento (lado N)', c: 'er', y: 'Relación 1:N: la clave del lado 1 pasa como FK al lado N.'},
  {t: 'En la columna software aparece «Word, Python» en una sola celda.', d: 'Separar en filas (1FN)', c: 'norm', y: 'Una celda, un solo valor: una fila por programa.'},
  {t: 'En uso_equipo se repiten el nombre y la carrera del estudiante en cada fila.', d: 'Moverlos a la tabla estudiante', c: 'norm', y: 'Un dato, un lugar: describen al estudiante, no al uso.'},
  {t: 'El precio del producto está repetido en cada venta.', d: 'Moverlo a la tabla producto', c: 'norm', y: 'Depende solo del producto, no de toda la clave de la venta (2FN).'},
  {t: 'El docente tiene departamento y el estudiante tiene carrera; ambos tienen cédula y nombre.', d: 'Especialización: Usuario con 2 subtipos', c: 'ext', y: 'Comparten datos (supertipo) y cada uno tiene datos propios (subtipos).'},
  {t: 'Un detalle de factura no existe sin su factura.', d: 'Entidad débil', c: 'ext', y: 'Depende por completo de otra entidad y se identifica con su clave más un número.'},
  {t: 'Los equipos son «portátil» o «de escritorio», pero tienen los mismos datos.', d: 'Una columna «tipo»', c: 'ext', y: 'Si los tipos no tienen datos distintos, no hace falta especializar.'}
];
const TAGN = {rel: 'Relacional', er: 'Del ER a tablas', norm: 'Normalización', ext: 'ER extendido'};

export default {
  meta: {
    titulo: 'Clases 5 y 6 · Modelado de Bases de Datos',
    descripcion: 'Presentación guiada: del diagrama ER a las tablas, normalización y ER extendido, con cinco ejercicios con retroalimentación.',
    autor: CONFIG.docente,
    fecha: '2026-12-16',
    unidad: CONFIG.materia,
    idioma: 'es',
  },
  tema: { base: 'modelado-bd-presentacion', ajustes: {}, ajustesOscuro: {} },
  layout: 'presentacion',
  config: CONFIG,
  bloques: BLK,
  diapositivas: SL,
  ejercicios: EXD,
  casos: CASES,
  etiquetasCaso: TAGN,
};
