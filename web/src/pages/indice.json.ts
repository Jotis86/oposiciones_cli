// Filas ligeras para la página de guardadas, que trabaja en el navegador.
import { datos } from "../lib/datos";
import { frase, lugar } from "../lib/formato";

export function GET() {
  const filas = datos().convocatorias.map((c) => ({
    referencia: c.referencia,
    titulo: frase(c.titulo) || c.referencia,
    organismo: c.organismo,
    lugar: lugar(c),
    cierre: c.cierre,
    cierre_estimado: c.cierre_estimado,
    plazas: c.plazas,
  }));
  return new Response(JSON.stringify(filas), { headers: { "Content-Type": "application/json" } });
}
