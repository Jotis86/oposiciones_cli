// Datos de la portada, calculados al construir con el mismo código que usa el servidor MCP:
// cifras del día, fechas de la ilustración y las conversaciones de ejemplo de la demo.
import type { Convocatoria } from "./datos";
import { buscar, proximosCierres, verConvocatoria, type Contexto, type Datos, type FiltrosBusqueda } from "./mcp/consultas";
import { diasEntre, fecha, frase, normalizar, numero, plural } from "./formato";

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

/** Una llamada a una herramienta del MCP, como la muestra un cliente MCP. */
export interface Llamada {
  herramienta: string;
  parametros: string;
  resultado: string;
}

/** Cuerpo de la respuesta: lista de convocatorias, ficha de una o barras con cifras. */
export type Cuerpo =
  | { tipo: "lista"; filas: Fila[] }
  | { tipo: "ficha"; datos: { clave: string; valor: string }[]; enlaces: { texto: string; href: string; externo: boolean }[] }
  | { tipo: "barras"; barras: { etiqueta: string; valor: number; detalle?: string }[] };

export interface Conversacion {
  corto: string;
  pregunta: string;
  llamadas: Llamada[];
  total: number;
  /** Texto con «{n}» donde va el total en negrita. */
  intro: string;
  cuerpo: Cuerpo;
  nota: string;
  /** Convocatorias que enseña (para no repetirlas entre ejemplos). */
  referencias: string[];
}

const abreviar = (organismo: string) => organismo.replace(/^Ayuntamiento de /i, "Ayto. de ");
const BOE = "Basado en datos del BOE.";
const NOTA_ESTIMADAS = "Las fechas aproximadas se calculan desde la publicación: presenta un día antes. " + BOE;

type Resumen = ReturnType<typeof buscar>["convocatorias"][number];

function filaDe(c: Resumen): Fila {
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
    ruta: rutaFicha(c.referencia),
    detalle: partes.filter(Boolean).join(" · "),
  };
}

const rutaFicha = (ref: string) => `convocatoria/${encodeURIComponent(ref)}/`;

const parametros = (f: object) =>
  Object.entries(f)
    .filter(([k, v]) => k !== "limite" && v != null)
    .map(([k, v]) => `${k}: ${JSON.stringify(v)}`)
    .join(", ");

const resultados = (n: number) => plural(n, "resultado", "resultados");

/** 1. Buscar: la lista de las que cierran antes. */
function conversacionBusqueda(datos: Datos, ctx: Contexto): Conversacion | null {
  const filtros: FiltrosBusqueda = { texto: "administrativo", lugar: "Andalucía" };
  const r = buscar(datos, { ...filtros, limite: 3 }, ctx);
  if (r.total === 0) return null;
  const filas = r.convocatorias.map(filaDe);
  const referencias = r.convocatorias.map((c) => c.referencia);
  return {
    corto: "Administrativo en Andalucía",
    pregunta: "¿Qué oposiciones de administrativo hay abiertas en Andalucía y cuándo cierran?",
    llamadas: [{ herramienta: "buscar_convocatorias", parametros: parametros(filtros), resultado: resultados(r.total) }],
    total: r.total,
    intro: `Hay {n} ${r.total === 1 ? "abierta. Es esta:" : "abiertas. Las que cierran antes:"}`,
    cuerpo: { tipo: "lista", filas },
    nota: filas.some((f) => f.estimado) ? NOTA_ESTIMADAS : `${BOE} Confirma la fecha exacta en las bases.`,
    referencias,
  };
}


// Puestos con muchas convocatorias locales: para la demo de «ver una» se usa el primero que tenga
// hoy alguna con el boletín de las bases identificado (el dato que más falta hace en las locales,
// que el BOE solo anuncia). Tasa y temario no: casi ningún anuncio del BOE los trae.
const PUESTOS: [string, string][] = [
  ["policía local", "Quiero ser policía local, ¿cuál cierra antes y dónde están sus bases?"],
  ["auxiliar administrativo", "Busco auxiliar administrativo: ¿cuál cierra antes y dónde están sus bases?"],
  ["administrativo", "Busco administrativo: ¿cuál cierra antes y dónde están sus bases?"],
];

/** «Boletín Oficial de la Provincia de Tarragona», sacado del aviso «… están en el «…»». */
const boletin = (aviso: string | null | undefined) => aviso?.match(/«([^»]+)»/)?.[1] ?? null;

/** 2. Buscar y ver una: la que cierra antes de un puesto común, con dónde están sus bases. */
function conversacionFicha(datos: Datos, ctx: Contexto): Conversacion | null {
  for (const [texto, pregunta] of PUESTOS) {
    const r = buscar(datos, { texto, limite: 50 }, ctx);
    // Mejor una de un solo puesto: en las que juntan varios, las plazas no son todas de este.
    const unPuesto = (t: string) => !t.includes(";");
    const orden = [...r.convocatorias.filter((x) => unPuesto(x.titulo)), ...r.convocatorias.filter((x) => !unPuesto(x.titulo))];
    for (const x of orden) {
      const v = verConvocatoria(datos, x.referencia, ctx);
      const bases = boletin(v?.requisitos.donde_estan_las_bases);
      if (!v || !bases || !v.plazo?.cierre) continue;
      const filas: { clave: string; valor: string }[] = [];
      filas.push({ clave: "Plazas", valor: v.plazas != null ? String(numero(v.plazas)) : "El anuncio no lo indica" });
      if (v.lugar) filas.push({ clave: "Dónde", valor: `${abreviar(v.organismo ?? "")}${v.lugar ? ` · ${v.lugar}` : ""}` });
      filas.push({
        clave: "Plazo",
        valor: v.plazo.estimado
          ? `Hasta hacia el ${diaCorto(v.plazo.cierre)} (aprox.): presenta antes del ${diaCorto(v.plazo.presentar_antes_de ?? v.plazo.cierre)}`
          : `Hasta el ${diaCorto(v.plazo.cierre)}`,
      });
      filas.push({ clave: "Bases", valor: bases });
      if (v.fecha_publicacion) filas.push({ clave: "Anuncio", valor: `BOE del ${diaCorto(v.fecha_publicacion)}` });
      const enlaces = [{ texto: "Ficha completa", href: rutaFicha(v.referencia), externo: false }];
      if (v.url_oficial) enlaces.push({ texto: "Anuncio en el BOE", href: v.url_oficial, externo: true });
      return {
        corto: texto.charAt(0).toUpperCase() + texto.slice(1),
        pregunta,
        llamadas: [
          { herramienta: "buscar_convocatorias", parametros: parametros({ texto }), resultado: resultados(r.total) },
          { herramienta: "ver_convocatoria", parametros: parametros({ referencia: v.referencia }), resultado: "ficha completa" },
        ],
        total: r.total,
        intro: `Hay {n} abiertas. La que cierra antes es «${v.titulo}»:`,
        cuerpo: { tipo: "ficha", datos: filas, enlaces },
        nota: `Las bases y el temario están en ese boletín; el BOE solo publica el anuncio. ${BOE}`,
        referencias: [v.referencia],
      };
    }
  }
  return null;
}

// Provincias con muchas convocatorias (por orden). Nombres que no estén contenidos en el de su
// comunidad: «Valencia» también encontraría toda la «Comunitat Valenciana».
const PROVINCIAS = ["Barcelona", "Madrid", "Alicante", "Sevilla", "Zaragoza", "Málaga"];

/** 3. Qué hay en una provincia: la primera de la lista con al menos 5 abiertas. */
function conversacionProvincia(datos: Datos, ctx: Contexto, yaMostradas: Set<string>): Conversacion | null {
  for (const lugar of PROVINCIAS) {
    const r = buscar(datos, { lugar, limite: 10 }, ctx);
    if (r.total < 5) continue;
    // Sin repetir las que ya salen en otro ejemplo de la demo.
    const elegidas = r.convocatorias.filter((c) => !yaMostradas.has(c.referencia)).slice(0, 3);
    const filas = elegidas.map(filaDe);
    return {
      corto: `Abiertas en ${lugar}`,
      pregunta: `¿Qué oposiciones hay abiertas en ${lugar}?`,
      llamadas: [{ herramienta: "buscar_convocatorias", parametros: parametros({ lugar }), resultado: resultados(r.total) }],
      total: r.total,
      intro: `Hay {n} abiertas en ${lugar}. Las que cierran antes:`,
      cuerpo: { tipo: "lista", filas },
      nota: filas.some((f) => f.estimado) ? NOTA_ESTIMADAS : `${BOE} Confirma la fecha exacta en las bases.`,
      referencias: elegidas.map((c) => c.referencia),
    };
  }
  return null;
}

/** 4. Próximos cierres en otra provincia: cuántas cierran cada día de las dos próximas semanas. */
function conversacionCierres(datos: Datos, ctx: Contexto, usada: string | null): Conversacion | null {
  const MAX_DIAS = 6;
  for (const lugar of [...PROVINCIAS.slice(2), ...PROVINCIAS.slice(0, 2)]) {
    if (lugar === usada) continue;
    const r = proximosCierres(datos, { dias: 14, lugar }, ctx);
    if (r.total < 4) continue;
    const dias = r.por_dia.slice(0, MAX_DIAS);
    const resto = r.por_dia.length - dias.length;
    return {
      corto: `Cierres en ${lugar}`,
      pregunta: `¿Qué cierra en las próximas dos semanas en ${lugar}?`,
      llamadas: [{ herramienta: "proximos_cierres", parametros: parametros({ dias: 14, lugar }), resultado: plural(r.total, "cierre", "cierres") }],
      total: r.total,
      intro: `En ${lugar} ${r.total === 1 ? "cierra {n}" : "cierran {n}"} en los próximos 14 días. Por día:`,
      cuerpo: {
        tipo: "barras",
        barras: dias.map((d) => ({ etiqueta: diaCorto(d.fecha), valor: d.total, detalle: d.convocatorias[0] ? frase(d.convocatorias[0].titulo) : undefined })),
      },
      nota: `${resto > 0 ? `Y ${plural(resto, "día", "días")} más con cierres. ` : ""}Muchas fechas son aproximadas: presenta un día antes. ${BOE}`,
      referencias: [],
    };
  }
  return null;
}

/** Conversaciones de ejemplo con los datos del día: preguntas que hace un opositor, con datos
 *  que el BOE trae casi siempre (puesto, lugar, plazo y boletín de las bases). Se omiten las vacías. */
export function conversaciones(datos: Datos, hoy: string): Conversacion[] {
  const ctx: Contexto = { hoy, origen: "https://localhost", base: "/" };
  const busqueda = conversacionBusqueda(datos, ctx);
  const ficha = conversacionFicha(datos, ctx);
  const mostradas = new Set([...(busqueda?.referencias ?? []), ...(ficha?.referencias ?? [])]);
  const provincia = conversacionProvincia(datos, ctx, mostradas);
  const usada = provincia ? provincia.corto.replace("Abiertas en ", "") : null;
  return [busqueda, ficha, provincia, conversacionCierres(datos, ctx, usada)].filter(
    (c): c is Conversacion => c !== null,
  );
}
