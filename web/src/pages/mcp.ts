// Servidor MCP remoto: https://<web>/mcp. Se ejecuta como función (no se genera en estático).
// Los datos se incluyen en la función al construir la web, así que van siempre a la par.
import type { APIRoute } from "astro";
import convocatorias from "../../data/convocatorias.json";
import meta from "../../data/meta.json";
import type { Datos } from "../lib/mcp/consultas";
import { manejar } from "../lib/mcp/servidor";

export const prerender = false;

const datos = { meta, convocatorias: convocatorias.convocatorias } as unknown as Datos;

export const ALL: APIRoute = ({ request }) => manejar(request, datos, import.meta.env.BASE_URL);
