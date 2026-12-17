/* ============================================================
   MOTOR
   ============================================================ */
const $ = function (s, r) { return (r || document).querySelector(s); };
const $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
// Diapositivas: se leen del HTML ya construido.
const SL = $$('.slide').map(function (el) { return {b: el.dataset.b, title: el.dataset.titulo}; });
const N = SL.length;
let cur = 0, desk = true, measuredH = 0;
const ST = {ex1: {i: 0, ans: []}, ex2: {i: 0, ans: []}, ex3: {i: 0, ans: []}, ex4: {i: 0, sel: [], done: []}, ex5: {i: 0, a: -1, b: -1, done: []}, cs: -1, seen: {}};

const stage = $('#stage');
function build() {
  // Las diapositivas, el progreso y el índice ya vienen en el HTML; aquí solo se pintan los ejercicios.
  ['ex1', 'ex2', 'ex3', 'ex4', 'ex5'].forEach(renderEx);
  renderCases();
}

/* ---------- escala y modo ---------- */
function detect() {
  const w = window.innerWidth, h = window.innerHeight;
  desk = (w >= 900 && (w / h) >= 1.15);
  document.body.classList.toggle('mob', !desk);
}
function fit() {
  const sl = $('#sl-' + cur);
  if (!sl) return;
  if (!desk) { sl.style.transform = 'none'; return; }
  sl.style.transform = 'none';
  const sw = stage.clientWidth, sh = stage.clientHeight;
  const h = sl.offsetHeight; measuredH = h;
  const s = Math.min((sw - 40) / 1180, (sh - 16) / h);
  const x = (sw - 1180 * s) / 2, y = Math.max(8, (sh - h * s) / 2);
  sl.style.transform = 'translate(' + x + 'px,' + y + 'px) scale(' + s + ')';
  sl.dataset.scale = s.toFixed(3);
}
function guardFit() { const sl = $('#sl-' + cur); if (sl && desk && sl.offsetHeight > measuredH + 1) fit(); }

/* ---------- navegación ---------- */
function go(n, fromHash) {
  n = Math.max(0, Math.min(N - 1, n));
  cur = n;
  $$('.slide').forEach(function (s, i) { s.classList.toggle('on', i === n); });
  ST.seen[n] = true;
  $$('#progress button').forEach(function (b, i) { b.className = (i === n ? 'cur' : (ST.seen[i] ? 'seen' : '')); });
  $('#count').textContent = (n + 1) + ' / ' + N;
  $('#sec').textContent = BLK[SL[n].b].n;
  $$('#idxnav .it').forEach(function (b, i) { b.classList.toggle('cur', i === n); });
  $('#prev').disabled = n === 0; $('#next').disabled = n === N - 1;
  if (!fromHash) { try { history.replaceState(null, '', '#' + (n + 1)); } catch (e) {} }
  fit();
  if (!desk) window.scrollTo(0, 0);
}

/* ---------- reloj de clase ---------- */
let clockT = null, clockS = 0;
function drawClock() {
  const m = Math.floor(clockS / 60), s = clockS % 60;
  $('#clock').textContent = (clockT ? '⏸ ' : '▶ ') + String(m).padStart(2, '0') + ':' + String(s).padStart(2, '0');
}
function toggleClock() {
  if (clockT) { clearInterval(clockT); clockT = null; }
  else { clockT = setInterval(function () { clockS++; drawClock(); }, 1000); }
  drawClock();
}

/* ---------- temporizadores de ejercicio ---------- */
const TM = {};
function drawTm(id) {
  const t = TM[id], b = $('#tm-' + id); if (!b) return;
  const s = t.left, m = Math.floor(s / 60);
  b.textContent = (t.run ? '⏸ ' : (s === 0 ? '⏰ ' : '⏱ ')) + m + ':' + String(s % 60).padStart(2, '0');
  b.classList.toggle('end', s === 0);
}
function toggleTm(id) {
  const t = TM[id] = TM[id] || {left: CONFIG.segundosEjercicio, run: false, h: null};
  if (t.run) { clearInterval(t.h); t.run = false; }
  else {
    if (t.left === 0) t.left = CONFIG.segundosEjercicio;
    t.run = true;
    t.h = setInterval(function () { t.left--; if (t.left <= 0) { t.left = 0; clearInterval(t.h); t.run = false; } drawTm(id); }, 1000);
  }
  drawTm(id);
}
function resetTm(id) {
  const t = TM[id] = TM[id] || {left: CONFIG.segundosEjercicio, run: false, h: null};
  clearInterval(t.h); t.run = false; t.left = CONFIG.segundosEjercicio; drawTm(id);
}

/* ---------- ejercicios ---------- */
function renderEx(id) {
  const el = $('#act-' + id); if (!el) return;
  const d = EXD[id], st = ST[id];
  if (id === 'ex4') return renderHunt(el);
  if (id === 'ex5') return renderSent(el);
  const it = d.items[st.i], ans = st.ans[st.i];
  let h = '<div class="nav" role="group" aria-label="Casos">' + d.items.map(function (x, k) {
    const a = st.ans[k];
    return '<button type="button" class="nb ' + (k === st.i ? 'cur ' : '') + (a == null ? '' : (a === x.a ? 'ok' : 'bad')) + '" data-act="stp" data-ex="' + id + '" data-i="' + k + '" aria-label="Caso ' + (k + 1) + '">' + (k + 1) + '</button>';
  }).join('') + '</div>';
  h += '<p class="q">' + (it.ctx ? '<span class="ctx">' + it.ctx + '</span>' : '') + it.p + '</p>';
  h += '<div class="opts' + (d.row ? ' row' : '') + '">' + it.o.map(function (t, k) {
    let c = 'opt' + (d.mono ? ' mono' : '');
    if (ans != null) { if (k === it.a) c += ' ok'; else if (k === ans) c += ' bad'; }
    return '<button type="button" class="' + c + '" data-act="opt" data-ex="' + id + '" data-k="' + k + '"' + (ans != null ? ' disabled' : '') + '>' + t + '</button>';
  }).join('') + '</div>';
  let fb = '', fc = '';
  if (ans != null) {
    const right = ans === it.a;
    const why = Array.isArray(it.y) ? it.y[ans] : it.y;
    fb = (right ? '✔ ¡Correcto! ' : '✖ No es esa. ' + (Array.isArray(it.y) ? '' : 'La respuesta es «' + it.o[it.a] + '». ')) + why;
    fc = right ? 'ok' : 'bad';
  }
  h += '<div class="fb rv ' + (ans != null ? 'on ' : '') + fc + '" aria-live="polite">' + fb + '</div>';
  h += '<div class="rowb"><button type="button" class="btn pri" data-act="nxt" data-ex="' + id + '"' + (st.i >= d.items.length - 1 ? ' disabled' : '') + '>Siguiente →</button></div>';
  el.innerHTML = h;
  guardFit();
}

function renderHunt(el) {
  const d = EXD.ex4, st = ST.ex4, c = d.cases[st.i];
  if (!st.sel[st.i]) st.sel[st.i] = [];
  const done = st.done[st.i];
  let h = '<div class="nav" role="group" aria-label="Casos">' + d.cases.map(function (x, k) {
    return '<button type="button" class="nb ' + (k === st.i ? 'cur ' : '') + (st.done[k] ? (st.done[k].good ? 'ok' : 'bad') : '') + '" data-act="stp" data-ex="ex4" data-i="' + k + '" aria-label="Caso ' + (k + 1) + '">' + (k + 1) + '</button>';
  }).join('') + '</div>';
  h += '<p class="q">Toca las columnas que no pertenecen a esta tabla.</p>';
  h += '<div class="tokbox">' + c.name + '( ' + c.toks.map(function (t, k) {
    const on = st.sel[st.i].indexOf(k) >= 0;
    let cls = 'tok';
    if (done) { if (on && t[1]) cls += ' ok'; else if (on && !t[1]) cls += ' bad'; else if (!on && t[1]) cls += ' miss'; }
    return '<button type="button" class="' + cls + '" aria-pressed="' + on + '" data-act="tok" data-k="' + k + '"' + (done ? ' disabled' : '') + '>' + t[0] + '</button>';
  }).join(', ') + ' )</div>';
  let fb = '', fc = '';
  if (done) { fb = (done.good ? '✔ ¡Bien! ' : '✖ Revisa las marcadas. ') + c.y; fc = done.good ? 'ok' : 'bad'; }
  h += '<div class="fb rv ' + (done ? 'on ' : '') + fc + '" aria-live="polite">' + fb + '</div>';
  h += '<div class="rowb"><button type="button" class="btn" data-act="chk"' + (done ? ' disabled' : '') + '>Comprobar</button><button type="button" class="btn pri" data-act="nxt" data-ex="ex4"' + (st.i >= d.cases.length - 1 ? ' disabled' : '') + '>Siguiente →</button></div>';
  el.innerHTML = h;
  guardFit();
}

function renderSent(el) {
  const d = EXD.ex5, st = ST.ex5, it = d.items[st.i], done = st.done[st.i];
  let h = '<div class="chips" role="group" aria-label="Ejemplos">' + d.items.map(function (x, k) {
    return '<button type="button" class="btn sm' + (k === st.i ? ' pri' : '') + '" data-act="scn" data-i="' + k + '">Ejemplo ' + (k + 1) + (st.done[k] ? (st.done[k].good ? ' ✔' : ' ✖') : '') + '</button>';
  }).join('') + '</div>';
  h += '<p class="scn">' + it.s + '</p>';
  const opts = function (arr, sel, id, ok) {
    return '<select id="' + id + '" data-act="sel" aria-label="' + (id === 'sa' ? 'Qué elegimos' : 'Por qué') + '" class="' + (done ? ok : '') + '"' + (done ? ' disabled' : '') + '><option value="-1">elige…</option>' +
      arr.map(function (t, k) { return '<option value="' + k + '"' + (k === sel ? ' selected' : '') + '>' + t + '</option>'; }).join('') + '</select>';
  };
  const selA = done ? done.a : st.a, selB = done ? done.b : st.b;
  h += '<p class="sent">Elegimos ' + opts(d.A, selA, 'sa', selA === it.a ? 'ok' : 'bad') + ' porque ' + opts(d.B, selB, 'sb', selB === it.b ? 'ok' : 'bad') + '.</p>';
  let fb = '', fc = '';
  if (done) { fb = (done.good ? '✔ ¡Correcto! ' : '✖ Casi. La frase correcta: elegimos ' + d.A[it.a] + ' porque ' + d.B[it.b] + '. ') + it.y; fc = done.good ? 'ok' : 'bad'; }
  h += '<div class="fb rv ' + (done ? 'on ' : '') + fc + '" aria-live="polite">' + fb + '</div>';
  h += '<div class="rowb"><button type="button" class="btn" data-act="dchk"' + (done ? ' disabled' : '') + '>Comprobar</button></div>';
  el.innerHTML = h;
  guardFit();
}

function renderCases() {
  $('#clist').innerHTML = CASES.map(function (c, i) {
    return '<button type="button" class="cbtn ' + (ST.cs === i ? 'cur' : (ST.seen['c' + i] ? 'seen' : '')) + '" data-act="case" data-i="' + i + '" aria-label="Caso ' + (i + 1) + '">' + (i + 1) + '</button>';
  }).join('');
  const p = $('#cpanel');
  if (ST.cs < 0) {
    p.innerHTML = '<div class="sit" style="color:var(--muted)">Toca un número para cargar un caso. Primero que el grupo diga qué haría; después la respuesta aparece sola.</div><div class="dec"></div><div class="why"></div>';
  } else {
    const c = CASES[ST.cs];
    p.innerHTML = '<div class="sit"><span class="lab" style="color:var(--muted)">Caso ' + (ST.cs + 1) + ' de ' + CASES.length + '</span><br>' + c.t + '</div>' +
      '<div class="dec"><span class="tag ' + c.c + '">' + TAGN[c.c] + '</span><span>' + c.d + '</span></div>' +
      '<div class="why"><b>Por qué:</b> ' + c.y + '</div>';
  }
}

/* ---------- eventos ---------- */
document.addEventListener('click', function (e) {
  const b = e.target.closest('[data-act]'); if (!b) return;
  const a = b.dataset.act, id = b.dataset.ex;
  if (a === 'go') { go(+b.dataset.i); closeIdx(); }
  else if (a === 'stp') { ST[id].i = +b.dataset.i; renderEx(id); }
  else if (a === 'opt') { const st = ST[id]; if (st.ans[st.i] == null) { st.ans[st.i] = +b.dataset.k; renderEx(id); } }
  else if (a === 'nxt') { const st = ST[id], max = (id === 'ex4' ? EXD.ex4.cases.length : EXD[id].items.length) - 1; if (st.i < max) { st.i++; renderEx(id); } }
  else if (a === 'hint') { document.getElementById(b.dataset.t).classList.toggle('on'); }
  else if (a === 'timer') toggleTm(id);
  else if (a === 'treset') resetTm(id);
  else if (a === 'tok') {
    const st = ST.ex4, s = st.sel[st.i], k = +b.dataset.k, p = s.indexOf(k);
    if (p >= 0) s.splice(p, 1); else s.push(k);
    b.setAttribute('aria-pressed', p < 0);
  }
  else if (a === 'chk') {
    const st = ST.ex4, c = EXD.ex4.cases[st.i], s = st.sel[st.i];
    const good = c.toks.every(function (t, k) { return !!t[1] === (s.indexOf(k) >= 0); });
    st.done[st.i] = {good: good}; renderHunt($('#act-ex4'));
  }
  else if (a === 'scn') { ST.ex5.i = +b.dataset.i; ST.ex5.a = -1; ST.ex5.b = -1; renderEx('ex5'); }
  else if (a === 'dchk') {
    const st = ST.ex5, it = EXD.ex5.items[st.i];
    const sa = +$('#sa').value, sb = +$('#sb').value;
    if (sa < 0 || sb < 0) { st.a = sa; st.b = sb; renderEx('ex5'); return; }
    st.done[st.i] = {a: sa, b: sb, good: sa === it.a && sb === it.b}; renderEx('ex5');
  }
  else if (a === 'ana') {
    const t = $('#tbl-ana'), f = $('#ana-fb'), on = !f.classList.contains('on');
    f.classList.toggle('on', on); $$('tr.ana', t).forEach(function (r) { r.classList.toggle('on', on); });
  }
  else if (a === 'case') { ST.cs = +b.dataset.i; ST.seen['c' + ST.cs] = true; renderCases(); }
});
document.addEventListener('change', function (e) {
  if (e.target.id === 'sa') ST.ex5.a = +e.target.value;
  if (e.target.id === 'sb') ST.ex5.b = +e.target.value;
});

$('#prev').addEventListener('click', function () { go(cur - 1); });
$('#next').addEventListener('click', function () { go(cur + 1); });
$('#clock').addEventListener('click', toggleClock);
$('#clockreset').addEventListener('click', function () { if (clockT) { clearInterval(clockT); clockT = null; } clockS = 0; drawClock(); });

function setTheme(t) {
  document.documentElement.setAttribute('data-theme', t);
  $('#theme').textContent = t === 'dark' ? '☀ Claro' : '☾ Oscuro';
  try { localStorage.setItem('clase-tema', t); } catch (e) {}
}
$('#theme').addEventListener('click', function () {
  setTheme(document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark');
});

function openIdx() { $('#idx').classList.add('on'); const c = $('#idxnav .it.cur'); (c || $('#idxclose')).focus(); }
function closeIdx() { if ($('#idx').classList.contains('on')) { $('#idx').classList.remove('on'); $('#idxbtn').focus(); } }
$('#idxbtn').addEventListener('click', openIdx);
$('#idx').addEventListener('click', function (e) { if (e.target.id === 'idx' || e.target.id === 'idxclose') closeIdx(); });

document.addEventListener('keydown', function (e) {
  const tag = (e.target.tagName || '').toLowerCase();
  if (tag === 'select' || tag === 'input' || tag === 'textarea') return;
  if (e.key === 'Escape') { closeIdx(); return; }
  if ($('#idx').classList.contains('on')) return;
  if (e.key === 'ArrowRight' || e.key === 'PageDown') { e.preventDefault(); go(cur + 1); }
  else if (e.key === 'ArrowLeft' || e.key === 'PageUp') { e.preventDefault(); go(cur - 1); }
  else if (e.key === 'Home') { go(0); }
  else if (e.key === 'End') { go(N - 1); }
  else if (e.key === 'i' || e.key === 'I') { openIdx(); }
});

function onResize() { detect(); fit(); }
window.addEventListener('resize', onResize);
if (window.ResizeObserver) new ResizeObserver(function () { fit(); }).observe(stage);
window.addEventListener('hashchange', function () {
  const m = /^#(\d+)$/.exec(location.hash || ''); if (m && (+m[1] - 1) !== cur) go(+m[1] - 1, true);
});

/* ---------- arranque ---------- */
build();
detect();
setTheme(document.documentElement.getAttribute('data-theme') || 'light');
drawClock();
(function () {
  const m = /^#(\d+)$/.exec(location.hash || ''); go(m ? (+m[1] - 1) : 0, true);
})();
if (document.fonts && document.fonts.ready) document.fonts.ready.then(function () { fit(); });
window.addEventListener('load', fit);
