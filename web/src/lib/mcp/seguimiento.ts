// «¿Cómo va la mía?»: lo que el BOE ha publicado después de una convocatoria. No se deduce por
// parecido: cada anuncio del BOE lleva en su XML las referencias posteriores que lo citan, y las
// mantiene el propio BOE. Se piden en el momento y no se guarda qué sigue nadie.
import type { Convocatoria } from "../datos";
import { frase } from "../formato";
import { consultaTexto } from "./busqueda";
import { boletinDeLasBases, fuente, type Contexto, type Datos } from "./consultas";
import { apartados, limpiar, type Lector } from "./texto";

/** Las referencias posteriores crecen con el tiempo: la copia en memoria vale poco rato. */
const RECIENTE_MS = 10 * 60_000;
/** Anuncios posteriores que se abren para dar su fecha y lo que dicen del examen. */
const ABIERTOS = 3;
const CANDIDATAS = 10;
const PARRAFOS = 8;
const LARGO = 700;

const urlBoe = (id: string) => `https://www.boe.es/diario_boe/txt.php?id=${id}`;
/** «BOE-A-2026-3659» → [2026, 3659]: el número crece con la fecha de publicación. */
const orden = (id: string) => id.split("-").slice(2).map(Number);
const masReciente = (a: string, b: string) => orden(b)[0] - orden(a)[0] || orden(b)[1] - orden(a)[1];

const campo = (xml: string, etiqueta: string) => limpiar(new RegExp(`<${etiqueta}\\b[^>]*>([\\s\\S]*?)</${etiqueta}>`).exec(xml)?.[1] ?? "");
const fecha = (aaaammdd: string) => (/^\d{8}$/.test(aaaammdd) ? `${aaaammdd.slice(0, 4)}-${aaaammdd.slice(4, 6)}-${aaaammdd.slice(6)}` : null);

export interface Referencia {
  referencia: string;
  que: string;
}

/** Referencias que el BOE ha anotado en un anuncio, de la más reciente a la más antigua. */
export function referencias(xml: string, cuales: "anterior" | "posterior"): Referencia[] {
  const salida = new Map<string, Referencia>();
  for (const m of xml.matchAll(new RegExp(`<${cuales}\\b[^>]*referencia="(BOE-A-\\d{4}-\\d+)"[^>]*>([\\s\\S]*?)</${cuales}>`, "g"))) {
    const que = `${campo(m[2], "palabra")} ${campo(m[2], "texto")}`.replace(/\s+([,.])/g, "$1").trim();
    const previa = salida.get(m[1]);
    salida.set(m[1], { referencia: m[1], que: previa ? `${previa.que}; ${que}` : que });
  }
  return [...salida.values()].sort((a, b) => masReciente(a.referencia, b.referencia));
}

const EXAMEN = /ejercicio|\bprueba|\bexamen/i;
const MES = "(?:enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre)";
// «el día 25 de octubre», «será el 3 de octubre», «Viernes 26 de junio». No la firma («Madrid, 9 de abril»).
const DIA = String.raw`\bd[ií]as? \d{1,2}(?: de|,| y)|\b(?:el|los|pr[oó]ximo|lunes|martes|mi[eé]rcoles|jueves|viernes|s[aá]bado|domingo),? \d{1,2} (?:y \d{1,2} )?de ${MES}|: \d{1,2} de ${MES}`;
// «el día 20 de diciembre de 2026, a las 10:00 horas». Los antecedentes («convocadas por Resolución
// de 3 de julio») también tienen fechas, pero no hora ni «el día».
const HORA = /\ba las? \d{1,2}(?:[:.,]\d{2})?\b|\b\d{1,2}(?:[:.,]\d{2})? ?(?:horas|h)\b/i;
const CITA = new RegExp(`${DIA}|${HORA.source}`, "i");
const ANTECEDENTE = /bolet[ií]n oficial|\bBOE\b|https?:/i;

/** Los párrafos largos se recortan alrededor de la cita, no por el principio. */
function recortar(p: string): string {
  if (p.length <= LARGO) return p;
  const desde = Math.max(0, Math.min(p.search(CITA) - LARGO / 2, p.length - LARGO));
  return `${desde ? "…" : ""}${p.slice(desde, desde + LARGO)}${desde + LARGO < p.length ? "…" : ""}`;
}

/** Párrafos, tal cual, que dan el día o la hora de un ejercicio, con la frase que los presenta
 *  («Convocar a los aspirantes al primer ejercicio:»). Sin tablas: son listas de personas. */
function sobreElExamen(xml: string): string[] | undefined {
  // Los títulos también presentan: «Fecha, hora y sede del primer ejercicio» de un anexo.
  const todos = apartados(xml).flatMap((a) => [`${a.titulo.replace(/[.:]$/, "")}:`, ...a.parrafos.filter((p) => !p.includes(" | "))]);
  const elegidos = new Set<number>();
  let presenta = -1;
  todos.forEach((p, i) => {
    if (/:$/.test(p) || /^(?:fecha|lugar|d[ií]a)\b[^.]{0,100}$/i.test(p)) presenta = EXAMEN.test(p) ? i : -1;
    const cita = HORA.test(p) || new RegExp(DIA, "i").test(p);
    if (!cita || ANTECEDENTE.test(p) || !(EXAMEN.test(p) || presenta >= 0)) return;
    if (presenta >= 0) elegidos.add(presenta);
    elegidos.add(i);
  });
  const parrafos = [...elegidos].sort((a, b) => a - b).slice(0, PARRAFOS).map((i) => recortar(todos[i]));
  return parrafos.length ? parrafos : undefined;
}

export interface FiltrosSeguimiento {
  referencia?: string;
  texto?: string;
  anio?: number;
}

interface Candidata {
  referencia: string;
  titulo: string;
  organismo: string;
  fecha: string | null;
}

/** Abiertas y pasadas que encajan con el texto; si ninguna lo cumple entero, las más parecidas. */
export function candidatas(datos: Datos, f: FiltrosSeguimiento): { lista: Candidata[]; aproximadas: boolean } {
  const todas = new Map<string, { c: Candidata; textos: Convocatoria[] }>();
  for (const { cuerpos, ...s } of datos.seguibles ?? []) todas.set(s.referencia, { c: s, textos: [{ ...s, cuerpo: cuerpos } as unknown as Convocatoria] });
  for (const c of datos.convocatorias) {
    const referencia = c.boe_id ?? c.referencia;
    const previa = todas.get(referencia);
    // Las abiertas dicen además qué cuerpos convocan, que a veces no está en el título.
    todas.set(referencia, { c: previa?.c ?? { referencia, titulo: frase(c.titulo) || referencia, organismo: c.organismo ?? "", fecha: c.fecha_publicacion }, textos: [...(previa?.textos ?? []), c] });
  }
  const delAnio = [...todas.values()].filter(({ c }) => !f.anio || c.fecha?.startsWith(String(f.anio)));
  const ordenar = (l: Candidata[]) => l.sort((a, b) => masReciente(a.referencia, b.referencia));
  const entero = consultaTexto(f.texto);
  const encajan = delAnio.filter(({ textos }) => textos.some(entero.coincide));
  // «Técnicos de hacienda» es un cuerpo, no todo lo técnico que convoca el Ministerio de Hacienda.
  const porNombre = encajan.filter(({ textos }) => textos.some((t) => entero.coincide({ ...t, organismo: null } as unknown as Convocatoria)));
  const exactas = (porNombre.length ? porNombre : encajan).map(({ c }) => c);
  if (exactas.length) return { lista: ordenar(exactas), aproximadas: false };
  const palabras = (f.texto ?? "").split(/\s+/).filter((p) => p.length > 3).map((p) => consultaTexto(p));
  const puntos = delAnio.map(({ c, textos }) => ({ c, n: palabras.filter((p) => textos.some(p.coincide)).length }));
  const mejor = Math.max(0, ...puntos.map((p) => p.n));
  return { lista: mejor ? ordenar(puntos.filter((p) => p.n === mejor).map((p) => p.c)) : [], aproximadas: true };
}

export async function comoVa(datos: Datos, f: FiltrosSeguimiento, ctx: Contexto, leer: Lector) {
  let referencia = f.referencia?.trim().toUpperCase();
  if (!referencia) {
    const { lista, aproximadas } = candidatas(datos, f);
    if (lista.length !== 1 || aproximadas) {
      return {
        total: lista.length,
        nota: !lista.length
          ? "No se encuentra ninguna convocatoria con ese nombre. Solo están las de los últimos 18 meses, sin las de ayuntamientos y universidades ya cerradas: pide al usuario la referencia (BOE-A-…) o remite a la web del organismo."
          : aproximadas
            ? "Ninguna tiene todas esas palabras: estas son las más parecidas y puede que no sea ninguna. Pregunta cuál es la suya y repite con su «referencia»."
            : "Hay varias: pregunta cuál es la suya (mira el año, el organismo y el turno) y repite con su «referencia».",
        candidatas: lista.slice(0, CANDIDATAS),
        fuente: fuente(datos.meta),
      };
    }
    referencia = lista[0].referencia;
  }
  if (!/^BOE-A-\d{4}-\d{1,6}$/.test(referencia)) return null;
  const xml = await leer(referencia, RECIENTE_MS);
  // Solo oposiciones y concursos (sección II.B): de una ley no se sigue nada aquí.
  if (campo(xml, "identificador") !== referencia || !/^2/.test(campo(xml, "seccion"))) return null;
  const posteriores = referencias(xml, "posterior");
  // Los últimos y, si no está entre ellos, el último que habla de los ejercicios.
  const abrir = new Set(posteriores.slice(0, ABIERTOS).map((p) => p.referencia));
  const examen = posteriores.find((p) => EXAMEN.test(p.que));
  if (examen) abrir.add(examen.referencia);
  const novedades = await Promise.all(
    posteriores.map(async (p) => {
      // Si uno no se puede abrir, se da igualmente lo que ya se sabe de él.
      const texto = abrir.has(p.referencia) ? await leer(p.referencia).catch(() => null) : null;
      let parrafos: string[] | undefined;
      try {
        parrafos = texto ? sobreElExamen(texto) : undefined;
      } catch {
        parrafos = undefined;
      }
      return { ...p, publicado: texto ? fecha(campo(texto, "fecha_publicacion")) : null, sobre_el_examen: parrafos, url: urlBoe(p.referencia) };
    }),
  );
  const abierta = datos.convocatorias.find((c) => (c.boe_id ?? c.referencia) === referencia);
  const anteriores = posteriores.length ? [] : referencias(xml, "anterior");
  return {
    referencia,
    titulo: campo(xml, "titulo"),
    organismo: campo(xml, "departamento"),
    fecha_publicacion: fecha(campo(xml, "fecha_publicacion")),
    consultado: ctx.hoy,
    total: novedades.length,
    // De la más reciente a la más antigua.
    novedades,
    // La referencia puede ser de una lista o una corrección, no de la convocatoria.
    se_refiere_a: anteriores.length ? anteriores : undefined,
    nota: novedades.length
      ? "Es lo publicado en el BOE. Las notas y muchos avisos salen solo en la web del organismo, y el BOE puede tardar en anotar un anuncio nuevo. Los párrafos de «sobre_el_examen» son literales: si varios dan fechas distintas, puede ser un cambio (vale la más reciente) o ser de otro ejercicio, turno o especialidad: explica a qué se refiere cada una."
      : anteriores.length
        ? "Este anuncio no tiene novedades propias, pero se refiere a otro anterior: si ese es la convocatoria, repite con su referencia."
        : "El BOE no ha anotado ningún anuncio posterior. No significa que no haya novedades: en las de ayuntamientos, universidades y muchas comunidades salen en su boletín o en su web, y en las del Estado también en la web del organismo.",
    boletin_de_las_bases: abierta && !novedades.length ? boletinDeLasBases(abierta) : undefined,
    url_oficial: urlBoe(referencia),
    fuente: fuente(datos.meta),
  };
}
