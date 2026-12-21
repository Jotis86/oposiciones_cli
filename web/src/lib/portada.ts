// Datos de la portada, calculados al construir con el mismo código que usa el servidor MCP:
// cifras del día, fechas de la ilustración y las conversaciones de ejemplo de la demo.
import type { Convocatoria } from "./datos";
import { buscar, type Datos, type FiltrosBusqueda } from "./mcp/consultas";
import { diasEntre, fecha, normalizar, plural } from "./formato";

export const REPO = "https://github.com/Jotis86/oposiciones_cli";

/** «2026-12-21» → «21 dic». */
const diaCorto = (iso: string) => fecha(iso, false);

export function sumarDias(iso: string, n: number): string {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}

export interface Cifras {
  abiertas: number;
  plazas: number;
  /** Abiertas que cierran de hoy a hoy + 6. */
  cierranSemana: number;
}

export function cifras(convocatorias: Convocatoria[], hoy: string): Cifras {
  const abiertas = convocatorias.filter((c) => c.estado === "abierto");
  return {
    abiertas: abiertas.length,
    plazas: abiertas.reduce((t, c) => t + (c.plazas ?? 0), 0),
    cierranSemana: abiertas.filter((c) => c.cierre && diasEntre(hoy, c.cierre) >= 0 && diasEntre(hoy, c.cierre) <= 6).length,
  };
}

/** Las tres fechas de cierre distintas más próximas (para las hojas de la ilustración). */
export function proximasFechas(convocatorias: Convocatoria[], hoy: string, n = 3): string[] {
  const fechas = new Set(
    convocatorias
      .filter((c) => c.estado === "abierto" && c.cierre && c.cierre >= hoy)
      .map((c) => c.cierre!)
      .sort(),
  );
  return [...fechas].slice(0, n).map(diaCorto);
}

export interface Fila {
  dia: string;
  estimado: boolean;
  titulo: string;
  ruta: string;
  detalle: string;
}

export interface Conversacion {
  corto: string;
  pregunta: string;
  /** Herramienta del MCP y sus parámetros, como los muestra un cliente MCP. */
  herramienta: string;
  parametros: string;
  total: number;
  /** Texto con «{n}» donde va el total en negrita. */
  intro: string;
  filas: Fila[];
  nota: string;
}

interface Guion {
  corto: string;
  pregunta: string;
  filtros: (hoy: string) => FiltrosBusqueda;
  intro: (n: number) => string;
}

const GUIONES: Guion[] = [
  {
    corto: "Administrativo en Andalucía",
    pregunta: "¿Qué oposiciones de administrativo hay abiertas en Andalucía y cuándo cierran?",
    filtros: () => ({ texto: "administrativo", lugar: "Andalucía" }),
    intro: (n) => `Hay {n} ${n === 1 ? "abierta. Es esta:" : "abiertas. Las que cierran antes:"}`,
  },
  {
    corto: "Policía local en Castilla y León",
    pregunta: "¿Hay plazas de policía local en Castilla y León?",
    filtros: () => ({ texto: "policía", lugar: "Castilla y León" }),
    intro: (n) => `Sí, hay {n} ${n === 1 ? "convocatoria abierta. Es esta:" : "convocatorias abiertas. Las más próximas:"}`,
  },
  {
    corto: "Bombero en Andalucía",
    pregunta: "Quiero ser bombero en Andalucía, ¿qué hay ahora?",
    filtros: () => ({ texto: "bombero", lugar: "Andalucía" }),
    intro: () => "Ahora mismo hay {n}:",
  },
  {
    corto: "Con bachillerato, esta semana",
    pregunta: "Tengo bachillerato, ¿qué cierra esta semana con más plazas?",
    filtros: (hoy) => ({ grupo: "C1", cierra_antes_de: sumarDias(hoy, 6), orden: "plazas" }),
    intro: (n) => `{n} del grupo C1 ${n === 1 ? "cierra esta semana. Es esta:" : "cierran esta semana. Las de más plazas:"}`,
  },
];

const abreviar = (organismo: string) => organismo.replace(/^Ayuntamiento de /i, "Ayto. de ");

function filaDe(c: ReturnType<typeof buscar>["convocatorias"][number]): Fila {
  const organismo = abreviar(c.organismo ?? "");
  // Provincia (o comunidad) entre paréntesis si el organismo no la nombra ya.
  const sitio = (c.lugar ?? "").split(" · ")[0];
  const conSitio = sitio && !normalizar(organismo).includes(normalizar(sitio)) ? `${organismo} (${sitio})` : organismo;
  const partes = [conSitio];
  if (c.plazas != null) partes.push(plural(c.plazas, "plaza", "plazas"));
  if (c.plazo?.estimado && c.plazo.presentar_antes_de) partes.push(`presenta antes del ${diaCorto(c.plazo.presentar_antes_de)}`);
  return {
    dia: c.plazo?.cierre ? diaCorto(c.plazo.cierre) : "—",
    estimado: Boolean(c.plazo?.estimado),
    titulo: c.titulo,
    ruta: `convocatoria/${encodeURIComponent(c.referencia)}/`,
    detalle: partes.filter(Boolean).join(" · "),
  };
}

const textoParametros = (f: FiltrosBusqueda) =>
  Object.entries(f)
    .filter(([k, v]) => k !== "limite" && v != null)
    .map(([k, v]) => `${k}: ${JSON.stringify(v)}`)
    .join(", ");

/** Conversaciones de ejemplo con los datos del día. Se omiten las que no tienen resultados. */
export function conversaciones(datos: Datos, hoy: string): Conversacion[] {
  const ctx = { hoy, origen: "https://localhost", base: "/" };
  return GUIONES.flatMap((g) => {
    const filtros = g.filtros(hoy);
    const r = buscar(datos, { ...filtros, limite: 3 }, ctx);
    if (r.total === 0) return [];
    const filas = r.convocatorias.map(filaDe);
    return [
      {
        corto: g.corto,
        pregunta: g.pregunta,
        herramienta: "buscar_convocatorias",
        parametros: textoParametros(filtros),
        total: r.total,
        intro: g.intro(r.total),
        filas,
        nota: filas.some((f) => f.estimado)
          ? "Las fechas aproximadas se calculan desde la publicación: presenta un día antes. Basado en datos del BOE."
          : "Basado en datos del BOE. Confirma la fecha exacta en las bases.",
      },
    ];
  });
}
