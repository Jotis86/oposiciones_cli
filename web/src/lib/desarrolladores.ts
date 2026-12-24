// Textos de /desarrolladores/ que dependen del código: un test comprueba que no falta ni sobra ningún
// filtro de la API ni ninguna herramienta del MCP, y la respuesta de ejemplo sale de los datos del día.
import { lista, type Filtro } from "./api";
import type { Contexto, Datos } from "./mcp/consultas";

/** Peticiones por minuto y por IP: la regla «Limite por IP» del firewall de Vercel (web/README.md). */
export const LIMITE_POR_MINUTO = 200;

export const FILTROS_DOC: Record<Filtro, { por: string; ejemplo: string; nota: string }> = {
  provincia: { por: "Provincia", ejemplo: "sevilla", nota: "Con o sin tildes" },
  comunidad: { por: "Comunidad", ejemplo: "andalucia", nota: "Con o sin tildes" },
  grupo: { por: "Grupo", ejemplo: "C1", nota: "A1, A2, B, C1, C2 o SIN (sin titulación)" },
  turno: { por: "Turno", ejemplo: "libre", nota: "libre, interna o discapacidad" },
  cierra_antes: { por: "Fecha de cierre", ejemplo: "2027-01-31", nota: "Cierran antes de ese día" },
};

export const HERRAMIENTAS_DOC: Record<string, string> = {
  buscar_convocatorias: "Busca por puesto, lugar, grupo, turno o fecha de cierre.",
  a_que_me_puedo_presentar: "Según los estudios, separa las que encajan de las dudosas.",
  ver_convocatoria: "Plazos, plazas, tasa, temario y dónde están las bases de una.",
  leer_convocatoria: "Lee un apartado del anuncio en el BOE, sin nombres ni DNI.",
  como_va_mi_convocatoria: "Lo que el BOE ha publicado después de una convocatoria.",
  proximos_cierres: "Lo que cierra en los próximos días.",
  resumen_convocatorias: "Cuántas convocatorias y plazas hay, por zona o por grupo.",
};

/** Una petición y su respuesta de hoy, con los campos principales de una convocatoria. */
export function ejemplo(datos: Datos, ctx: Contexto) {
  const deSevilla = lista(datos, new URLSearchParams("provincia=sevilla"), ctx);
  const consulta = deSevilla.total ? "?provincia=sevilla" : "";
  const r = consulta ? deSevilla : lista(datos, new URLSearchParams(), ctx);
  // Mejor una con grupo: enseña más.
  const c = r.convocatorias.find((x) => x.grupos.length) ?? r.convocatorias[0];
  if (!c) return null;
  const { referencia, titulo, organismo, provincia, grupos, plazas, cierre, cierre_estimado, presentar_antes_de } = c;
  return {
    consulta,
    referencia,
    respuesta: {
      datos_a_fecha: r.datos_a_fecha,
      total: r.total,
      sin_dato: r.sin_dato,
      convocatorias: [{ referencia, titulo, organismo, provincia, grupos, plazas, cierre, cierre_estimado, presentar_antes_de }],
    },
  };
}
