// API pública (/api/v1): la lista con filtros (función con caché) y el detalle (JSON estático).
// Funciones puras sobre los datos que publica la web (solo BOE). Lo que no se sabe va como `null` y
// se cuenta en `sin_dato`. No salen frases de los anuncios ni nada que caduque («abierto», «quedan
// 3 días»): solo fechas. Cambiar o quitar un campo rompe a quien la use: iría en /api/v2.
import type { CitaBoletin, Convocatoria, Meta } from "./datos";
import { avisoTitulacion, estudiosMinimos, GRUPOS, comunidad, datoQueFalta, diarioDe, frase, margen, normalizar, provincia } from "./formato";
import { atribucionDe, avisoDatos, sinFecha, sinGrupo, tieneTurno, vigentes, type Contexto, type Datos } from "./mcp/consultas";
import { hoyEnEspana, plazoDe } from "./plazo";

const GRUPOS_API = ["A1", "A2", "B", "C1", "C2", "SIN"] as const;
const TURNOS_API = ["libre", "interna", "discapacidad"] as const;
export const FILTROS = ["provincia", "comunidad", "grupo", "turno", "cierra_antes"] as const;
export type Filtro = (typeof FILTROS)[number];

/** Más largo que cualquier combinación válida de filtros: lo demás ni se analiza. */
const MAXIMO_CONSULTA = 300;

// Con una sola provincia, pedir la provincia es pedir la comunidad.
const UNIPROVINCIALES = new Set([
  "ASTURIAS, PRINCIPADO DE", "BALEARS, ILLES", "CANTABRIA", "CIUDAD DE CEUTA", "CIUDAD DE MELILLA",
  "MADRID, COMUNIDAD DE", "MURCIA, REGIÓN DE", "NAVARRA, COMUNIDAD FORAL DE", "RIOJA, LA",
]);

export class ErrorConsulta extends Error {
  constructor(mensaje: string, readonly valores?: readonly string[]) {
    super(mensaje);
  }
}

// ---------------------------------------------------------------- respuestas

function cabecera(meta: Meta, c?: Convocatoria) {
  const boe = atribucionDe(meta, c);
  return {
    datos_a_fecha: meta.estados_a_fecha,
    fuente: {
      cita: boe?.cita ?? "Basado en datos de la Agencia Estatal Boletín Oficial del Estado",
      url: boe?.url ?? "https://www.boe.es",
      condiciones: boe?.condiciones ?? "https://www.boe.es/informacion/aviso_legal/index.php",
    },
    /** Todas las fuentes de los datos: hay que citar las de las convocatorias que se usen. */
    fuentes: (c ? [boe] : meta.atribucion).map((a) => ({ diario: /\((\w+)\)$/.exec(a.nombre)?.[1] ?? null, cita: a.cita, url: a.url, condiciones: a.condiciones })),
    aviso:
      "Proyecto no oficial. Prevalecen la convocatoria y sus bases. Los cierres con «cierre_estimado» se calculan " +
      "desde la publicación y pueden variar un día. Un dato vacío es que no consta, no que no exista.",
  };
}

function avisos(c: Convocatoria, falta: string | undefined): string[] {
  return [
    falta,
    c.cierre ? undefined : "No consta la fecha de cierre: puede haber terminado ya.",
    c.observaciones || c.plazo_reabierto
      ? `El ${diarioDe(c)} la corrigió o reabrió su plazo después de publicarla, y puede afectar solo a algunas plazas: hay que leer las correcciones.`
      : undefined,
  ].filter((a): a is string => !!a);
}

function basica(c: Convocatoria, ctx: Contexto) {
  const ruta = (r: string) => new URL(`${ctx.base.replace(/\/?$/, "/")}${r}`, ctx.origen).href;
  return {
    referencia: c.referencia,
    /** Diario oficial del anuncio: BOE, DOG (Galicia), BOCYL (Castilla y León), BOPV (País Vasco) o BOJA (Andalucía). */
    diario: diarioDe(c),
    titulo: frase(c.titulo) || c.referencia,
    organismo: c.organismo,
    comunidad: c.comunidad ? comunidad(c.comunidad) : null,
    provincia: c.provincia ? provincia(c.provincia) : null,
    /** Vacío si no consta o si es personal laboral, que no tiene. */
    grupos: c.grupo_codigo ? [c.grupo_codigo] : (c.grupos ?? []),
    personal_laboral: !!c.laboral,
    acceso: c.via,
    plazas: c.plazas,
    fecha_publicacion: c.fecha_publicacion,
    inicio: plazoDe(c).inicio,
    cierre: c.cierre,
    cierre_estimado: !!c.cierre && c.cierre_estimado,
    /** Con el cierre estimado, un día de margen. */
    presentar_antes_de: c.cierre && c.cierre_estimado ? margen(c.cierre) : c.cierre,
    avisos: avisos(c, datoQueFalta(c)?.texto),
    url_api: ruta(`api/v1/convocatorias/${c.referencia}.json`),
    url_ficha: ruta(`convocatoria/${c.referencia}/`),
    url_oficial: c.enlaces?.info ?? c.enlaces?.pdf ?? null,
  };
}

const cita = (b: CitaBoletin) => ({ boletin: b.boletin, numero: b.numero, fecha: b.fecha, url: b.url_fecha ?? b.url });

export function detalle(meta: Meta, c: Convocatoria, ctx: Contexto) {
  const d = c.plazas_detalle ?? {};
  const bases = c.analisis?.bases;
  return {
    ...cabecera(meta, c),
    convocatoria: {
      ...basica(c, ctx),
      avisos: avisos(c, avisoDatos(c)),
      titulacion_minima: estudiosMinimos(c),
      /** Convocatorias del BOPV: qué perfil lingüístico piden, si el anuncio lo dice. */
      euskera: c.fuente === "BOPV" ? c.requisitos : null,
      /** Personal laboral de Castilla y León: lo que pide su convenio para esa categoría. */
      segun_convenio: c.titulacion_origen === "convenio" ? { titulacion: c.titulacion, otros_requisitos: c.requisitos, aviso: avisoTitulacion(c) } : null,
      plazas_por_turno: {
        libre: d.libres ?? null,
        promocion_interna: d.internas ?? null,
        discapacidad: d.discapacidad_general ?? null,
        discapacidad_intelectual: d.discapacidad_intelectual ?? null,
        movilidad: d.movilidad ?? null,
        reserva_militar: d.reserva_militar ?? null,
      },
      plazos: (c.plazos ?? []).map(({ inicio, fin, estimado }) => ({ inicio, fin, estimado })),
      correcciones: (c.disposiciones ?? []).map((x) => ({ referencia: x.id, fecha: x.fecha_publicacion, url: x.mas_informacion })),
      bases: bases ? { ...cita(bases), rectificaciones: (bases.rectificaciones ?? []).map(cita) } : null,
      url_pdf: c.enlaces?.pdf ?? null,
    },
  };
}

/** Las que tienen detalle: todas menos las cerradas al generar los datos. */
export const publicables = (convocatorias: Convocatoria[]) =>
  convocatorias.filter((c) => c.estado !== "cerrado" && /^(?:BOE-[A-Z]-\d{4}-\d+|DOG-[\w-]+|CYL-\d+|BOPV-\d{9}(?:-\d+)?|BOJA-\d{4}-\d+-\d+(?:-\d+)?)$/.test(c.referencia));

// ------------------------------------------------------------------- filtros

const clave = (t: string) => normalizar(t).replace(/[^a-z0-9]+/g, " ").trim();
const orden = (a: string, b: string) => a.localeCompare(b, "es");
const unicos = (lista: string[]) => [...new Set(lista)].sort(orden);

/** `true` si cumple, `false` si no y `null` si el anuncio no permite saberlo. */
type Prueba = (c: Convocatoria) => boolean | null;

function deComunidad(codigo: string): Prueba {
  return (c) => (c.comunidad ? c.comunidad === codigo : null);
}

function pruebaDe(filtro: Filtro, valor: string, datos: Datos): Prueba {
  const lugares = datos.meta.lugares;
  const sitio = Object.hasOwn(lugares, clave(valor)) ? lugares[clave(valor)] : undefined;
  switch (filtro) {
    case "comunidad":
      if (!sitio?.comunidad)
        throw new ErrorConsulta("«comunidad» no es válida.", unicos(Object.values(lugares).flatMap((l) => (l.comunidad ? [comunidad(l.comunidad)] : []))));
      return deComunidad(sitio.comunidad);
    case "provincia": {
      if (sitio?.comunidad && UNIPROVINCIALES.has(sitio.comunidad)) return deComunidad(sitio.comunidad);
      // Los anuncios no dicen la isla: filtrar por su provincia sin decirlo engañaría.
      if (!sitio?.provincia || sitio.isla)
        throw new ErrorConsulta(
          "«provincia» no es válida.",
          unicos(Object.values(lugares).flatMap((l) =>
            l.provincia && !l.isla ? [provincia(l.provincia)] : l.comunidad && UNIPROVINCIALES.has(l.comunidad) ? [comunidad(l.comunidad)] : [])),
        );
      const codigo = sitio.provincia;
      // Sin provincia, pero de otra comunidad: se sabe que no es.
      const suya = datos.convocatorias.find((c) => c.provincia === codigo && c.comunidad)?.comunidad;
      return (c) => (c.provincia ? c.provincia === codigo : suya && c.comunidad && c.comunidad !== suya ? false : null);
    }
    case "grupo": {
      const grupo = GRUPOS_API.find((g) => g === valor.toUpperCase());
      if (!grupo) throw new ErrorConsulta("«grupo» no es válido.", GRUPOS_API);
      return (c) => c.grupo_codigo === grupo || (c.grupos ?? []).includes(grupo) || (sinGrupo(c, grupo) && !c.laboral ? null : false);
    }
    case "turno": {
      const turno = TURNOS_API.find((t) => t === valor.toLowerCase());
      if (!turno) throw new ErrorConsulta("«turno» no es válido.", TURNOS_API);
      return (c) => tieneTurno(c, turno);
    }
    case "cierra_antes": {
      const dia = /^20\d{2}-\d{2}-\d{2}$/.test(valor) ? new Date(`${valor}T00:00:00Z`) : null;
      if (!dia || Number.isNaN(dia.getTime()) || dia.toISOString().slice(0, 10) !== valor)
        throw new ErrorConsulta("«cierra_antes» tiene que ser una fecha AAAA-MM-DD.");
      return (c) => (c.cierre ? c.cierre < valor : null);
    }
  }
}

export function lista(datos: Datos, parametros: URLSearchParams, ctx: Contexto) {
  const pruebas = new Map<Filtro, Prueba>();
  for (const [nombre, valor] of parametros) {
    const filtro = FILTROS.find((f) => f === nombre);
    if (!filtro) throw new ErrorConsulta("Hay un filtro que no existe.", FILTROS);
    if (pruebas.has(filtro)) throw new ErrorConsulta(`«${filtro}» está repetido.`);
    pruebas.set(filtro, pruebaDe(filtro, valor, datos));
  }
  const elegidas: Convocatoria[] = [];
  const sin_dato = Object.fromEntries([...pruebas.keys()].map((f) => [f, 0])) as Partial<Record<Filtro, number>>;
  for (const c of publicables([...vigentes(datos, ctx), ...sinFecha(datos)])) {
    const resultados = [...pruebas].map(([f, prueba]) => [f, prueba(c)] as const);
    if (resultados.some(([, r]) => r === false)) continue;
    const dudas = resultados.filter(([, r]) => r === null);
    if (!dudas.length) elegidas.push(c);
    for (const [f] of dudas) sin_dato[f]! += 1;
  }
  return {
    ...cabecera(datos.meta),
    total: elegidas.length,
    /** Por filtro: cuántas podrían cumplir, pero el anuncio no da ese dato. No están en la lista. */
    sin_dato,
    convocatorias: elegidas.map((c) => basica(c, ctx)),
  };
}

// ---------------------------------------------------------------------- HTTP

/** Segundos que vale una respuesta: hasta medianoche en España, porque la lista cambia de día. Como
 *  mucho 12 horas, para no pasarse el día del cambio de hora. */
export function segundosDeCache(ahora = new Date()): number {
  const [h, m, s] = new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/Madrid", hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23" })
    .format(ahora).split(":").map(Number);
  return Math.max(1, Math.min(12 * 3600, 86400 - (h * 3600 + m * 60 + s)));
}

const COMUNES = {
  "Content-Type": "application/json; charset=utf-8",
  "Access-Control-Allow-Origin": "*",
  "X-Content-Type-Options": "nosniff",
  "X-Robots-Tag": "noindex",
};

/** Atiende GET /api/v1/convocatorias. Solo lectura: no guarda nada ni sale a la red. */
export function atender(request: Request, datos: Datos, sitio: Pick<Contexto, "origen" | "base">, ahora = new Date()): Response {
  const conCuerpo = request.method !== "HEAD";
  const responder = (estado: number, cuerpo: object, extra: Record<string, string>) =>
    new Response(conCuerpo ? JSON.stringify(cuerpo) : null, { status: estado, headers: { ...COMUNES, ...extra } });
  const rechazar = (estado: number, error: string, mas: { valores?: readonly string[] } = {}, extra: Record<string, string> = {}) =>
    responder(estado, { error, ...mas }, { "Cache-Control": "no-store", ...extra });

  if (request.method === "OPTIONS")
    return new Response(null, { status: 204, headers: { "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Methods": "GET, HEAD, OPTIONS", "Access-Control-Max-Age": "86400" } });
  if (request.method !== "GET" && request.method !== "HEAD")
    return rechazar(405, "Esta API es de solo lectura: usa GET.", {}, { Allow: "GET, HEAD, OPTIONS" });

  const { search, searchParams } = new URL(request.url);
  if (search.length > MAXIMO_CONSULTA) return rechazar(414, "La consulta es demasiado larga.");
  try {
    const cuerpo = lista(datos, searchParams, { ...sitio, hoy: hoyEnEspana(ahora) });
    const segundos = segundosDeCache(ahora);
    return responder(200, cuerpo, {
      "Cache-Control": `public, max-age=${Math.min(300, segundos)}`,
      // Solo para la CDN de Vercel: una copia por dirección. Cada despliegue empieza sin copias.
      "Vercel-CDN-Cache-Control": `max-age=${segundos}`,
    });
  } catch (e) {
    if (e instanceof ErrorConsulta) return rechazar(400, e.message, { valores: e.valores });
    throw e;
  }
}
