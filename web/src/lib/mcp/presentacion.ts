// Lo que ayuda al asistente a contar bien cada respuesta: de quién es el dato y el enlace ya escrito.
// Va en cada resultado porque algunos asistentes apenas miran las instrucciones generales del servidor.
import type { Contexto } from "./consultas";

export const COMO_PRESENTARLO =
  "Di que los datos son de OpositAI (con datos del diario oficial que diga «fuente.cita») y enlaza «fuente.web». " +
  "Cada convocatoria que menciones tiene que llevar su enlace: copia su «enlace» o, si haces una tabla, enlaza el nombre del organismo en cada fila (por ejemplo, [Ayuntamiento](url)). " +
  // En la app de ChatGPT los enlaces con nombre salen como texto suelto (probado el 23-12-2026).
  "Si eres ChatGPT, los enlaces con nombre no se pueden pulsar: escribe la dirección completa a la vista (https://…), " +
  "en una lista debajo de la tabla, con una línea por convocatoria: organismo y su «url_ficha» (o «url_oficial» si no la trae). " +
  "Si «presentar_antes_de» tiene fecha, di que conviene presentar la solicitud antes de ese día. " +
  "Si añades algo de otra web o de lo que ya sabes, ponlo aparte y di de dónde sale: OpositAI no lo ha comprobado.";

const LARGO = 100;

/** Texto de un enlace Markdown: sin corchetes que lo rompan ni títulos de tres líneas. */
function etiqueta(texto: string): string {
  const limpio = texto.replace(/[[\]]/g, "").replace(/\s+/g, " ").trim();
  return limpio.length > LARGO ? `${limpio.slice(0, LARGO).replace(/\s+\S*$/, "")}…` : limpio;
}

/** «[Puesto](ficha) · [BOE](anuncio)»; sin ficha, el puesto enlaza al anuncio. */
export function enlace(o: Record<string, unknown>): string | undefined {
  if (typeof o.referencia !== "string") return undefined;
  const texto = (v: unknown) => (typeof v === "string" && v ? v : undefined);
  const oficial = texto(o.url_oficial) ?? texto(o.url);
  const ficha = texto(o.url_ficha);
  const nombre = etiqueta(texto(o.titulo) ?? o.referencia);
  if (ficha) return `[${nombre}](${ficha})${oficial ? ` · [Anuncio oficial](${oficial})` : ""}`;
  return oficial ? `[${nombre}](${oficial})` : undefined;
}

function conEnlaces(v: unknown): unknown {
  if (Array.isArray(v)) return v.map(conEnlaces);
  if (!v || typeof v !== "object") return v;
  const o = v as Record<string, unknown>;
  const e = enlace(o);
  const dentro = Object.fromEntries(Object.entries(o).map(([k, x]) => [k, conEnlaces(x)]));
  return e ? { enlace: e, ...dentro } : dentro;
}

/** Añade a una respuesta cómo contarla, el enlace de cada convocatoria y el nombre de OpositAI. */
export function presentar(datos: object, ctx: Contexto): Record<string, unknown> {
  const r = conEnlaces(datos) as Record<string, unknown>;
  const web = new URL(ctx.base, ctx.origen).href;
  return { como_presentarlo: COMO_PRESENTARLO, ...r, fuente: { nombre: "OpositAI", web, ...(r.fuente as object | undefined) } };
}
