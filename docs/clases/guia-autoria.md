# Guía de autoría de clases interactivas

Para crear o editar una clase **sin tocar el runtime**. Cada clase es un archivo de datos en `clases-src/clases/` que se convierte en un HTML con un comando.

## 1. Pasos

1. Copia una clase existente: `clases-src/clases/modelado-bd-clase-db-browser.data.js` → `clases-src/clases/mi-clase.data.js`. El nombre solo lleva minúsculas, números y guiones.
2. Cambia `meta`, `tema` y `secciones` (ver abajo).
3. Construye: `node scripts/construir-clase.mjs mi-clase` → crea `clases/mi-clase.html` y dice cuántas diapositivas tiene (ese número va en `total_diapositivas` al registrar la clase).
4. Ábrela en el navegador y revisa (sección 6).
5. Comprueba: `npm run test:clases`.
6. Sube a `main` el `.data.js` **y** el `.html` generado. Para registrarla en un curso, mira `docs/CLASES.md`.

> No edites `clases/*.html` a mano: se sobrescriben al construir. La prueba `test:clases` falla si el HTML no coincide con su origen.

## 2. Dos layouts

- **`slide`** (por defecto): clase para estudiar a su ritmo, con secciones y bloques (esta guía). Ejemplo: `modelado-bd-clase-db-browser.data.js`.
- **`presentacion`**: presentación guiada por el docente, con reloj de clase, temporizador por ejercicio y ejercicios de varios tipos. Ejemplo: `modelado-bd-clases-5-y-6.data.js`. Se escribe con `add(bloque, título, contenido)`, las funciones `T()` (tabla), `F()` (qué es · ejemplo · cuidado) y `EXS()` (ejercicio guiado), y los datos de ejercicios (`EXD`) y casos (`CASES`) al final del archivo. El contenido es HTML de confianza: se escribe sin datos de usuarios.

- **`vistas`**: clase con vistas que cambian según lo que se toca (votaciones, ejercicios con respuesta, temporizadores, notas del docente con la tecla N, reloj de 135 minutos). Ejemplo: `modelos-de-proceso-y-requerimientos.data.js` + `.contenido.js`. El archivo `.data.js` lleva solo los metadatos y apunta al `.contenido.js`, que se escribe en JavaScript con las piezas del motor: `add(parte, título, vista(i), alAccionar(a, elemento, i))`, `S(i)` (estado de la diapositiva), `st` (estado de la clase), `head()`, `quiz()`, `pick()`, `vf()`, `howto()`, `timer()` y `esc()`. Es el layout para agregar funciones nuevas: se suman al motor (`clases-src/runtime-vistas/`) y todas las clases `vistas` las reciben.

Lo que sigue describe el layout `slide`.

## 3. Estructura mínima

```js
export default {
  meta: {
    titulo: 'Título de la clase',
    descripcion: 'Una frase de qué trata.',
    autor: 'Nombre de quien la hace',
    fecha: '2026-12-16',
    unidad: 'Nombre de la unidad curricular',
  },
  tema: { base: 'modelado-bd' },   // tema de la unidad (clases-src/temas/)
  layout: 'slide',
  secciones: [
    { tipo: 'portada', unidad: 'Unidad', titulo: 'Título', autor: 'Autor', texto: 'Cómo usar la clase.' },
    { tipo: 'diapositiva', titulo: 'Mi primera diapositiva', bloques: [
      { b: 'p', t: 'Un párrafo con **negrita** y `código`.' },
    ] },
  ],
};
```

La primera sección siempre es la portada. Los errores (falta un dato, un bloque mal escrito) los dice el comando al construir, con el número de diapositiva.

## 4. Tipos de sección

| `tipo` | Para qué |
|---|---|
| `portada` | Primera diapositiva (`unidad`, `titulo`, `autor`, `texto`). |
| `diapositiva` | Contenido normal. |
| `ejercicio` | Se numera sola: «Ejercicio 1», «Ejercicio 2»… |
| `practica` | Se numera sola: «Tu práctica 1 de 4»… |

Opcionales: `color` (`tb`, `ck`, `dt`, `cs`: color del título) y `rol` (`objetivos`, `mapa`, `si-algo-falla`, `checklist`, `cierre`: solo etiqueta).

## 5. Marcado dentro de los textos

| Escribes | Resulta |
|---|---|
| `**texto**` | negrita |
| `` `texto` `` | código |
| `[[ck k\|texto]]` | texto con las clases `ck k` (verde y negrita) |
| `[[tag v\|Debes ver]]` | etiqueta verde |

El resto se escribe tal cual: `<`, `>` y `&` se muestran como texto.

## 6. Bloques (`bloques: [ … ]`)

| `b` | Campos |
|---|---|
| `p` | `t`, `mu` (true = gris) |
| `tarjetas` | `items: [{ titulo, texto, color }]`. Color: vacío (azul), `d`, `c`, `q`, `no`, `neutro`. Opcionales: `ejemplo`, `mono` (texto en letra de código; `\n` = salto), `tituloMono` |
| `pasos` | `items: ['…', '…']` (lista numerada) |
| `tabla` | `desc` (obligatorio: describe la tabla), `cabecera`, `filas`, `variante` (`d` o `q`), `mono: [0,1]` (columnas en letra de código). Una celda puede ser `{ t: 'sí', c: 'ck' }` |
| `ver` | `t`, `extra`. Recuadro «Debes ver» |
| `nota` | `t`. Aviso importante |
| `codigo` | `t`. Bloque de código; admite `[[cs k\|SELECT]]` |
| `pestanas` | `desc`, `tabs: [{ titulo, texto }]` |
| `opcion-multiple` | `opciones: [{ t, ok: true, mono }]` (exactamente una con `ok`), `acierto`, `error` |
| `selectores` | `desc`, `columnas`, `opciones`, `filas: [{ etiqueta, correcta, aria }]`, `ok`, `parcial` (usa `{ok}` y `{n}`) |
| `consulta` | Campo de texto que se compara con reglas: `aria`, `vacio`, `reglas: [{ debe, mensaje }]`, `correcta`, `ok`, `casi: [{ si, mensaje }]`, `casiDefecto`. Las expresiones se aplican al texto en minúsculas, sin espacios repetidos ni «;» final |
| `demo-error` | `boton`, `mensaje`, `explicacion` |
| `demo-consultas` | `desc`, `botones: [{ etiqueta, sql, columnas, filas }]` |
| `checklist` | `intro`, `items`, `completo` |

## 7. Tema y colores

El tema de la unidad está en `clases-src/temas/<unidad>.css`. Para cambiar un color solo en una clase:

```js
tema: { base: 'modelado-bd', ajustes: { '--tb': '#0b57d0' }, ajustesOscuro: { '--tb': '#8ab4ff' } }
```

Colores disponibles: `--bg` (fondo), `--fg` (texto), `--mu` (texto atenuado), `--cd` (tarjeta), `--ln` (líneas), `--tb` azul, `--ck` verde, `--dt` naranja, `--cs` violeta, `--ok`, `--no`, `--wa`. Si cambias uno, revisa que el texto siga leyéndose bien (contraste mínimo 4,5:1).

## 8. Qué revisar en el navegador

- Se abre en la diapositiva 1 y avanza con →, espacio y el botón; vuelve con ←.
- El índice abre y cada enlace lleva a su diapositiva.
- Cada ejercicio responde bien y mal.
- Se ve bien a 360 px de ancho y en modo oscuro.
- Se puede hacer todo con el teclado (Tab, Enter, flechas).

## 9. Errores comunes

| Error | Solución |
|---|---|
| «falta `desc`» en una tabla | Escribe una frase corta que diga qué muestra |
| «una opción múltiple necesita exactamente 1 correcta» | Marca solo una opción con `ok: true` |
| «comilla invertida sin cerrar» | Cada `` ` `` necesita su pareja |
| La prueba dice «desactualizado» | Vuelve a construir y sube el `.html` |
| Cambié el `.html` y se perdió | Los cambios van en el `.data.js` |

## 10. Lista antes de publicar

- [ ] `node scripts/construir-clase.mjs <nombre>` sin errores
- [ ] `npm run test:clases` pasa
- [ ] Revisada en navegador (sección 8)
- [ ] Sin datos de personas reales
- [ ] `.data.js` y `.html` subidos juntos
- [ ] Registrada en el curso con su `total_diapositivas`

## Pendiente del framework

Aún no existen: los layouts `card`, `scroll` y `split`, y los temas de las otras tres unidades (llegan al migrar cada clase). El temporizador y el reloj existen solo en el layout `presentacion`.
