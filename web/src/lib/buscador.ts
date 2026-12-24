// Buscador de la web. Usa las mismas piezas que el MCP (qué puesto y qué lugar se piden, qué está
// abierto, qué no se sabe), para que los dos den lo mismo. Se ejecuta en el navegador.
import type { Convocatoria } from "./datos";
import { GRUPOS, comunidad, normalizar, provincia, raiz } from "./formato";
import { VACIAS, consultaLugar, consultaTexto, contiene, palabras, textoDe, type Lugares } from "./mcp/busqueda";
import { esEstatal, sinFecha, sinGrupo, tieneTurno, vigentes, type Contexto, type Datos, type GRUPOS_MCP } from "./mcp/consultas";

export interface Filtros {
  /** Puesto y, si se quiere, lugar: «administrativo en Galicia». */
  q: string;
  /** «c:GALICIA» (comunidad) o «p:LUGO» (provincia). */
  lugar: string;
  grupo: "" | (typeof GRUPOS_MCP)[number];
  libre: boolean;
  semana: boolean;
  /** Lo que se avisa aparte y se puede añadir. */
  conSinGrupo: boolean;
  conEstatales: boolean;
  conSinFecha: boolean;
}

export const VACIO: Filtros = { q: "", lugar: "", grupo: "", libre: false, semana: false, conSinGrupo: false, conEstatales: false, conSinFecha: false };

export interface Resultado {
  referencias: string[];
  /** Lugar que se ha entendido en el texto. */
  lugar: string | null;
  /** Cuántas cumplen lo demás, pero no se puede afirmar que encajen. */
  sinGrupo: number;
  estatales: number;
  sinFecha: number;
  turnoSinDato: number;
}

const CAMPOS = [
  "referencia", "titulo", "organismo", "ambito", "comunidad", "provincia", "grupo_codigo", "grupos", "grupo_incompleto",
  "servicios", "cuerpo", "via", "cierre", "estado", "plazas", "descripcion", "titulacion", "palabras",
] as const;

/** Solo lo que hace falta para buscar, sin campos vacíos: es lo que descarga el navegador. */
export function ligera(c: Convocatoria): Partial<Convocatoria> {
  const con = (o: object) => Object.fromEntries(Object.entries(o).filter(([, v]) => v != null && v !== false && !(Array.isArray(v) && !v.length)));
  return con({ ...Object.fromEntries(CAMPOS.map((k) => [k, c[k]])), plazas_detalle: con(c.plazas_detalle ?? {}) });
}

/** Separa el lugar de una pregunta: «bombero en la provincia de Madrid» → «bombero» y «madrid».
 *  Un municipio se queda en el texto, que también se busca en el nombre del organismo. */
export function separarLugar(q: string, lugares: Lugares): { texto: string; lugar: string | null } {
  const p = normalizar(q).split(/[^a-z0-9]+/).filter(Boolean);
  for (let n = Math.min(5, p.length); n > 0; n--) {
    for (let i = p.length - n; i >= 0; i--) {
      const nombre = p.slice(i, i + n).join(" ");
      if (!Object.hasOwn(lugares, nombre)) continue;
      const antes = p.slice(0, i).join(" ").replace(/(?:^| )(?:en |de |por )?(?:la )?(?:provincia|comunidad autonoma|comunidad)(?: de| del)?$/, "");
      return { texto: [antes, ...p.slice(i + n)].join(" ").trim(), lugar: nombre };
    }
  }
  return { texto: q, lugar: null };
}

/** «Administrativo C1» o «grupo B»: el grupo escrito vale como el del menú. */
export function separarGrupo(q: string): { texto: string; grupo: Filtros["grupo"] } {
  const m = / (?:(?:sub)?grupo )?(a1|a2|c1|c2) | (?:sub)?grupo (b|ap) /.exec(` ${palabras(q).join(" ")} `);
  if (!m) return { texto: q, grupo: "" };
  const g = (m[1] ?? m[2])!.toUpperCase();
  return { texto: ` ${palabras(q).join(" ")} `.replace(m[0], " ").trim(), grupo: (g === "AP" ? "SIN" : g) as Filtros["grupo"] };
}

// Hoy y seis días más, como la cifra «cierran en 7 días» de la portada.
const masDias = (iso: string, n: number) => new Date(Date.parse(`${iso}T00:00:00Z`) + n * 86400000).toISOString().slice(0, 10);

export function buscarEnWeb(datos: Datos, pedido: Filtros, ctx: Contexto): Resultado {
  const escrito = pedido.grupo ? { texto: pedido.q, grupo: pedido.grupo } : separarGrupo(pedido.q);
  const r = buscarCon(datos, { ...pedido, q: escrito.texto, grupo: escrito.grupo }, ctx);
  // «Permiso C1»: si como grupo no sale nada, tal cual se ha escrito.
  return r.referencias.length || escrito.grupo === pedido.grupo ? r : buscarCon(datos, pedido, ctx);
}

function buscarCon(datos: Datos, f: Filtros, ctx: Contexto): Resultado {
  const partido = separarLugar(f.q, datos.meta.lugares);
  const intento = (textoPedido: string, lugarPedido: string | null) => {
    const texto = consultaTexto(textoPedido);
    const sitio = consultaLugar(lugarPedido ?? undefined, datos.meta.lugares);
    const [tipo, ...resto] = f.lugar.split(":");
    const elegido = resto.join(":");
    const enLugar = (c: Convocatoria) => sitio.coincide(c) && (!elegido || (tipo === "c" ? c.comunidad : c.provincia) === elegido);
    const cumple = (c: Convocatoria) => texto.coincide(c) && !(f.libre && tieneTurno(c, "libre") === false);
    const grupo = f.grupo;
    const deGrupo = (c: Convocatoria) => !grupo || c.grupo_codigo === grupo || (c.grupos ?? []).includes(grupo);
    const dudaGrupo = (c: Convocatoria) => !!grupo && !deGrupo(c) && sinGrupo(c, grupo);

    const abiertas = vigentes(datos, ctx).filter((c) => cumple(c) && (!f.semana || (!!c.cierre && c.cierre <= masDias(ctx.hoy, 6))));
    const hayLugar = !!lugarPedido || !!elegido;
    const estatal = (c: Convocatoria) => hayLugar && !enLugar(c) && esEstatal(c);
    const zona = abiertas.filter((c) => enLugar(c) || (f.conEstatales && estatal(c)));
    const lista = zona.filter((c) => deGrupo(c) || (f.conSinGrupo && dudaGrupo(c)));
    // Sin fecha de cierre no se sabe si cierran esta semana.
    const dudosas = f.semana ? [] : sinFecha(datos).filter((c) => cumple(c) && enLugar(c) && (deGrupo(c) || dudaGrupo(c)));
    const todas = f.conSinFecha ? [...lista, ...dudosas] : lista;
    return {
      referencias: todas.map((c) => c.referencia),
      lugar: sitio.entendido,
      sinGrupo: zona.filter(dudaGrupo).length,
      estatales: abiertas.filter((c) => estatal(c) && (deGrupo(c) || (f.conSinGrupo && dudaGrupo(c)))).length,
      sinFecha: dudosas.length,
      turnoSinDato: f.libre ? todas.filter((c) => tieneTurno(c, "libre") === null).length : 0,
    };
  };
  const r = intento(partido.texto, partido.lugar);
  // «Universidad de León»: si separando el lugar no sale nada, todo el texto junto.
  if (partido.lugar && !r.referencias.length && !r.sinGrupo && !r.estatales && !r.sinFecha) {
    const junto = intento(f.q, null);
    if (junto.referencias.length) return junto;
  }
  return r;
}

/** Comunidades y provincias con convocatorias, para el desplegable. */
export function opcionesLugar(lista: Convocatoria[]) {
  const mapa = new Map<string, Set<string>>();
  for (const c of lista) {
    if (!c.comunidad) continue;
    if (!mapa.has(c.comunidad)) mapa.set(c.comunidad, new Set());
    if (c.provincia) mapa.get(c.comunidad)!.add(c.provincia);
  }
  const orden = (a: { nombre: string }, b: { nombre: string }) => a.nombre.localeCompare(b.nombre, "es");
  return [...mapa]
    .map(([clave, ps]) => ({
      valor: `c:${clave}`,
      nombre: comunidad(clave),
      provincias: [...ps].map((p) => ({ valor: `p:${p}`, nombre: provincia(p) })).filter((p) => p.nombre !== comunidad(clave)).sort(orden),
    }))
    .sort(orden);
}

/** Otros nombres de una opción del menú: «Euskadi», «Vizcaya», «Mallorca». */
export function otrosNombres(valor: string, lugares: Lugares): string[] {
  const [tipo, ...resto] = valor.split(":");
  const clave = resto.join(":");
  return Object.entries(lugares)
    .filter(([, f]) => (tipo === "p" ? f.provincia === clave : f.comunidad === clave || (!!f.provincia && provincia(f.provincia) === comunidad(clave))))
    .map(([nombre]) => nombre);
}

export interface Salida {
  texto: string;
  filtros: Filtros;
}

/** Cuántas letras hay que cambiar para pasar de una palabra a otra. */
function distancia(a: string, b: string): number {
  let fila = Array.from({ length: b.length + 1 }, (_, i) => i);
  for (let i = 1; i <= a.length; i++) {
    const nueva = [i];
    for (let j = 1; j <= b.length; j++) nueva[j] = Math.min(fila[j]! + 1, nueva[j - 1]! + 1, fila[j - 1]! + (a[i - 1] === b[j - 1] ? 0 : 1));
    fila = nueva;
  }
  return fila[b.length]!;
}

// Quien escribe sus estudios en la caja: a qué grupos del menú corresponde ese nivel.
const ESTUDIOS: [RegExp, Filtros["grupo"][]][] = [
  [/ (sin (estudios|titulo|titulacion)) /, ["SIN"]],
  [/ (eso|graduado escolar|secundaria) /, ["C2"]],
  [/ (bachillerato|bachiller|grado medio) /, ["C1"]],
  [/ (grado superior|tecnico superior|fp superior) /, ["B"]],
  [/ (universitario|universitaria|universidad|carrera|licenciatura|licenciado|licenciada|graduado|graduada) /, ["A1", "A2"]],
];

/** Sin resultados: qué palabra no sale en ninguna abierta y por dónde seguir. Solo se ofrece lo que da algo. */
export function salidas(datos: Datos, f: Filtros, ctx: Contexto): { sobra: string[]; opciones: Salida[] } {
  const base: Filtros = { ...f, conSinGrupo: false, conEstatales: false, conSinFecha: false };
  const cuantas = (x: Filtros) => buscarEnWeb(datos, x, ctx).referencias.length;
  const opciones: Salida[] = [];
  const ofrecer = (filtros: Filtros, texto: (n: number) => string) => {
    const n = cuantas(filtros);
    if (n && opciones.length < 3) opciones.push({ texto: texto(n), filtros });
    return n > 0;
  };

  const abiertas = vigentes(datos, ctx);
  const textos = abiertas.map(textoDe);
  const lugares = new Set(Object.keys(datos.meta.lugares).flatMap((l) => l.split(" ")));
  const pedidas = palabras(f.q);
  const tal = new Map((f.q.match(/[\p{L}\p{N}]+/gu) ?? []).map((w) => [normalizar(w), w.toLowerCase()]));
  const sobra = pedidas.filter((p) => !VACIAS.has(p) && !/^(a1|a2|b|c1|c2|ap|grupo|subgrupo)$/.test(p) && !lugares.has(p) && !textos.some((t) => contiene(t, p)));

  const escrito = ` ${pedidas.join(" ")} `;
  const nivel = ESTUDIOS.find(([re]) => re.test(escrito));
  if (nivel && !f.grupo) {
    const resto = escrito.replace(nivel[0], " ").trim();
    for (const grupo of nivel[1]) ofrecer({ ...base, q: resto, grupo }, (n) => `Ver ${n} del grupo ${GRUPOS[grupo]!.corto}: ${GRUPOS[grupo]!.estudios}`);
    if (opciones.length) return { sobra: [], opciones };
  } else if (sobra.length) {
    // Erratas: la palabra más parecida de los puestos y lugares que hay. Una letra; dos si es larga.
    const vocabulario = new Map<string, { escrita: string; veces: number }>();
    for (const c of abiertas)
      for (const w of `${(c.titulo ?? "").toLowerCase()} ${c.comunidad ? comunidad(c.comunidad) : ""} ${provincia(c.provincia)}`.match(/\p{L}{4,}/gu) ?? []) {
        const v = vocabulario.get(normalizar(w));
        if (v) v.veces++;
        else vocabulario.set(normalizar(w), { escrita: w, veces: 1 });
      }
    const parecida = (p: string) => {
      const tope = p.length >= 8 ? 2 : 1;
      return [...vocabulario]
        .filter(([w]) => p.length >= 4 && w[0] === p[0] && Math.abs(w.length - p.length) <= tope)
        .map(([w, v]) => ({ ...v, d: distancia(p, w) }))
        .filter((v) => v.d <= tope)
        .sort((a, b) => a.d - b.d || b.veces - a.veces)[0]?.escrita;
    };
    const cambios = new Map(sobra.map((p) => [p, parecida(p)]));
    if ([...cambios.values()].some(Boolean)) {
      const q = pedidas.map((p) => cambios.get(p) ?? vocabulario.get(p)?.escrita ?? tal.get(p) ?? p).join(" ");
      if (ofrecer({ ...base, q }, () => `¿Querías decir «${q}»?`)) return { sobra: [], opciones };
    }
    const q = pedidas.filter((p) => !sobra.includes(p)).map((p) => tal.get(p) ?? p).join(" ").replace(/( (en|de|del|la|el))+$/, "");
    // «Auxilio» casa con «auxiliar» por la raíz, pero es otro puesto: solo si la palabra sale de verdad.
    const quedan = palabras(q).filter((p) => !VACIAS.has(p));
    const sale = (p: string) => textos.some((t) => new RegExp(` ${raiz(p)}(as|os|es|a|o|s)? `).test(t));
    if (quedan.length && quedan.every((p) => lugares.has(p) || sale(p))) ofrecer({ ...base, q }, (n) => `Ver ${n} de «${q}»`);
  }

  // «Enfermera Cuenca»: el mismo puesto, sin el lugar.
  const partido = separarLugar(f.q, datos.meta.lugares);
  if (!opciones.length && partido.lugar && partido.texto) {
    const q = palabras(partido.texto).map((p) => tal.get(p) ?? p).join(" ").replace(/( (en|de|del|la|el))+$/, "");
    ofrecer({ ...base, q, lugar: "" }, (n) => `Ver ${n} de «${q}» en toda España`);
  }

  if (f.semana) ofrecer({ ...base, semana: false }, (n) => `Quitar «Cierra pronto» (${n})`);
  if (f.libre) ofrecer({ ...base, libre: false }, (n) => `Quitar «Turno libre» (${n})`);
  if (f.grupo) ofrecer({ ...base, grupo: "" }, (n) => `Cualquier grupo (${n})`);
  if (f.lugar) ofrecer({ ...base, lugar: "" }, (n) => `Toda España (${n})`);
  if (!opciones.length && f.q.trim() && (f.lugar || f.grupo || f.libre || f.semana)) ofrecer({ ...base, q: "" }, (n) => `Quitar «${f.q.trim()}» (${n})`);
  return { sobra, opciones };
}
