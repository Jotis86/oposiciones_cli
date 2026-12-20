// @ts-check
import { defineConfig } from "astro/config";

// En GitHub Pages de proyecto la web vive en /<repo>/: BASE_PATH=/oposiciones_cli.
export default defineConfig({
  site: process.env.SITE_URL || undefined,
  base: process.env.BASE_PATH || "/",
  trailingSlash: "ignore",
  build: { format: "directory" },
});
