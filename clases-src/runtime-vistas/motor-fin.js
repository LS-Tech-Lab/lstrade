/* Motor «vistas», parte 2: pintado de la diapositiva, escala, navegación, eventos, notas del docente, tema, índice y teclado. */
let cur=0;const main=$('#main'),slideEl=$('#slide');
const EXS=new Set(['Cómo se construye una app','Cascada y prototipo','Ejercicio: elige el modelo','Proceso Unificado','Ejercicio: fases del Proceso Unificado','Verdadero o falso','Preguntas abiertas y cerradas','Práctica: abierta o cerrada','Errores al preguntar','Requerimiento claro','Ejercicio: frases vagas','¿Qué modelo elijo?','Justifica tus decisiones','Así será la Evaluación 3']);
function dirty(){return Object.keys(S(cur)).length>0||!!st.rev[cur]}
function resetEx(){const s=S(cur);for(const k in (s.ak||{}))delete st.ans[k];st.s[cur]={};delete st.rev[cur];
 slideEl.querySelectorAll('[data-tid]').forEach(el=>{const x=st.tm[el.dataset.tid];if(x){x.left=x.secs;x.run=false}});render(true)}
function render(keepScroll){
  const sl=slides[cur];const y=main.scrollTop;
  slideEl.innerHTML=sl.view(cur);slideEl.dataset.n=String(cur+1).padStart(2,'0');slideEl.classList.toggle('enter',!keepScroll);main.style.setProperty('--tintc',TONE[sl.title]?'var('+TONE[sl.title]+')':'transparent');
  main.scrollTop=keepScroll?y:0;
  $('#part').textContent=sl.part;
  $('#cnt').textContent=(cur+1)+' / '+slides.length;
  $('#bReset').hidden=!(EXS.has(sl.title)||dirty());$('#bPrev').disabled=cur===0;$('#bNext').disabled=cur===slides.length-1;
  $('#prog').innerHTML=slides.map((_,n)=>`<i class="${n<=cur?'on':''}"></i>`).join('');
  document.title=sl.title+' · Modelos de Proceso y Requerimientos';fit();
}

function fit(){const root=document.documentElement;const on=innerWidth>=900&&innerWidth/innerHeight>=1.15;root.classList.toggle('fit',on);
  if(!on){slideEl.style.transform='';return}
  const W=1180,aw=main.clientWidth,ah=main.clientHeight,nh=slideEl.offsetHeight||1;
  const sc=Math.min((aw-72)/W,(ah-16)/nh,1.8);const top=Math.max(0,Math.min(36,(ah-nh*sc)/2));
  slideEl.style.transform='translate('+((aw-W*sc)/2)+'px,'+top+'px) scale('+sc+')';window.__sc=sc}
window.addEventListener('resize',fit);
if(window.ResizeObserver)new ResizeObserver(fit).observe(slideEl);
function go(n){cur=Math.max(0,Math.min(slides.length-1,n));try{history.replaceState(null,'','#s'+(cur+1))}catch(e){location.hash='s'+(cur+1)}render(false)}
function fromHash(){const m=/^#s?(\d+)$/.exec(location.hash);cur=m?Math.max(0,Math.min(slides.length-1,+m[1]-1)):0;render(false)}
window.addEventListener('hashchange',fromHash);

function act(e){
  const t=e.target.closest('[data-a]');if(!t)return;
  const a=t.dataset.a;
  if(a==='tt'){const x=st.tm[t.dataset.id];if(x.left===0)x.left=x.secs;x.run=!x.run;const el=$(`[data-tid="${t.dataset.id}"]`);$('.t',el).textContent=fmt(x.left);el.classList.remove('end');t.textContent=x.run?'Pausar':'Iniciar';return}
  if(a==='tr'){const x=st.tm[t.dataset.id];x.left=x.secs;x.run=false;const el=$(`[data-tid="${t.dataset.id}"]`);$('.t',el).textContent=fmt(x.left);el.classList.remove('end');$('button',el).textContent='Iniciar';return}
  if(a==='rev'){st.rev[cur]=!st.rev[cur];render(true);return}
  if(a==='ans'){st.ans[t.dataset.k]=+t.dataset.i;(S(cur).ak=S(cur).ak||{})[t.dataset.k]=1;render(true);return}
  if(a==='vf'){st.ans[t.dataset.k]=t.dataset.v==='true';(S(cur).ak=S(cur).ak||{})[t.dataset.k]=1;render(true);return}
  const r=slides[cur].on&&slides[cur].on(a,t,cur);
  if(r)render(true);
}
slideEl.addEventListener('click',e=>{const t=e.target.closest('[data-a]');if(!t)return;if(t.tagName==='INPUT'||t.tagName==='TEXTAREA'||t.tagName==='SELECT')return;act(e)});
slideEl.addEventListener('input',e=>{const t=e.target;if(!t.dataset||!t.dataset.a)return;const a=t.dataset.a;
  if(t.tagName==='TEXTAREA'){const r=slides[cur].on(a,t,cur);if(r)render(true)}});
slideEl.addEventListener('change',e=>{const t=e.target;if(!t.dataset||!t.dataset.a)return;const a=t.dataset.a;
  if(t.type==='checkbox'||t.tagName==='SELECT'){if(slides[cur].on(a,t,cur))render(true)}});
slideEl.addEventListener('input',e=>{const t=e.target;if(t.dataset&&t.dataset.a==='rng'){if(slides[cur].on('rng',t,cur)){const f=document.activeElement&&document.activeElement.id;render(true);if(f){const n=document.getElementById(f);n&&n.focus()}}}});

function openNotes(){const sl=slides[cur];$('#ntBox').innerHTML='<div class="row" style="justify-content:space-between"><b style="font:800 22px var(--f-display)">Notas del docente</b><button class="ghost" id="ntc">Cerrar</button></div><h3>'+(cur+1)+'. '+sl.title+'</h3><p>'+(NOTES[sl.title]||'Sin notas.')+'</p>';$('#nt').hidden=false;$('#ntc').onclick=()=>$('#nt').hidden=true}
$('#bNotes').onclick=openNotes;
$('#nt').addEventListener('click',e=>{if(e.target.id==='nt')$('#nt').hidden=true});
$('#bTea').onclick=()=>{st.teacher=!st.teacher;const b=$('#bTea');b.textContent='Docente: '+(st.teacher?'sí':'no');b.classList.toggle('on',st.teacher);b.setAttribute('aria-pressed',st.teacher);render(true)};
function curTheme(){const d=document.documentElement.dataset.theme;return d||(matchMedia('(prefers-color-scheme:dark)').matches?'dark':'light')}
function paintTheme(){const t=curTheme();$('#bTheme').textContent=t==='dark'?'☀ Claro':'☾ Oscuro'}
$('#bTheme').onclick=()=>{const n=curTheme()==='dark'?'light':'dark';document.documentElement.dataset.theme=n;try{localStorage.setItem('clase-tema',n)}catch(e){}paintTheme()};
paintTheme();
$('#bReset').onclick=resetEx;
$('#clk').onclick=()=>{st.clock.run=!st.clock.run;updClk()};
$('#clk').ondblclick=()=>{st.clock.t=0;st.clock.run=false;updClk()};
$('#bPrev').onclick=()=>go(cur-1);$('#bNext').onclick=()=>go(cur+1);
document.addEventListener('keydown',e=>{
  const tag=(e.target.tagName||'');if(tag==='TEXTAREA'||tag==='INPUT'&&e.target.type!=='range'||tag==='SELECT')return;
  if(!$('#nt').hidden){if(e.key==='Escape'||e.key==='n'||e.key==='N')$('#nt').hidden=true;return}
  if(!$('#idx').hidden){if(e.key==='Escape')$('#idx').hidden=true;return}
  if(e.key==='n'||e.key==='N'){openNotes();return}
  if(e.key==='ArrowRight'||e.key==='PageDown'){go(cur+1)}else if(e.key==='ArrowLeft'||e.key==='PageUp'){go(cur-1)}else if(e.key==='Home'){go(0)}else if(e.key==='End'){go(slides.length-1)}});
$('#bIdx').onclick=()=>{let last='';$('#idxBox').innerHTML='<div class="row" style="justify-content:space-between"><b style="font:800 22px var(--f-display)">Diapositivas</b><button class="ghost" id="cl">Cerrar</button></div>'+slides.map((s,n)=>{const g=s.part!==last?`<div class="g">${s.part}</div>`:'';last=s.part;return g+`<button class="it ${n===cur?'cur':''}" data-go="${n}"><span class="num">${n+1}</span><span>${s.title}</span></button>`}).join('');$('#idx').hidden=false;$('#cl').onclick=()=>$('#idx').hidden=true};
$('#idx').addEventListener('click',e=>{const b=e.target.closest('[data-go]');if(b){$('#idx').hidden=true;go(+b.dataset.go)}else if(e.target.id==='idx')$('#idx').hidden=true});

fromHash();
