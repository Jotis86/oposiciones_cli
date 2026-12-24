// GET /api/v1/convocatorias/BOE-A-2026-1234.json: un fichero por convocatoria, hecho al construir la web.
import type { APIRoute, GetStaticPaths } from "astro";
import { detalle, publicables } from "../../../../lib/api";
import { datos, type Convocatoria } from "../../../../lib/datos";

export const getStaticPaths: GetStaticPaths = () =>
  publicables(datos().convocatorias).map((c) => ({ params: { ref: c.referencia }, props: { c } }));

export const GET: APIRoute<{ c: Convocatoria }> = ({ props, site, url }) =>
  new Response(
    JSON.stringify(detalle(datos().meta, props.c, { hoy: datos().meta.estados_a_fecha, origen: (site ?? url).origin, base: import.meta.env.BASE_URL })),
    { headers: { "Content-Type": "application/json; charset=utf-8" } },
  );
