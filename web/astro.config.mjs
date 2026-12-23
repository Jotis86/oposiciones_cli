// @ts-check
import { defineConfig } from "astro/config";
import vercel from "@astrojs/vercel";

// BASE_PATH solo si la web se sirve en una subruta; en Vercel va en la raíz.
// Todo se genera en estático salvo /mcp (servidor MCP), que Vercel ejecuta como función.
export default defineConfig({
  output: "static",
  // Visitas de la web (Vercel Web Analytics, sin cookies): solo en el despliegue, que lleva SITE_URL.
  // Si se quita o se cambia, hay que actualizar los apartados 5 y 6 del aviso legal.
  adapter: vercel({ webAnalytics: { enabled: Boolean(process.env.SITE_URL) } }),
  site: process.env.SITE_URL || undefined,
  base: process.env.BASE_PATH || "/",
  trailingSlash: "ignore",
  build: { format: "directory" },
  // Sin la barra de desarrollo: en local se ve igual que publicada.
  devToolbar: { enabled: false },
});
