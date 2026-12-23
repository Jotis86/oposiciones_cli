// Datos de la portada, calculados al construir con el mismo código que usa el servidor MCP:
// cifras del día, fechas de la ilustración y las conversaciones de ejemplo de la demo.
import type { Convocatoria } from "./datos";
import { buscar, proximosCierres, verConvocatoria, type Contexto, type Datos, type FiltrosBusqueda } from "./mcp/consultas";
import { aQueMePuedoPresentar } from "./mcp/estudios";
import { comoVa } from "./mcp/seguimiento";
import { masReciente, type Lector } from "./mcp/texto";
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
  /** Ruta de la ficha, o dirección completa si el enlace es al BOE. */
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
  | { tipo: "lista"; filas: Fila[]; nota?: string }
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
  /** Convocatorias que enseña (para no repetirlas entre ejemplos). */
  referencias: string[];
}

const abreviar = (organismo: string) => organismo.replace(/^Ayuntamiento de /i, "Ayto. de ").replace(/^Universidad /i, "Univ. ");

/** Consejo para una fecha estimada; sin margen (cierra hoy o mañana) no hay fecha que dar. */
const consejo = (antes: string | null) => (antes ? `presenta antes del ${diaCorto(antes)}` : "presenta cuanto antes");

/** Título para la demo: si junta varios puestos, el que se ha buscado (o el primero) «y otros puestos». */
export function tituloCorto(titulo: string, buscado = ""): string {
  const puestos = titulo.split(";").map((p) => p.trim()).filter(Boolean);
  const elegido = puestos.find((p) => buscado && normalizar(p).includes(normalizar(buscado))) ?? puestos[0] ?? titulo;
  const corto = elegido.length > 64 ? `${elegido.slice(0, 64).replace(/\s+\S*$/, "")}…` : elegido;
  return puestos.length > 1 ? `${corto} y otros puestos` : corto;
}

type Resumen = ReturnType<typeof buscar>["convocatorias"][number];

function filaDe(c: Resumen, buscado?: string): Fila {
  const organismo = abreviar(c.organismo ?? "");
  // Provincia (o comunidad) entre paréntesis si el organismo no la nombra ya.
  const sitio = (c.lugar ?? "").split(" · ")[0];
  const conSitio = sitio && !normalizar(organismo).includes(normalizar(sitio)) ? `${organismo} (${sitio})` : organismo;
  const partes = [conSitio];
  if (c.plazas != null) partes.push(plural(c.plazas, "plaza", "plazas"));
  if (c.plazo?.estimado) partes.push(consejo(c.plazo.presentar_antes_de));
  return {
    dia: c.plazo?.cierre ? diaCorto(c.plazo.cierre) : "—",
    estimado: Boolean(c.plazo?.estimado),
    titulo: tituloCorto(c.titulo, buscado),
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
  const r = buscar(datos, { ...filtros, limite: 2 }, ctx);
  if (r.total === 0) return null;
  const filas = r.convocatorias.map((c) => filaDe(c, filtros.texto));
  const referencias = r.convocatorias.map((c) => c.referencia);
  return {
    corto: "Administrativo en Andalucía",
    pregunta: "¿Hay oposiciones de administrativo en Andalucía?",
    llamadas: [{ herramienta: "buscar_convocatorias", parametros: parametros(filtros), resultado: resultados(r.total) }],
    total: r.total,
    intro: `Hay {n} ${r.total === 1 ? "abierta. Es esta:" : "abiertas. Las que cierran antes:"}`,
    cuerpo: { tipo: "lista", filas },
    referencias,
  };
}


// Puestos con muchas convocatorias locales: para la demo de «ver una» se usa el primero que tenga
// hoy alguna con el boletín de las bases identificado (el dato que más falta hace en las locales,
// que el BOE solo anuncia). Tasa y temario no: casi ningún anuncio del BOE los trae.
const PUESTOS: [string, string][] = [
  ["policía local", "Policía local: ¿cuál cierra antes y dónde están las bases?"],
  ["auxiliar administrativo", "Auxiliar administrativo: ¿cuál cierra antes y dónde están las bases?"],
  ["administrativo", "Administrativo: ¿cuál cierra antes y dónde están las bases?"],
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
      const sitio = (v.lugar ?? "").split(" · ")[0];
      const organismo = abreviar(v.organismo ?? "");
      const donde = sitio && !normalizar(organismo).includes(normalizar(sitio)) ? `${organismo} (${sitio})` : organismo;
      const plazas = v.plazas != null ? plural(v.plazas, "plaza", "plazas") : "Plazas sin indicar";
      filas.push({ clave: "Qué", valor: [plazas, donde].filter(Boolean).join(" · ") });
      filas.push({
        clave: "Plazo",
        valor: v.plazo.estimado
          ? `${diaCorto(v.plazo.cierre)} aprox. · ${consejo(v.plazo.presentar_antes_de)}`
          : `Hasta el ${diaCorto(v.plazo.cierre)}`,
      });
      filas.push({ clave: "Bases", valor: bases });
      const enlaces = [{ texto: "Ver ficha", href: rutaFicha(v.referencia), externo: false }];
      if (v.url_oficial) enlaces.push({ texto: "Anuncio del BOE", href: v.url_oficial, externo: true });
      return {
        corto: texto.charAt(0).toUpperCase() + texto.slice(1),
        pregunta,
        llamadas: [
          { herramienta: "buscar_convocatorias", parametros: parametros({ texto }), resultado: resultados(r.total) },
          { herramienta: "ver_convocatoria", parametros: parametros({ referencia: v.referencia }), resultado: "ficha completa" },
        ],
        total: r.total,
        intro: `Hay {n} abiertas. La que cierra antes es «${tituloCorto(v.titulo, texto)}»:`,
        cuerpo: { tipo: "ficha", datos: filas, enlaces },
        referencias: [v.referencia],
      };
    }
  }
  return null;
}

// Provincias con muchas convocatorias (por orden). Nombres que no estén contenidos en el de su
// comunidad: «Valencia» también encontraría toda la «Comunitat Valenciana».
const PROVINCIAS = ["Barcelona", "Madrid", "Alicante", "Sevilla", "Zaragoza", "Málaga"];

/** Reserva de la 3. Qué hay en una provincia: la primera de la lista con al menos 5 abiertas. */
function conversacionProvincia(datos: Datos, ctx: Contexto, yaMostradas: Set<string>): Conversacion | null {
  for (const lugar of PROVINCIAS) {
    const r = buscar(datos, { lugar, limite: 10 }, ctx);
    if (r.total < 5) continue;
    // Sin repetir las que ya salen en otro ejemplo de la demo.
    const elegidas = r.convocatorias.filter((c) => !yaMostradas.has(c.referencia)).slice(0, 2);
    const filas = elegidas.map((c) => filaDe(c));
    return {
      corto: `Abiertas en ${lugar}`,
      pregunta: `¿Qué hay abierto en ${lugar}?`,
      llamadas: [{ herramienta: "buscar_convocatorias", parametros: parametros({ lugar }), resultado: resultados(r.total) }],
      total: r.total,
      intro: `Hay {n} abiertas en ${lugar}. Las que cierran antes:`,
      cuerpo: { tipo: "lista", filas },
      referencias: elegidas.map((c) => c.referencia),
    };
  }
  return null;
}

/** 3. A qué me puedo presentar: dos puestos distintos de los que encajan, con plazo de sobra. */
function conversacionEstudios(datos: Datos, ctx: Contexto, yaMostradas: Set<string>): Conversacion | null {
  const estudios = "bachillerato";
  if (!datos.meta.estudios?.[estudios]) return null;
  const r = aQueMePuedoPresentar(datos, { estudios, limite: 50 }, ctx);
  const vistos = new Set<string>();
  // Primero, puestos que no salen ya en los otros ejemplos.
  const repetido = (c: { titulo: string }) => Number(/administrativ|polic[ií]a/i.test(c.titulo));
  const elegidas = [...(r.encajan.convocatorias ?? [])].sort((a, b) => repetido(a) - repetido(b)).filter((c) => {
    // Un solo puesto y grupo (así todas sus plazas son de ese nivel), sin avisos y a tiempo de
    // presentarse: el ejemplo tiene que ser claro.
    if (typeof c.grupo !== "string" || c.plazas == null) return false;
    if (yaMostradas.has(c.referencia) || c.titulo.includes(";") || c.titulo.length > 36 || c.aviso_datos || !c.plazo) return false;
    if (c.plazo.estimado && !c.plazo.presentar_antes_de) return false;
    // Que el detalle quepa en una línea en el ordenador: si no, estira la caja del chat.
    if (filaDe(c as unknown as Resumen).detalle.length > 90) return false;
    // «Auxiliar administrativo/a» y «Administrativo/a» se parecen demasiado: cuenta la última palabra.
    const puesto = normalizar(c.titulo).replace(/\/\w+/g, "").split(/\s+/).at(-1) ?? "";
    if (vistos.has(puesto)) return false;
    vistos.add(puesto);
    return true;
  }).slice(0, 2).sort((a, b) => (a.plazo?.cierre ?? "").localeCompare(b.plazo?.cierre ?? ""));
  if (elegidas.length < 2) return null;
  const dudosas = r.dudosas.total;
  return {
    corto: "Tengo bachillerato",
    pregunta: "Tengo bachillerato, ¿a qué me puedo presentar?",
    llamadas: [{ herramienta: "a_que_me_puedo_presentar", parametros: parametros({ estudios }), resultado: `${r.encajan.total} encajan` }],
    total: r.encajan.total,
    intro: "Por estudios, encajas en {n}. Dos de ellas:",
    cuerpo: {
      tipo: "lista",
      filas: elegidas.map((c) => filaDe(c as unknown as Resumen)),
      nota: dudosas ? `Otras ${dudosas} son dudosas: mira sus bases.` : undefined,
    },
    referencias: elegidas.map((c) => c.referencia),
  };
}

// Oposiciones conocidas del Estado con novedades en el BOE casi todo el año. Se usa la primera que
// las tenga recientes; el patrón busca su convocatoria de acceso libre entre las que se pueden seguir.
const SEGUIDAS: { corto: string; nombre: string; patron: RegExp }[] = [
  { corto: "Prisiones", nombre: "Ayudantes de Prisiones", patron: /acceso libre.*ayudantes de instituciones penitenciarias/i },
  { corto: "Guardia Civil", nombre: "Guardia Civil", patron: /pruebas selectivas.*escala de cabos y guardias/i },
  { corto: "Policía Nacional", nombre: "Policía Nacional", patron: /oposici[oó]n libre.*escuela nacional de polic[ií]a/i },
];
const DIAS_NOVEDAD = 120;

/** Lo que publica cada anuncio, en corto. Sin regla clara no se resume (null). */
export function novedadCorta(que: string): string | null {
  const examen = /fecha.*(?:prueba|ejercicio)/i.test(que) ? " y fecha del examen" : "";
  if (/nombramiento/i.test(que)) return "Nombramientos";
  if (/provisional.*admitid/i.test(que)) return `Lista provisional de admitidos${examen}`;
  if (/definitiva.*admitid/i.test(que)) return `Lista definitiva de admitidos${examen}`;
  if (/admitid/i.test(que)) return `Lista de admitidos${examen}`;
  if (/aprobad.*fase de oposici[oó]n/i.test(que)) return "Aprobados de la fase de oposición";
  if (/aprobad|han superado/i.test(que)) return "Lista de aprobados";
  if (/tribunal/i.test(que)) return "Cambios en el tribunal";
  return null;
}

/** 4. Cómo va la mía: lo último que ha publicado el BOE de una oposición conocida. Es la única que
 *  consulta el BOE al construir la web; si falla o no hay novedades, null (sale otro ejemplo). */
export async function conversacionSeguimiento(datos: Datos, hoy: string, leer: Lector): Promise<Conversacion | null> {
  const ctx: Contexto = { hoy, origen: "https://localhost", base: "/" };
  for (const { corto, nombre, patron } of SEGUIDAS) {
    const suyas = (datos.seguibles ?? []).filter((s) => patron.test(s.titulo)).sort((a, b) => masReciente(a.referencia, b.referencia));
    // La última puede no tener novedades aún: se mira también la anterior.
    for (const { referencia } of suyas.slice(0, 2)) {
      const r = await comoVa(datos, { referencia }, ctx, leer).catch(() => null);
      if (!r || !("novedades" in r) || !r.novedades) continue;
      const filas = r.novedades.slice(0, 3).flatMap((n) => {
        const titulo = novedadCorta(n.que);
        return titulo && n.publicado ? [{ fecha: n.publicado, titulo, url: n.url }] : [];
      });
      if (filas.length < 2 || diasEntre(filas[0].fecha, hoy) > DIAS_NOVEDAD) continue;
      return {
        corto: `Cómo va ${corto}`,
        pregunta: `¿Cómo va la oposición de ${nombre}?`,
        llamadas: [{ herramienta: "como_va_mi_convocatoria", parametros: parametros({ referencia }), resultado: plural(r.total, "novedad", "novedades") }],
        total: r.total,
        intro: "Lo último que ha publicado el BOE:",
        cuerpo: { tipo: "lista", filas: filas.map((f) => ({ dia: diaCorto(f.fecha), estimado: false, titulo: f.titulo, ruta: f.url, detalle: "" })) },
        referencias: [referencia],
      };
    }
  }
  return null;
}

/** Reserva de la 4. Próximos cierres en otra provincia: cuántas cierran cada día de las dos próximas semanas. */
function conversacionCierres(datos: Datos, ctx: Contexto, usada: string | null): Conversacion | null {
  const MAX_DIAS = 4;
  for (const lugar of [...PROVINCIAS.slice(2), ...PROVINCIAS.slice(0, 2)]) {
    if (lugar === usada) continue;
    const r = proximosCierres(datos, { dias: 14, lugar }, ctx);
    if (r.total < 4) continue;
    const dias = r.por_dia.slice(0, MAX_DIAS);
    const resto = r.por_dia.length - dias.length;
    const aprox = dias.some((d) => d.convocatorias.some((c) => c.plazo?.estimado));
    return {
      corto: `Cierres en ${lugar}`,
      pregunta: `¿Qué cierra en ${lugar} estas dos semanas?`,
      llamadas: [{ herramienta: "proximos_cierres", parametros: parametros({ dias: 14, lugar }), resultado: plural(r.total, "cierre", "cierres") }],
      total: r.total,
      intro: `En ${lugar} ${r.total === 1 ? "cierra {n}" : "cierran {n}"} en 14 días${aprox ? " (fechas aprox.)" : ""}. ${resto > 0 ? "Los primeros días:" : "Por día:"}`,
      cuerpo: {
        tipo: "barras",
        barras: dias.map((d) => ({ etiqueta: diaCorto(d.fecha), valor: d.total })),
      },
      referencias: [],
    };
  }
  return null;
}

/** Conversaciones de ejemplo con los datos del día: preguntas que hace un opositor, con datos
 *  que el BOE trae casi siempre (puesto, lugar, plazo y boletín de las bases). Se omiten las vacías.
 *  `seguimiento` se calcula aparte porque consulta el BOE. */
export function conversaciones(datos: Datos, hoy: string, seguimiento: Conversacion | null = null): Conversacion[] {
  const ctx: Contexto = { hoy, origen: "https://localhost", base: "/" };
  const busqueda = conversacionBusqueda(datos, ctx);
  const ficha = conversacionFicha(datos, ctx);
  const mostradas = new Set([...(busqueda?.referencias ?? []), ...(ficha?.referencias ?? [])]);
  const estudios = conversacionEstudios(datos, ctx, mostradas);
  const provincia = estudios ? null : conversacionProvincia(datos, ctx, mostradas);
  const usada = provincia ? provincia.corto.replace("Abiertas en ", "") : null;
  return [busqueda, ficha, estudios ?? provincia, seguimiento ?? conversacionCierres(datos, ctx, usada)].filter(
    (c): c is Conversacion => c !== null,
  );
}
