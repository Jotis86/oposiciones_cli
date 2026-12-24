// Lee los JSON de `oposiciones exportar` al construir la web. Aquí no hay reglas de negocio:
// plazos, grupos y requisitos ya vienen calculados por el CLI.
import { existsSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";

export const SCHEMA_VERSION = 1;

export interface Plazo {
  inicio: string | null;
  fin: string | null;
  estimado: boolean;
  mas_informacion: string | null;
}

export interface Disposicion {
  id: string | null;
  descripcion: string | null;
  fuente: string | null;
  fecha_disposicion: string | null;
  fecha_publicacion: string | null;
  mas_informacion: string | null;
}

export interface Convocatoria {
  referencia: string;
  titulo: string | null;
  organismo: string | null;
  ambito: string | null;
  comunidad: string | null;
  provincia: string | null;
  grupo_codigo: string | null;
  grupo_origen: string | null;
  grupos?: string[];
  grupo_incompleto?: boolean;
  /** Personal laboral: no tiene grupo A1-C2, lo clasifica su convenio. */
  laboral?: boolean;
  /** Policía Local o bomberos: el título a veces solo dice «Cabo». */
  servicios?: string[];
  /** El BOE abrió un plazo nuevo después de la convocatoria original. */
  plazo_reabierto?: boolean;
  grupo: string | null;
  cuerpo: string | null;
  seleccion: string | null;
  via: string | null;
  tipo: string | null;
  fecha_publicacion: string | null;
  fecha_disposicion: string | null;
  cierre: string | null;
  cierre_estimado: boolean;
  dias_restantes: number | null;
  estado: "abierto" | "proximo" | "cerrado" | "desconocido";
  plazas: number | null;
  plazas_libres: number | null;
  plazas_internas: number | null;
  plazas_discapacidad: number | null;
  plazas_detalle: Record<string, number | null>;
  fuente: "PAG" | "BOE" | "DOG" | "CYL" | "BOPV" | "BOJA";
  descripcion: string | null;
  titulacion: string | null;
  /** «convenio»: no la dice la convocatoria, sino el convenio del personal laboral. */
  titulacion_origen?: "convenio";
  /** A1 o A2 en la que vale cualquier título universitario de ese nivel. */
  titulacion_generica?: boolean;
  exige_doctorado?: boolean;
  /** Sin grupo, pero el anuncio dice el título: grupo de nivel equivalente (no el de la plaza). */
  nivel_exigido?: string;
  requisitos: string | null;
  observaciones: string | null;
  nivel_titulacion: string | null;
  unidad: string | null;
  boe_id: string | null;
  diario: string | null;
  /** Solo sin fecha de cierre: la frase del anuncio que da el plazo. */
  plazo_segun_anuncio?: string | null;
  plazos: Plazo[];
  disposiciones: Disposicion[];
  enlaces: { pdf: string | null; info: string | null; pruebas: string | null; web: string | null };
  // Solo si se exportó con --requisitos: null si no se pudo analizar.
  analisis?: Analisis | null;
}

export interface Dato {
  valor: unknown;
  confianza: number | null;
  evidencia: string | null;
}

/** Número de un boletín, tal como lo cita el anuncio. `url` es la página del boletín y `url_fecha`,
 *  si se conoce, la de ese día; ninguna es la del anuncio. */
export interface CitaBoletin {
  boletin: string;
  numero: string | null;
  fecha: string | null;
  url: string;
  url_fecha?: string | null;
}

export interface Analisis {
  titulacion: Dato | null;
  /** Con plazas de varios grupos, `valor` es null y `por_grupo` da la de cada uno. */
  tasa: (Dato & { por_grupo?: { grupo: string; libre: number | null; interna: number | null }[] }) | null;
  requisitos: string[];
  pruebas: string[];
  plazas: Dato | null;
  temario: {
    temas: number | null;
    rango: [number, number] | null;
    programa: string | null;
    bloques: { titulo: string | null; desde: number | null; hasta: number | null; temas: number }[] | null;
  } | null;
  /** Dónde se publicaron las bases, si el BOE solo anuncia la convocatoria. */
  bases?: (CitaBoletin & { tambien_en: CitaBoletin[]; rectificaciones: CitaBoletin[] }) | null;
  avisos: string[];
  fuente: { tipo: string | null; url: string | null };
}

/** Qué grupos encajan con un nivel de estudios (ver `niveles.para_web` en el CLI). */
export interface ReglasEstudios {
  grupos: string[];
  /** Encajan por nivel, pero hay que confirmar que el título vale. */
  por_confirmar: Record<string, "carrera_concreta" | "tecnico_superior">;
  /** Accesibles por promoción interna sin el título, por antigüedad. */
  interna_sin_titulo: string[];
  doctorado: boolean;
}

export interface Meta {
  schema_version: number;
  indice_actualizado: string | null;
  estados_a_fecha: string;
  seleccion: { solo_vigentes: boolean; incluye_bolsas: boolean; requisitos: boolean; fuentes?: string[] };
  totales: {
    convocatorias: number;
    por_fuente: Record<string, number>;
    por_estado: Record<string, number>;
  };
  fuente_pag: Record<string, string>;
  cobertura_boe: {
    boe_dias: number;
    boe_dias_total: number;
    completa: boolean;
    boe_desde: string;
  } | null;
  /** Nombre normalizado -> comunidad o provincia (ver `geografia.lugares` en el CLI). */
  lugares: Record<string, { comunidad?: string; provincia?: string; isla?: string }>;
  estudios: Record<string, ReglasEstudios>;
  festivos_nacionales: string[];
  publicadas_por_semana: { semana: string; convocatorias: number }[];
  aviso: string;
  atribucion: { nombre: string; titular: string; cita: string; url: string; condiciones: string }[];
}

const DIRECTORIO = resolve(process.env.OPOSICIONES_WEB_DATA || join(process.cwd(), "data"));

function leer<T>(nombre: string): T {
  const ruta = join(DIRECTORIO, nombre);
  if (!existsSync(ruta)) {
    throw new Error(
      `No encuentro ${ruta}. Genera los datos con \`npm run datos\` ` +
        "(o `oposiciones exportar --out web/data`) antes de construir la web.",
    );
  }
  const datos = JSON.parse(readFileSync(ruta, "utf-8")) as T & { schema_version?: number };
  if (datos.schema_version !== SCHEMA_VERSION) {
    throw new Error(
      `${nombre} tiene schema_version ${datos.schema_version}; esta web espera ${SCHEMA_VERSION}.`,
    );
  }
  return datos;
}

let cache: { meta: Meta; convocatorias: Convocatoria[] } | null = null;

export function datos() {
  if (!cache) {
    cache = {
      meta: leer<Meta>("meta.json"),
      convocatorias: leer<{ convocatorias: Convocatoria[] }>("convocatorias.json").convocatorias,
    };
  }
  return cache;
}

/** Abiertas o por abrir, las que cierran antes primero. */
export function vigentes(): Convocatoria[] {
  return datos()
    .convocatorias.filter((c) => c.estado === "abierto" || c.estado === "proximo")
    .sort(
      (a, b) =>
        (a.cierre ?? "9999").localeCompare(b.cierre ?? "9999") ||
        (b.plazas ?? 0) - (a.plazas ?? 0) ||
        a.referencia.localeCompare(b.referencia),
    );
}

/** ¿Los datos publicados incluyen el Punto de Acceso General? (exportar sin --solo-boe) */
export function conPag(): boolean {
  return (datos().meta.seleccion.fuentes ?? ["BOE", "PAG"]).includes("PAG");
}

/** ¿Los datos publicados incluyen el Diario Oficial de Galicia? (exportar con --con-doga) */
export function conDoga(): boolean {
  return (datos().meta.seleccion.fuentes ?? []).includes("DOG");
}

/** ¿Y los datos abiertos de la Junta de Castilla y León? (exportar con --con-cyl) */
export function conCyl(): boolean {
  return (datos().meta.seleccion.fuentes ?? []).includes("CYL");
}

/** ¿Y el Boletín Oficial del País Vasco? (exportar con --con-bopv) */
export function conBopv(): boolean {
  return (datos().meta.seleccion.fuentes ?? []).includes("BOPV");
}

/** ¿Y el Boletín Oficial de la Junta de Andalucía? (exportar con --con-boja) */
export function conBoja(): boolean {
  return (datos().meta.seleccion.fuentes ?? []).includes("BOJA");
}

/** Nombre de las fuentes publicadas, para «publicadas en …» y «a partir de los anuncios de …». */
export function origen(): { en: string; de: string } {
  return conPag()
    ? { en: "en el BOE y en el Punto de Acceso General", de: "del BOE y del Punto de Acceso General" }
    : { en: "en el Boletín Oficial del Estado (BOE)", de: "del Boletín Oficial del Estado (BOE)" };
}
