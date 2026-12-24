// Cómo entiende el MCP lo que se le pregunta: lugares («Euskadi», «Vizcaya») y puestos («TAG»,
// «oposiciones de administrativo»). Los nombres de lugar vienen del CLI (meta.lugares).
import type { Convocatoria } from "../datos";
import { comunidad, normalizar, provincia, raiz } from "../formato";

export interface FiltroLugar {
  comunidad?: string;
  provincia?: string;
  /** El anuncio no dice la isla: se busca en su provincia. */
  isla?: string;
}
export type Lugares = Record<string, FiltroLugar>;

/** Como `norm` del CLI: sin tildes, en minúsculas y con espacios sueltos. */
const clave = (t: string) => normalizar(t).replace(/[^a-z0-9]+/g, " ").trim();

export const palabras = (t: string) => clave(t).split(" ").filter(Boolean);

// Palabras de la pregunta que no distinguen una convocatoria de otra.
export const VACIAS = new Set(
  ("a al con de del el en la las lo los o para por que u un una y e " +
    "oposicion oposiciones convocatoria convocatorias plaza plazas empleo publico proceso procesos selectivo selectivos " +
    "puesto puestos trabajo trabajar examen").split(" "),
);

// Formas distintas de pedir el mismo puesto. Cada fila son equivalentes entre sí.
const EQUIVALENTES: string[][] = [
  ["policia local", "policia municipal", "guardia urbana", "guardia urbano"],
  ["tag", "tecnico administracion general"],
  ["abogado", "abogada", "letrado", "letrada", "asesor juridico", "asesora juridica"],
  ["informatico", "informatica", "tecnologias informacion", "tic"],
  ["enfermeria", "enfermero"],
  ["barrendero", "barrendera", "limpieza viaria"],
  ["socorrista", "salvamento"],
  ["electricista", "electricidad"],
  ["tcae", "auxiliar enfermeria", "cuidados auxiliares enfermeria"],
  ["funcionario prisiones", "funcionaria prisiones", "prisiones", "instituciones penitenciarias"],
  ["aparejador", "aparejadora", "arquitecto tecnico"],
  ["secretario interventor", "secretaria interventora", "interventor", "interventora", "habilitacion nacional"],
  ["bibliotecario", "bibliotecaria", "biblioteca"],
  ["archivero", "archivera", "archivo"],
  ["bedel", "conserje", "ordenanza"],
  ["chofer", "conductor"],
  ["enterrador", "enterradora", "sepulturero"],
];

/** ¿Empieza alguna palabra del texto por esta raíz? Las siglas y palabras muy cortas, enteras. */
export const contiene = (texto: string, palabra: string) =>
  palabra.length <= 3 ? texto.includes(` ${palabra} `) : texto.includes(` ${raiz(palabra)}`);

const conBordes = (partes: (string | null | undefined)[]) => ` ${partes.filter(Boolean).map((p) => clave(p!)).join(" ")} `;

export const textoDe = (c: Convocatoria) => conBordes([c.titulo, c.cuerpo, c.organismo, c.descripcion, c.titulacion, c.palabras, c.referencia, ...(c.servicios ?? [])]);

export interface Consulta {
  coincide: (c: Convocatoria) => boolean;
  /** Otras formas del puesto que también se han buscado. */
  tambien: string[];
}

export function consultaTexto(texto: string | undefined): Consulta {
  const pedidas = palabras(texto ?? "").filter((p) => !VACIAS.has(p));
  if (!pedidas.length) return { coincide: () => true, tambien: [] };
  const frase = ` ${pedidas.map(raiz).join(" ")} `;
  const alternativas = [pedidas];
  const tambien: string[] = [];
  for (const fila of EQUIVALENTES) {
    const dicha = fila.find((f) => frase.includes(` ${palabras(f).map(raiz).join(" ")} `));
    if (!dicha) continue;
    // El resto de la pregunta («abogado urbanismo») se mantiene en cada alternativa.
    const suyas = new Set(palabras(dicha).map(raiz));
    const resto = pedidas.filter((p) => !suyas.has(raiz(p)));
    for (const otra of fila) {
      const nuevas = palabras(otra);
      if (nuevas.every((n) => suyas.has(raiz(n)))) continue;
      alternativas.push([...resto, ...nuevas]);
      tambien.push(otra);
    }
  }
  return {
    coincide: (c) => {
      const t = textoDe(c);
      return alternativas.some((a) => a.every((p) => contiene(t, p)));
    },
    tambien,
  };
}

// Cómo se llaman los puestos de cada carrera: «Derecho» también es «letrado» o «jurista».
const CARRERAS: [string, string[]][] = [
  ["derecho", ["jurista", "juridico", "abogado", "letrado"]],
  ["medicina", ["medico"]],
  ["enfermeria", ["enfermero"]],
  ["psicologia", ["psicologo"]],
  ["farmacia", ["farmaceutico"]],
  ["fisioterapia", ["fisioterapeuta"]],
  ["veterinaria", ["veterinario"]],
  ["arquitectura", ["arquitecto"]],
  ["ingenieria", ["ingeniero"]],
  ["informatica", ["informatico", "tecnologias informacion", "sistemas informacion"]],
  ["economia", ["economista"]],
  ["trabajo social", ["trabajador social"]],
  ["educacion social", ["educador social"]],
  ["magisterio", ["maestro"]],
  ["educacion infantil", ["maestro", "educador infantil"]],
  ["educacion primaria", ["maestro"]],
  ["biblioteconomia", ["bibliotecario", "biblioteca", "archivero", "archivo"]],
  ["periodismo", ["periodista"]],
  ["biologia", ["biologo"]],
  ["quimica", ["quimico"]],
  ["arqueologia", ["arqueologo"]],
];

/** ¿Nombra el puesto o la titulación esta carrera? No mira el organismo ni la disposición. */
export function consultaCarrera(carrera: string | undefined): ((c: Convocatoria) => boolean) | null {
  const pedidas = palabras(carrera ?? "").filter((p) => !VACIAS.has(p) && !["grado", "graduado", "graduada", "licenciado", "licenciada", "licenciatura"].includes(p));
  if (!pedidas.length) return null;
  const dicha = pedidas.join(" ");
  const alternativas = [pedidas, ...CARRERAS.filter(([nombre]) => ` ${dicha} `.includes(` ${nombre} `)).flatMap(([, puestos]) => puestos.map(palabras))];
  return (c) => {
    const t = conBordes([c.titulo, c.cuerpo, c.titulacion, c.palabras]);
    return alternativas.some((a) => a.every((p) => contiene(t, p)));
  };
}

export interface ConsultaLugar {
  coincide: (c: Convocatoria) => boolean;
  /** Cómo se ha entendido, para que el asistente lo cuente si hace falta. */
  entendido: string | null;
  /** Partes que no son comunidad ni provincia: se buscan en el nombre del organismo. */
  municipios: { nombre: string; coincide: (c: Convocatoria) => boolean }[];
}

const PREFIJO = /^(?:la )?(?:provincia|comunidad autonoma|comunidad) (?:de |del )?/;

function resolver(texto: string, lugares: Lugares): { filtro: FiltroLugar } | null {
  const k = clave(texto);
  // «provincia de Valencia» es la provincia; «Comunidad de Madrid» ya está en la lista.
  const filtro = lugares[k] ?? lugares[k.replace(PREFIJO, "")];
  return filtro ? { filtro } : null;
}

export function consultaLugar(texto: string | undefined, lugares: Lugares): ConsultaLugar {
  if (!texto || !clave(texto)) return { coincide: () => true, entendido: null, municipios: [] };
  // «Sevilla, Andalucía» o «Sevilla (Andalucía)»: todas las partes, si no es ya un nombre entero.
  const partes = resolver(texto, lugares) ? [texto] : texto.split(/[,;·()]| - /).filter((p) => clave(p));
  const entendidos: string[] = [];
  const municipios: ConsultaLugar["municipios"] = [];
  const pruebas = partes.map((parte) => {
    const f = resolver(parte, lugares)?.filtro;
    if (f?.comunidad) {
      entendidos.push(comunidad(f.comunidad));
      return (c: Convocatoria) => c.comunidad === f.comunidad;
    }
    if (f?.provincia) {
      entendidos.push(f.isla ? `provincia de ${provincia(f.provincia)}: los anuncios no indican la isla (${f.isla})` : `provincia de ${provincia(f.provincia)}`);
      return (c: Convocatoria) => c.provincia === f.provincia;
    }
    // Un municipio: por el nombre del organismo («Ayuntamiento de Vigo»).
    const nombre = palabras(parte).filter((p) => p !== "ayuntamiento" && p !== "ciudad");
    entendidos.push(`organismos de «${parte.trim()}»`);
    const buscado = ` ${nombre.join(" ")} `;
    const coincide = (c: Convocatoria) => conBordes([c.organismo]).includes(buscado);
    municipios.push({ nombre: parte.trim(), coincide });
    return coincide;
  });
  return { coincide: (c) => pruebas.every((p) => p(c)), entendido: entendidos.join(" + "), municipios };
}
