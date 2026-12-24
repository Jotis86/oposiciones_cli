// GET /api/v1/convocatorias?provincia=&comunidad=&grupo=&turno=&cierra_antes=
// Función, como /mcp, pero la CDN guarda cada respuesta: ver `atender`.
import type { APIRoute } from "astro";
import convocatorias from "../../../../../data/convocatorias.json";
import meta from "../../../../../data/meta.json";
import { atender } from "../../../../lib/api";
import type { Datos } from "../../../../lib/mcp/consultas";

export const prerender = false;

const datos = { meta, convocatorias: convocatorias.convocatorias } as unknown as Datos;

// Los enlaces usan la dirección configurada: la cabecera Host la escribe quien llama.
export const ALL: APIRoute = ({ request, site, url }) =>
  atender(request, datos, { origen: (site ?? url).origin, base: import.meta.env.BASE_URL });
