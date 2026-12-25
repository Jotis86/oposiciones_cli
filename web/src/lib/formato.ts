// Solo presentación: nombres legibles, fechas y enlaces internos.
import type { Convocatoria } from "./datos";

const MINUSCULAS = new Set(["de", "del", "la", "las", "el", "los", "y", "e", "i", "en", "a", "o", "u", "al", "con", "por", "para"]);

// Los nombres del PAG vienen como "MADRID, COMUNIDAD DE" o "BALEARS (ILLES)".
const COMUNIDADES: Record<string, string> = {
  "MADRID, COMUNIDAD DE": "Comunidad de Madrid",
  "MURCIA, REGIÓN DE": "Región de Murcia",
  "RIOJA, LA": "La Rioja",
  "BALEARS, ILLES": "Illes Balears",
  "ASTURIAS, PRINCIPADO DE": "Asturias",
  "NAVARRA, COMUNIDAD FORAL DE": "Navarra",
  "COMUNITAT VALENCIANA": "Comunitat Valenciana",
  "CASTILLA-LA MANCHA": "Castilla-La Mancha",
  "CIUDAD DE MELILLA": "Melilla",
  "CIUDAD DE CEUTA": "Ceuta",
};

const PROVINCIAS: Record<string, string> = {
  "BALEARS (ILLES)": "Illes Balears",
  "PALMAS (LAS)": "Las Palmas",
  "CORUÑA (A)": "A Coruña",
  "RIOJA (LA)": "La Rioja",
};

/** "ARQUEÓLOGOS DE LA JUNTA" → "Arqueólogos de la Junta". */
export function titulo(texto: string | null | undefined): string {
  if (!texto) return "";
  return texto
    .toLocaleLowerCase("es")
    .split(/(\s+|-|\/)/)
    .map((palabra, i) =>
      i > 0 && MINUSCULAS.has(palabra)
        ? palabra
        : palabra.charAt(0).toLocaleUpperCase("es") + palabra.slice(1),
    )
    .join("");
}

/** Títulos de la fuente en mayúsculas → frase normal; los que ya vienen bien, intactos. */
export function frase(texto: string | null | undefined): string {
  if (!texto) return "";
  const limpio = texto.trim().replace(/\s+/g, " ").replace(/\.$/, "");
  const letras = limpio.replace(/[^\p{L}]/gu, "");
  const mayus = letras.replace(/[^\p{Lu}]/gu, "").length;
  const base = letras.length > 0 && mayus / letras.length > 0.6
    ? limpio
        .split(" ")
        // Se conservan siglas con puntos ("OO.AA.") y números romanos ("BLOQUE II:").
        .map((p) => ((/\./.test(p) && p.length <= 8) || /^[IVXLC]+[:.,;)]?$/.test(p) ? p : p.toLocaleLowerCase("es")))
        .join(" ")
    : limpio;
  return base.charAt(0).toLocaleUpperCase("es") + base.slice(1);
}

export function comunidad(valor: string | null | undefined): string {
  if (!valor) return "Estatal";
  return COMUNIDADES[valor] ?? titulo(valor);
}

export function provincia(valor: string | null | undefined): string {
  if (!valor) return "";
  return PROVINCIAS[valor] ?? titulo(valor);
}

export function lugar(c: { provincia: string | null; comunidad: string | null; ambito: string | null }): string {
  if (c.ambito === "NACIONAL" && !c.provincia) return "Toda España";
  if (c.ambito === "INTERNACIONAL") return "Internacional";
  const p = provincia(c.provincia);
  const com = c.comunidad ? comunidad(c.comunidad) : "";
  if (p && com && p !== com) return `${p} · ${com}`;
  return p || com || "Sin ubicación";
}

export function ambito(valor: string | null | undefined): string {
  const nombres: Record<string, string> = {
    LOCAL: "Ayuntamientos y diputaciones",
    NACIONAL: "Administración del Estado",
    AUTONÓMICO: "Comunidades autónomas",
    INTERNACIONAL: "Internacional",
  };
  return valor ? (nombres[valor] ?? titulo(valor)) : "Sin dato";
}

// Titulación mínima de cada grupo (art. 76 del EBEP). Orientativo: manda la convocatoria.
export const GRUPOS: Record<string, { corto: string; estudios: string }> = {
  A1: { corto: "A1", estudios: "Grado universitario" },
  A2: { corto: "A2", estudios: "Grado universitario" },
  B: { corto: "B", estudios: "Técnico Superior (FP)" },
  C1: { corto: "C1", estudios: "Bachillerato o Técnico (FP)" },
  C2: { corto: "C2", estudios: "ESO" },
  SIN: { corto: "AP", estudios: "Sin titulación" },
};

export function grupo(valor: string | null | undefined): string {
  if (!valor) return "Sin dato";
  return GRUPOS[valor] ? `${GRUPOS[valor].corto} · ${GRUPOS[valor].estudios}` : valor;
}

export const ORIGEN_GRUPO: Record<string, string> = {
  PAG: "según el PAG",
  anuncio: "según el anuncio",
  subescala: "deducido de la subescala",
  promocion: "deducido de la promoción interna",
  ley: "fijado por una norma",
  tasa: "deducido de la tasa de examen",
  BOE: "según el BOE",
};

/** Titulación que cita el anuncio, solo si vale para todas las plazas: con varios grupos el texto
 *  da la de cada uno y aquí llega la primera (la ESO de las plazas C2 en una con C1 y A2). */
export function titulacionUnica(c: Convocatoria): string | null {
  if ((c.grupos?.length ?? 0) > 1 || c.grupo_incompleto) return null;
  const leida = c.analisis?.titulacion?.valor;
  return c.titulacion ?? (typeof leida === "string" ? leida : null);
}

/** Diario en el que salió el anuncio, para nombrarlo («el anuncio del DOG»). */
export const diarioDe = (c: Convocatoria): "BOE" | "DOG" | "BOCYL" | "BOPV" | "BOJA" => (c.fuente === "DOG" || c.fuente === "BOPV" || c.fuente === "BOJA" ? c.fuente : c.fuente === "CYL" ? "BOCYL" : "BOE");

/** Estudios mínimos en pocas palabras: por el grupo o, sin él, por el título que piden. `null` si no se sabe. */
export function estudiosMinimos(c: Convocatoria): string | null {
  if (c.grupo_codigo) return GRUPOS[c.grupo_codigo]?.estudios ?? null;
  if (c.nivel_exigido) return GRUPOS[c.nivel_exigido]?.estudios ?? null;
  // El convenio va sin nivel solo cuando pide un título concreto de grado medio (tests/test_cyl.py lo comprueba).
  return c.titulacion_origen === "convenio" ? "Técnico (FP)" : null;
}

/** De dónde sale la titulación cuando no la dice la convocatoria. */
export const avisoTitulacion = (c: Convocatoria): string | undefined =>
  c.titulacion_origen === "convenio" ? "Es lo que pide el convenio del personal laboral de la Junta para esta categoría. Las bases pueden concretar algo más: compruébalo en la convocatoria oficial." : undefined;

/** Qué dato de titulación no da el anuncio, dicho claro. `null` si no falta nada. */
export function datoQueFalta(c: Convocatoria): { falta: "grupo" | "grupo_de_algunas_plazas" | "titulacion"; texto: string } | null {
  const hayTitulacion = !!(c.titulacion ?? c.analisis?.titulacion?.valor);
  if (c.grupo_codigo) return null;
  // Aquí no se lee el anuncio, sino un listado que no trae la titulación: no es que el anuncio no la diga.
  if (c.fuente === "CYL")
    return hayTitulacion ? null : { falta: c.laboral ? "titulacion" : "grupo", texto: "El listado de la Junta de Castilla y León no dice qué titulación piden." };
  // La API del BOPV no trae las tablas del PDF, y la titulación suele estar en una.
  if (c.fuente === "BOPV" && !hayTitulacion)
    return { falta: c.laboral ? "titulacion" : "grupo", texto: "No hemos podido leer qué titulación piden: puede estar en una tabla del PDF del BOPV." };
  // En el BOJA el anuncio trae las bases enteras: si falta es que no la hemos sabido leer.
  if (c.fuente === "BOJA" && !hayTitulacion)
    return { falta: c.laboral ? "titulacion" : "grupo", texto: "No hemos podido leer qué titulación piden: míralo en el anuncio del BOJA." };
  if (c.laboral)
    return hayTitulacion ? null : { falta: "titulacion", texto: `El anuncio del ${diarioDe(c)} no dice qué titulación piden: son plazas de personal laboral, y eso lo fijan las bases.` };
  if (c.grupos?.length)
    return c.grupo_incompleto
      ? {
          falta: "grupo_de_algunas_plazas",
          texto: `El anuncio del ${diarioDe(c)} solo permite saber el grupo de una parte de las plazas (${c.grupos.map((g) => GRUPOS[g]?.corto ?? g).join(", ")}). De las demás no se sabe el grupo ni qué titulación piden.`,
        }
      : null;
  return {
    falta: "grupo",
    texto: hayTitulacion
      ? `El anuncio del ${diarioDe(c)} no dice el grupo (A1, A2, B, C1, C2), pero sí habla de la titulación.`
      : `El anuncio del ${diarioDe(c)} no dice el grupo (A1, A2, B, C1, C2) ni qué titulación piden.`,
  };
}

const MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sept", "oct", "nov", "dic"];

export function fecha(iso: string | null | undefined, conAnio = true): string {
  if (!iso) return "—";
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  if (!y || !m || !d) return iso;
  return conAnio ? `${d} ${MESES[m - 1]} ${y}` : `${d} ${MESES[m - 1]}`;
}

export function diasEntre(desde: string, hasta: string): number {
  const a = Date.parse(`${desde.slice(0, 10)}T00:00:00Z`);
  const b = Date.parse(`${hasta.slice(0, 10)}T00:00:00Z`);
  return Math.round((b - a) / 86400000);
}

/** "hoy", "mañana", "en 5 días"… La misma regla la aplica el script del layout en el navegador. */
export function cuando(dias: number): string {
  if (dias < 0) return "cerrado";
  if (dias === 0) return "hoy";
  if (dias === 1) return "mañana";
  return `en ${dias} días`;
}

export function numero(valor: number | null | undefined): string {
  return valor == null ? "—" : valor.toLocaleString("es-ES");
}

export function plural(n: number, uno: string, varios: string): string {
  return `${numero(n)} ${n === 1 ? uno : varios}`;
}

/** La dirección tal cual si es http o https; si no (``javascript:``, sin protocolo…), nada. */
export function enlaceWeb(direccion: string | null | undefined): string | undefined {
  return direccion && /^https?:\/\/[^\s/]/i.test(direccion) && URL.canParse(direccion) ? direccion : undefined;
}

export function url(ruta: string): string {
  const base = import.meta.env.BASE_URL.replace(/\/$/, "");
  return `${base}/${ruta.replace(/^\//, "")}`;
}

export function normalizar(texto: string): string {
  return texto.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
}

/** Raíz sencilla para buscar: "administrativo" encuentra también "administrativa". */
export function raiz(token: string): string {
  return token.length > 5 ? token.replace(/(as|os|es|a|o|s)$/, "") : token;
}

// Tipo de administración: color (categórico, validado para daltonismo) e icono.
export const AMBITOS: Record<string, { clase: string; icono: string; corto: string }> = {
  NACIONAL: { clase: "amb-estado", icono: "estado", corto: "Estado" },
  AUTONÓMICO: { clase: "amb-auto", icono: "autonomico", corto: "Autonómica" },
  LOCAL: { clase: "amb-local", icono: "local", corto: "Local" },
  INTERNACIONAL: { clase: "amb-inter", icono: "internacional", corto: "Internacional" },
};

export function ambitoInfo(valor: string | null | undefined) {
  return (valor && AMBITOS[valor]) || { clase: "amb-otro", icono: "local", corto: "Sin dato" };
}

/** Día anterior: margen de seguridad para las fechas de cierre estimadas (pueden fallar ±1 día). */
export function margen(iso: string): string {
  const d = new Date(`${iso.slice(0, 10)}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() - 1);
  return d.toISOString().slice(0, 10);
}

/** Texto del margen para una fecha estimada, visto desde ``hoy``. */
export function textoMargen(cierre: string, hoy: string): string {
  const m = margen(cierre);
  if (diasEntre(hoy, m) <= 0) return "Presenta cuanto antes";
  return `Presenta antes del ${fecha(m, false)}`;
}

/** «Ayuntamiento de Lugo» → «Ayto. de Lugo»: en poco sitio, que se lea el nombre. */
export const abreviar = (organismo: string) => organismo.replace(/^Ayuntamiento de /i, "Ayto. de ").replace(/^Universidad /i, "Univ. ");

/** Numeración del anuncio delante de una frase: «Titulación 3.7 Las personas…» → «Las personas…». */
export function sinNumeral(texto: string): string {
  const t = texto.trim().replace(/^(?:(?:Titulación(?: y otros requisitos)?|Pago de las tasas) )?(?:\d+(?:\.\d+)+\.?|[a-z]\)) (?=\p{Lu})/u, "");
  return t.charAt(0).toLocaleUpperCase("es") + t.slice(1);
}

const REAPERTURA = /^Reapertura para algunas de estas plazas: /;
/** Con «Reapertura para algunas de estas plazas: …» delante no se veía el puesto: va aparte. */
export const reabierta = (c: { titulo: string | null }) => REAPERTURA.test(c.titulo ?? "");
export const puesto = (c: { titulo: string | null; referencia: string }) => frase((c.titulo ?? "").replace(REAPERTURA, "")) || c.referencia;
