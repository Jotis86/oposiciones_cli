// Solo presentación: nombres legibles, fechas y enlaces internos.

const MINUSCULAS = new Set(["de", "del", "la", "las", "el", "los", "y", "e", "i", "en", "a"]);

// Los nombres del PAG vienen como "MADRID, COMUNIDAD DE" o "BALEARS (ILLES)".
const COMUNIDADES: Record<string, string> = {
  "MADRID, COMUNIDAD DE": "Comunidad de Madrid",
  "MURCIA, REGIÓN DE": "Región de Murcia",
  "RIOJA, LA": "La Rioja",
  "BALEARS, ILLES": "Illes Balears",
  "ASTURIAS, PRINCIPADO DE": "Principado de Asturias",
  "NAVARRA, COMUNIDAD FORAL DE": "Comunidad Foral de Navarra",
  "COMUNITAT VALENCIANA": "Comunitat Valenciana",
  "CIUDAD DE MELILLA": "Melilla",
  "CIUDAD DE CEUTA": "Ceuta",
};

const PROVINCIAS: Record<string, string> = {
  "BALEARS (ILLES)": "Illes Balears",
  "PALMAS (LAS)": "Las Palmas",
  "CORUÑA (A)": "A Coruña",
  "RIOJA (LA)": "La Rioja",
};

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

export function comunidad(valor: string | null | undefined): string {
  if (!valor) return "Ámbito estatal o sin comunidad";
  return COMUNIDADES[valor] ?? titulo(valor);
}

export function provincia(valor: string | null | undefined): string {
  if (!valor) return "";
  return PROVINCIAS[valor] ?? titulo(valor);
}

export function ambito(valor: string | null | undefined): string {
  const nombres: Record<string, string> = {
    LOCAL: "Local",
    NACIONAL: "Estatal",
    AUTONÓMICO: "Autonómico",
    INTERNACIONAL: "Internacional",
  };
  return valor ? (nombres[valor] ?? titulo(valor)) : "Sin dato";
}

export function grupo(valor: string | null | undefined): string {
  if (!valor) return "Grupo sin dato";
  return valor === "SIN" ? "Sin titulación" : valor;
}

export const ORIGEN_GRUPO: Record<string, string> = {
  PAG: "lo declara el PAG",
  anuncio: "lo dice el anuncio del BOE",
  subescala: "deducido de la subescala",
  BOE: "del BOE",
};

const MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sept", "oct", "nov", "dic"];
const MESES_LARGOS = [
  "enero", "febrero", "marzo", "abril", "mayo", "junio",
  "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
];

export function fecha(iso: string | null | undefined): string {
  if (!iso) return "—";
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  if (!y || !m || !d) return iso;
  return `${d} ${MESES[m - 1]} ${y}`;
}

export function mes(clave: string): string {
  const [y, m] = clave.split("-").map(Number);
  return m ? `${MESES_LARGOS[m - 1]} ${y}` : clave;
}

export function numero(valor: number | null | undefined): string {
  return valor == null ? "—" : valor.toLocaleString("es-ES");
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
