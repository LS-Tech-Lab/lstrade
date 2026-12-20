// Una sola familia tipográfica (Inter variable, autoalojada): legible a
// tamaños chicos, con cifras tabulares para alinear los números. Antes eran
// dos fuentes decorativas (Archivo Black + JetBrains Mono) cargadas desde
// Google Fonts. Los subsets se descargan solo si la página los necesita.
import "@fontsource-variable/inter/index.css";
import "./globals.css";

export const metadata = {
  title: "Trader IA 24/7 — Panel",
  description: "Bitácora en vivo del sistema de trading",
};

// Barra del navegador móvil y controles nativos acordes a cada tema.
export const viewport = {
  width: "device-width",
  initialScale: 1,
  colorScheme: "dark light",
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#f6f7f9" },
    { media: "(prefers-color-scheme: dark)", color: "#0b0d10" },
  ],
};

// Aplica el tema guardado ANTES de pintar, para que no haya un destello del
// tema equivocado. Sin preferencia guardada se sigue la del sistema.
const THEME_INIT = `try{var t=localStorage.getItem("theme");if(t==="light"||t==="dark"){document.documentElement.dataset.theme=t}}catch(e){}`;

export default function RootLayout({ children }) {
  return (
    <html lang="es" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_INIT }} />
      </head>
      <body>{children}</body>
    </html>
  );
}
