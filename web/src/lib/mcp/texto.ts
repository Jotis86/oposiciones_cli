// Texto de una convocatoria, leído en el BOE cuando se pide (no se publica ni se guarda en los
// datos de la web). Aquí solo se separa en apartados y se busca: no se interpretan requisitos.
import type { Convocatoria } from "../datos";
import { frase, normalizar, raiz } from "../formato";
import { boletinDeLasBases, fuente, plazo, type Contexto, type Datos } from "./consultas";

const DOCUMENTO = "https://www.boe.es/diario_boe/xml.php?id=";
const AGENTE = "opositai/1.0 (+https://github.com/Jotis86/oposiciones_cli; public employment convocatorias; contact in the repository)";
const ESPERA_MS = 20_000;
const EN_MEMORIA = 30;
/** Por debajo de esto, un apartado suele ser solo «el programa figura en el anexo». */
const REMITE = 400;
/** Caracteres de texto por respuesta: unas bases del Estado pasan de 500.000. */
const POR_PAGINA = 12_000;

export interface Apartado {
  titulo: string;
  /** Títulos de los apartados que lo contienen («ANEXO II · Programa»). */
  dentro_de: string | null;
  parrafos: string[];
}

const ENTIDADES: Record<string, string> = { amp: "&", lt: "<", gt: ">", quot: '"', apos: "'", nbsp: " " };

export function limpiar(xml: string): string {
  return xml
    .replace(/<[^>]+>/g, "")
    .replace(/&(#x[0-9a-f]+|#\d+|\w+);/gi, (todo, e: string) => {
      if (e[0] !== "#") return ENTIDADES[e] ?? todo;
      const n = /^#x/i.test(e) ? parseInt(e.slice(2), 16) : Number(e.slice(1));
      return n > 0 && n <= 0x10ffff ? String.fromCodePoint(n) : "";
    })
    .replace(/\s+/g, " ")
    .trim();
}

// Clases de párrafo del BOE que son títulos, de mayor a menor.
const NIVEL: Record<string, number> = { anexo: 0, anexo_num: 0, anexo_tit: 0, centro_negrita: 1, articulo: 1, centro_cursiva: 2, centro_redonda: 3 };

/** Apartados del anuncio en su orden. Sin títulos, un único apartado con todo el texto. */
export function apartados(xml: string): Apartado[] {
  const cuerpo = /<texto\b[^>]*>([\s\S]*)<\/texto>/.exec(xml)?.[1];
  if (cuerpo == null) throw new Error("el documento del BOE no tiene el formato esperado");
  const salida: Apartado[] = [{ titulo: "Anuncio", dentro_de: null, parrafos: [] }];
  let titulos: { nivel: number; texto: string; clase: string }[] = [];
  // De qué cuelga la numeración «1.», «2.»… de cada clase: un título suelto entre medias (el nombre
  // de un cuerpo dentro de «2. Plazas») no se convierte en padre de «3. Requisitos».
  const numerados = new Map<string, typeof titulos>();
  for (const m of cuerpo.matchAll(/<table\b[\s\S]*?<\/table>|<p\b([^>]*)>([\s\S]*?)<\/p>/g)) {
    if (m[2] === undefined) {
      const filas = [...m[0].matchAll(/<tr\b[^>]*>([\s\S]*?)<\/tr>/g)].map((f) =>
        [...f[1].matchAll(/<t[dh]\b[^>]*?(?:\/>|>([\s\S]*?)<\/t[dh]>)/g)].map((c) => limpiar((c[1] ?? "").replace(/<\/p>/g, " "))).join(" | "),
      );
      salida.at(-1)!.parrafos.push(...filas.filter((f) => /[^\s|]/.test(f)));
      continue;
    }
    const texto = limpiar(m[2]);
    if (!texto) continue;
    const clase = /class="([^"]*)"/.exec(m[1])?.[1] ?? "";
    const nivel = NIVEL[clase];
    if (nivel === undefined) {
      salida.at(-1)!.parrafos.push(texto);
      continue;
    }
    const previo = titulos.at(-1);
    // «ANEXO II» y su título van en dos párrafos seguidos.
    if (clase === "anexo_tit" && previo?.clase === "anexo_num" && !salida.at(-1)!.parrafos.length) {
      previo.texto = `${previo.texto} · ${texto}`;
      previo.clase = clase;
      salida.at(-1)!.titulo = previo.texto;
      continue;
    }
    if (nivel === 0) numerados.clear();
    const numero = Number(/^(\d+)\.(?!\d)/.exec(texto)?.[1] ?? 0);
    let padres = titulos.filter((t) => t.nivel < nivel);
    if (numero > 1) padres = numerados.get(clase) ?? padres;
    if (numero) numerados.set(clase, padres);
    titulos = [...padres, { nivel, texto, clase }];
    salida.push({ titulo: texto, dentro_de: titulos.slice(0, -1).map((t) => t.texto).join(" · ") || null, parrafos: [] });
  }
  return salida.filter((a) => a.parrafos.length);
}

export const TEMAS_MCP = ["requisitos", "examen", "temario", "solicitud", "tasa", "meritos", "calendario"] as const;
export type Tema = (typeof TEMAS_MCP)[number];

// Sobre el texto sin tildes y en minúsculas. `titulo`: apartados enteros; `parrafo`: si ningún
// título lo dice (anuncios sin apartados).
const TEMAS: Record<Tema, { titulo: RegExp; parrafo: RegExp }> = {
  requisitos: { titulo: /\brequisitos\b(?! y meritos)|\btitulacion\b/, parrafo: /\brequisit|\btitulacion|estar en posesion|nacionalidad|carnet|carne de conducir|permiso de conduc/ },
  examen: { titulo: /proceso selectivo|\bejercicios?\b|fase de oposicion|\bpruebas?\b|procedimiento de seleccion|sistema selectivo|desarrollo de las pruebas/, parrafo: /\bejercicio|fase de oposicion|concurso[ -]oposicion|cuestionario|prueba/ },
  temario: { titulo: /\bprogramas?\b|\btemarios?\b|\btemas\b/, parrafo: /\btemario|\btemas?\b|\bprograma\b/ },
  solicitud: { titulo: /\bsolicitud(?:es)?\b|\binstancias\b|plazo de presentacion|medios electronicos/, parrafo: /\bsolicitud|\binstancia|plazo de presentacion/ },
  tasa: { titulo: /\btasas?\b|derechos de examen/, parrafo: /\btasas?\b|derechos de examen/ },
  meritos: { titulo: /\bmeritos\b|fase de concurso|\bvaloracion\b/, parrafo: /\bmeritos?\b|fase de concurso/ },
  calendario: { titulo: /\bduracion\b|\bcalendario\b/, parrafo: /fecha (?:prevista|del (?:primer )?ejercicio)|primer ejercicio se|celebrara/ },
};

const plano = (t: string) => normalizar(t).replace(/[^a-z0-9]+/g, " ").trim();

const SINONIMOS: string[][] = [["carnet", "carne", "permiso de conducir", "permiso de conduccion", "permiso de circulacion"], ["ingles", "idioma"], ["edad", "anos de edad"]];

/** Formas de lo que se busca: «carnet de conducir» también es «permiso de conducción». */
function formas(buscar: string): string[][] {
  const pedido = plano(buscar);
  const otras = SINONIMOS.filter((s) => s.some((x) => ` ${pedido} `.includes(` ${x} `))).flat();
  return [pedido, ...otras].map((f) => f.split(" ").filter((p) => p.length > 2 && !["del", "los", "las", "una", "con", "por", "para", "que"].includes(p))).filter((f) => f.length);
}

const contiene = (texto: string, palabras: string[]) => palabras.every((p) => ` ${texto}`.includes(` ${p.length > 4 ? raiz(p) : p}`));

export interface Seleccion {
  apartados: Apartado[];
  /** Apartados enteros por su título, o solo los párrafos que hablan de ello. */
  como: "apartados" | "parrafos";
}

export function seleccionar(todos: Apartado[], f: { tema?: Tema; apartado?: string; buscar?: string }): Seleccion {
  let lista = todos;
  let como: Seleccion["como"] = "apartados";
  const parrafosCon = (origen: Apartado[], prueba: (p: string) => boolean) =>
    origen.map((a) => ({ ...a, parrafos: a.parrafos.filter(prueba) })).filter((a) => a.parrafos.length);
  if (f.tema) {
    const { titulo, parrafo } = TEMAS[f.tema];
    lista = todos.filter((a) => titulo.test(plano(`${a.dentro_de ?? ""} ${a.titulo}`)));
    if (!lista.length) {
      como = "parrafos";
      lista = parrafosCon(todos, (p) => parrafo.test(plano(p)));
    }
  }
  if (f.apartado) {
    const pedido = plano(f.apartado);
    lista = todos.filter((a) => pedido && plano(`${a.dentro_de ?? ""} ${a.titulo}`).includes(pedido));
  }
  if (f.buscar) {
    const buscadas = formas(f.buscar);
    como = "parrafos";
    lista = parrafosCon(lista, (p) => buscadas.some((b) => contiene(plano(p), b)));
  }
  return { apartados: lista, como };
}

/** Parte en páginas sin cortar párrafos (salvo los que solos no caben). */
function paginar(lista: Apartado[]): Apartado[][] {
  const paginas: Apartado[][] = [[]];
  let ocupado = 0;
  for (const a of lista) {
    let abierto = false;
    for (const entero of a.parrafos)
      for (let i = 0; i < entero.length; i += POR_PAGINA) {
        const p = entero.slice(i, i + POR_PAGINA);
        if (ocupado && ocupado + p.length > POR_PAGINA) {
          paginas.push([]);
          ocupado = 0;
          abierto = false;
        }
        if (!abierto) paginas.at(-1)!.push({ ...a, parrafos: [] });
        abierto = true;
        paginas.at(-1)!.at(-1)!.parrafos.push(p);
        ocupado += p.length;
      }
  }
  return paginas;
}

/** `maximoMs`: edad máxima de la copia en memoria, para lo que el BOE añade después al anuncio. */
export type Lector = (boeId: string, maximoMs?: number) => Promise<string>;

const memoria = new Map<string, { texto: Promise<string>; hora: number }>();

async function descargar(boeId: string): Promise<string> {
  const pedir = () => fetch(DOCUMENTO + boeId, { headers: { "User-Agent": AGENTE, Accept: "application/xml" }, signal: AbortSignal.timeout(ESPERA_MS) });
  // Un solo reintento, y solo si no hubo respuesta: el BOE a veces tarda en aceptar la conexión.
  const r = await pedir().catch(pedir);
  if (!r.ok) throw new Error(`el BOE respondió ${r.status}`);
  return r.text();
}

/** Lee del BOE con copia en memoria: un anuncio publicado no cambia. Los fallos no se guardan. */
export const leerDelBoe: Lector = (boeId, maximoMs = Infinity) => {
  const copia = memoria.get(boeId);
  if (copia && Date.now() - copia.hora <= maximoMs) return copia.texto;
  const nueva = { texto: descargar(boeId), hora: Date.now() };
  memoria.set(boeId, nueva);
  nueva.texto.catch(() => memoria.get(boeId) === nueva && memoria.delete(boeId));
  if (memoria.size > EN_MEMORIA) memoria.delete(memoria.keys().next().value!);
  return nueva.texto;
};

export interface FiltrosTexto {
  referencia: string;
  tema?: Tema;
  /** Título de un apartado, como sale en «indice». */
  apartado?: string;
  buscar?: string;
  pagina?: number;
}

export async function leerConvocatoria(datos: Datos, f: FiltrosTexto, ctx: Contexto, leer: Lector = leerDelBoe) {
  const ref = f.referencia.trim().toUpperCase();
  const c: Convocatoria | undefined = datos.convocatorias.find((x) => x.referencia.toUpperCase() === ref);
  if (!c) return null;
  // Solo anuncios del BOE que ya están en los datos: nunca una dirección que venga de fuera.
  const boeId = /^BOE-[A-Z]-\d{4}-\d+$/.exec(c.boe_id ?? c.referencia)?.[0];
  if (!boeId) return null;
  const todos = apartados(await leer(boeId));
  const { apartados: lista, como } = seleccionar(todos, f);
  const paginas = paginar(lista);
  const pagina = Math.min(Math.max(f.pagina ?? 1, 1), paginas.length);
  const basesEn = c.analisis?.avisos.find((t) => /bases/.test(t) && /est[aá]n en/.test(t)) ?? null;
  const hayApartado = !f.apartado || seleccionar(todos, { apartado: f.apartado }).apartados.length > 0;
  const largo = lista.reduce((t, a) => t + a.parrafos.join("").length, 0);
  const pedido = [f.apartado && `«${f.apartado}»`, f.tema && `«${f.tema}»`, f.buscar && `«${f.buscar}»`].filter(Boolean).join(" con ");
  return {
    referencia: c.referencia,
    titulo: frase(c.titulo) || c.referencia,
    organismo: c.organismo,
    tema: f.tema,
    buscar: f.buscar,
    encontrado: lista.length > 0,
    nota: lista.length
      ? como === "parrafos"
        ? "Son solo los párrafos que lo mencionan, sin su contexto: si hay duda, lee el apartado entero."
        : largo < REMITE
          ? "El apartado es muy breve y puede remitir a un anexo: búscalo en «indice» y pídelo con «apartado»."
          : undefined
      : !hayApartado
        ? `El anuncio no tiene ningún apartado que se llame «${f.apartado}». Elige uno de «indice», o usa «tema» o «buscar». No digas que el anuncio no trata de ello.`
        : `El anuncio del BOE no menciona ${pedido || "nada más"}. Eso no significa que no se pida: ${basesEn ? "hay que mirarlo en las bases." : "puede estar en las bases o en otra norma que cite el anuncio."}`,
    donde_estan_las_bases: basesEn,
    boletin_de_las_bases: boletinDeLasBases(c),
    pagina,
    paginas: paginas.length,
    texto: paginas[pagina - 1],
    // Para pedir otra cosa: qué apartados tiene el anuncio.
    indice: pagina === 1 || !hayApartado ? [...new Set(todos.map((a) => a.dentro_de ?? a.titulo))].slice(0, 60) : undefined,
    plazo: plazo(c, ctx),
    aviso_boe: c.observaciones ?? undefined,
    url_oficial: c.enlaces?.info ?? c.enlaces?.pdf ?? null,
    fuente: fuente(datos.meta),
  };
}
