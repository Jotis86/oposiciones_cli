// Solo presentación: nombres legibles, fechas y enlaces internos.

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
  BOE: "según el BOE",
};

const MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sept", "oct", "nov", "dic"];
const MESES_LARGOS = [
  "enero", "febrero", "marzo", "abril", "mayo", "junio",
  "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
];

export function fecha(iso: string | null | undefined, conAnio = true): string {
  if (!iso) return "—";
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  if (!y || !m || !d) return iso;
  return conAnio ? `${d} ${MESES[m - 1]} ${y}` : `${d} ${MESES[m - 1]}`;
}

export function mes(clave: string): string {
  const [y, m] = clave.split("-").map(Number);
  return m ? `${MESES_LARGOS[m - 1]} ${y}` : clave;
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

export function url(ruta: string): string {
  const base = import.meta.env.BASE_URL.replace(/\/$/, "");
  return `${base}/${ruta.replace(/^\//, "")}`;
}

export function enlaceFicha(ref: string): string {
  return url(`convocatoria/${encodeURIComponent(ref)}/`);
}

export function normalizar(texto: string): string {
  return texto.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
}

/** Raíz sencilla para buscar: "administrativo" encuentra también "administrativa". */
export function raiz(token: string): string {
  return token.length > 5 ? token.replace(/(as|os|es|a|o|s)$/, "") : token;
}

export function tokens(consulta: string): string[] {
  return normalizar(consulta).split(/[^a-z0-9ñ]+/).filter(Boolean).map(raiz);
}

// Búsquedas frecuentes de la portada. Son consultas de texto, no categorías: cada una lleva
// al listado con esa búsqueda.
export const BUSQUEDAS: { q: string; icono: string }[] = [
  { q: "Administrativo", icono: "maletin" },
  { q: "Auxiliar", icono: "maletin" },
  { q: "Enfermería", icono: "salud" },
  { q: "Policía", icono: "escudo" },
  { q: "Bombero", icono: "llama" },
  { q: "Profesor", icono: "libro" },
  { q: "Técnico", icono: "engranaje" },
  { q: "Celador", icono: "salud" },
  { q: "Informática", icono: "chip" },
  { q: "Ingeniero", icono: "engranaje" },
  { q: "Conserje", icono: "llave" },
  { q: "Trabajador social", icono: "manos" },
  { q: "Arquitecto", icono: "regla" },
  { q: "Médico", icono: "salud" },
  { q: "Limpieza", icono: "escoba" },
  { q: "Educador", icono: "libro" },
];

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
