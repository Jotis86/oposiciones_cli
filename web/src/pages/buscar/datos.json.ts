// Datos del buscador: los descarga el navegador, que es quien busca.
import type { APIRoute } from "astro";
import { ligera } from "../../lib/buscador";
import { datos } from "../../lib/datos";

export const GET: APIRoute = () => {
  const { meta, convocatorias } = datos();
  return new Response(
    JSON.stringify({ lugares: meta.lugares, convocatorias: convocatorias.filter((c) => c.estado !== "cerrado").map(ligera) }),
    { headers: { "Content-Type": "application/json; charset=utf-8" } },
  );
};
