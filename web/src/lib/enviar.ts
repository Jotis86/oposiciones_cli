// Lo que se envía de una ficha: se entiende sin abrir el enlace y no da por exacta una fecha estimada.
import type { Convocatoria } from "./datos";
import { plural, puesto, reabierta } from "./formato";
import { corto } from "./mcp/consultas";
import { plazoDe, textoPlazo } from "./plazo";

const plazas = (c: Convocatoria) => (c.plazas == null ? (reabierta(c) ? "Reabre alguna plaza. " : "") : `${plural(c.plazas, "plaza", "plazas")}. `);

/** «21 plazas. Cierra hacia el 23 dic 2026 (fecha aproximada)». */
export const resumenPlazo = (c: Convocatoria, hoy: string): string => plazas(c) + textoPlazo(plazoDe(c), hoy);

/** Todo menos el plazo, que el navegador escribe con la fecha del día. */
export const cabezaEnviar = (c: Convocatoria): string =>
  `${[corto(puesto(c), 110), c.organismo].filter(Boolean).join(", ")}\n${plazas(c)}`;

export const textoEnviar = (c: Convocatoria, hoy: string): string => cabezaEnviar(c) + textoPlazo(plazoDe(c), hoy);
