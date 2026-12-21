// Datos de la portada, calculados al construir con el mismo código que usa el servidor MCP:
// cifras del día, fechas de la ilustración y las conversaciones de ejemplo de la demo.
import type { Convocatoria } from "./datos";
import { buscar, proximosCierres, resumen, verConvocatoria, type Contexto, type Datos, type FiltrosBusqueda } from "./mcp/consultas";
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
  return {
    corto: "Administrativo en Andalucía",
    pregunta: "¿Qué oposiciones de administrativo hay abiertas en Andalucía y cuándo cierran?",
    llamadas: [{ herramienta: "buscar_convocatorias", parametros: parametros(filtros), resultado: resultados(r.total) }],
    total: r.total,
    intro: `Hay {n} ${r.total === 1 ? "abierta. Es esta:" : "abiertas. Las que cierran antes:"}`,
    cuerpo: { tipo: "lista", filas },
    nota: filas.some((f) => f.estimado) ? NOTA_ESTIMADAS : `${BOE} Confirma la fecha exacta en las bases.`,
  };
}

const TURNOS: [string, (d: Record<string, number | null | undefined>) => number | null][] = [
  ["libres", (d) => d.libres ?? null],
  ["promoción interna", (d) => d.internas ?? null],
  ["discapacidad", (d) => (d.discapacidad_general == null && d.discapacidad_intelectual == null ? null : (d.discapacidad_general ?? 0) + (d.discapacidad_intelectual ?? 0))],
];
const euros = (v: number) => `${v.toLocaleString("es-ES", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} €`;

// Oposiciones populares, de más a menos: la demo de «ver una» usa la primera que tenga hoy una
// convocatoria con tasa y temario en el anuncio (las locales casi nunca los traen en el BOE).
const POPULARES: [string, string][] = [
  ["Auxiliar Administrativo", "auxiliar administrativo"],
  ["Administrativo", "administrativo"],
  ["Policía Local", "policía local"],
  ["Policía Nacional", "policía nacional"],
  ["Guardia Civil", "guardia civil"],
  ["Bombero", "bombero"],
  ["Instituciones Penitenciarias", "instituciones penitenciarias"],
  ["Correos", "correos"],
  ["Auxilio Judicial", "auxilio judicial"],
  ["Tramitación Procesal", "tramitación procesal"],
  ["Gestión Procesal", "gestión procesal"],
  ["Agentes de Hacienda", "agentes hacienda"],
  ["Celador", "celador"],
  ["Enfermería", "enfermería"],
  ["Maestro", "maestro"],
];

/** «del Ministerio…», «de la Universidad…», «de Correos». */
function deOrganismo(o: string): string {
  if (/^(Ministerio|Ayuntamiento|Consejo|Consell|Instituto|Servicio|Cabildo|Organismo|Tribunal|Departamento)\b/.test(o)) return `del ${o}`;
  if (/^(Universidad|Diputación|Junta|Comunidad|Agencia|Consejería|Mancomunidad|Dirección|Secretaría|Subsecretaría|Entidad|Generalitat|Xunta|Administración)\b/.test(o)) return `de la ${o}`;
  return `de ${o}`;
}

/** 2. Buscar y ver una: una oposición conocida, con tasa, temario y plazo holgado. */
function conversacionFicha(datos: Datos, ctx: Contexto): Conversacion | null {
  const porRef = new Map(datos.convocatorias.map((c) => [c.referencia, c]));
  const completa = (c: Convocatoria | undefined): c is Convocatoria =>
    c != null && c.estado === "abierto" && c.cierre != null && diasEntre(ctx.hoy, c.cierre) >= 5 &&
    typeof c.analisis?.tasa?.valor === "number" && Boolean(c.analisis?.temario?.temas);
  for (const [nombre, texto] of POPULARES) {
    const r = buscar(datos, { texto, limite: 50 }, ctx);
    // De las que encuentra la búsqueda, la completa con más plazas.
    const elegida = r.convocatorias
      .map((x) => porRef.get(x.referencia))
      .filter(completa)
      .sort((a, b) => (b.plazas ?? 0) - (a.plazas ?? 0))[0];
    if (!elegida) continue;
    const v = verConvocatoria(datos, elegida.referencia, ctx);
    if (!v) continue;
    const a = elegida.analisis!;
    const filas: { clave: string; valor: string }[] = [];
    const det = (v.plazas_detalle ?? {}) as Record<string, number | null | undefined>;
    const turnos = TURNOS.map(([k, f]) => [k, f(det)] as const).filter(([, n]) => n != null && n !== 0);
    if (v.plazas != null) filas.push({ clave: "Plazas", valor: [String(numero(v.plazas)), ...turnos.map(([k, n]) => `${numero(n)} ${k}`)].join(" · ") });
    if (v.plazo?.cierre) {
      filas.push({
        clave: "Plazo",
        valor: v.plazo.estimado
          ? `Hasta hacia el ${diaCorto(v.plazo.cierre)} (aprox.): presenta antes del ${diaCorto(v.plazo.presentar_antes_de ?? v.plazo.cierre)}`
          : `Hasta el ${diaCorto(v.plazo.cierre)}`,
      });
    }
    if (v.grupo?.codigo && v.grupo.titulacion_minima) filas.push({ clave: "Titulación", valor: `${v.grupo.titulacion_minima} (grupo ${v.grupo.codigo})` });
    filas.push({ clave: "Tasa", valor: euros(a.tasa!.valor as number) });
    const bloques = a.temario!.bloques?.length ?? 0;
    filas.push({ clave: "Temario", valor: `${plural(a.temario!.temas!, "tema", "temas")}${bloques > 1 ? ` en ${bloques} bloques` : ""}` });
    const enlaces = [{ texto: "Ficha completa", href: rutaFicha(elegida.referencia), externo: false }];
    if (v.url_oficial) enlaces.push({ texto: "Anuncio en el BOE", href: v.url_oficial, externo: true });
    const quien = `«${frase(elegida.titulo)}»${elegida.organismo ? `, ${deOrganismo(elegida.organismo)}` : ""}`;
    return {
      corto: nombre,
      pregunta: `¿Qué tasa y temario tiene la de ${nombre}?`,
      llamadas: [
        { herramienta: "buscar_convocatorias", parametros: parametros({ texto }), resultado: resultados(r.total) },
        { herramienta: "ver_convocatoria", parametros: parametros({ referencia: elegida.referencia }), resultado: "ficha completa" },
      ],
      total: r.total,
      intro: r.total === 1 ? `Es ${quien}. Según el anuncio:` : `Hay {n} abiertas; la de más plazas es ${quien}. Según el anuncio:`,
      cuerpo: { tipo: "ficha", datos: filas, enlaces },
      nota: `Resumen orientativo: valen siempre las bases. ${BOE}`,
    };
  }
  return null;
}

/** 3. Próximos cierres: cuántas cierran cada día de esta semana. */
function conversacionCierres(datos: Datos, ctx: Contexto): Conversacion | null {
  const r = proximosCierres(datos, { dias: 7 }, ctx);
  if (r.total === 0) return null;
  return {
    corto: "Lo que cierra esta semana",
    pregunta: "¿Qué oposiciones cierran esta semana?",
    llamadas: [{ herramienta: "proximos_cierres", parametros: parametros({ dias: 7 }), resultado: plural(r.total, "cierre", "cierres") }],
    total: r.total,
    intro: `${r.total === 1 ? "Cierra {n} convocatoria" : "Cierran {n} convocatorias"} en los próximos 7 días. Por día:`,
    cuerpo: {
      tipo: "barras",
      barras: r.por_dia.map((d) => ({ etiqueta: diaCorto(d.fecha), valor: d.total, detalle: d.convocatorias[0] ? frase(d.convocatorias[0].titulo) : undefined })),
    },
    nota: `Muchas fechas son aproximadas: presenta un día antes. ${BOE}`,
  };
}

/** 4. Resumen: dónde hay más convocatorias abiertas. */
function conversacionResumen(datos: Datos, ctx: Contexto): Conversacion | null {
  const r = resumen(datos, "comunidad", ctx);
  if (r.abiertas === 0) return null;
  return {
    corto: "Dónde hay más",
    pregunta: "¿En qué comunidades hay más oposiciones abiertas ahora mismo?",
    llamadas: [{ herramienta: "resumen_convocatorias", parametros: parametros({ por: "comunidad" }), resultado: plural(r.filas.length, "fila", "filas") }],
    total: r.abiertas,
    intro: "Hay {n} abiertas. Donde más:",
    cuerpo: {
      tipo: "barras",
      barras: r.filas.slice(0, 5).map((f) => ({ etiqueta: f.nombre, valor: f.convocatorias, detalle: plural(f.plazas, "plaza", "plazas") })),
    },
    nota: `Las plazas solo suman donde el anuncio las indica. ${BOE}`,
  };
}

/** Conversaciones de ejemplo con los datos del día, una por herramienta del MCP. Se omiten las vacías. */
export function conversaciones(datos: Datos, hoy: string): Conversacion[] {
  const ctx: Contexto = { hoy, origen: "https://localhost", base: "/" };
  return [conversacionBusqueda, conversacionFicha, conversacionCierres, conversacionResumen]
    .map((f) => f(datos, ctx))
    .filter((c): c is Conversacion => c !== null);
}
