// Consultas del MCP sobre los datos que publica la web (solo BOE). Funciones puras: reciben
// los datos y «hoy», devuelven objetos listos para serializar. Sin red ni estado.
import type { Convocatoria, Meta } from "../datos";
import { GRUPOS, ambito, comunidad, diasEntre, frase, lugar, margen, normalizar, provincia, tokens } from "../formato";

export interface Datos {
  meta: Meta;
  convocatorias: Convocatoria[];
}

export interface Contexto {
  /** Día de la consulta (YYYY-MM-DD, hora de Madrid). */
  hoy: string;
  /** Origen público de la web, para construir enlaces absolutos (p. ej. https://ejemplo.vercel.app). */
  origen: string;
  /** Ruta base de la web («/» o «/oposiciones/»). */
  base: string;
}

export const AMBITOS_MCP = ["local", "estatal", "autonomico", "internacional"] as const;
const AMBITO_CLAVE: Record<(typeof AMBITOS_MCP)[number], string> = {
  local: "LOCAL",
  estatal: "NACIONAL",
  autonomico: "AUTONÓMICO",
  internacional: "INTERNACIONAL",
};
export const GRUPOS_MCP = ["SIN", "C2", "C1", "B", "A2", "A1"] as const;
export const ORDENES_MCP = ["cierre", "recientes", "plazas"] as const;
export const AGRUPACIONES_MCP = ["comunidad", "provincia", "grupo", "administracion"] as const;

/** Día de hoy en España (las fechas de cierre son de calendario español). */
export function hoyEnEspana(ahora = new Date()): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Madrid" }).format(ahora);
}

export function fuente(meta: Meta) {
  const boe = meta.atribucion.find((a) => a.nombre.includes("BOE")) ?? meta.atribucion[0];
  return {
    cita: boe?.cita ?? "Basado en datos de la Agencia Estatal Boletín Oficial del Estado",
    url: boe?.url ?? "https://www.boe.es",
    datos_actualizados: meta.indice_actualizado,
    aviso:
      "Web no oficial. Prevalecen siempre la convocatoria y las bases publicadas en el diario oficial. " +
      "Las fechas de cierre marcadas como estimadas se calculan desde la publicación y pueden variar un día.",
  };
}

function urlFicha(c: Convocatoria, ctx: Contexto): string {
  return new URL(`${ctx.base.replace(/\/?$/, "/")}convocatoria/${encodeURIComponent(c.referencia)}/`, ctx.origen).href;
}

function grupoDe(c: Convocatoria) {
  if (c.grupo_codigo && GRUPOS[c.grupo_codigo]) {
    return { codigo: c.grupo_codigo, titulacion_minima: GRUPOS[c.grupo_codigo].estudios, varios: null };
  }
  if ((c.grupos?.length ?? 0) > 1) return { codigo: null, titulacion_minima: null, varios: c.grupos };
  return null;
}

function plazo(c: Convocatoria, ctx: Contexto) {
  if (!c.cierre) return null;
  const dias = diasEntre(ctx.hoy, c.cierre);
  const antes = c.cierre_estimado ? margen(c.cierre) : c.cierre;
  // Estimada y a un día o menos: el margen ya ha pasado y no hay fecha que recomendar.
  const sinMargen = c.cierre_estimado && antes <= ctx.hoy;
  return {
    cierre: c.cierre,
    estimado: c.cierre_estimado,
    // Con fecha estimada (puede variar un día) se recomienda presentar con un día de margen.
    presentar_antes_de: sinMargen ? null : antes,
    aviso: sinMargen
      ? `Fecha estimada: el plazo puede terminar hoy${antes < ctx.hoy ? " o haber terminado ya" : ""}. Confírmalo en las bases cuanto antes.`
      : undefined,
    dias_restantes: dias,
    abierto: c.estado === "abierto" && dias >= 0,
  };
}

/** Lo esencial de una convocatoria, para listados. */
export function resumenConvocatoria(c: Convocatoria, ctx: Contexto) {
  return {
    referencia: c.referencia,
    titulo: frase(c.titulo) || c.referencia,
    organismo: c.organismo,
    lugar: lugar(c),
    administracion: ambito(c.ambito),
    grupo: grupoDe(c),
    plazas: c.plazas,
    plazo: plazo(c, ctx),
    url_ficha: urlFicha(c, ctx),
    url_oficial: c.enlaces?.info ?? c.enlaces?.pdf ?? null,
  };
}

function vigentes(datos: Datos, ctx: Contexto): Convocatoria[] {
  return datos.convocatorias
    .filter((c) => (c.estado === "abierto" || c.estado === "proximo") && (!c.cierre || c.cierre >= ctx.hoy))
    .sort(
      (a, b) =>
        (a.cierre ?? "9999").localeCompare(b.cierre ?? "9999") ||
        (b.plazas ?? 0) - (a.plazas ?? 0) ||
        a.referencia.localeCompare(b.referencia),
    );
}

const textoDe = (c: Convocatoria) =>
  normalizar([c.titulo, c.organismo, c.cuerpo, c.descripcion, c.titulacion, c.referencia].filter(Boolean).join(" "));
const lugarDe = (c: Convocatoria) =>
  normalizar([c.comunidad, comunidad(c.comunidad), c.provincia, provincia(c.provincia), lugar(c)].filter(Boolean).join(" "));

type Grupo = (typeof GRUPOS_MCP)[number];

const sinGrupo = (c: Convocatoria) => !c.grupo_codigo && !c.grupos?.length;

/** Filtro por grupo que no esconde lo que no sabe: cuenta las que cumplen el resto de filtros
 *  pero cuyo anuncio no dice el grupo, y las añade si se piden. */
function porGrupo(lista: Convocatoria[], grupo: Grupo | undefined, incluirSinGrupo = false) {
  if (!grupo) return { lista, sin_grupo: undefined };
  const n = lista.filter(sinGrupo).length;
  const una = n === 1;
  return {
    lista: lista.filter(
      (c) => c.grupo_codigo === grupo || (c.grupos ?? []).includes(grupo) || (incluirSinGrupo && sinGrupo(c)),
    ),
    sin_grupo: {
      total: n,
      incluidas: incluirSinGrupo,
      nota:
        n === 0
          ? undefined
          : incluirSinGrupo
            ? `${una ? "Se incluye 1 convocatoria" : `Se incluyen ${n} convocatorias`} sin grupo conocido («grupo: null»): ${una ? "puede" : "pueden"} no ser ${grupo}; hay que mirarlo en las bases.`
            : `${una ? "Otra convocatoria cumple" : `Otras ${n} convocatorias cumplen`} el resto de filtros, pero no se conoce su grupo y no ${una ? "está" : "están"} en estos resultados. Díselo al usuario; para verlas, repite con «incluir_sin_grupo: true».`,
    },
  };
}

export interface FiltrosBusqueda {
  texto?: string;
  lugar?: string;
  grupo?: Grupo;
  incluir_sin_grupo?: boolean;
  administracion?: (typeof AMBITOS_MCP)[number];
  cierra_antes_de?: string;
  plazas_minimas?: number;
  orden?: (typeof ORDENES_MCP)[number];
  limite?: number;
}

export function buscar(datos: Datos, f: FiltrosBusqueda, ctx: Contexto) {
  const tks = f.texto ? tokens(f.texto) : [];
  const lugarTks = f.lugar ? tokens(f.lugar) : [];
  const candidatas = vigentes(datos, ctx).filter(
    (c) =>
      tks.every((t) => textoDe(c).includes(t)) &&
      lugarTks.every((t) => lugarDe(c).includes(t)) &&
      (!f.administracion || c.ambito === AMBITO_CLAVE[f.administracion]) &&
      (!f.cierra_antes_de || (c.cierre != null && c.cierre <= f.cierra_antes_de)) &&
      (f.plazas_minimas == null || (c.plazas ?? 0) >= f.plazas_minimas),
  );
  const filtro = porGrupo(candidatas, f.grupo, f.incluir_sin_grupo);
  let lista = filtro.lista;
  if (f.orden === "recientes") lista = [...lista].sort((a, b) => (b.fecha_publicacion ?? "").localeCompare(a.fecha_publicacion ?? ""));
  if (f.orden === "plazas") lista = [...lista].sort((a, b) => (b.plazas ?? -1) - (a.plazas ?? -1));
  const limite = Math.min(Math.max(f.limite ?? 20, 1), 50);
  return {
    total: lista.length,
    devueltas: Math.min(limite, lista.length),
    sin_grupo: filtro.sin_grupo,
    convocatorias: lista.slice(0, limite).map((c) => resumenConvocatoria(c, ctx)),
    fuente: fuente(datos.meta),
  };
}

export function verConvocatoria(datos: Datos, referencia: string, ctx: Contexto) {
  const ref = referencia.trim().toUpperCase();
  const c = datos.convocatorias.find((x) => x.referencia.toUpperCase() === ref);
  if (!c) return null;
  const a = c.analisis ?? null;
  const conValor = (d: { valor: unknown; evidencia: string | null } | null | undefined) =>
    d && d.valor != null ? { valor: d.valor, segun_el_texto: d.evidencia } : null;
  const basesEn = a?.avisos.find((t) => /bases/.test(t) && /est[aá]n en/.test(t)) ?? null;
  return {
    ...resumenConvocatoria(c, ctx),
    descripcion: c.descripcion,
    fecha_publicacion: c.fecha_publicacion,
    plazas_detalle: c.plazas_detalle,
    plazos: c.plazos.map((p) => ({ inicio: p.inicio, fin: p.fin, estimado: p.estimado })),
    grupo_origen: c.grupo_origen,
    requisitos: {
      titulacion: c.titulacion ?? conValor(a?.titulacion),
      tasa_examen_euros: conValor(a?.tasa),
      temario: a?.temario && (a.temario.temas || a.temario.rango)
        ? { temas: a.temario.temas, rango: a.temario.rango, bloques: a.temario.bloques }
        : null,
      donde_estan_las_bases: basesEn,
    },
    enlaces_oficiales: Object.fromEntries(Object.entries(c.enlaces ?? {}).filter(([, v]) => v)),
    fuente: fuente(datos.meta),
  };
}

export function proximosCierres(
  datos: Datos,
  f: { dias?: number; lugar?: string; grupo?: Grupo; incluir_sin_grupo?: boolean },
  ctx: Contexto,
) {
  const dias = Math.min(Math.max(f.dias ?? 7, 1), 60);
  const hasta = new Date(`${ctx.hoy}T00:00:00Z`);
  hasta.setUTCDate(hasta.getUTCDate() + dias - 1);
  const limite = hasta.toISOString().slice(0, 10);
  const candidatas = vigentes(datos, ctx).filter(
    (c) =>
      c.cierre != null && c.cierre >= ctx.hoy && c.cierre <= limite &&
      (!f.lugar || tokens(f.lugar).every((t) => lugarDe(c).includes(t))),
  );
  const { lista: todas, sin_grupo } = porGrupo(candidatas, f.grupo, f.incluir_sin_grupo);
  const porDia = new Map<string, ReturnType<typeof resumenConvocatoria>[]>();
  for (const c of todas) porDia.set(c.cierre!, [...(porDia.get(c.cierre!) ?? []), resumenConvocatoria(c, ctx)]);
  return {
    desde: ctx.hoy,
    hasta: limite,
    total: todas.length,
    sin_grupo,
    por_dia: [...porDia.entries()].map(([fecha, lista]) => ({ fecha, total: lista.length, convocatorias: lista.slice(0, 20) })),
    nota: [...porDia.values()].some((l) => l.length > 20)
      ? "Algunos días tienen más de 20 cierres: se muestran 20; usa buscar_convocatorias con «cierra_antes_de» para ver el resto."
      : undefined,
    fuente: fuente(datos.meta),
  };
}

export function resumen(datos: Datos, por: (typeof AGRUPACIONES_MCP)[number], ctx: Contexto) {
  const lista = vigentes(datos, ctx).filter((c) => c.estado === "abierto");
  const clave = (c: Convocatoria): string => {
    if (por === "comunidad") return c.comunidad ? comunidad(c.comunidad) : "Toda España (estatales)";
    if (por === "provincia") return provincia(c.provincia) || "Sin provincia";
    if (por === "administracion") return ambito(c.ambito);
    const g = grupoDe(c);
    return g?.codigo ? `${g.codigo} (${g.titulacion_minima})` : g?.varios ? "Varios grupos" : "Sin dato";
  };
  const filas = new Map<string, { convocatorias: number; plazas: number }>();
  for (const c of lista) {
    const k = clave(c);
    const f = filas.get(k) ?? { convocatorias: 0, plazas: 0 };
    f.convocatorias += 1;
    f.plazas += c.plazas ?? 0;
    filas.set(k, f);
  }
  return {
    abiertas: lista.length,
    plazas: lista.reduce((t, c) => t + (c.plazas ?? 0), 0),
    por,
    filas: [...filas.entries()]
      .map(([nombre, v]) => ({ nombre, ...v }))
      .sort((a, b) => b.convocatorias - a.convocatorias || b.plazas - a.plazas),
    nota: "Las plazas solo suman donde el anuncio las indica.",
    fuente: fuente(datos.meta),
  };
}
