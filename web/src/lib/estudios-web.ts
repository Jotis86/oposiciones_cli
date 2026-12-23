// Página «¿A qué me puedo presentar?»: textos para personas y datos que se mandan al navegador.
// La clasificación es la misma que la del MCP (`mcp/estudios.ts`).
import type { Convocatoria, Meta } from "./datos";
import { comunidad, provincia } from "./formato";
import type { Datos } from "./mcp/consultas";
import type { Motivo } from "./mcp/estudios";

/** Nombre de cada nivel de `meta.estudios`, en el orden del desplegable. */
export const NIVELES_WEB: [string, string][] = [
  ["sin-titulacion", "Sin titulación"],
  ["eso", "ESO o Graduado Escolar"],
  ["tecnico", "FP de grado medio (Técnico)"],
  ["bachillerato", "Bachillerato"],
  ["tecnico-superior", "FP de grado superior (Técnico Superior)"],
  ["diplomatura", "Diplomatura o ingeniería técnica"],
  ["grado", "Grado, licenciatura o ingeniería"],
  ["master", "Máster"],
  ["doctorado", "Doctorado"],
];

export const MOTIVOS_WEB: Record<Motivo, { titulo: string; texto: string }> = {
  carrera_concreta: { titulo: "Pueden pedir una carrera concreta", texto: "Son de nivel universitario, pero el anuncio no deja claro si vale cualquier carrera." },
  tecnico_superior: { titulo: "Piden un Técnico Superior", texto: "Pueden exigir una FP concreta. Si tienes un título universitario, confirma que lo admiten." },
  personal_laboral: { titulo: "Personal laboral", texto: "No tienen grupo de funcionario y el anuncio no deja clara la titulación: está en las bases." },
  grupo_desconocido: { titulo: "No dicen el nivel de estudios", texto: "El anuncio no lo indica: está en las bases." },
  promocion_interna: { titulo: "Promoción interna", texto: "Depende de tu cuerpo, tu grupo y tu antigüedad." },
  solo_discapacidad: { titulo: "Reservadas a personas con discapacidad", texto: "Hace falta tenerla reconocida." },
  turno_sin_dato: { titulo: "No dicen el turno", texto: "Pueden ser solo de promoción interna." },
};

const CAMPOS = [
  "referencia", "titulo", "organismo", "ambito", "comunidad", "provincia", "grupo_codigo", "grupos", "grupo_incompleto", "laboral",
  "servicios", "cuerpo", "via", "titulacion_generica", "exige_doctorado", "nivel_exigido", "plazas", "plazas_detalle", "cierre",
  "cierre_estimado", "estado", "fecha_publicacion", "observaciones",
] as const satisfies readonly (keyof Convocatoria)[];

export function paraNavegador({ meta, convocatorias }: Datos): Datos {
  const { estudios, lugares, atribucion, indice_actualizado } = meta;
  return {
    meta: { estudios, lugares, atribucion, indice_actualizado } as Meta,
    convocatorias: convocatorias.map((c) => ({
      ...Object.fromEntries(CAMPOS.filter((k) => c[k] != null && c[k] !== false).map((k) => [k, c[k]])),
      // Para buscar la carrera; el texto no se pinta.
      titulacion: c.titulacion?.slice(0, 300),
    })) as unknown as Convocatoria[],
  };
}

/** Comunidades y provincias con convocatorias, para el desplegable. El valor lo entiende `consultaLugar`. */
export function lugaresConDatos(convocatorias: Convocatoria[]) {
  const unicos = (valores: (string | null)[], nombre: (v: string) => string) =>
    [...new Set(valores.filter((v): v is string => !!v))].map((v) => nombre(v)).sort((a, b) => a.localeCompare(b, "es"));
  return {
    comunidades: unicos(convocatorias.map((c) => c.comunidad), comunidad),
    provincias: unicos(convocatorias.map((c) => c.provincia), provincia),
  };
}
