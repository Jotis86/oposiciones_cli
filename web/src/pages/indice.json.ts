// Filas ligeras para páginas que trabajan en el navegador (favoritos).
import { datos } from "../lib/datos";

export function GET() {
  const filas = datos().convocatorias.map((c) => ({
    referencia: c.referencia,
    titulo: c.titulo,
    organismo: c.organismo,
    cierre: c.cierre,
    cierre_estimado: c.cierre_estimado,
    estado: c.estado,
    plazas: c.plazas,
  }));
  return new Response(JSON.stringify(filas), { headers: { "Content-Type": "application/json" } });
}
