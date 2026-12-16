// Fuentes autoalojadas (@fontsource): antes se cargaban con un @import de
// Google Fonts en el CSS, que bloquea el render y hace un pedido a un tercero.
// Solo el subset latino (cubre el español); font-display: swap viene incluido.
import "@fontsource/archivo-black/latin-400.css";
import "@fontsource/jetbrains-mono/latin-400.css";
import "@fontsource/jetbrains-mono/latin-500.css";
import "@fontsource/jetbrains-mono/latin-600.css";
import "@fontsource/jetbrains-mono/latin-700.css";
import "./globals.css";

export const metadata = {
  title: "Trader IA 24/7 — Panel",
  description: "Bitácora en vivo del sistema de trading",
};

// Tema oscuro declarado: barra del navegador móvil y controles nativos
// (scrollbars, inputs) coherentes con el panel.
export const viewport = {
  width: "device-width",
  initialScale: 1,
  themeColor: "#0A0D12",
  colorScheme: "dark",
};

export default function RootLayout({ children }) {
  return (
    <html lang="es">
      <body>{children}</body>
    </html>
  );
}
