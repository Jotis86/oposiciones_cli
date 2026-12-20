// @ts-check
import { defineConfig } from "astro/config";
import vercel from "@astrojs/vercel";

// BASE_PATH solo si la web se sirve en una subruta; en Vercel va en la raíz.
// Todo se genera en estático salvo /mcp (servidor MCP), que Vercel ejecuta como función.
export default defineConfig({
  output: "static",
  adapter: vercel(),
  site: process.env.SITE_URL || undefined,
  base: process.env.BASE_PATH || "/",
  trailingSlash: "ignore",
  build: { format: "directory" },
  // Sin la barra de desarrollo: en local se ve igual que publicada.
  devToolbar: { enabled: false },
});
