// Mapa del sitio: portada, buscador, explicación y las fichas que siguen abiertas.
import type { APIRoute } from "astro";
import { vigentes } from "../lib/datos";
import { url } from "../lib/formato";

export const GET: APIRoute = ({ site }) => {
  const rutas = ["/", "buscar/", "como-funciona/", "desarrolladores/", ...vigentes().map((c) => `convocatoria/${c.referencia}/`)];
  const entradas = site ? rutas.map((r) => `<url><loc>${new URL(url(r), site).href}</loc></url>`) : [];
  return new Response(
    `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">${entradas.join("")}</urlset>\n`,
    { headers: { "Content-Type": "application/xml; charset=utf-8" } },
  );
};
