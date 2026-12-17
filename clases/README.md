# Clases interactivas

HTML de una sola pieza que los estudiantes abren dentro de su curso (diapositivas con ejercicios y prácticas). Las entrega `api/clase.ts` con un pase firmado y las muestra la plataforma con su marco (título, avance, pantalla completa).

## Clases actuales

| Archivo | Unidad |
|---|---|
| `ingenieria-social.html` | Seguridad Informática |
| `modelado-bd-clase-db-browser.html` | Modelado de Bases de Datos |
| `modelado-bd-clases-5-y-6.html` | Modelado de Bases de Datos |
| `modelos-de-proceso-y-requerimientos.html` | Sistemas I |
| `tia-942-centro-de-computo.html` | Gerencia de Cómputo (TIA-942) |

Estado detallado: `docs/clases/inventario.md`.

## Relación con Evalúa-T

La clase es material de estudio. La entrega se hace como taller en la plataforma (por ejemplo, el archivo `.db` de la práctica de DB Browser). Las clases no se conectan a la plataforma ni guardan notas.

## Cómo abrir una clase

- **Estudiante o docente:** en el curso, sección «Clases».
- **Prueba local:** abrir el `.html` en el navegador. Dentro de la plataforma el recuadro es más restrictivo (sin conexiones y sin `localStorage`), así que la prueba final se hace allí.

## Reglas que debe cumplir una clase

- Un solo archivo HTML, con estilos, scripts y datos adentro.
- Guarda la diapositiva actual en la dirección como `#N`.
- Sin `fetch`, CDN ni fuentes externas.
- Funciona con las flechas del teclado y se ve bien a 360 px.

## Clases generadas desde `clases-src/`

`modelado-bd-clase-db-browser.html`, `modelado-bd-clases-5-y-6.html` y `modelos-de-proceso-y-requerimientos.html` se generan desde `clases-src/clases/<nombre>.data.js`. **No se edita a mano**: se cambia el origen y se ejecuta `node scripts/construir-clase.mjs <nombre>`. Guía: `docs/clases/guia-autoria.md`. Las otras dos clases (`ingenieria-social`, `tia-942`) siguen siendo HTML editables hasta que se migren.

## Agregar o cambiar una clase

- **Nueva:** desde el panel del curso con «+ Agregar clase», o por el repositorio con `node scripts/preparar-clase.mjs "Mi clase.html" nombre-de-la-clase`. Pasos completos en `docs/CLASES.md`.
- **Existente:** editar el `.html` y subirlo a `main`.

## Pruebas

```
npm run test:clases     # clases generadas: al día, accesibles y compatibles con la plataforma
npm run test:preparar   # preparación de archivos de clase
npm run test:pase       # pase firmado y función de Vercel
```

## Formato unificado

Mismo comportamiento en todas las clases y un tema por unidad. Diseño: `docs/clases/diseno-framework.md`. Fuente: `clases-src/README.md`.
