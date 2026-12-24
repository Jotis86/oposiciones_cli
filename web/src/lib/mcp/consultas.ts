// Consultas del MCP sobre los datos que publica la web (solo BOE). Funciones puras: reciben
// los datos y «hoy», devuelven objetos listos para serializar. Sin red ni estado.
import { estadoEn, plazoDe } from "../plazo";
import type { CitaBoletin, Convocatoria, Meta } from "../datos";
import { GRUPOS, ORIGEN_GRUPO, ambito, avisoTitulacion, comunidad, datoQueFalta, diarioDe, diasEntre, frase, lugar, margen, provincia, titulacionUnica } from "../formato";
import { consultaLugar, consultaTexto, type ConsultaLugar } from "./busqueda";

export interface Datos {
  meta: Meta;
  convocatorias: Convocatoria[];
  /** Convocatorias no locales de los últimos meses, también cerradas (seguibles.json). */
  seguibles?: Seguible[];
}

export interface Seguible {
  referencia: string;
  titulo: string;
  organismo: string;
  fecha: string;
  /** Si el título habla de varios cuerpos: cuáles, según las tablas del anuncio. */
  cuerpos?: string;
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
export const TURNOS_MCP = ["libre", "interna", "discapacidad"] as const;
export const ORDENES_MCP = ["cierre", "recientes", "plazas"] as const;
export const AGRUPACIONES_MCP = ["comunidad", "provincia", "grupo", "administracion"] as const;

/** Día de hoy en España (las fechas de cierre son de calendario español). */
export { hoyEnEspana } from "../plazo";

/** Atribución de una convocatoria, según el diario en el que salió. */
export const atribucionDe = (meta: Meta, c?: Convocatoria) =>
  meta.atribucion.find((a) => a.nombre.includes(`(${c ? diarioDe(c) : "BOE"})`)) ?? meta.atribucion[0];

/** Con `c`, la cita de esa convocatoria; sin ella, la de todas las fuentes que se publican. */
export function fuente(meta: Meta, c?: Convocatoria) {
  const boe = atribucionDe(meta, c);
  return {
    cita: (c ? boe?.cita : meta.atribucion.map((a) => a.cita).join(" · ")) || "Basado en datos de la Agencia Estatal Boletín Oficial del Estado",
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

/** De dónde sale el grupo cuando el anuncio no lo dice con esas palabras. */
const origenGrupo = (c: Convocatoria) =>
  c.grupo_origen && !["anuncio", "BOE", "PAG"].includes(c.grupo_origen)
    ? `${ORIGEN_GRUPO[c.grupo_origen] ?? c.grupo_origen}; el anuncio no lo dice expresamente: se confirma en las bases`
    : undefined;

/** Aviso para el usuario cuando falta el grupo o la titulación, y dónde mirarlo. */
export function avisoDatos(c: Convocatoria): string | undefined {
  const falta = datoQueFalta(c);
  if (!falta) return undefined;
  const b = c.analisis?.bases;
  const cita = b && [b.boletin, b.numero && `n.º ${b.numero}`, b.fecha].filter(Boolean).join(", ");
  return `${falta.texto} ${cita ? `Hay que mirarlo en las bases: ${cita} (${b.url_fecha ?? b.url}).${b.rectificaciones.length ? " Se rectificaron después: hay que leer también las rectificaciones." : ""}` : "Hay que mirarlo en la convocatoria oficial."}`;
}

function grupoDe(c: Convocatoria) {
  if (c.grupo_codigo && GRUPOS[c.grupo_codigo]) {
    return { codigo: c.grupo_codigo, titulacion_minima: GRUPOS[c.grupo_codigo].estudios, varios: null, origen: origenGrupo(c) };
  }
  if (c.grupos?.length)
    return {
      codigo: null,
      titulacion_minima: null,
      varios: c.grupos,
      origen: origenGrupo(c),
      nota: c.grupo_incompleto ? "Hay otras plazas cuyo grupo no se conoce." : undefined,
    };
  return null;
}

export function plazo(c: Convocatoria, ctx: Contexto) {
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
    abierto: estadoEn(plazoDe(c), ctx.hoy) === "abierto",
  };
}

/** Títulos con muchos puestos: en los listados basta el principio (la ficha los da todos). */
export function corto(titulo: string, maximo = 160): string {
  if (titulo.length <= maximo) return titulo;
  const corte = titulo.lastIndexOf(" ", maximo - 1);
  return `${titulo.slice(0, corte > 0 ? corte : maximo - 1).replace(/[ ,;]+$/, "")}…`;
}

/** Plazas de cada turno. Sin desglose no se reparte a ojo: se dice que no consta. */
function porTurno(c: Convocatoria) {
  const d = c.plazas_detalle ?? {};
  if (c.plazas == null) return undefined;
  if (d.libres == null)
    return c.via === "Acceso libre"
      ? "acceso libre; no consta cuántas se reservan a personas con discapacidad"
      : "no consta: «plazas» puede incluir turnos reservados";
  return {
    libre: d.libres,
    promocion_interna: d.internas || undefined,
    discapacidad: d.discapacidad_general || undefined,
    discapacidad_intelectual: d.discapacidad_intelectual || undefined,
    movilidad: d.movilidad || undefined,
    reserva_militar: d.reserva_militar || undefined,
  };
}

/** Lo esencial de una convocatoria, para listados. */
export function resumenConvocatoria(c: Convocatoria, ctx: Contexto) {
  return {
    referencia: c.referencia,
    titulo: corto(frase(c.titulo) || c.referencia),
    // Convocatorias conjuntas (p. ej. las de la AGE): qué cuerpos incluye.
    cuerpos: c.cuerpo ? c.cuerpo.split("; ") : undefined,
    organismo: c.organismo,
    lugar: lugar(c),
    administracion: ambito(c.ambito),
    grupo: grupoDe(c),
    aviso_datos: avisoDatos(c),
    personal_laboral: c.laboral
      ? "Todas las plazas de esta convocatoria son de personal laboral; ninguna es de funcionario. No tienen grupo A1-C2: las clasifica su convenio."
      : undefined,
    servicio: c.servicios?.length ? c.servicios : undefined,
    plazas: c.plazas,
    plazas_por_turno: porTurno(c),
    acceso: c.via ?? undefined,
    plazo: plazo(c, ctx),
    plazo_segun_anuncio: c.cierre ? undefined : (c.plazo_segun_anuncio ?? undefined),
    // Correcciones y reaperturas del BOE: cambian el plazo o las plazas a las que se aplica.
    aviso_boe: c.observaciones ?? undefined,
    url_ficha: urlFicha(c, ctx),
    url_oficial: c.enlaces?.info ?? c.enlaces?.pdf ?? null,
  };
}

export function vigentes(datos: Datos, ctx: Contexto): Convocatoria[] {
  return datos.convocatorias
    // De madrugada los datos son de ayer: la que abre hoy ya está abierta.
    .map((c) => (c.estado === "proximo" && estadoEn(plazoDe(c), ctx.hoy) === "abierto" ? { ...c, estado: "abierto" as const } : c))
    .filter((c) => (c.estado === "abierto" || c.estado === "proximo") && (!c.cierre || c.cierre >= ctx.hoy))
    .sort(
      (a, b) =>
        (a.cierre ?? "9999").localeCompare(b.cierre ?? "9999") ||
        (b.plazas ?? 0) - (a.plazas ?? 0) ||
        a.referencia.localeCompare(b.referencia),
    );
}

/** Convocatorias cuyo anuncio no permite saber cuándo cierran: el plazo cuenta desde otro boletín
 *  y no dice su fecha. Pueden haber cerrado, así que no van con las abiertas, pero se avisa. */
export const sinFecha = (datos: Datos) => datos.convocatorias.filter((c) => c.estado === "desconocido");

export function avisoSinFecha(lista: Convocatoria[], ctx: Contexto) {
  if (!lista.length) return undefined;
  return {
    total: lista.length,
    nota: "Cumplen los filtros, pero no se sabe cuándo cierran y pueden haber terminado ya: no cuentan en «total». Menciónalas y remite al boletín que cita «plazo_segun_anuncio».",
    convocatorias: [...lista]
      .sort((a, b) => (b.fecha_publicacion ?? "").localeCompare(a.fecha_publicacion ?? ""))
      .slice(0, 5)
      .map((c) => ({
        referencia: c.referencia,
        titulo: corto(frase(c.titulo) || c.referencia),
        organismo: c.organismo,
        lugar: lugar(c),
        grupo: c.grupo_codigo ?? (c.grupos?.length ? c.grupos : null),
        aviso_datos: avisoDatos(c),
        plazas: c.plazas,
        plazas_por_turno: porTurno(c),
        fecha_publicacion: c.fecha_publicacion,
        plazo_segun_anuncio: c.plazo_segun_anuncio ?? undefined,
        url_oficial: c.enlaces?.info ?? c.enlaces?.pdf ?? null,
      })),
  };
}

type Grupo = (typeof GRUPOS_MCP)[number];

/** No se sabe si alguna de sus plazas es del grupo pedido: ni la convocatoria lo dice ni, si solo
 *  se conoce el de una parte de las plazas, es uno de los conocidos. */
export const sinGrupo = (c: Convocatoria, grupo: Grupo) =>
  !c.grupo_codigo && (!c.grupos?.length || (!!c.grupo_incompleto && !c.grupos.includes(grupo)));

/** Filtro por grupo que no esconde lo que no sabe: cuenta las que cumplen el resto de filtros
 *  pero cuyo anuncio no dice el grupo, y las añade si se piden. */
function porGrupo(lista: Convocatoria[], grupo: Grupo | undefined, incluirSinGrupo = false) {
  if (!grupo) return { lista, sin_grupo: undefined };
  const n = lista.filter((c) => sinGrupo(c, grupo)).length;
  const laborales = lista.filter((c) => sinGrupo(c, grupo) && c.laboral).length;
  const una = n === 1;
  const deEllas = laborales
    ? ` ${laborales === n ? (una ? "Es" : "Son") : `De ellas, ${laborales} ${laborales === 1 ? "es" : "son"}`} de personal laboral, que no tiene grupo de funcionario.`
    : "";
  return {
    lista: lista.filter(
      (c) => c.grupo_codigo === grupo || (c.grupos ?? []).includes(grupo) || (incluirSinGrupo && sinGrupo(c, grupo)),
    ),
    sin_grupo: {
      total: n,
      personal_laboral: laborales || undefined,
      incluidas: incluirSinGrupo,
      nota:
        n === 0
          ? undefined
          : incluirSinGrupo
            ? `${una ? "Se incluye 1 convocatoria" : `Se incluyen ${n} convocatorias`} sin grupo conocido, o que solo dicen el de una parte de las plazas (lo explica «aviso_datos»): ${una ? "puede" : "pueden"} no ser ${grupo}; hay que mirarlo en las bases.${deEllas}`
            : `${una ? "Otra convocatoria cumple" : `Otras ${n} convocatorias cumplen`} el resto de filtros, pero no se conoce su grupo, o no el de todas las plazas, y no ${una ? "está" : "están"} en estos resultados. Díselo al usuario; para verlas, repite con «incluir_sin_grupo: true».${deEllas}`,
    },
  };
}

type Turno = (typeof TURNOS_MCP)[number];

/** ¿Tiene plazas de ese turno? `null` si el anuncio no permite saberlo. */
export function tieneTurno(c: Convocatoria, turno: Turno): boolean | null {
  const d = c.plazas_detalle ?? {};
  if (d.libres != null) {
    if (turno === "libre") return d.libres > 0;
    if (turno === "interna") return (d.internas ?? 0) > 0;
    return (d.discapacidad_general ?? 0) + (d.discapacidad_intelectual ?? 0) > 0;
  }
  // Sin desglose, el título puede decir el turno («por el sistema general de acceso libre»), pero
  // no si se reservan plazas a personas con discapacidad.
  if (!c.via || turno === "discapacidad") return null;
  return c.via.toLowerCase().includes(turno);
}

/** Filtro por turno que no esconde lo que no sabe: las que no dicen el turno van aparte. */
function filtrarTurno(lista: Convocatoria[], turno: Turno | undefined) {
  if (!turno) return { lista, turno_sin_dato: undefined };
  const dudosas = lista.filter((c) => tieneTurno(c, turno) === null);
  return {
    lista: lista.filter((c) => tieneTurno(c, turno)),
    turno_sin_dato: dudosas.length
      ? {
          total: dudosas.length,
          nota: `Cumplen el resto de filtros, pero no consta si tienen plazas de turno ${turno}: no cuentan en «total». Díselo al usuario; hay que mirarlo en las bases.`,
          convocatorias: dudosas.slice(0, 5).map((c) => ({
            referencia: c.referencia,
            titulo: corto(frase(c.titulo) || c.referencia),
            organismo: c.organismo,
            url_oficial: c.enlaces?.info ?? c.enlaces?.pdf ?? null,
          })),
        }
      : undefined,
  };
}

export const esEstatal = (c: Convocatoria) => c.ambito === "NACIONAL" && !c.provincia && !c.comunidad;

/** Un lugar que no es comunidad ni provincia y que ningún organismo de los datos nombra: puede estar
 *  mal escrito o no tener convocatorias. Sin avisar, «0» parecería que no hay nada en la zona. */
export function avisoLugar(datos: Datos, sitio: ConsultaLugar): string | undefined {
  const raros = sitio.municipios.filter((m) => !datos.convocatorias.some(m.coincide)).map((m) => `«${m.nombre}»`);
  if (!raros.length) return undefined;
  return `No se reconoce ${raros.join(" ni ")} como comunidad o provincia, y ningún organismo con convocatorias abiertas se llama así. Puede estar mal escrito o ser un municipio sin convocatorias ahora: díselo al usuario, no digas que no hay nada en la zona, y repite con la provincia.`;
}

/** Al filtrar por lugar, las estatales (sin lugar en el anuncio) no salen: se cuentan y se avisa. */
export function avisoEstatales(n: number, lugar: string | undefined, incluidas = false) {
  if (!lugar || !n) return undefined;
  return {
    total: n,
    incluidas,
    nota: incluidas
      ? "Se incluyen las convocatorias estatales («Toda España»): el destino puede no estar en el lugar pedido; hay que mirarlo en las bases."
      : "Hay convocatorias estatales («Toda España») que cumplen el resto de filtros y no están en estos resultados. Díselo al usuario; para verlas, repite con «incluir_estatales: true».",
  };
}

export interface FiltrosBusqueda {
  texto?: string;
  lugar?: string;
  grupo?: Grupo;
  incluir_sin_grupo?: boolean;
  incluir_estatales?: boolean;
  plazo_reabierto?: boolean;
  turno?: Turno;
  publicada_desde?: string;
  administracion?: (typeof AMBITOS_MCP)[number];
  cierra_antes_de?: string;
  plazas_minimas?: number;
  orden?: (typeof ORDENES_MCP)[number];
  limite?: number;
}

/** Sin resultados: qué filtro sobra, para no concluir que no hay nada. */
function sugerencia(datos: Datos, f: FiltrosBusqueda, ctx: Contexto): string | undefined {
  const filtros = (["lugar", "grupo", "administracion", "cierra_antes_de", "plazas_minimas", "plazo_reabierto", "turno", "publicada_desde"] as const).filter((k) => f[k] != null);
  const pistas = filtros.flatMap((k) => {
    const n = buscar(datos, { ...f, [k]: undefined }, ctx).total;
    return n ? [`sin «${k}» hay ${n}`] : [];
  });
  if (pistas.length) return `Con estos filtros no hay ninguna abierta; ${pistas.join(", ")}.`;
  return f.texto ? "No hay ninguna abierta con ese texto. Prueba con otro nombre del puesto o con una sola palabra." : undefined;
}

export function buscar(datos: Datos, f: FiltrosBusqueda, ctx: Contexto) {
  const texto = consultaTexto(f.texto);
  const sitio = consultaLugar(f.lugar, datos.meta.lugares);
  const cumple = (c: Convocatoria) =>
    texto.coincide(c) &&
    (!f.publicada_desde || (c.fecha_publicacion ?? "") >= f.publicada_desde) &&
    (!f.plazo_reabierto || c.plazo_reabierto === true) &&
    (!f.administracion || c.ambito === AMBITO_CLAVE[f.administracion]) &&
    (f.plazas_minimas == null || (c.plazas ?? 0) >= f.plazas_minimas);
  const enTodas = vigentes(datos, ctx).filter(
    (c) => cumple(c) && (!f.cierra_antes_de || (c.cierre != null && c.cierre <= f.cierra_antes_de)),
  );
  // Con grupo, también las que no lo dicen: aquí solo se avisa de que existen.
  const dudosas = porGrupo(sinFecha(datos).filter((c) => cumple(c) && sitio.coincide(c)), f.grupo, true).lista.filter(
    (c) => !f.turno || tieneTurno(c, f.turno) !== false,
  );
  const candidatas = enTodas.filter((c) => sitio.coincide(c) || (f.incluir_estatales && esEstatal(c)));
  const turno = filtrarTurno(candidatas, f.turno);
  const filtro = porGrupo(turno.lista, f.grupo, f.incluir_sin_grupo);
  // El aviso de turno, solo con las que además son (o pueden ser) del grupo pedido.
  const { turno_sin_dato } = filtrarTurno(porGrupo(candidatas, f.grupo, true).lista, f.turno);
  const estatales = porGrupo(filtrarTurno(enTodas.filter(esEstatal), f.turno).lista, f.grupo, f.incluir_sin_grupo).lista.length;
  let lista = filtro.lista;
  if (f.orden === "recientes") lista = [...lista].sort((a, b) => (b.fecha_publicacion ?? "").localeCompare(a.fecha_publicacion ?? ""));
  if (f.orden === "plazas") lista = [...lista].sort((a, b) => (b.plazas ?? -1) - (a.plazas ?? -1));
  const limite = Math.min(Math.max(f.limite ?? 20, 1), 50);
  return {
    total: lista.length,
    devueltas: Math.min(limite, lista.length),
    lugar_entendido: sitio.entendido ?? undefined,
    aviso_lugar: avisoLugar(datos, sitio),
    tambien_buscado: texto.tambien.length ? texto.tambien : undefined,
    sin_grupo: filtro.sin_grupo,
    turno_sin_dato,
    estatales: avisoEstatales(estatales, f.lugar, f.incluir_estatales),
    sin_fecha_de_cierre: avisoSinFecha(dudosas, ctx),
    sugerencia: lista.length ? undefined : sugerencia(datos, f, ctx),
    convocatorias: lista.slice(0, limite).map((c) => resumenConvocatoria(c, ctx)),
    fuente: fuente(datos.meta),
  };
}

/** Boletín, número y fecha para encontrar las bases, que aquí no se leen. */
export function boletinDeLasBases(c: Convocatoria) {
  const b = c.analisis?.bases;
  if (!b) return undefined;
  // El enlace más cercano que se conoce: el boletín de ese día o, si no, su página general.
  const cita = (x: CitaBoletin) => ({
    boletin: x.boletin,
    numero: x.numero,
    fecha: x.fecha,
    url: x.url_fecha ?? x.url,
    enlace_a: x.url_fecha ? "el boletín de ese día" : "la página general del boletín",
  });
  return {
    ...cita(b),
    tambien_en: b.tambien_en.length ? b.tambien_en.map(cita) : undefined,
    rectificaciones: b.rectificaciones.length ? b.rectificaciones.map(cita) : undefined,
    nota: [
      b.url_fecha
        ? "El enlace abre el boletín de ese día, no las bases: allí hay que buscar el organismo."
        : `El enlace es a la página general del boletín, no a las bases: allí hay que buscar ${b.numero && b.fecha ? "la fecha y el número" : b.numero ? "el número" : "la fecha"}.`,
      b.numero && b.fecha ? "Si el número y la fecha no coinciden, prueba primero la fecha: el BOE a veces cita mal el número." : "",
      "Aquí no se han leído: ese boletín puede traer solo un anuncio y remitir a la web o al tablón del organismo.",
      b.rectificaciones.length ? "Las bases se rectificaron después: hay que leer también las rectificaciones." : "",
    ].filter(Boolean).join(" "),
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
    titulo: frase(c.titulo) || c.referencia,
    descripcion: c.descripcion,
    correcciones: c.disposiciones.length
      ? c.disposiciones.map((d) => ({ referencia: d.id, fecha: d.fecha_publicacion, titulo: d.descripcion, url: d.mas_informacion }))
      : undefined,
    fecha_publicacion: c.fecha_publicacion,
    plazas_detalle: c.plazas_detalle,
    plazos: c.plazos.map((p) => ({ inicio: p.inicio, fin: p.fin, estimado: p.estimado })),
    grupo_origen: c.grupo_origen,
    requisitos: {
      titulacion: titulacionUnica(c) && (c.titulacion ?? conValor(a?.titulacion)),
      // Con varios grupos no hay una titulación común: se da la mínima de cada uno.
      titulacion_minima_por_grupo: (c.grupos?.length ?? 0) > 1
        ? c.grupos!.map((g) => ({ grupo: g, minima: GRUPOS[g]?.estudios ?? null }))
        : undefined,
      aviso_titulacion: (c.grupos?.length ?? 0) > 1
        ? `Convoca plazas de varios grupos (${c.grupos!.join(", ")}): la titulación depende de la plaza. Para la de una en concreto, usa leer_convocatoria.`
        : avisoTitulacion(c),
      otros_requisitos: c.titulacion_origen || c.fuente === "BOPV" ? (c.requisitos ?? undefined) : undefined,
      tasa_examen_euros: a?.tasa?.por_grupo
        ? { valor: null, por_grupo: a.tasa.por_grupo, nota: "Depende del grupo de la plaza: da la del grupo que interese al usuario." }
        : conValor(a?.tasa),
      temario: a?.temario && (a.temario.temas || a.temario.rango)
        ? { temas: a.temario.temas, rango: a.temario.rango, bloques: a.temario.bloques }
        : null,
      donde_estan_las_bases: basesEn,
      boletin_de_las_bases: boletinDeLasBases(c),
    },
    enlaces_oficiales: Object.fromEntries(Object.entries(c.enlaces ?? {}).filter(([, v]) => v)),
    fuente: fuente(datos.meta, c),
  };
}

/** Fila breve: en una lista de cierres puede haber más de cien. */
function filaCierre(c: Convocatoria, ctx: Contexto) {
  const r = resumenConvocatoria(c, ctx);
  return {
    referencia: r.referencia,
    titulo: corto(r.titulo),
    organismo: r.organismo,
    lugar: r.lugar,
    grupo: r.grupo?.codigo ?? r.grupo?.varios ?? null,
    falta: datoQueFalta(c)?.falta,
    plazas: r.plazas,
    libres: c.plazas == null ? undefined : (c.plazas_detalle?.libres ?? null),
    plazo: { estimado: c.cierre_estimado, presentar_antes_de: r.plazo?.presentar_antes_de ?? null },
    url_ficha: r.url_ficha,
  };
}

export function proximosCierres(
  datos: Datos,
  f: { por_dia?: number; dias?: number; lugar?: string; grupo?: Grupo; incluir_sin_grupo?: boolean; incluir_estatales?: boolean; turno?: Turno },
  ctx: Contexto,
) {
  const dias = Math.min(Math.max(f.dias ?? 7, 1), 60);
  const hasta = new Date(`${ctx.hoy}T00:00:00Z`);
  hasta.setUTCDate(hasta.getUTCDate() + dias - 1);
  const limite = hasta.toISOString().slice(0, 10);
  const maximo = Math.min(Math.max(f.por_dia ?? 5, 1), 50);
  const sitio = consultaLugar(f.lugar, datos.meta.lugares);
  const enPlazo = vigentes(datos, ctx).filter(
    (c) => c.cierre != null && c.cierre >= ctx.hoy && c.cierre <= limite,
  );
  const candidatas = enPlazo.filter((c) => sitio.coincide(c) || (f.incluir_estatales && esEstatal(c)));
  const estatales = porGrupo(filtrarTurno(enPlazo.filter(esEstatal), f.turno).lista, f.grupo, f.incluir_sin_grupo).lista.length;
  const { turno_sin_dato } = filtrarTurno(porGrupo(candidatas, f.grupo, true).lista, f.turno);
  const { lista: todas, sin_grupo } = porGrupo(filtrarTurno(candidatas, f.turno).lista, f.grupo, f.incluir_sin_grupo);
  const porDia = new Map<string, ReturnType<typeof filaCierre>[]>();
  for (const c of todas) porDia.set(c.cierre!, [...(porDia.get(c.cierre!) ?? []), filaCierre(c, ctx)]);
  return {
    desde: ctx.hoy,
    hasta: limite,
    total: todas.length,
    lugar_entendido: sitio.entendido ?? undefined,
    aviso_lugar: avisoLugar(datos, sitio),
    sin_grupo,
    turno_sin_dato,
    estatales: avisoEstatales(estatales, f.lugar, f.incluir_estatales),
    sin_fecha_de_cierre: avisoSinFecha(porGrupo(sinFecha(datos).filter((c) => sitio.coincide(c) && (!f.turno || tieneTurno(c, f.turno) !== false)), f.grupo, true).lista, ctx),
    por_dia: [...porDia.entries()].map(([fecha, lista]) => ({ fecha, total: lista.length, convocatorias: lista.slice(0, maximo) })),
    nota: [...porDia.values()].some((l) => l.length > maximo)
      ? `Se muestran como mucho ${maximo} por día («total» es el número real de cada día). Para verlas todas, filtra por lugar o grupo, sube «por_dia» o usa buscar_convocatorias con «cierra_antes_de».`
      : undefined,
    aviso_plazos: todas.some((c) => c.cierre_estimado)
      ? "Las fechas con «estimado: true» pueden variar un día. Si «presentar_antes_de» es null, el plazo puede terminar hoy o haber terminado ya: hay que confirmarlo en las bases."
      : undefined,
    fuente: fuente(datos.meta),
  };
}

export function resumen(datos: Datos, por: (typeof AGRUPACIONES_MCP)[number], ctx: Contexto) {
  // Las mismas que da buscar_convocatorias sin filtros: con el plazo abierto o a punto de abrir.
  const lista = vigentes(datos, ctx);
  const abiertas = lista.filter((c) => c.estado === "abierto").length;
  const dudosas = sinFecha(datos).length;
  const clave = (c: Convocatoria): string => {
    if (por === "comunidad") return c.comunidad ? comunidad(c.comunidad) : "Toda España (estatales)";
    if (por === "provincia") return provincia(c.provincia) || "Sin provincia";
    if (por === "administracion") return ambito(c.ambito);
    const g = grupoDe(c);
    return g?.codigo ? `${g.codigo} (${g.titulacion_minima})` : g?.varios ? "Varios grupos o solo se conoce el de algunas plazas" : c.laboral ? "Personal laboral (sin grupo de funcionario)" : "Sin dato";
  };
  const filas = new Map<string, { convocatorias: number; plazas: number; plazas_turno_libre: number; plazas_promocion_interna: number }>();
  for (const c of lista) {
    const k = clave(c);
    const f = filas.get(k) ?? { convocatorias: 0, plazas: 0, plazas_turno_libre: 0, plazas_promocion_interna: 0 };
    f.convocatorias += 1;
    f.plazas += c.plazas ?? 0;
    f.plazas_turno_libre += c.plazas_detalle?.libres ?? 0;
    f.plazas_promocion_interna += c.plazas_detalle?.internas ?? 0;
    filas.set(k, f);
  }
  return {
    total: lista.length,
    abiertas,
    abren_pronto: lista.length - abiertas,
    sin_fecha_de_cierre: dudosas || undefined,
    plazas: lista.reduce((t, c) => t + (c.plazas ?? 0), 0),
    plazas_turno_libre: lista.reduce((t, c) => t + (c.plazas_detalle?.libres ?? 0), 0),
    plazas_promocion_interna: lista.reduce((t, c) => t + (c.plazas_detalle?.internas ?? 0), 0),
    por,
    filas: [...filas.entries()]
      .map(([nombre, v]) => ({ nombre, ...v }))
      .sort((a, b) => b.convocatorias - a.convocatorias || b.plazas - a.plazas),
    nota: "«total» y las filas incluyen las que abren pronto, pero no las de «sin_fecha_de_cierre», que van aparte. Las plazas solo suman donde el anuncio las indica, y «plazas_turno_libre» y «plazas_promocion_interna», donde además dice el turno (las reservadas a discapacidad van aparte).",
    fuente: fuente(datos.meta),
  };
}
