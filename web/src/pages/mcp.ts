// Servidor MCP remoto: https://<web>/mcp. Se ejecuta como función (no se genera en estático).
// Los datos se incluyen en la función al construir la web, así que van siempre a la par.
import type { APIRoute } from "astro";
import convocatorias from "../../data/convocatorias.json";
import meta from "../../data/meta.json";
import type { Datos, Seguible } from "../lib/mcp/consultas";
import { manejar } from "../lib/mcp/servidor";

export const prerender = false;

// Puede faltar en datos exportados con una versión anterior del CLI.
const pasadas = Object.values(import.meta.glob<{ convocatorias: Seguible[] }>("../../data/seguibles.json", { eager: true, import: "default" }))[0];

const datos = { meta, convocatorias: convocatorias.convocatorias, seguibles: pasadas?.convocatorias ?? [] } as unknown as Datos;

export const ALL: APIRoute = ({ request }) => manejar(request, datos, import.meta.env.BASE_URL);
