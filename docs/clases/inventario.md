# Inventario de clases interactivas

Estado a partir del commit `b32fd55`. Se analizó el HTML de cada archivo (conteo de marcas, atributos y scripts). **No se abrió ninguna clase en un navegador**: lo que depende de verla funcionar está marcado como *sin verificar*.

Leyenda: ✅ verificado en el código · ❓ sin verificar (necesita navegador).

## Resumen

| Clase | Unidad | Diapositivas | Origen del contenido | Peso |
|---|---|---|---|---|
| `ingenieria-social.html` | Seguridad Informática | 41 `<section>` ✅ | HTML estático | 282 KB |
| `modelado-bd-clase-db-browser.html` | Modelado de BD (Mod2026-3) | 34 `<section>` ✅ | HTML estático | 36 KB |
| `modelado-bd-clases-5-y-6.html` | Modelado de BD (Mod2026-3) | 23 según `docs/CLASES.md`; 1 `<section>` en el HTML ✅ | Armado por JavaScript | 64 KB |
| `modelos-de-proceso-y-requerimientos.html` | Sistemas I | 23 ✅ (`add(...)` en el script) | Armado por JavaScript **en cada interacción** (vistas con estado) ✅ | 94 KB |
| `tia-942-centro-de-computo.html` | Gerencia de Cómputo (PSM) | 30 según `docs/CLASES.md`; 1 `<section>` ✅ | Armado por JavaScript | 194 KB |

La unidad de `tia-942` sale de `docs/CLASES.md` (curso `GEC-2026-2`).

## Metadatos

| Clase | `<title>` | `lang` | `viewport` | `description` / autor / fecha |
|---|---|---|---|---|
| ingenieria-social | sí | `es` | sí (+ `color-scheme`) | no |
| db-browser | sí | `es` | sí | no |
| clases-5-y-6 | sí | `es` | sí (+ `color-scheme`) | no |
| modelos-de-proceso | sí | **falta** | sí | no |
| tia-942 | sí | `es` | sí | no |

## Navegación y teclado ✅ (detectado en el código)

| Clase | Teclas detectadas |
|---|---|
| ingenieria-social | ← → Inicio Fin AvPág RePág Espacio |
| db-browser | ← → AvPág RePág Espacio Enter |
| clases-5-y-6 | ← → Inicio Fin AvPág RePág Espacio Esc |
| modelos-de-proceso | ← → Inicio Fin AvPág RePág Espacio Esc, `N` |
| tia-942 | ← → Espacio (nada más) |

Los atajos **no son los mismos** entre clases. Cuál es el comportamiento exacto de cada tecla: ❓.

## Accesibilidad observable ✅

| Clase | `aria-*` | `role` | `aria-live` | `aria-current` | Enlace para saltar | `:focus-visible` | `prefers-reduced-motion` |
|---|---|---|---|---|---|---|---|
| ingenieria-social | 88 | 10 | 4 | 3 | sí | sí | sí |
| db-browser | 21 | 6 | 8 | 0 | no | sí | sí |
| clases-5-y-6 | 31 | 5 | 5 | 0 | no | sí | sí |
| modelos-de-proceso | 17 | 4 | 1 | 0 | no | sí | sí |
| tia-942 | 14 | 1 | 0 | 0 | no | sí | sí |

- Ningún archivo usa `onclick=` en línea ✅.
- Ninguna clase tiene imágenes `<img>`; no hay textos alternativos que revisar ✅.
- `modelos-de-proceso` no declara `lang` ✅.
- `tia-942` no tiene `aria-live` (los cambios de diapositiva pueden no anunciarse) ✅/❓.
- Contraste, orden de foco y lectura con lector de pantalla: ❓.

## Ejercicios interactivos ✅

| Clase | Controles encontrados |
|---|---|
| ingenieria-social | sin `<input>`/`<select>`; los ejercicios usan botones ❓ |
| db-browser | 7 `input`, 5 `select`, 6 casillas; secciones «Si algo falla» (3 menciones) |
| clases-5-y-6 | 1 `select`; resto por botones ❓ |
| modelos-de-proceso | 1 `input`, 1 `select`; mención de lista de verificación |
| tia-942 | 1 `select`; resto por botones ❓ |

El tipo exacto de cada ejercicio (opción múltiple, campo SQL, etc.) requiere abrir las clases: ❓.

## Progreso y persistencia

- **Dentro de la plataforma** ✅: el avance lo guarda la plataforma (`/clase-avance`) leyendo `#N` de la dirección. Las cinco clases usan `history.replaceState`. `api/clase.ts` reemplaza `localStorage` por uno **en memoria**, así que lo que la clase guarde ahí se pierde al recargar.
- **Fuera de la plataforma** ✅: solo `ingenieria-social` (`tema`) y `clases-5-y-6` (`bd56-theme`) usan `localStorage`, y solo para el tema claro/oscuro. Las claves son distintas.
- Cómo se limpia: no está documentado ✅.

## Dependencias externas ✅

- Ninguna usa `fetch`, CDN ni Google Fonts.
- Fuentes: `ingenieria-social` y `tia-942` las llevan dentro del archivo (`data:`); db-browser, clases-5-y-6 y modelos-de-proceso usan `/clases-fuentes/`.
- Enlaces externos: solo `ingenieria-social` (4 noticias, de lectura).

## Evalúa-T

Ninguna clase menciona «Evalúa-T» en el texto ✅. El enlace con el taller de DB Browser (entrega del `.db`) está en la plataforma, no en la clase ❓.

## Pendiente de verificar con navegador

1. Que las 5 clases abran y naveguen bien dentro del visor de la plataforma.
2. Contenido real de las tres clases armadas por JavaScript.
3. Tipos de ejercicio y su retroalimentación.
4. Contraste, foco y lectores de pantalla.
5. Que la clase se vea bien a 360 px.

## Revisión del código de `modelos-de-proceso-y-requerimientos` ✅

Revisada para decidir su migración (diciembre 2026):

- **Funcionamiento:** cada diapositiva es una función `view(i)` que devuelve HTML a partir de un objeto de estado (`st`, 48 usos) y un manejador `on(accion, elemento, i)`. Cada clic vuelve a pintar toda la diapositiva (`render()` reescribe `innerHTML`). Incluye modo docente (respuestas ocultas hasta revelarlas), notas del docente (tecla N), votaciones, temporizadores y un reloj de 135 minutos.
- **Documento:** tiene dos `<head>`, dos `<meta charset>`, dos `<meta viewport>`, `<title>` y un segundo `<style>` dentro del `<body>`, y `<html>` sin `lang`. El navegador lo tolera, pero un lector de pantalla no sabe el idioma.
- **Persistencia:** no usa `localStorage` (el tema no se recuerda); el avance va en `#sN`.
- **Teclado:** ← → AvPág RePág Inicio Fin Esc N.
- **Accesibilidad:** el progreso es `aria-hidden`; los botones de anterior y siguiente usan `disabled`; los botones de opción cambian de aspecto al responder, y el texto de retroalimentación aparece de nuevo en cada repintado (el `aria-live` depende de lo que el script defina) ❓.
- **Consecuencia:** no encaja en los layouts `slide` ni `presentacion` (contenido estático + ejercicios sueltos). Ver decisión 6 en `diseno-framework.md`.
