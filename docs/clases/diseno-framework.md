# Diseño del framework de clases interactivas

Documento para revisar **antes** de implementar.

## 1. Restricciones reales (por qué el diseño es así)

Según `api/clase.ts` y `docs/CLASES.md`:

- La plataforma entrega **un solo HTML por clase**, en un recuadro aislado (`sandbox`) con CSP `default-src 'none'`.
- No puede cargar otros archivos ni conectarse a nada. Las fuentes solo pueden ser `data:` o de `/clases-fuentes/`.
- La posición se guarda como `#N` en la dirección (`history.replaceState`); la plataforma la lee para retomar y medir el avance.
- El panel acepta un `.html` de hasta 5 MB; las URLs `clases/<archivo>.html` no deben cambiar.

Por eso el framework **no se carga en la clase**: se **une al construirla**.

## 2. Principios

1. Mismo comportamiento en todas las clases; distinto aspecto por unidad.
2. El contenido se escribe como datos, sin tocar el runtime.
3. El resultado sigue siendo un solo HTML autocontenido.
4. Sin dependencias externas; JavaScript y CSS nativos.
5. Accesible por teclado y lector de pantalla.
6. Migración una clase a la vez; las demás no se tocan.

## 3. Arquitectura

```text
Fuente (se edita)                         Resultado (lo que sirve la plataforma)
clases-src/                               clases/<archivo>.html   (un solo archivo)
  runtime/   navegación, teclado,
             ejercicios, a11y
  estilos/   tokens, base, componentes
  temas/     un tema por unidad
  clases/    <archivo>.data.js
scripts/construir-clase.mjs  ──── une todo ────►
```

- **Runtime:** navegación, índice, atajos de teclado, modo oscuro, temporizador, ejercicios, anuncio de cambios y reporte del `#N`.
- **Temas:** variables CSS (design tokens) por unidad: color de acento, tipografía, decoración, radio y espaciado.
- **Datos:** cada clase declara metadatos, tema y secciones.

## 4. Modelo de datos de una clase

```js
export default {
  meta: { titulo, descripcion, autor, fecha, unidad: 'modelado-bd', idioma: 'es' },
  tema: { base: 'modelado-bd', ajustes: { '--acento': '#c8f31d' } },
  layout: 'slide',               // slide | card | scroll | split
  secciones: [
    { tipo: 'portada', ... },
    { tipo: 'objetivos', items: [...] },
    { tipo: 'mapa', ... },
    { tipo: 'ejercicio', formato: 'opcion-multiple', pregunta, opciones, correcta, explicacion },
    { tipo: 'practica', pasos: [...] },
    { tipo: 'si-algo-falla', items: [...] },
    { tipo: 'checklist', items: [...] },
    { tipo: 'cierre', ... }
  ]
};
```

Tipos de ejercicio iniciales: opción múltiple, verdadero/falso, campo de texto con respuesta, casillas (checklist) y ordenar pasos. Se amplían según lo que muestre la revisión en navegador (ver inventario).

## 5. Temas

| Tema | Unidad | Estado |
|---|---|---|
| `seguridad-informatica` | Seguridad Informática | tomar de `ingenieria-social` |
| `modelado-bd` | Modelado de BD | tomar de db-browser y clases-5-y-6 |
| `sistemas-i` | Sistemas I | tomar de modelos-de-proceso |
| `tia-942` | Gerencia de Cómputo | tomar de tia-942 |

Cada clase hereda su tema y puede cambiar tokens sueltos con `tema.ajustes`.

## 6. Layouts

`slide` (una diapositiva por pantalla, el actual), `card`, `scroll` y `split`. Se implementa primero `slide`, que es lo que usan las cinco clases.

## 7. Compatibilidad

- URLs `clases/<archivo>.html`: sin cambios.
- `scripts/preparar-clase.mjs` y la subida desde el panel: sin cambios (el resultado cumple sus reglas: `#N`, sin recursos externos).
- Clave del tema: una sola, `clase-tema`; el runtime lee también `tema` y `bd56-theme` para no perder la preferencia.
- Dentro de la plataforma el tema viene por `postMessage` y `data-theme`; el runtime lo respeta.

## 8. Migración

1. Construir el runtime y el tema de una clase piloto (**db-browser**, la más completa y estática).
2. Comparar en navegador la versión generada contra la actual.
3. Migrar las demás de una en una; cada una conserva su contenido.
4. Mientras una clase no se migre, su archivo actual sigue sirviéndose igual.

## 9. Riesgos

| Riesgo | Mitigación |
|---|---|
| La versión generada se ve distinta | Comparar con la clase actual antes de reemplazar |
| Se pierde el avance de estudiantes | No cambia la lógica del `#N` |
| Sin entorno local para construir | Se entrega el HTML ya generado dentro del zip |
| Crece el peso del archivo | El límite es 5 MB; hoy la mayor pesa 282 KB |
| Regresión de accesibilidad | Pruebas automáticas (ver abajo) |

## 10. Pruebas (decisión pendiente)

Hoy las pruebas del repo son scripts de node (`npm run test:*`), y no hay Playwright en `package.json`.

- **Opción A (propuesta):** pruebas de node que comprueban cada HTML generado (metadatos, `lang`, `#N`, sin recursos externos, roles y nombres accesibles).
- **Opción B:** agregar Playwright como dependencia de desarrollo para probar navegación y ejercicios en navegador.

## 11. Decisiones del propietario

| Decisión | Resultado |
|---|---|
| Arquitectura | Aprobada: un solo HTML generado por clase |
| Pruebas | Aprobada la opción A: scripts de node (`npm run test:clases`) |
| Carpeta fuente | Aprobada: `clases-src/` |
| Clase piloto | Aprobada: `modelado-bd-clase-db-browser` (migrada) |

## 12. Estado de la implementación

| Clase | Estado | Layout |
|---|---|---|
| `modelado-bd-clase-db-browser` | Migrada (piloto) | `slide` |
| `modelado-bd-clases-5-y-6` | Migrada | `presentacion` |
| `ingenieria-social` | Pendiente | — |
| `modelos-de-proceso-y-requerimientos` | Migrada | `vistas` |
| `tia-942-centro-de-computo` | Pendiente | — |

- Hecho: layout `vistas` (motor, contenido y tema `sistemas-i`); runtime del layout `slide` (navegación, teclado, índice, tema, anuncios, ejercicios, pestañas, demostraciones) y del layout `presentacion` (escenario escalado, reloj, temporizadores, cuatro tipos de ejercicio), temas `modelado-bd` y `modelado-bd-presentacion`, constructor y prueba.
- La clase 5 y 6 se verificó contra la original: mismo CSS, mismo HTML de las 23 diapositivas, progreso e índice, y 33 instantáneas de comportamiento iguales (teclado, índice, ejercicios, casos, reloj, temporizador). Único cambio: la clave del tema pasó de `bd56-theme` a `clase-tema` (se siguen leyendo las claves antiguas).
- Pendiente: migrar las 2 clases restantes (cada una trae su tema), layouts `card`/`scroll`/`split`, y las decisiones de la sección 13.

## 13. Decisiones nuevas

1. **Borde de los controles.** En el tema `modelado-bd` el borde de botones, listas y campos (`--ln`) tiene contraste 1,3 a 1,5 con el fondo; el criterio WCAG 1.4.11 pide 3:1 para identificar campos. No se cambió para no alterar el diseño. Propuesta: usar `--mu` (5,5:1) en `select`, campos de texto y casillas.
2. **Fuentes sin conexión.** La clase pide `/clases-fuentes/fuentes.css` (como `preparar-clase`). Abierta fuera de la plataforma usa las fuentes del sistema.
3. **Progreso de la lista de verificación.** No se guarda al recargar (la plataforma solo guarda la diapositiva). Se puede agregar si se desea.
4. **Dos paletas en la misma unidad.** `modelado-bd` (autoestudio) y `modelado-bd-presentacion` (clases 5 y 6) usan colores distintos. Se mantuvieron para no alterar el diseño. Propuesta: unificarlas en un solo tema de unidad cuando se decida la identidad visual.
5. **Presentación 5 y 6: accesibilidad por revisar.** Se conservó el comportamiento original. Con navegador conviene revisar: el índice (`role="dialog"`) no atrapa el foco; el anuncio del cambio de diapositiva depende del contador `aria-live`; y el contraste del tema (no se midió).
6. **`modelos-de-proceso-y-requerimientos`: resuelto con el layout `vistas`.** La clase repinta cada diapositiva según el estado, así que no cabía en `slide` ni `presentacion`. Criterio del propietario: no perder ninguna función, mantener compatibilidad con la plataforma y poder agregar funciones a futuro. Se separó el motor (`clases-src/runtime-vistas/`: estado, reloj, temporizadores, quiz, pick, vf, howto, head, pintado, escala, navegación, notas, índice y teclado) del contenido (`.contenido.js`) y del tema `sistemas-i`. Se verificó contra la original con 478 comparaciones del HTML completo (cada diapositiva, cada control, modo estudiante y modo docente, notas, índice, teclado, tema y reloj): 0 diferencias.
   - Se corrigió el documento: un solo `<head>`, `<title>`, `<meta charset>` y `<meta viewport>`; `lang="es"`; metadatos (descripción, autor, fecha, unidad).
   - Cambio de comportamiento: el tema ahora se recuerda (`clase-tema`).
   - Se conservó tal cual: los botones «Docente» y «Notas» están ocultos en el marcado (`display:none`); las notas se abren con la tecla N. El reloj de 135 minutos está escrito en el motor (pendiente: pasarlo a configuración).
   - Pendiente de accesibilidad (sin cambios por ahora): la barra de progreso es `aria-hidden`; el cambio de diapositiva no se anuncia; el índice y las notas son capas sin trampa de foco.
