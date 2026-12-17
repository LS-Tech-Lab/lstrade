/* Motor «vistas», parte 1: estado, reloj, temporizadores y piezas reutilizables (quiz, pick, vf, howto, head) y el registro de diapositivas (add). */
const $=(s,r=document)=>r.querySelector(s);
const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const st={ans:{},tm:{},s:{},rev:{},teacher:false,clock:{t:0,run:false}};
const revBtn=()=>st.teacher?`<button class="btn alt" data-a="rev">${st.rev[cur]?'Ocultar respuestas':'Mostrar respuestas'}</button>`:'';
function S(i){return st.s[i]||(st.s[i]={})}

/* ---------- piezas ---------- */
function timer(id,secs){const t=st.tm[id]||(st.tm[id]={left:secs,run:false,secs});
 return `<div class="timer ${t.left===0?'end':''}" data-tid="${id}"><span class="t" aria-live="off">${fmt(t.left)}</span>
 <button class="ghost" data-a="tt" data-id="${id}">${t.run?'Pausar':'Iniciar'}</button><button class="ghost" data-a="tr" data-id="${id}">Reiniciar</button></div>`}
const fmt=n=>String(Math.floor(n/60)).padStart(2,'0')+':'+String(n%60).padStart(2,'0');
function updClk(){const c=$('#clk');if(!c)return;const t=st.clock.t;c.textContent=fmt(Math.floor(t/60)>99?t:t).replace(/^(\d+):(\d+)$/,(m,a,b)=>m)+' / 135:00';c.classList.toggle('run',st.clock.run&&t<=8100);c.classList.toggle('over',t>8100)}
function tickAll(){if(st.clock.run){st.clock.t++;updClk()}for(const id in st.tm){const t=st.tm[id];if(!t.run)continue;t.left--;
  const el=$(`[data-tid="${id}"]`);
  if(t.left<=0){t.left=0;t.run=false;if(el){el.classList.add('end');$('button',el).textContent='Iniciar'}}
  if(el)$('.t',el).textContent=fmt(t.left)}}
setInterval(tickAll,1000);
function quiz(key,prompt,opts,ok,why){const a=st.ans[key];const done=a!==undefined;const rv=st.teacher&&st.rev[cur];const show=done&&(!st.teacher||rv);
 return `<div class="q"><div class="p">${prompt}</div><div class="grid g4" style="grid-template-columns:repeat(auto-fit,minmax(min(100%,150px),1fr))">${
 opts.map((o,i)=>{const t=typeof o==='string'?{t:o}:o;let c='opt';if(t.v)c+=' m';if(show||rv){if(i===ok)c+=' ok';else if(show&&i===a)c+=' bad'}else if(done&&i===a)c+=' sel';
  return `<button class="${c}" ${t.v?`style="--m:var(${t.v})"`:''} data-a="ans" data-k="${key}" data-i="${i}">${t.t}</button>`}).join('')}</div>
 <div class="fb ${show||rv?(a===ok||!done?'ok':'bad'):'ok rsvoff'}"><b>${show||rv?(a===ok?'Correcto.':done?'Casi.':'Respuesta.'):'Correcto.'}</b> ${why}</div></div>`}
function pick(key,opts,ok,why){const a=st.ans[key],done=a!==undefined,rv=st.teacher&&st.rev[cur],show=done&&(!st.teacher||rv);
 return `<div class="pick">${opts.map((t,k)=>{let c='opt';if(show||rv){if(k===ok)c+=' ok';else if(show&&k===a)c+=' bad'}else if(done&&k===a)c+=' sel';return `<button class="${c}" data-a="ans" data-k="${key}" data-i="${k}">${t}</button>`}).join('')}<div class="fb ${show||rv?(a===ok?'ok':'bad'):'ok rsvoff'}">${show||rv?(a===ok?'✓ Correcto. ':'✗ Casi. '):'✓ '}${why}</div></div>`}
function vf(key,text,truth,why){const a=st.ans[key];const done=a!==undefined;const rv=st.teacher&&st.rev[cur];const show=done&&(!st.teacher||rv);
 return `<div class="card"><div style="font-weight:600;font-size:18px">${text}</div><div class="row">
 ${[true,false].map(v=>{let c='opt';if(show||rv){if(v===truth)c+=' ok';else if(show&&v===a)c+=' bad'}else if(done&&v===a)c+=' sel';
  return `<button class="${c}" data-a="vf" data-k="${key}" data-v="${v}" style="min-width:90px;text-align:center">${v?'Verdadero':'Falso'}</button>`}).join('')}</div>
 <div class="fb ${show||rv?(a===truth||!done?'ok':'bad'):'ok rsvoff'}">${show||rv?(a===truth?'Correcto. ':'Respuesta: '+(truth?'verdadero. ':'falso. ')):'Correcto. '}${why}</div></div>`}
const howto=(steps,goal)=>`<div class="card howto"><span class="lbl">Qué hacer</span><ol>${steps.map(t=>`<li><span>${t}</span></li>`).join('')}</ol><div class="goal"><b>Listo cuando:</b> ${goal}</div></div>`;
const head=(k,t,w,x)=>{const h=`<div><div class="kick">${k}</div><h2 ${w?'class="wide"':''}>${t}</h2></div>`;return x?`<div class="hrow">${h}<div class="hx">${x}</div></div>`:h};

/* ---------- diapositivas ---------- */
const slides=[];
const add=(part,title,view,on)=>slides.push({part,title,view,on});
