// En qué punto está un plazo un día dado y cómo se cuenta. La web se construye por la mañana: de
// madrugada los datos son de ayer, así que el navegador lo vuelve a calcular con este mismo código.
import type { Convocatoria } from "./datos";
import { cuando, diasEntre, fecha, margen, numero, textoMargen } from "./formato";

export interface Plazo {
  estado: Convocatoria["estado"];
  inicio: string | null;
  cierre: string | null;
  estimado: boolean;
}

/** Fecha en España: la de quien visita la web puede ir por otro día. */
export function hoyEnEspana(ahora = new Date()): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Madrid" }).format(ahora);
}

export function plazoDe(c: Convocatoria): Plazo {
  const plazos = c.plazos ?? []; // el buscador descarga las convocatorias sin ellos
  const inicio = plazos.find((p) => p.fin === c.cierre && p.inicio)?.inicio ?? (c.estado === "proximo" ? plazos.find((p) => p.inicio)?.inicio : null);
  return { estado: c.estado, inicio: inicio ?? null, cierre: c.cierre, estimado: !!c.cierre_estimado };
}

export function estadoEn(p: Plazo, hoy: string): Plazo["estado"] {
  if (p.cierre && p.cierre < hoy) return "cerrado";
  return p.estado === "proximo" && p.inicio && p.inicio <= hoy ? "abierto" : p.estado;
}

/** Urgencia para el color. Las estimadas llevan un día de margen. */
export function nivelDe(cierre: string, estimado: boolean, hoy: string): "cerrado" | "urgente" | "pronto" | "normal" {
  if (cierre < hoy) return "cerrado";
  const n = diasEntre(hoy, estimado ? margen(cierre) : cierre);
  return n <= 2 ? "urgente" : n <= 7 ? "pronto" : "normal";
}

/** Los textos del plazo en la ficha. */
export function vistaPlazo(p: Plazo, hoy: string) {
  const estado = estadoEn(p, hoy);
  const abre = estado === "proximo" ? p.inicio : null;
  const cierra = !p.cierre ? "Sin fecha de cierre" : `${p.estimado ? "Cierra hacia el" : "Cierra el"} ${fecha(p.cierre)}`;
  const etiqueta = { abierto: "Plazo abierto", proximo: "Abre pronto", cerrado: "Plazo cerrado" }[estado as string] ?? "";
  let valor: string;
  let nota: string;
  if (abre) [valor, nota] = [`Abre el ${fecha(abre, false)}`, cierra];
  else if (!p.cierre) [valor, nota] = ["Plazo sin fecha", "Consulta el anuncio"];
  else if (estado === "cerrado") [valor, nota] = ["Plazo cerrado", p.estimado ? `Hacia el ${fecha(p.cierre, false)}. Fecha estimada` : `Cerró el ${fecha(p.cierre)}`];
  else if (p.estimado) [valor, nota] = [`Hacia el ${fecha(p.cierre, false)}`, `Estimado. ${textoMargen(p.cierre, hoy)}`];
  else [valor, nota] = [`Cierra ${cuando(diasEntre(hoy, p.cierre))}`, fecha(p.cierre)];

  const tramo = p.inicio && p.cierre ? diasEntre(p.inicio, p.cierre) : 0;
  const pasado = tramo ? Math.min(Math.max(diasEntre(p.inicio!, hoy), 0), tramo) : 0;
  return {
    estado,
    etiqueta,
    valor,
    nota,
    nivel: abre || !p.cierre ? (abre ? "" : "cerrado") : nivelDe(p.cierre, p.estimado, hoy),
    /** Barra del plazo; sin fechas o ya cerrado, no hay. */
    barra: tramo > 0 && estado !== "cerrado"
      ? { abre: !!abre, pct: Math.round((pasado / tramo) * 100), inicio: abre ? "Abre el" : "Abrió el", centro: abre ? "Aún no ha abierto" : pasado === 0 ? "Primer día" : `Día ${pasado + 1} de ${tramo + 1}` }
      : null,
    consejo: !p.cierre || !p.estimado
      ? ""
      : estado === "cerrado"
        ? "Según ese cálculo ya ha cerrado: confírmalo en las bases."
        : `${textoMargen(p.cierre, hoy)} o confirma la fecha exacta en las bases.`,
  };
}

/** «Cierra hacia el 23 dic 2026 (fecha aproximada)», para enviar la ficha. */
export function textoPlazo(p: Plazo, hoy: string): string {
  const estado = estadoEn(p, hoy);
  const abre = estado === "proximo" && p.inicio ? `Abre el ${fecha(p.inicio)}. ` : "";
  if (!p.cierre) return `${abre}No consta la fecha de cierre`;
  const verbo = estado === "cerrado" ? "Cerró" : "Cierra";
  return `${abre}${verbo} ${p.estimado ? "hacia el" : "el"} ${fecha(p.cierre)}${p.estimado ? " (fecha aproximada)" : ""}`;
}

/** «478 abiertas y 21 que abren pronto. Primero, las que antes cierran.» */
export function resumenAbiertas(abiertas: number, pronto: number): string {
  return `${pronto ? `${numero(abiertas)} abiertas y ${pronto} que ${pronto === 1 ? "abre" : "abren"} pronto. ` : ""}Primero, las que antes cierran.`;
}
