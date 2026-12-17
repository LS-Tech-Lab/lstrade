/* Contenido de «Modelos de proceso y requerimientos» (Sistemas I). Se ejecuta en el navegador, dentro del motor «vistas».
   Usa: add(parte, título, vista(i), alAccionar(a, elemento, i)), S(i) (estado de la diapositiva), st (estado de la clase),
   head(), quiz(), pick(), vf(), howto(), timer(), esc(). Ver docs/clases/guia-autoria.md (layout vistas). */
const M={
 casc:{n:'Cascada',v:'--c-casc',idea:'Casa con planos',ven:'Orden y documentación.',lim:'Cambiar tarde sale muy caro; el cliente ve el sistema solo al final.',cu:'Requerimientos claros y estables (ej. sistema de nómina).'},
 proto:{n:'Prototipo',v:'--c-proto',idea:'Maqueta de edificio',ven:'Aclara lo confuso antes de gastar presupuesto.',lim:'El cliente cree que la maqueta ya es el sistema final.',cu:'El cliente no sabe bien qué quiere (ej. app nueva).'},
 incr:{n:'Incremental',v:'--c-incr',idea:'Tienda que abre y agrega más',ven:'El usuario recibe valor desde la primera entrega.',lim:'Exige definir bien la estructura base para que las partes encajen.',cu:'Hay que entregar algo útil pronto.'},
 esp:{n:'Espiral',v:'--c-esp',idea:'Ensayos de cohete',ven:'Revisa los riesgos en cada vuelta antes de avanzar.',lim:'Es costoso y exige gran experiencia.',cu:'Proyectos grandes o de riesgo alto (ej. control de vuelo).'}
};
const ILL={
 casc:`<svg viewBox="0 0 200 104" class="ill" aria-hidden="true">${['Req','Dis','Cons','Prue','Mant'].map((t,k)=>`<g class="pop" style="animation-delay:${k*.55}s"><rect x="${4+k*38}" y="${4+k*18}" width="36" height="20" rx="4" fill="currentColor"/><text x="${22+k*38}" y="${18+k*18}" text-anchor="middle" font-size="9" font-weight="700" fill="#fff">${t}</text></g>`).join('')}<path d="M6 100h188" stroke="currentColor" stroke-width="2" stroke-dasharray="3 5" opacity=".5"/></svg>`,
 proto:`<svg viewBox="0 0 200 104" class="ill" aria-hidden="true"><rect x="14" y="12" width="56" height="80" rx="8" fill="none" stroke="currentColor" stroke-width="3" stroke-dasharray="5 4" class="dash"/><path d="M26 34h32M26 46h22M26 58h28" stroke="currentColor" stroke-width="3" opacity=".5"/><path d="M84 38h30M106 30l8 8-8 8M114 66H84M92 58l-8 8 8 8" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/><rect x="128" y="8" width="64" height="88" rx="8" fill="currentColor"/><rect x="138" y="20" width="44" height="30" rx="3" fill="#fff" opacity=".92"/><path d="M138 62h44M138 74h30" stroke="#fff" stroke-width="3" stroke-linecap="round" opacity=".92"/></svg>`,
 incr:`<svg viewBox="0 0 200 104" class="ill" aria-hidden="true">${[0,1,2,3].map(k=>`<rect class="pop" style="animation-delay:${k*.6}s" x="${12+k*46}" y="${74-k*18}" width="38" height="${24+k*18}" rx="4" fill="currentColor" opacity="${1-k*.15}"/>`).join('')}<path d="M6 100h188" stroke="currentColor" stroke-width="2" opacity=".5"/></svg>`,
 esp:`<svg viewBox="0 0 200 104" class="ill" aria-hidden="true"><path class="draw" pathLength="1" d="M100 52a5 5 0 0 1 10 0a12 12 0 0 1-24 0a20 20 0 0 1 40 0a28 28 0 0 1-56 0a36 36 0 0 1 72 0a44 44 0 0 1-88 0" fill="none" stroke="currentColor" stroke-width="3.5" stroke-linecap="round"/><text x="4" y="12" font-size="9" font-weight="700" fill="currentColor">1 Planificar</text><text x="196" y="12" font-size="9" font-weight="700" fill="currentColor" text-anchor="end">2 Riesgos</text><text x="196" y="100" font-size="9" font-weight="700" fill="currentColor" text-anchor="end">3 Construir</text><text x="4" y="100" font-size="9" font-weight="700" fill="currentColor">4 Evaluar</text></svg>`
};
const SV={
 cloud:`<svg viewBox="0 0 120 64" width="120" height="64" aria-hidden="true" style="color:var(--c-usdp)"><path d="M30 54a16 16 0 0 1-2-31 22 22 0 0 1 42-6 18 18 0 0 1 22 20 16 16 0 0 1-4 17z" fill="none" stroke="currentColor" stroke-width="3"/><g fill="currentColor"><circle cx="44" cy="38" r="4"/><circle cx="62" cy="28" r="5"/><circle cx="80" cy="40" r="4"/></g><path d="M44 38l18-10 18 12M44 38l36 2" stroke="currentColor" stroke-width="2" fill="none"/></svg>`,
 clus:`<svg viewBox="0 0 120 64" width="120" height="64" aria-hidden="true" style="color:var(--c-usdp)"><g fill="none" stroke="currentColor" stroke-width="3"><circle cx="30" cy="32" r="22"/><circle cx="72" cy="22" r="14"/><circle cx="90" cy="46" r="12"/></g><g fill="currentColor"><circle cx="24" cy="28" r="4"/><circle cx="36" cy="38" r="4"/><circle cx="70" cy="22" r="4"/><circle cx="90" cy="46" r="4"/></g></svg>`
};
function mcard(k,extra='',attrs=''){const m=M[k];
 return `<div class="card m ${extra}" ${attrs} style="--m:var(${m.v})"><div style="color:var(${m.v})">${ILL[k]}</div><h3>${m.n}</h3><div class="lbl">Idea: ${m.idea}</div>
 <div class="dl"><div><b>Ventaja:</b> ${m.ven}</div><div><b>Límite:</b> ${m.lim}</div><div><b>Cuándo usarlo:</b> ${m.cu}</div></div></div>`}

// 0
add('Portada','Portada',(i)=>`<div class="cover"><div class="cl"><div class="kick" style="margin-bottom:6px">Unidad curricular</div>
 <h1 class="ctitle"><span>Sistemas I</span></h1>
 <h2>Modelos de proceso y requerimientos de software</h2>
 <div class="cdots"><i style="--m:var(--c-casc)">Cascada</i><i style="--m:var(--c-proto)">Prototipo</i><i style="--m:var(--c-incr)">Incremental</i><i style="--m:var(--c-esp)">Espiral</i><i style="--m:var(--c-usdp)">Proceso Unificado</i><i style="--m:var(--c-agil);color:#1a1a1a">Ágil y Scrum</i></div>
 <div class="cmeta"><div><span class="lbl">Docente</span><b>Ing. Luis Solorzano</b></div><div><span class="lbl">Duración</span><b>135 min</b></div></div></div>
 <div class="card agenda"><div class="lbl">Hoy veremos</div><ol>${['Modelos de proceso clásicos','Proceso Unificado, Booch y Meyer','Enfoque Ágil y Scrum','Entrevistas y requerimientos','Cómo será la Evaluación 3'].map(t=>`<li>${t}</li>`).join('')}</ol></div></div>`);

// 1
add('Clásicos','Cómo se construye una app',(i)=>{
 const s=S(i);s.v=s.v||[0,0,0,0];const tot=s.v.reduce((a,b)=>a+b,0);
 const O=[['A','Planificar todo y luego construir.','casc'],['B','Hacer pantallas y mostrárselas al cliente.','proto'],['C','Entregar el sistema por partes.','incr'],['D','Revisar riesgos antes de cada avance.','esp']];
 return head('Inicio','¿Cómo se construye una app funcional en 3 meses?',true)+
 `<p class="lead">Toca la opción cada vez que alguien la elija para contar votos.</p>
 <div class="grid g2">${O.map((o,k)=>`<button class="card m" style="--m:var(${M[o[2]].v});text-align:left" data-a="vote" data-i="${k}">
  <div class="row"><b style="font:800 34px var(--f-display)">${o[0]}</b><span style="font-size:19px">${o[1]}</span></div>
  <div style="height:8px;background:var(--bg);border-radius:4px;overflow:hidden"><div style="height:100%;width:${tot?s.v[k]/tot*100:0}%;background:var(${M[o[2]].v})"></div></div>
  <div class="row" style="justify-content:space-between"><span class="lbl">${s.v[k]} voto${s.v[k]===1?'':'s'}</span>${s.show?`<span class="chip on" style="background:var(${M[o[2]].v});color:#fff;font-weight:700">${M[o[2]].n}</span>`:''}</div></button>`).join('')}</div>
 <div class="row"><button class="btn" data-a="reveal">${s.show?'Ocultar modelos':'Ver a qué modelo corresponde cada una'}</button><button class="btn alt" data-a="vreset">Reiniciar conteo</button></div>
 <div class="row"><span class="lbl">Mapa de la sesión</span><span class="chip">Clásicos</span><span class="chip">Modernos</span><span class="chip">Práctica</span></div>`},
 (a,e,i)=>{const s=S(i);if(a==='vote'){s.v[+e.dataset.i]++;return 1}if(a==='reveal'){s.show=!s.show;return 1}if(a==='vreset'){s.v=[0,0,0,0];return 1}});

// 2
add('Clásicos','El ciclo de vida',(i)=>{
 const s=S(i);const k=s.k??0;
 const P=[['Requerimientos','Qué necesita el cliente y qué debe hacer el sistema.'],['Diseño','Cómo se va a resolver: estructura, pantallas, datos.'],['Construcción','Programar el sistema según el diseño.'],['Pruebas','Comprobar que funciona y que cumple lo pedido.'],['Mantenimiento','Corregir y mejorar el sistema después de entregarlo.']];
 return head('Punto de partida','El modelo de proceso ordena el ciclo de vida del software.')+
 `<div class="steps">${P.map((p,n)=>`<button class="step ${n===k?'on':''}" data-a="step" data-i="${n}"><span class="n">${n+1}</span><span style="font-weight:600">${p[0]}</span></button>`).join('')}</div>
 <div class="card"><h3>${P[k][0]}</h3><p>${P[k][1]}</p></div>
 <p class="note">Sin modelo se improvisa y los errores aparecen tarde. <b>No hay un modelo perfecto, solo el adecuado para cada contexto.</b></p>`},
 (a,e,i)=>{if(a==='step'){S(i).k=+e.dataset.i;return 1}});

// 3
add('Clásicos','Cascada y prototipo',(i)=>{
 const s=S(i);const v=s.v??70;const pick=v>=45?'casc':'proto';
 return head('Modelos clásicos','La cascada requiere certeza; el prototipo aclara dudas.',true)+
 `<p class="lead">Mueve el control o toca un modelo para elegirlo.</p>
 <div class="grid g2">${mcard('casc',pick==='casc'?'hi':'dim','id="m-casc" data-a="pickm" data-k="casc" role="button" tabindex="0" style="cursor:pointer"')}${mcard('proto',pick==='proto'?'hi':'dim','id="m-proto" data-a="pickm" data-k="proto" role="button" tabindex="0" style="cursor:pointer"')}</div>
 <div class="card"><label for="r1" class="lbl">¿Qué tan claros están los requerimientos?</label>
 <input id="r1" type="range" min="0" max="100" value="${v}" data-a="rng" style="width:100%">
 <div class="row" style="justify-content:space-between"><span>El cliente no sabe qué quiere</span><span>Todo está definido</span></div>
 <div class="fb ok" id="rec">Con este nivel conviene <b>${M[pick].n}</b>.</div></div>
 <p class="note">Cascada con prototipo = cascada + maqueta inicial.</p>`},
 (a,e,i)=>{const s=S(i);
  if(a==='pickm'){s.v=e.dataset.k==='casc'?80:20;return 1}
  if(a==='rng'){s.v=+e.value;const pick=s.v>=45?'casc':'proto';
   for(const k of ['casc','proto']){const c=document.getElementById('m-'+k);if(c){c.classList.toggle('hi',k===pick);c.classList.toggle('dim',k!==pick)}}
   const r=document.getElementById('rec');if(r)r.innerHTML='Con este nivel conviene <b>'+M[pick].n+'</b>.';return 0}});

// 4
add('Clásicos','Incremental y espiral',(i)=>{
 const s=S(i);const k=s.k||'incr';
 return head('Modelos clásicos','Lo incremental da valor rápido; la espiral controla el riesgo.',true)+
 `<div class="row"><span class="lbl">¿Qué pesa más en tu proyecto?</span>
  <button class="chip ${k==='incr'?'on':''}" data-a="pk" data-k="incr">Entregar algo útil pronto</button>
  <button class="chip ${k==='esp'?'on':''}" data-a="pk" data-k="esp">Controlar riesgos altos</button></div>
 <div class="grid g2">${mcard('incr',k==='incr'?'hi':'dim')}${mcard('esp',k==='esp'?'hi':'dim')}</div>
 <div class="card"><div class="lbl">Espiral: cuatro pasos en cada vuelta</div><div class="row">${['Planificar','Analizar riesgos','Construir','Evaluar con el cliente'].map((t,n)=>`<span class="chip" style="border-color:var(--c-esp)">${n+1}. ${t}</span>`).join('')}</div></div>`},
 (a,e,i)=>{if(a==='pk'){S(i).k=e.dataset.k;return 1}});

// 5
add('Clásicos','Los cuatro modelos clásicos',(i)=>{
 const s=S(i);const f=s.f;
 return head('Resumen','Los cuatro modelos clásicos')+
 `<p class="lead">Toca un modelo para enfocarlo.</p><div class="tw"><table><thead><tr><th>Modelo</th><th>Idea</th><th>Ventaja principal</th><th>Límite principal</th><th>Cuándo usarlo</th></tr></thead><tbody>
 ${Object.entries(M).map(([k,m])=>`<tr class="rowm ${f&&f!==k?'dim':''}" style="--m:var(${m.v})" data-a="foc" data-k="${k}"><td>${m.n}</td><td>${m.idea}</td><td>${m.ven}</td><td>${m.lim}</td><td>${m.cu}</td></tr>`).join('')}</tbody></table></div>`},
 (a,e,i)=>{if(a==='foc'){const s=S(i);s.f=s.f===e.dataset.k?null:e.dataset.k;return 1}});

// 6
add('Clásicos','Ejercicio: elige el modelo',(i)=>{
 const opts=Object.values(M).map(m=>({t:m.n,v:m.v}));
 return head('Ejercicio · en equipo','La elección del modelo depende de cinco variables.',true)+
 `<div class="row">${timer('e6',420)}${revBtn()}<span class="note">Analiza en equipo y levanta tu tarjeta de color para cada caso.</span></div>
 <div class="row">${['requerimientos claros','tamaño y riesgo','participación del cliente','plazo','experiencia del equipo'].map(t=>`<span class="chip">${t}</span>`).join('')}</div>
 <div class="grid g2">
 <div class="card">${quiz('c6a','(a) Sistema de nómina con reglas fijas.',opts,0,'Los requerimientos son claros y estables, así que conviene planificar todo antes de construir.')}</div>
 <div class="card">${quiz('c6b','(b) App nueva con un cliente que no sabe qué quiere.',opts,1,'Una maqueta aclara las dudas antes de gastar presupuesto.')}</div>
 <div class="card">${quiz('c6c','(c) Control de vuelo con riesgos altos.',opts,3,'Con riesgo alto se revisan los riesgos en cada vuelta antes de avanzar.')}</div>
 <div class="card">${quiz('c6d','(d) Tienda en línea que debe empezar a vender ya y sumar funciones después.',opts,2,'Conviene entregar algo útil pronto y agregar partes en cada entrega.')}</div></div>`});

// 8
add('Modernos','Proceso Unificado',(i)=>{
 const s=S(i);const k=s.k??0;const p=s.p??1;
 const F=[['Inicio','Viabilidad y presupuesto','Alcance acordado con el cliente y objetivos claros del proyecto.',['Identificar los casos de uso principales (ej. «registrar préstamo»).','Estimar costo, tiempo y riesgos.','Decidir si el proyecto vale la pena.']],
 ['Elaboración','Planos y arquitectura base','La arquitectura base queda definida y probada.',['Definir la arquitectura base: pantallas, lógica y base de datos.','Detallar la mayoría de los requerimientos.','Probar la arquitectura con un caso de uso completo.']],
 ['Construcción','Levantar y programar el sistema','El sistema funciona con sus funciones principales.',['Programar el resto de los casos de uso, ciclo por ciclo.','Probar cada entrega.','Integrar las partes.']],
 ['Transición','Entregar las llaves, capacitar y corregir','El producto se libera y los usuarios aprenden a usarlo.',['Probar con usuarios reales.','Capacitar y corregir errores.','Entregar la versión final.']]];
 const R=[['Dirigido por casos de uso','Cada función se describe como algo que un usuario hace con el sistema. Ej.: «registrar un préstamo». Los casos de uso guían todo el trabajo.'],['Centrado en la arquitectura','La arquitectura es la estructura del sistema: sus partes y cómo se conectan. Ej.: tres capas, pantallas (interfaz), lógica del negocio y base de datos.'],['Iterativo e incremental','Se trabaja en ciclos cortos. Cada ciclo entrega una parte del sistema que ya funciona, y se mejora en el siguiente.']];
 const f=F[k];
 return head('Enfoques modernos','El Proceso Unificado construye software como se levanta un edificio.',true)+
 `<div class="grid g2"><div class="floors">${F.map((x,n)=>`<button class="floor ${n===k?'on':''}" data-a="fl" data-i="${n}"><b>${x[0]}</b><span>${x[1]}</span></button>`).join('')}</div>
 <div class="card"><div class="lbl">Fase ${f[0]} · hito</div><h3>${f[2]}</h3><div class="lbl">Qué se hace</div><ul class="ex">${f[3].map(t=>`<li>${t}</li>`).join('')}</ul></div></div>
 <div class="lbl">Tres rasgos del Proceso Unificado · toca uno</div>
 <div class="found">${R.map((r,n)=>`<button class="${n===p?'on':''}" data-a="pu" data-i="${n}">${r[0]}</button>`).join('')}</div>
 <div class="fb ok">${R[p][1]}</div>
 <p class="note">En todas las fases se hace un poco de todo; cambia el énfasis. Aportes: Jacobson, Booch y Rumbaugh crearon el Proceso Unificado y UML.</p>`},
 (a,e,i)=>{if(a==='fl'){S(i).k=+e.dataset.i;return 1}if(a==='pu'){S(i).p=+e.dataset.i;return 1}});

// 9
add('Modernos','Ejercicio: fases del Proceso Unificado',(i)=>{
 const ph=['Inicio','Elaboración','Construcción','Transición'];
 const A=[['Definir el alcance con el cliente',0],['Construir las funciones principales',2],['Capacitar a los usuarios y liberar',3],['Establecer la arquitectura base',1]];
 return head('Ejercicio · 3 min','¿En qué fase del Proceso Unificado va cada actividad?',true)+
 `<div class="row">${timer('e9',180)}${revBtn()}</div><div class="grid g2">${A.map((x,n)=>`<div class="card">${quiz('a9'+n,x[0],ph,x[1],'Esa actividad es el centro de la fase '+ph[x[1]]+'.')}</div>`).join('')}</div>`});

// 10
add('Modernos','Booch y Meyer',(i)=>{
 const s=S(i);const k=s.k??0;const C=['Especificación','Diseño','Implementación','Verificación','Generalización'];
 return head('Dos aportes al enfoque orientado a objetos','Booch y Meyer')+
 `<div class="grid g2"><div class="card m" style="--m:var(--c-usdp)">${SV.cloud}<h3>Booch</h3><div class="dl"><div>Método de análisis y diseño orientado a objetos.</div><div>Clases dibujadas como nubes.</div><div>Junto a Rumbaugh y Jacobson dio origen a UML.</div></div></div>
 <div class="card m" style="--m:var(--c-usdp)">${SV.clus}<h3>Meyer</h3><div class="dl"><div>El sistema se divide en clústeres (grupos de clases).</div><div>Cada uno tiene un mini ciclo: especificación, diseño, implementación y verificación.</div><div>Paso final: generalización para reutilizar.</div></div></div></div>
 <div class="card"><div class="lbl">Mini ciclo de un clúster · toca un paso</div><div class="row">${C.map((c,n)=>`<button class="chip ${n===k?'on':''}" data-a="cl" data-i="${n}">${n+1}. ${c}</button>`).join('')}</div>
 <p>${['Se define qué debe hacer el grupo de clases.','Se decide cómo se organizan las clases.','Se programa el clúster.','Se comprueba que cumple lo especificado.','Se extrae lo reutilizable para otros proyectos.'][k]}</p></div>`},
 (a,e,i)=>{if(a==='cl'){S(i).k=+e.dataset.i;return 1}});

// 11
add('Modernos','Enfoque Ágil',(i)=>{
 const s=S(i);s.g=s.g||[0,0,0,0];
 const P=[['Personas y su interacción','Procesos y herramientas'],['Software funcionando','Documentación extensa'],['Colaboración con el cliente','Negociación de un contrato'],['Respuesta ante el cambio','Seguir un plan']];
 return head('Manifiesto Ágil · 2001','El enfoque Ágil valora la adaptación por encima de la rigidez.',true)+
 `<p class="lead">Toca cada balanza para pesar qué valora más el enfoque Ágil.</p>
 <div class="grid">${P.map((p,n)=>`<button class="bal ${s.g[n]?'go':''}" data-a="bal" data-i="${n}"><span class="l">${p[0]}</span><span class="beam ${s.g[n]?'go':''}"><i></i><u></u></span><span class="r">${p[1]}</span></button>`).join('')}</div>
 <div class="card"><div class="lbl">Lo que dice el Manifiesto</div>${(()=>{const FR=['Individuos e interacciones sobre procesos y herramientas.','Software funcionando sobre documentación extensa.','Colaboración con el cliente sobre negociación contractual.','Respuesta ante el cambio sobre seguir un plan.'];const on=FR.filter((f,n)=>s.g[n]);return on.length?on.map(f=>`<div style="font-weight:700;font-size:18px">${f}</div>`).join(''):'<span class="note">Toca una balanza para ver la frase completa.</span>'})()}</div>
 <p class="note">Los elementos de la derecha también tienen valor, solo pesan menos.</p>`},
 (a,e,i)=>{if(a==='bal'){const s=S(i);s.g[+e.dataset.i]^=1;return 1}});

// 12
add('Modernos','Scrum',(i)=>{
 const s=S(i);const k=s.k??0;
 const F=[['Product Backlog','La lista de todo lo que el cliente quiere, ordenada por prioridad. La cuida el Product Owner.'],['Planificación del sprint','El equipo elige qué parte de la lista va a construir en este ciclo.'],['Sprint Backlog','Las tareas elegidas para el sprint.'],['Sprint','De 1 a 4 semanas de trabajo, con una reunión diaria corta para coordinarse.'],['Revisión con el cliente','Se muestra lo construido y se recibe opinión.'],['Retrospectiva','El equipo revisa cómo trabajó y qué va a mejorar. Luego vuelve a empezar.']];
 const pos=n=>{const a=(-90+n*60)*Math.PI/180;return [110+78*Math.cos(a),110+78*Math.sin(a)]};
 const ring=`<svg viewBox="0 0 220 220" class="ring" role="group" aria-label="Ciclo de Scrum"><circle cx="110" cy="110" r="78" fill="none" stroke="var(--line)" stroke-width="4"/><circle cx="110" cy="110" r="78" fill="none" stroke="var(--c-agil)" stroke-width="4" stroke-dasharray="6 9" class="spin"/>
 ${F.map((f,n)=>{const [x,y]=pos(n);return `<g data-a="fw" data-i="${n}" style="cursor:pointer" tabindex="0" role="button" aria-label="${f[0]}"><circle cx="${x}" cy="${y}" r="19" fill="${n===k?'var(--c-agil)':'var(--panel)'}" stroke="${n===k?'var(--ink)':'var(--line)'}" stroke-width="3"/><text x="${x}" y="${y+5}" text-anchor="middle" font-size="15" font-weight="800" fill="${n===k?'#1B1600':'var(--ink)'}">${n+1}</text></g>`}).join('')}
 <text x="110" y="106" text-anchor="middle" font-size="14" font-weight="800" fill="var(--ink)">Sprint</text><text x="110" y="124" text-anchor="middle" font-size="11" fill="var(--muted)">1 a 4 semanas</text>
 <circle r="5" fill="var(--ink)"><animateMotion dur="9s" repeatCount="indefinite" path="M110 32A78 78 0 1 1 109.9 32Z"/></circle></svg>`;
 return head('Enfoque Ágil','Scrum organiza el trabajo en roles claros y ciclos cortos.',true)+
 `<div class="grid g3">
 <div class="card m" style="--m:var(--c-agil)"><h3>Product Owner</h3><p>Representa al cliente, es dueño de la lista y decide qué va primero.</p></div>
 <div class="card m" style="--m:var(--c-agil)"><h3>Scrum Master</h3><p>Ayuda al equipo y quita obstáculos. No es el jefe.</p></div>
 <div class="card m" style="--m:var(--c-agil)"><h3>Developers</h3><p>Construyen el producto.</p></div></div>
 <div class="grid g2" style="align-items:center"><div class="card">${ring}</div>
 <div class="card"><div class="lbl">Paso ${k+1} de 6</div><h3>${F[k][0]}</h3><p>${F[k][1]}</p><div class="row"><button class="btn alt" data-a="fwp">← Anterior</button><button class="btn" data-a="fwn">Siguiente →</button></div></div></div>
 <p class="note">Analogía: un equipo deportivo que juega partidos cortos, revisa qué pasó y ajusta la jugada.</p>`},
 (a,e,i)=>{const s=S(i);if(a==='fw'){s.k=+e.dataset.i;return 1}if(a==='fwn'){s.k=((s.k??0)+1)%6;return 1}if(a==='fwp'){s.k=((s.k??0)+5)%6;return 1}});

// 13
add('Modernos','Comparación de enfoques',(i)=>{
 const s=S(i);const f=s.f;
 const R=[['Cascada','--c-casc','Baja, única final','Muy rígido','Muy alta','Al inicio y al final'],['USDP','--c-usdp','Moderada, en fases','Estructurado, controlado','Alta, detallada','En cada iteración'],['Ágil / Scrum','--c-agil','Muy alta, continua','Adaptable, bienvenida','La necesaria','Continua']];
 return head('Comparación','Cada enfoque responde distinto al cambio y a la entrega.',true)+
 `<p class="lead">Toca una fila para enfocarla.</p><div class="tw"><table><thead><tr><th>Enfoque</th><th>Frecuencia de entrega</th><th>Manejo de cambios</th><th>Volumen de documentación</th><th>Participación del cliente</th></tr></thead><tbody>
 ${R.map(r=>`<tr class="rowm ${f&&f!==r[0]?'dim':''}" style="--m:var(${r[1]})" data-a="foc" data-k="${r[0]}"><td>${r[0]}</td><td>${r[2]}</td><td>${r[3]}</td><td>${r[4]}</td><td>${r[5]}</td></tr>`).join('')}</tbody></table></div>`},
 (a,e,i)=>{if(a==='foc'){const s=S(i);s.f=s.f===e.dataset.k?null:e.dataset.k;return 1}});

// 14
add('Modernos','Verdadero o falso',(i)=>head('Ejercicio · 3 min','Verdadero o falso')+
 `<div class="row">${timer('e14',180)}${revBtn()}</div><div class="grid g2">
 ${vf('v1','Ágil significa no documentar.',false,'Ágil documenta lo necesario, ni más ni menos.')}
 ${vf('v2','El Scrum Master es el jefe del equipo.',false,'Ayuda al equipo y quita obstáculos; no manda.')}
 ${vf('v3','Un sprint tiene duración fija.',true,'Es un ciclo de tiempo fijo, de 1 a 4 semanas.')}
 ${vf('v4','Scrum es un modelo con etapas fijas, como la cascada.',false,'Scrum trabaja en ciclos cortos que se repiten y se ajustan.')}</div>`);

// 15
add('Práctica','Preguntas abiertas y cerradas',(i)=>{
 const s=S(i);s.o=s.o||{};
 const T=[{k:'a',n:'Pregunta abierta',c:'--c-casc',def:'Invita a explicar con palabras propias.',st:'¿Cómo…? ¿Qué…? ¿Por qué…? Cuéntame…',ex:['¿Cómo registran hoy los pedidos?','¿Qué es lo más difícil de su trabajo?','¿Qué esperan del nuevo sistema?'],ven:'Descubres cosas que no esperabas.',cui:'Las respuestas son largas y toman tiempo.',ans:'«Los anoto en un cuaderno, pero a veces se me olvidan y los clientes me llaman a reclamar.»',gain:'Resultado: datos nuevos, con contexto.'},
 {k:'c',n:'Pregunta cerrada',c:'--c-proto',def:'Se responde con Sí, No o un dato corto.',st:'¿Cuántos…? ¿Cuándo…? ¿Es…? ¿Tienen…?',ex:['¿Cuántos pedidos reciben por día?','¿Necesitan imprimir facturas?','¿Quién aprueba los descuentos?'],ven:'Es rápida y fácil de medir.',cui:'Solo confirma lo que ya imaginabas.',ans:'«Unos veinte.»',gain:'Resultado: un dato exacto que se puede comprobar.'}];
 const F=[['--c-casc','1 · Abierta amplia','¿Cómo registran hoy los pedidos?','100%'],['--c-esp','2 · Abierta que profundiza','¿Qué pasa cuando se les olvida uno?','100%'],['--c-proto','3 · Cerrada que mide','¿Cuántos se les olvidan por semana?','100%']];
 return head('Entrevistar bien','Dos tipos de pregunta',true)+
 `<div class="grid g3">${T.map(t=>`<div class="card m" style="--m:var(${t.c})"><div class="lbl">${t.n}</div><h3>${t.def}</h3>
 <div class="dl"><div><b>Suele empezar con:</b> ${t.st}</div><div><b>Ejemplos:</b></div></div><ul class="ex">${t.ex.map(x=>`<li>${x}</li>`).join('')}</ul>
 <div class="dl"><div><b>Ventaja:</b> ${t.ven}</div><div><b>Cuidado:</b> ${t.cui}</div></div>
 <div class="row"><button class="btn alt" data-a="ask" data-k="${t.k}">${s.o[t.k]?'Ocultar respuesta':'¿Qué responde el cliente?'}</button></div></div>`).join('')}
 <div class="card"><div class="lbl">Así se combinan · ejemplo panadería</div>
 <div class="funnel">${F.map(f=>`<div style="--m:var(${f[0]});width:${f[3]}"><b>${f[1]}</b>${f[2]}</div>`).join('')}</div>
 <p class="note" style="margin:0"><b>Regla de oro:</b> primero abiertas para descubrir, después cerradas para confirmar y medir.</p>
 ${T.map(t=>`<div class="fb ok ${s.o[t.k]?'':'rsvoff'}"><b>${t.k==='a'?'Abierta':'Cerrada'}:</b> ${t.ans}</div>`).join('')}</div></div>`},
 (a,e,i)=>{if(a==='ask'){const s=S(i);s.o[e.dataset.k]=!s.o[e.dataset.k];return 1}});

// 16
add('Práctica','Práctica: abierta o cerrada',(i)=>{
 const s=S(i);
 const Q=[['¿Cómo se enteran hoy de que un libro fue devuelto?',0,'Hay que explicar: abierta.'],['¿Cuántos estudiantes usan la biblioteca por día?',1,'Se responde con un número: cerrada.'],['¿Qué te quita más tiempo cuando anotas en el cuaderno?',0,'Invita a contar: abierta.'],['¿Tienen internet en el local?',1,'Se responde Sí o No: cerrada.']];
 const rv=st.teacher&&st.rev[cur];
 const row=(n,q)=>{const key='oc'+n,a=st.ans[key],done=a!==undefined,show=done&&(!st.teacher||rv);
  const b=['Abierta','Cerrada'].map((t,k)=>{let c='opt';if(show||rv){if(k===q[1])c+=' ok';else if(show&&k===a)c+=' bad'}else if(done&&k===a)c+=' sel';return `<button class="${c}" data-a="ans" data-k="${key}" data-i="${k}">${t}</button>`}).join('');
  return `<div class="oq"><div class="t">${n+1}. ${q[0]}</div><div class="seg">${b}</div><div class="fbs" style="visibility:${show||rv?'visible':'hidden'}">${show?(a===q[1]?'✓ Correcto. ':'✗ Casi. '):''}${q[2]}</div></div>`};
 return head('Práctica · 4 min','¿Abierta o cerrada?',true,timer('e16',240)+revBtn())+
 `
 <div class="grid g2 split"><div class="stack">${howto(['Lee cada pregunta de la derecha.','Si se responde con <b>Sí, No o un número</b>, es cerrada. Si hay que explicar, es abierta.','Toca tu respuesta.','Abajo, elige la mejor versión abierta de la pregunta.'],'aciertas las cuatro y la de abajo.')}
 <div class="card"><div class="lbl">Ahora tú · elige la mejor pregunta abierta</div><div style="font-weight:600">Para cambiar «¿Usan cuaderno para anotar los pedidos?»</div>
 ${pick('oc9',['«¿Cómo anotan hoy los pedidos?»','«¿Usan cuaderno o computadora?»','«¿Verdad que anotan en un cuaderno?»'],0,'La abierta pide explicar. La segunda se responde con una palabra y la tercera induce la respuesta.')}</div></div>
 <div class="card"><div class="lbl">Clasifica cada pregunta</div>${Q.map((q,n)=>row(n,q)).join('')}</div></div>`},
 (a,e,i)=>{const s=S(i);if(a==='rw'){s.w=e.value;return 0}if(a==='rwx'){s.x=!s.x;return 1}});

// 17
add('Práctica','Errores al preguntar',(i)=>{
 const E=[['1','Le pones la respuesta en la boca','Pregunta inductora','¿Verdad que lo quieren fácil de usar?','El cliente solo dice «sí» para quedar bien. No aprendes nada.','¿Qué necesitan que sea fácil?'],
 ['2','Preguntas dos cosas a la vez','Pregunta doble','¿Qué quiere y para cuándo?','El cliente contesta solo una y la otra se pierde.','Primero: ¿qué necesitas? Después: ¿para cuándo?'],
 ['3','Hablas en idioma técnico','Pregunta con jerga','¿Necesitan una API con autenticación OAuth?','El cliente no entiende y dice «sí» por pena.','¿Quieren que otros programas se conecten al sistema de forma segura?']];
 const C=[['q17a','«¿Necesitan reportes y cuántos usuarios habrá?»',1,'Tiene dos preguntas en una: reportes y usuarios.'],['q17b','«¿Verdad que el sistema debe ser muy rápido?»',0,'Ya trae la respuesta dentro: «verdad que…».'],['q17c','«¿Usarán una base de datos relacional con ORM?»',2,'Palabras técnicas que el cliente no maneja.']];
 const o=['Error 1','Error 2','Error 3'];
 return head('Entrevistar bien','Tres formas de preguntar mal',true)+
 `<div class="grid g3">${E.map(e=>`<div class="card"><div class="lbl">Error ${e[0]}</div><h3>${e[1]}</h3><div class="fb bad"><b>Mal:</b> ${e[3]}</div><p class="note" style="margin:0">¿Por qué falla? ${e[4]}</p><div class="fb ok"><b>Bien:</b> ${e[5]}</div></div>`).join('')}</div>
 <div class="card"><div class="row" style="justify-content:space-between"><span class="lbl">Ahora tú · ¿qué error tiene cada pregunta? Error 1, 2 o 3</span>${revBtn()}</div>
 <div class="grid g3">${C.map(c=>quiz(c[0],c[1],o,c[2],c[3])).join('')}</div></div>`});

// 16
const CARDS=[['Panadería','Anotas los pedidos en un cuaderno y los clientes llaman para encargar tortas. A veces se olvida un pedido. Quieres saber cuánto pan hacer cada día. Lo usarían tú y un empleado.'],['Escuela','Las notas están en papel y los representantes preguntan por WhatsApp. Hay unos 300 estudiantes y 12 docentes. Quieres que cada docente cargue sus propias notas.'],['Taller mecánico','Las órdenes de servicio están en hojas sueltas. No sabes qué carro está listo. Quieres avisar al cliente cuando termine. Trabajan 5 mecánicos.']];
// 17
const VAGUE=['rápido','rápida','rápidos','rápidas','fácil','fáciles','amigable','amigables','moderno','moderna','bonito','bonita','seguro','segura','eficiente','flexible','intuitivo','intuitiva','simple','sencillo','potente','bueno','buena','mejor','cómodo','cómoda','ágil','robusto','completo','óptimo','cuando lo necesitemos','lo antes posible','user friendly'];
const VRE=new RegExp('(?<![\\p{L}])('+VAGUE.sort((a,b)=>b.length-a.length).join('|')+')(?![\\p{L}])','giu');
function detect(txt){const found=new Set();const html=esc(txt).replace(VRE,m=>{found.add(m.toLowerCase());return `<mark>${m}</mark>`}).replace(/\n/g,'<br>');return{html,found:[...found]}}
const FV=[
 ['El sistema debe ser rápido, fácil de usar y moderno.',['rápido','fácil','moderno'],'Cada una pide una pregunta: ¿qué tan rápido? ¿fácil para quién y en cuántos pasos? ¿qué significa moderno?'],
 ['La aplicación debe ser segura y estar disponible cuando se necesite.',['segura','necesite'],'¿Segura contra qué? ¿Cuándo exactamente se necesita? Hay que poner un criterio.'],
 ['El reporte debe cargar en menos de 3 segundos y mostrar las ventas del mes.',[],'Esta frase está bien: tiene un número y dice qué muestra.']];
add('Práctica','Requerimiento claro',(i)=>{
 const s=S(i);const f=s.f??0;const v=s.v??0;s.tp=s.tp||{};s.cl=s.cl||{};const F=FV[v];const tp=s.tp[v]||{};
 const P=[['Quién','Como bibliotecario,','Es la persona que usa el sistema. Así sabes para quién lo construyes.','--c-casc'],['Qué y cuánto','quiero registrar una devolución en menos de 30 segundos,','Qué hace el sistema y con qué medida. Un número se puede comprobar.','--c-proto'],['Para qué','para atender la fila sin demora.','El beneficio. Sirve para decidir qué va primero.','--c-incr']];
 const V=[['rápido','carga en menos de 3 segundos'],['fácil','se aprende en 10 minutos sin ayuda'],['moderno','tiene el mismo diseño en celular y computadora'],['seguro','pide usuario y clave para entrar']];
 const words=F[0].split(' ');const isV=w=>F[1].includes(w.replace(/[.,;]/g,'').toLowerCase());
 const found=words.filter((w,n)=>tp[n]&&isV(w)).length;const wrong=words.filter((w,n)=>tp[n]&&!isV(w)).length;
 const done=F[1].length?found===F[1].length:!!s.cl[v];
 return head('Escribir requerimientos','Un requerimiento claro se puede comprobar.',true)+
 `<div class="card"><div class="lbl">Una frase, tres partes · toca cada parte</div>
 <div class="sent">${P.map((p,n)=>`<button class="${n===f?'on':''}" style="--m:var(${p[3]})" data-a="pf" data-i="${n}">${p[1]}</button>`).join('')}</div>
 <div class="fb ok"><b>${P[f][0]}:</b> ${P[f][2]}</div></div>
 <div class="grid g2" style="align-items:stretch">
 <div class="card"><div class="lbl">Cambia la palabra vaga por algo medible</div><div class="vg">${V.map(x=>`<div><b>${x[0]}</b><span class="ar">→</span><i>${x[1]}</i></div>`).join('')}</div></div>
 <div class="card"><div class="row" style="justify-content:space-between"><span class="lbl">Caza palabras vagas · toca las vagas</span><span class="row">${FV.map((_,n)=>`<button class="chip ${n===v?'on':''}" data-a="vk" data-i="${n}" aria-label="Frase ${n+1}">${n+1}</button>`).join('')}</span></div>
 <div class="tkrow">${words.map((w,n)=>`<button class="tk ${tp[n]?(isV(w)?'ok':'bad'):''}" data-a="vt" data-i="${n}">${w}</button>`).join('')}</div>
 ${F[1].length?'':`<div><button class="btn alt" data-a="vc">${s.cl[v]?'✓ Sin palabras vagas':'No tiene palabras vagas'}</button></div>`}
 <div class="fb ${done?'ok':(wrong?'bad':'ok')}">${done?'✓ '+F[2]:(F[1].length?`Encontraste ${found} de ${F[1].length}.${wrong?' Esa palabra sí se puede medir.':' Toca las palabras que no se pueden medir.'}`:'¿Tiene palabras vagas? Toca el botón si crees que no.')}</div></div></div>`},
 (a,e,i)=>{const s=S(i);if(a==='pf'){s.f=+e.dataset.i;return 1}if(a==='vk'){s.v=+e.dataset.i;return 1}
  if(a==='vt'){const v=s.v??0;s.tp=s.tp||{};const t=s.tp[v]=s.tp[v]||{};const n=+e.dataset.i;t[n]=!t[n];return 1}
  if(a==='vc'){s.cl=s.cl||{};const v=s.v??0;s.cl[v]=!s.cl[v];return 1}});

// 19
add('Práctica','Ejercicio: frases vagas',(i)=>{
 const s=S(i);s.h=s.h||{};const k=s.k??0;
 const P=[['Quiero que sea fácil de usar.','¿Quién lo usa? ¿Qué debe poder hacer sin ayuda? ¿En cuántos pasos o minutos?',['«Que tenga un diseño bonito.»','«Un bibliotecario nuevo registra un préstamo en máximo 3 pasos, sin capacitación.»','«Que se vea muy sencillo.»'],1,'Tiene quién, qué y un número: se puede comprobar.'],
 ['Quiero saber qué libros están prestados.','¿Quién necesita saberlo? ¿Qué datos debe ver? ¿Para qué?',['«El sistema debe mostrar información de los libros.»','«Como bibliotecario, quiero ver la lista de libros prestados con el nombre del lector y la fecha de entrega, para saber quién tiene cada libro.»','«El sistema debe tener un buen control de libros.»'],1,'Dice quién, qué datos y para qué.'],
 ['Tiene que ser rápido al devolver un libro.','¿Qué tan rápido? ¿Cuánto tiempo máximo?',['«Registrar una devolución toma menos de 30 segundos.»','«Debe ser lo más rápido posible.»','«Debe ser veloz al devolver.»'],0,'Tiene un tiempo máximo. «Lo más rápido posible» no se puede comprobar.'],
 ['Tiene que funcionar cuando lo necesitemos.','¿Cuándo exactamente? ¿Cuánta caída se acepta?',['«Debe funcionar la mayor parte del tiempo.»','«Debe funcionar casi siempre.»','«Disponible de lunes a sábado, de 7:00 a 19:00, con máximo 1 hora de caída al mes.»'],2,'Dice cuándo y cuánta caída se acepta.']];
 const p=P[k];
 return head('Ejercicio · 5 min','De frase vaga a requerimiento medible',true,timer('e18b',300))+
 `<div class="card"><div class="lbl">Ejemplo resuelto · así se hace</div><div class="flow"><div class="bad"><b>1. El cliente dice</b>«Quiero que sea rápido.»</div><div class="ar">→</div><div><b>2. Tú preguntas</b>«¿Qué es rápido? ¿Cuánto tiempo?»</div><div class="ar">→</div><div class="ok"><b>3. Lo escribes con un número</b>«La pantalla de inicio carga en menos de 3 segundos.»</div></div></div>
 <div class="card"><div class="row" style="justify-content:space-between"><span class="lbl">Ahora tú · frase ${k+1} de 4</span><span class="row">${P.map((_,n)=>`<button class="chip ${n===k?'on':''}" data-a="fk" data-i="${n}" aria-label="Frase ${n+1}">${n+1}</button>`).join('')}<button class="btn" data-a="fn" ${k===3?'disabled':''}>Siguiente →</button></span></div>
 <div class="grid g2 split"><div class="stack"><div class="q-big" style="font-size:clamp(22px,2.6vw,30px);line-height:1.15">«${p[0]}»</div>
 <div class="lbl">Elige la versión que se puede comprobar</div>
 <div><button class="btn alt" data-a="hint">${s.h[k]?'Ocultar pista':'Necesito una pista'}</button></div>
 <div class="fb ok ${s.h[k]?'':'rsvoff'}"><b>Pista:</b> ${p[1]}</div></div>
 ${pick('fv'+k,p[2],p[3],p[4])}</div></div>`},
 (a,e,i)=>{const s=S(i);if(a==='hint'){const k=s.k??0;s.h[k]=!s.h[k];return 1}
  if(a==='fk'){s.k=+e.dataset.i;return 1}if(a==='fn'){s.k=Math.min(3,(s.k??0)+1);return 1}});

const TREE={
 n0:['¿Los requerimientos están claros y estables?','n1','n4'],
 n1:['¿El riesgo es alto o el proyecto es muy grande?','r_esp','n2'],
 n2:['¿Hay que entregar algo útil pronto?','r_incr','r_casc'],
 n4:['¿El cliente puede participar siempre y el equipo trabaja en ciclos cortos?','r_scrum','r_proto']};
const RES={r_casc:['casc','Cascada','Planifica todo y luego construye. Los requerimientos estables hacen que el orden y la documentación valgan la pena.'],
 r_incr:['incr','Incremental','Entrega el sistema por partes, empezando por lo que ya da valor.'],
 r_esp:['esp','Espiral','Revisa los riesgos en cada vuelta antes de avanzar. Si el equipo es grande, mira también el Proceso Unificado.'],
 r_proto:['proto','Prototipo','Muestra una maqueta para aclarar lo que el cliente aún no sabe decir, antes de gastar presupuesto.'],
 r_scrum:['agil','Ágil / Scrum','Trabaja en sprints cortos con el cliente cerca, y ajusta en cada revisión.']};
const CASOS=[
 ['Sistema de nómina de la universidad','Las reglas de pago están escritas en la ley y casi no cambian. No hay apuro: se entrega cuando esté listo.',[1,0,0],'Los requerimientos son estables y no hay urgencia: conviene planificar todo y documentarlo.'],
 ['App para una panadería','El dueño quiere «algo para los pedidos», pero no sabe cómo debe verse ni qué debe hacer.',[0,0],'Los requerimientos no están claros: una maqueta ayuda al dueño a descubrir lo que quiere.'],
 ['Tienda en línea de ropa','Se sabe qué se necesita, pero hay que empezar a vender ya y sumar funciones después.',[1,0,1],'Hay que entregar valor pronto: primero el catálogo y el pago, luego lo demás.'],
 ['Control de vuelo de un dron','Un fallo puede causar un accidente. Hay tecnología nueva y muchos riesgos por revisar.',[1,1],'El riesgo es alto: en cada vuelta se revisan los riesgos antes de avanzar.'],
 ['Startup con el cliente en la oficina','El cliente cambia sus ideas cada semana y puede revisar avances todos los días.',[0,1],'El cliente está cerca y los cambios son constantes: sprints cortos con revisión.'],
 ['Sistema de un banco con miles de usuarios','Proyecto muy grande, con equipos grandes y mucho riesgo. Los requerimientos principales están definidos.',[1,1],'Es grande y riesgoso: Espiral, o el Proceso Unificado si el equipo es numeroso.'],
 ['Inscripciones de una escuela','Se sabe cómo inscribir. Las clases empiezan en un mes y algo debe funcionar para entonces.',[1,0,1],'Hay una fecha límite: se entrega primero la inscripción básica y después los reportes.'],
 ['Rediseño de la web del colegio','El director dice «que se vea moderna», pero no puede explicar cómo.',[0,0],'No sabe decir qué quiere: se le muestran maquetas para que reaccione.'],
 ['App para un equipo de 5 personas','El cliente puede reunirse cada dos semanas y el equipo prefiere ciclos cortos.',[0,1],'Ciclos cortos con el cliente cerca: Scrum, con sprints de dos semanas.'],
 ['Control de una máquina industrial','Hay normas fijas, se documenta todo y no se acepta ningún cambio a mitad de camino.',[1,0,0],'Todo está definido y no cambia: planificar y construir en orden.']];
add('Práctica','¿Qué modelo elijo?',(i)=>{
 const s=S(i);s.n=s.n||'n0';s.h=s.h||[];
 const res=RES[s.n];const cs=s.c!=null?CASOS[s.c]:null;
 const crumbs=s.h.map(h=>`<span class="chip">${h[0]} → <b>${h[1]?'Sí':'No'}</b></span>`).join('');
 let body;
 if(res){const col=res[0]==='agil'?'--c-agil':M[res[0]].v;
  body=`<div class="card res ${res[0]==='agil'?'y':''}" style="--m:var(${col})"><div class="lbl">Te conviene</div><div class="q-big">${res[1]}</div><p style="font-size:17px;margin:0">${cs?cs[3]:res[2]}</p><div class="row"><button class="btn" style="background:#fff;color:#0B0B10" data-a="dreset">Probar otro caso</button></div></div>`}
 else{const q=TREE[s.n];body=`<div class="card"><div class="lbl">Pregunta ${s.h.length+1}</div><div class="q-big">${q[0]}</div><div class="big"><button data-a="dq" data-v="1">Sí</button><button data-a="dq" data-v="0">No</button></div></div>`}
 return head('Resumen de la clase','¿Qué modelo elijo?',true)+
 `<div class="grid g2 split2"><div class="stack">
 <div class="card"><div class="lbl">${cs?'Caso '+(s.c+1):'Tu proyecto'}</div>${cs?`<h3>${cs[0]}</h3><p style="margin:0">${cs[1]}</p>`:'<p style="margin:0">Elige un caso de la derecha, o piensa en tu propio proyecto y responde Sí o No. Antes de tocar un caso, pide al grupo que adivine el modelo.</p>'}</div>
 ${s.h.length?`<div class="row">${crumbs}</div>`:''}${body}</div>
 <div class="card"><div class="lbl">Casos para probar con el grupo</div><div class="cases">${CASOS.map((c,n)=>`<button class="${s.c===n?'on':''}" data-a="dcase" data-i="${n}"><b>${n+1}</b>${c[0]}</button>`).join('')}</div>
 <p class="note" style="margin:0">Es una guía, no una regla. El Proceso Unificado se considera cuando el proyecto y el equipo son grandes.</p></div></div>`},
 (a,e,i)=>{const s=S(i);if(a==='dq'){const q=TREE[s.n];const yes=e.dataset.v==='1';s.h.push([q[0].replace(/^¿|\?$/g,''),yes]);s.n=yes?q[1]:q[2];return 1}
  if(a==='dreset'){s.n='n0';s.h=[];s.c=null;return 1}
  if(a==='dcase'){const k=+e.dataset.i;s.c=k;s.n='n0';s.h=[];for(const v of CASOS[k][2]){const q=TREE[s.n];s.h.push([q[0].replace(/^¿|\?$/g,''),!!v]);s.n=v?q[1]:q[2]}return 1}});

const EJ=[
 ['Sistema de nómina','cascada','claros y estables','participa poco','bajo','Las reglas no cambian y no hay apuro, así que conviene planificar todo y documentar.'],
 ['App para una panadería','prototipo','poco claros','participa en cada ciclo','medio','El dueño no sabe qué quiere. Una maqueta le permite verlo y corregirlo antes de programar.'],
 ['Tienda en línea','incremental','claros y estables','participa en cada ciclo','bajo','Hay que vender pronto. Se entrega primero lo básico y después se agregan funciones.'],
 ['Control de un dron','espiral','claros y estables','participa poco','alto','Un fallo es muy costoso. En cada vuelta se revisan los riesgos antes de seguir.'],
 ['Startup con cambios semanales','Scrum','cambiantes','participa en cada ciclo','medio','El cliente está cerca y cambia de idea. Los sprints cortos permiten ajustar cada semana.'],
 ['Sistema de un banco','USDP','claros y estables','participa poco','alto','Es un proyecto grande con muchos roles. Se organiza por fases y se construye una arquitectura sólida.']];
add('Práctica','Justifica tus decisiones',(i)=>{
 const s=S(i);const sel=(k,o)=>`<select id="j${k}" data-a="jf" data-k="${k}" aria-label="${({m:'Modelo elegido',r:'Cómo son los requerimientos',c:'Participación del cliente',k:'Nivel de riesgo'})[k]}"><option value="">elige</option>${o.map(x=>`<option ${s[k]===x?'selected':''}>${x}</option>`).join('')}</select>`;
 const ok=s.m&&s.r&&s.c&&s.k;const ej=s.e!=null?EJ[s.e]:null;
 return head('Cierre de la práctica','Justifica tus decisiones con base en el contexto y el riesgo.',true)+
 `<div class="grid g2 split"><div class="stack">${howto(['Elige un proyecto o carga un ejemplo.','Completa la frase con los menús.','Léela en voz alta a tu pareja.','Tu pareja responde: «¿Estoy de acuerdo? ¿Por qué?»'],'tu pareja entiende tu razón sin que expliques más.')}
 <div class="card"><div class="lbl">Guía rápida</div><div class="dl"><div>Requerimientos claros y estables → <b>Cascada</b></div><div>Requerimientos poco claros → <b>Prototipo</b></div><div>Entregar algo útil pronto → <b>Incremental</b></div><div>Riesgo alto → <b>Espiral</b></div><div>Proyecto grande → <b>USDP</b></div><div>Cliente cerca y ciclos cortos → <b>Scrum</b></div></div></div></div>
 <div class="stack"><div class="card"><div class="lbl">Cargar un ejemplo</div><div class="exr">${EJ.map((x,n)=>`<button class="chip ${s.e===n?'on':''}" data-a="jex" data-i="${n}">${x[0]}</button>`).join('')}<button class="chip" data-a="jclr">Limpiar</button></div></div>
 <div class="card"><p class="fill" style="margin:0">Elegimos el modelo ${sel('m',['cascada','prototipo','incremental','espiral','USDP','Scrum'])} porque los requerimientos son ${sel('r',['claros y estables','poco claros','cambiantes'])} y el cliente ${sel('c',['participa poco','participa en cada ciclo'])}. El riesgo es ${sel('k',['bajo','medio','alto'])}.</p></div>
 <div class="fb ok ${ok?'':'rsvoff'}"><b>${ej?ej[0]+': ':'Tu decisión: '}</b>${ej?ej[5]:'defiéndela en voz alta.'}</div></div></div>`},
 (a,e,i)=>{const s=S(i);if(a==='jf'){s[e.dataset.k]=e.value;s.e=null;return 1}if(a==='jex'){const x=EJ[+e.dataset.i];s.e=+e.dataset.i;s.m=x[1];s.r=x[2];s.c=x[3];s.k=x[4];return 1}if(a==='jclr'){s.e=null;s.m=s.r=s.c=s.k='';return 1}});

// 22
add('Práctica','Así será la Evaluación 3',(i)=>{
 const s=S(i);const good=!!s.g;
 return head('25 de noviembre · en parejas · 60 minutos','Así será la Evaluación 3',true)+
 `<div class="grid g2"><div class="card"><span class="lbl">Parte 1</span><h3>Entrevista simulada</h3>
 <div class="lbl">Qué haces</div><div class="dl"><div>1. Una pareja hace de analista y cliente.</div><div>2. El analista pregunta: primero abiertas, luego cerradas.</div><div>3. Resume en voz alta lo que entendió.</div><div>4. Recomienda un modelo de proceso y explica por qué.</div></div>
 <div class="lbl">Qué se revisa</div><div class="chk">${['Abiertas primero','Sin errores de pregunta','Resumen claro','Modelo con razón'].map(t=>`<span class="tag">✓ ${t}</span>`).join('')}</div></div>
 <div class="card"><span class="lbl">Parte 2</span><h3>Seis requerimientos</h3>
 <div class="lbl">Qué haces</div><div class="dl"><div>1. Escribes seis requerimientos del sistema.</div><div>2. Usas la fórmula <b>Como… quiero… para…</b></div><div>3. Cada uno dice una sola cosa y se puede medir.</div></div>
 <div class="lbl">Qué se revisa</div><div class="chk">${['Una sola cosa','Se puede comprobar','Sin palabras vagas','Indica quién lo usa'].map(t=>`<span class="tag">✓ ${t}</span>`).join('')}</div></div></div>
 <div class="card"><div class="row"><span class="lbl">Ejemplo de un requerimiento</span><button class="chip ${good?'':'on'}" data-a="evm">Mal escrito</button><button class="chip ${good?'on':''}" data-a="evb">Bien escrito</button></div>
 <div class="fb ${good?'ok':'bad'}" style="font-size:18px">${good?'Como bibliotecario, quiero registrar una devolución en menos de 30 segundos, para atender la fila sin demora.':'El sistema debe ser rápido y fácil de usar.'}</div></div>
 <div class="pre"><div><b>Prepárate 1.</b> Practica la entrevista con un compañero.</div><div><b>Prepárate 2.</b> Escribe seis requerimientos con la fórmula.</div><div><b>Prepárate 3.</b> Revísalos con el detector de palabras vagas.</div></div>`},
 (a,e,i)=>{if(a==='evm'){S(i).g=false;return 1}if(a==='evb'){S(i).g=true;return 1}});

// 23
add('Práctica','Lo que sigue',(i)=>{
 const s=S(i);
 const L=[['1','No hay modelo perfecto.','Elige el que encaja con tu proyecto.'],['2','Pregunta bien.','Primero abiertas, después cerradas.'],['3','Si no se mide, no se entrega.','Cambia «rápido» por un número.'],['4','Entrega pronto.','Un cliente que ve avances no se pierde.']];
 return head('Cierre','Lo que te llevas')+
 `<div class="quote"><p class="q-big">El software no se rompe por falta de código. Se rompe por una <em>pregunta que nadie hizo</em>.</p></div>
 <div class="les">${L.map(l=>`<div class="card"><div class="n">${l[0]}</div><h3>${l[1]}</h3><p class="note" style="margin:0">${l[2]}</p></div>`).join('')}</div>
 <div class="grid g2"><div class="card"><div class="lbl">18 de noviembre</div><h3>Feriado</h3><p style="margin:0">No hay clase.</p></div>
 <div class="card"><div class="lbl">25 de noviembre</div><h3>Evaluación 3</h3><p style="margin:0">En parejas.</p></div></div>`},
 ()=>{});

const TONE={'Cascada y prototipo':'--c-casc','Incremental y espiral':'--c-incr','Proceso Unificado':'--c-usdp','Ejercicio: fases del Proceso Unificado':'--c-usdp','Booch y Meyer':'--c-usdp','Enfoque Ágil':'--c-agil','Scrum':'--c-agil','Verdadero o falso':'--c-agil'};
const NOTES={
'Cómo se construye una app':'Abre sin teoría. Pide que cada estudiante elija una esquina del salón (A, B, C o D) y cuenta votos tocando cada opción. No hay respuesta correcta. Luego revela que cada opción es un modelo y presenta el mapa de la clase: Clásicos, Modernos y Práctica.',
'El ciclo de vida':'Recorre los cinco pasos tocándolos. Idea central: sin modelo se improvisa y los errores aparecen tarde. Cierra con la frase: no hay un modelo perfecto, solo el adecuado para cada contexto.',
'Cascada y prototipo':'Usa la analogía: casa con planos contra maqueta de edificio. Mueve el control para mostrar que la elección depende de qué tan claros están los requerimientos. Aclara que cascada con prototipo es cascada más una maqueta inicial.',
'Incremental y espiral':'Incremental: la tienda que abre y agrega más. Espiral: ensayos de cohete, cada vuelta revisa riesgos. Pregunta al salón qué pesa más en su proyecto.',
'Los cuatro modelos clásicos':'Es el resumen. Toca cada fila para enfocarla y pide que digan una ventaja y un límite de memoria.',
'Ejercicio: elige el modelo':'Siete minutos en equipo. Cada equipo levanta la tarjeta de color del modelo. Con Modo docente activo, deja que discutan y revela las respuestas al final. El caso (d) es el incremental.',
'Proceso Unificado':'Tres rasgos: dirigido por casos de uso, centrado en la arquitectura, iterativo e incremental. Cuatro fases, cada una con su hito. Idea clave: en cada fase se hace de todo, pero cambia el énfasis. Aportes de Jacobson, Booch y Rumbaugh (UML).',
'Ejercicio: fases del Proceso Unificado':'Tres minutos. Que ubiquen cada actividad en su fase y justifiquen en voz alta.',
'Booch y Meyer':'Diapositiva corta. Booch: método orientado a objetos, clases como nubes, origen de UML junto a Rumbaugh y Jacobson. Meyer: clústeres con mini ciclo y generalización para reutilizar.',
'Enfoque Ágil':'Toca cada balanza para pesar. Aclara que lo de la derecha también tiene valor, solo pesa menos. Lee la frase completa del manifiesto.',
'Scrum':'Primero los tres roles. Luego recorre el ciclo con el anillo o los botones. El Scrum Master no es el jefe. El sprint dura de 1 a 4 semanas. Analogía: un equipo deportivo que juega partidos cortos.',
'Comparación de enfoques':'Compara cascada, Proceso Unificado y Ágil/Scrum por entrega, cambios, documentación y participación del cliente.',
'Verdadero o falso':'Tres minutos. Desmonta mitos: ágil no es no documentar; el Scrum Master no manda; el sprint tiene duración fija; Scrum no es una cascada.',
'Preguntas abiertas y cerradas':'Explica con el ejemplo de la panadería. Abierta: el cliente explica y aparecen datos nuevos. Cerrada: da un dato exacto. Toca el botón de cada tarjeta para mostrar qué responde el cliente. Regla de oro: primero abiertas para descubrir, después cerradas para confirmar y medir.',
'Práctica: abierta o cerrada':'Cuatro minutos. Truco: si se puede responder con Sí, No o un número, es cerrada. Al final, cada estudiante elige la mejor pregunta abierta entre tres opciones.',
'Errores al preguntar':'Muestra los tres errores con su versión mala y su versión mejor. Inductora: mete la respuesta en la pregunta. Doble: dos preguntas en una. Con jerga: palabras que el cliente no entiende. Luego los dos casos para detectar el error.',
'Requerimiento claro':'Toca cada parte de la frase: quién, qué y cuánto, para qué. Luego la tabla de palabras vagas y el juego de cazarlas: tres frases, la última no tiene ninguna. Pregunta siempre: ¿cuánto? ¿cómo se comprueba?',
'_x':'Toca cada parte de la fórmula: quién, qué y cuánto, para qué. Luego la lista de verificación. Escribe una frase con palabras vagas en el detector y pregunta siempre: ¿cuánto? ¿cómo se comprueba?',
'Ejercicio: frases vagas':'Cinco minutos. Lee primero el ejemplo resuelto en voz alta: frase, pregunta, número. Luego cada estudiante elige, entre tres opciones, la versión que se puede comprobar en cada una de las cuatro frases. La pista y la explicación están disponibles.',
'¿Qué modelo elijo?':'Diez casos para probar. Antes de tocar cada uno, pide al grupo que adivine el modelo y que explique por qué. Al tocar el caso, el árbol responde solo y muestra la razón. Hay dos casos por modelo.',
'_oldq':'Resumen de toda la clase. Pide un proyecto real a un estudiante y recorre las preguntas con él. Es una guía, no una regla.',
'Justifica tus decisiones':'Cierra la práctica: cada pareja completa la frase y la defiende en voz alta.',
'Así será la Evaluación 3':'Avance de la evaluación del 25/11: en parejas, 60 minutos, entrevista simulada y seis requerimientos. Muestra el ejemplo mal escrito y bien escrito.',
'Lo que sigue':'Lee la frase del cierre en voz alta y haz una pausa. Repasa las cuatro enseñanzas. 18/11 feriado, 25/11 Evaluación 3 en parejas.'
};
